"""G-0712c (owner order 2026-12-26): the trigger of the open questions for the owner files (`umwayi/openq.py`, G-0712b).

Flow position: gaps and stuck tasks are found by the gap feed (`umwayi/gapfeed.py`) and become queue task rows for goal creation. Some of them can
only be fixed by a change to a file the owner keeps (the Yes rule of rules.yaml, the roster, a limit). The gap row keeps going as before; this
lane, at the panel steps after the loop (next to `deploy/amendlane.py`), adds ONE question for the owner and waits for nothing:

1. picks the open gap rows whose cause word is `tool_blocked_by_rule`, `rules_said_ask`, `config` or `rule_blocks_tool` and that were not tried;
2. asks the guide ONE bounded question. The answer is ONE line in a fixed shape the code parses (as `panel.parse_verdict` does for a verdict):
   `UMWAYI-OWNERQ NONCE {json}` with the keys file, old, new, evidence, why, options, risk, recommended; or `UMWAYI-OWNERQ NONCE none`.
   No free prose is read. A file that is not an owner file, a bad shape, or two lines give no question;
3. runs `deploy/researchstep.ensure` with `openq.research_topic(file, issue)`, so stored research ids exist (research is mandatory);
4. calls `openq.file_question` (dedupe by the hash of file and exact change; a No that stands keeps it closed) and says
   `Open question Q-nnnn filed for FILE: ...`.

At most MAX_PER_SLICE new questions in a slice (a number, never a limit on work). A row is tried once: the answer, filed or none, is kept in
`.umwayi/open-questions/tried.json`, so the guide is not asked again for it. G-0714b (Q-1624): an answer that does not parse is asked ONE more time
with a new nonce (the guide is asked at most twice for a row); the first try is kept as `ROW#1`, the final one as `ROW`. No owner file is written. Nothing here reaches `umwayi/amend.py`.
"""
from __future__ import annotations

import json
import re
import secrets
from pathlib import Path

from umwayi import fsutil, openq, panel, research, taskqueue
from umwayi.errors import UsageError

TAG = "UMWAYI-OWNERQ"
MAX_PER_SLICE = 2
WORDS = ("tool_blocked_by_rule", "rules_said_ask", "config", "rule_blocks_tool")
TRIED = "tried.json"
MAX_ANSWER = 4000
KEYS = ("file", "old", "new", "evidence", "why", "options", "risk", "recommended")
_TITLE = re.compile(r"(G-[A-Z]?\d{4,}) (T-\d{2}) (?:parked as (\w+)|(rule_blocks_tool)):")
LINE_FILED = "Open question {qid} filed for {file}: {what}"
LINE_NONE = "Open question not filed for gap {row}: {why}."
LINE_RETRY = "Open question for gap {row}: the guide's answer was not in the fixed shape, so it is asked once more with a new nonce."  # G-0714b (Q-1624)
RETRY_MARK = "#1"  # the key suffix of the first try in tried.json


def cause_of(row):
    """The cause word of a gap row title, or None when the row is not one of WORDS."""
    m = _TITLE.match(row.title)
    word = (m.group(3) or m.group(4)) if m else None
    return word if word in WORDS else None


def prompt(row, nonce: str) -> str:
    owner = ", ".join(openq.OWNER_FILES) + ", " + openq.OWNER_PREFIX + "*"
    return (f"A gap row of the queue waits for a plan: {row.id} {row.title}\n{row.recommendation[:500]}\n\n"
            "Decide whether ONLY a change to a file that the owner keeps can fix it. The owner files are: " + owner + ".\n"
            "If yes, name the one file and the exact change (the old text and the new text, or the key and the value). "
            "Answer with exactly ONE line and nothing that you want read besides it:\n"
            f'{TAG} {nonce} {{"file": "...", "old": "...", "new": "...", "evidence": "...", "why": "...", "options": "...", '
            '"risk": "...", "recommended": "..."}\n'
            f"If no owner file needs to change, answer exactly: {TAG} {nonce} none\n"
            "The row stays and keeps going; nothing waits for the answer. Do not write any file.")


