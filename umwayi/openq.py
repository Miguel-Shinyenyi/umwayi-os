"""G-0712b (owner order 2026-12-26): open questions for the owner files.

Some stuck tasks and gaps can only be fixed by a change to a file the owner keeps: queue.md, rules.yaml, agents.yaml, units.yaml,
autonomy.yaml, guidance.yaml, credits.yaml, jobs.yaml, main-goal.md, .github/* and deploy/projects.json. The panel may not write them
and no vote may change them (`umwayi/amend.py` never shapes them, `umwayi/panel.py` never gives them an owner file class). Until now such a need
was a plan wait or a loose note. This module files ONE open question for each proposed change and lets everything run with the file as it is.

It reuses what exists, it builds no new queue kind and no new command:
  * the row is a queue row of kind `decision` whose title ends in `?` (`taskqueue.is_ask_title`), added with `taskqueue.add_once`, so an open
    row of the same title is not added twice and a No that stands (`taskqueue.kept_no`) keeps the same question from coming back;
  * the title carries a key made of the file and the exact change, so the same file and change is one question for ever;
  * the recommendation carries the word `owner-file-change`, which `queuedecide.NEVER` keeps with the owner, in shadow mode too (it is not
    in `shadowresolve.SOFT_QUEUE_WORDS`): the panel may log a recommendation and never answers the row;
  * the owner answers with the existing `umwayi queue answer ID Yes` (agree) or `umwayi queue answer ID No --revisit-if ...` (disagree);
  * the detail (what, why, options, the research ids, the risk, the recommended option, the old and new text) is written to
    `.umwayi/open-questions/KEY.md`; research is mandatory: the ids must exist in the research store (`umwayi/research.py`).
Agree applies nothing here. The owner applies the change in the owner file the way the owner always did. Nothing waits for the answer.
Pure: no network, no subprocess, no clock (callers pass `today`)."""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from umwayi import fsutil, research, taskqueue
from umwayi.errors import UsageError

WORD = "owner-file-change"
DIR = ".umwayi/open-questions"
OWNER_FILES = ("queue.md", "rules.yaml", "agents.yaml", "units.yaml", "autonomy.yaml", "guidance.yaml", "credits.yaml", "jobs.yaml",
               "main-goal.md", "deploy/projects.json")
OWNER_PREFIX = ".github/"
NEVER_FILES = ("umwayi/panel.py", "umwayi/amend.py")  # code, never an owner file here: a proposal naming them is refused
HEADING = "Open questions for you (owner files)"
KEEPS_RUNNING = "Everything keeps running with the file as it is until you decide."
MAX_FIELD = 600
MAX_WHAT = 160
_ISSUE = re.compile(r"(?:Q-[A-Z]?\d{4,}|E\d{1,3}-\d{1,3}|G-[A-Z]?\d{4,}(?: task T-\d{2})?)")
_KEY = re.compile(r"[0-9a-f]{8}")
_TITLE = re.compile(r"Change (\S{1,80}) \(([0-9a-f]{8})\), do you agree\?")
_YES = re.compile(r"(?i)(?:yes|agree|accept)\b.*")


def is_owner_file(path) -> bool:
    """True for a path that is an owner file by name (a plain, relative, forward slash path)."""
    p = path.strip() if isinstance(path, str) else ""
    if not p or p.startswith("/") or ".." in p.split("/") or "\\" in p or p in NEVER_FILES:
        return False
    return p in OWNER_FILES or (p.startswith(OWNER_PREFIX) and len(p) > len(OWNER_PREFIX))


def key(path: str, old: str, new: str) -> str:
    """The same file and the same exact change always give the same 8 hex characters."""
    return hashlib.sha256(f"{path}\n{old}\n{new}".encode("utf-8")).hexdigest()[:8]


def title(path: str, k: str) -> str:
    return f"Change {path} ({k}), do you agree?"


def detail_path(root, k: str) -> Path:
    return Path(root) / DIR / f"{k}.md"


def _field(value, what: str, limit: int = MAX_FIELD, required: bool = True) -> str:
    v = value.strip() if isinstance(value, str) else ""
    if (required and not v) or len(v) > limit or "\x00" in v or research._secret(v):
        raise UsageError(f"open question: {what} must be plain text of 1 to {limit} characters and hold no secret. Nothing was filed.")
    return v


def research_topic(path: str, issue: str) -> str:
    """The topic a research pass uses for the proposal (the words are fixed, so the topic match is stable)."""
    return f"owner file change {path} {issue}"