def parse(text, nonce: str):
    """The change as a dict with KEYS, the word `none`, or None when there is not exactly one well formed line of this nonce."""
    if not isinstance(text, str) or not isinstance(nonce, str) or not re.fullmatch(r"[0-9a-f]{8,64}", nonce):
        return None
    prefix = f"{TAG} {nonce} "
    found = []
    for ln in text.split("\n"):
        norm = ln if ln.startswith(prefix) else ln.lstrip(panel._MD_LEAD).rstrip(panel._MD_TAIL)
        if norm.startswith(prefix):
            found.append(norm[len(prefix):].strip())
    if len(found) != 1 or len(found[0]) > MAX_ANSWER:
        return None
    if found[0] == "none":
        return "none"
    try:
        data = json.loads(found[0])
    except ValueError:
        return None
    if not isinstance(data, dict) or set(data) != set(KEYS) or not all(isinstance(data[k], str) for k in KEYS):
        return None
    return data if openq.is_owner_file(data["file"]) else None


def _tried(root) -> dict:
    try:
        data = json.loads((Path(root) / openq.DIR / TRIED).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _mark(root, rid: str, state: str) -> None:
    data = _tried(root)
    data[rid] = state
    folder = Path(root) / openq.DIR
    folder.mkdir(parents=True, exist_ok=True)
    fsutil.atomic_write(folder / TRIED, (json.dumps(data, sort_keys=True) + "\n").encode("utf-8"), mode=0o600)


def run(root, names, today, ask=None, out=print, cap=MAX_PER_SLICE, ensure=None, nonce=None) -> list:
    """The steps above. `ask(root, name, prompt)` asks the guide (tests pass a fake), `ensure` is researchstep.ensure. Returns the ids of the
    new question rows. Never raises."""
    root, filed = Path(root), []
    try:
        names = list(names)
        if not names or cap <= 0:
            return filed
        if ask is None:
            from deploy import shadow
            ask = shadow._agent_run
        if ensure is None:
            from deploy import researchstep
            ensure = researchstep.ensure
        tried = _tried(root)
        for row in taskqueue.list_rows(root, status="open", kind="task"):
            if len(filed) >= cap:
                break
            if cause_of(row) is None or row.id in tried:
                continue
            n = nonce() if nonce else secrets.token_hex(8)
            got = parse(ask(str(root), names[0], prompt(row, n)), n)
            if got is None:  # G-0714b (Q-1624, owner 2026-12-27): an unparseable answer is asked once more with a new nonce, then `none`
                _mark(root, row.id + RETRY_MARK, "none")  # the first try, kept in tried.json beside the final mark
                n2 = nonce() if nonce else secrets.token_hex(8)
                if n2 == n:
                    n2 = secrets.token_hex(8)
                out(LINE_RETRY.format(row=row.id))
                got = parse(ask(str(root), names[0], prompt(row, n2)), n2)
            if not isinstance(got, dict):
                _mark(root, row.id, "none")
                out(LINE_NONE.format(row=row.id, why="the guide named no owner file change in the fixed shape" if got is None else "no owner file needs to change"))
                continue
            topic = openq.research_topic(got["file"], row.id)
            ensure(root, topic, today, out=out)
            ids = [i["id"] for i in research.matching(root, topic, today)[-3:]]
            try:
                qrow, added = openq.file_question(root, got["file"], got["old"], got["new"], row.id, got["evidence"], got["why"], got["options"],
                                                  got["risk"], got["recommended"], ids, today)
            except UsageError as e:
                _mark(root, row.id, "none")
                out(LINE_NONE.format(row=row.id, why=str(e)[:160]))
                continue
            _mark(root, row.id, "filed")
            if added:
                filed.append(qrow.id)
                out(LINE_FILED.format(qid=qrow.id, file=got["file"], what=got["recommended"][:120]))
    except Exception:  # noqa: BLE001  a fault here never stops the panel steps
        try:
            out("Open question lane: stopped by an unexpected error. Nothing more was done in it.")
        except Exception:  # noqa: BLE001
            pass
    return filed