def file_question(root, path: str, old: str, new: str, issue: str, evidence: str, why: str, options: str, risk: str, recommended: str,
                  sources, today: str, environ=None):
    """File ONE open question and return (row, added). Refused with UsageError: a file that is not an owner file, an issue that is no
    queue row, E-number or goal, a missing field, and (research is mandatory) a source id the research store does not hold.
    `old` and `new` are the exact text (or, for a key and value, the key and the value); `new` may be empty for a removal."""
    if not is_owner_file(path):
        raise UsageError("open question: the file is not an owner file, so nothing is filed. Nothing was filed.")
    if not isinstance(issue, str) or not _ISSUE.fullmatch(issue.strip()):
        raise UsageError("open question: the issue is a queue row (Q-0001), an E-number (E36-19) or a goal (G-0001 task T-01). Nothing was filed.")
    issue = issue.strip()
    ids = [s.strip() for s in (sources or ()) if isinstance(s, str) and s.strip()]
    if research.enabled(os.environ if environ is None else environ):
        if not ids or any(not research.ID_RE.fullmatch(i) for i in ids) or research.missing_ids(root, ids):
            raise UsageError("open question: research is mandatory. Name the ids of stored research (R-0001) that the recommendation rests on. "
                             "Nothing was filed.")
    old_t, new_t = _field(old, "the old text", required=False), _field(new, "the new text", required=False)
    if not old_t and not new_t:
        raise UsageError("open question: name the old text or the new text of the change. Nothing was filed.")
    fields = {"Issue that needs it": issue, "Evidence": _field(evidence, "the evidence"), "Why": _field(why, "the why"),
              "Options": _field(options, "the options"), "Risk": _field(risk, "the risk"),
              "Recommended option": _field(recommended, "the recommended option")}
    k = key(path, old_t, new_t)
    body = [f"# Open question {k}: change {path}", "", f"{KEEPS_RUNNING}", "", f"File: {path}", f"Old text or key: {old_t or '(none)'}",
            f"New text or value: {new_t or '(removed)'}"]
    body += [f"{name}: {text}" for name, text in fields.items()]
    body += [f"Research ids: {', '.join(ids) if ids else 'none possible (research is switched off)'}", "",
             "Agree: `umwayi queue answer ID Yes`, then apply the change in the file yourself. The panel and the builders never write it.",
             "Disagree: `umwayi queue answer ID No --revisit-if none`. The reason is kept and the panel does not file this change again.", ""]
    folder = Path(root) / DIR
    folder.mkdir(parents=True, exist_ok=True)
    fsutil.atomic_write(detail_path(root, k), ("\n".join(body)).encode("utf-8"), mode=0o600)
    short = fields["Recommended option"][:MAX_WHAT]
    rec = f"{WORD}: {short} Detail: {DIR}/{k}.md. {KEEPS_RUNNING} Answer Yes to agree or No to disagree."
    return taskqueue.add_once(root, "decision", title(path, k), rec[:taskqueue.MAX_RECOMMENDATION], today)


def open_rows(root) -> list:
    """The open decision rows of this kind, oldest first. Reads only; a queue that cannot be read gives none."""
    try:
        rows = taskqueue.list_rows(Path(root), status="open", kind="decision")
    except Exception:  # noqa: BLE001
        return []
    return [r for r in rows if WORD in r.recommendation and _TITLE.fullmatch(r.title)]


def count(root) -> int:
    return len(open_rows(root))


def agreed_rows(root) -> list:
    """The answered rows of this kind that the owner agreed to. The owner applies them; the panel never does."""
    try:
        rows = taskqueue.list_rows(Path(root), status="answered", kind="decision")
    except Exception:  # noqa: BLE001
        return []
    return [r for r in rows if WORD in r.recommendation and _TITLE.fullmatch(r.title) and _YES.fullmatch(r.answer.strip())]


def lines(root) -> list:
    """Fixed lines for the owner flow: the heading with the count, then one line for each open question. Empty when none is open."""
    rows = open_rows(root)
    if not rows:
        return []
    out = [f"{HEADING}: {len(rows)}. {KEEPS_RUNNING}"]
    for r in rows:
        m = _TITLE.fullmatch(r.title)
        out.append(f"  {r.id} {m.group(1)}: read {DIR}/{m.group(2)}.md, answer with `umwayi queue answer {r.id} Yes` or `... No`.")
    return out


def end_line(root) -> str:
    """`Open questions: N` for the slice end, only when N is above 0."""
    n = count(root)
    return f"Open questions: {n}" if n > 0 else ""
