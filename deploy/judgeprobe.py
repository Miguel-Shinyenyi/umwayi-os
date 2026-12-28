"""G-0417 (owner, 2026-12-21): the JUDGE PROBE. A judge that gives no verdict line wastes a panel vote and a shadow row (a silent row
never counts as agreeing). The probe asks each helper that can judge ONE verdict on a FAKE small plan, with the real plan vote prompt
(`panelstep._vote_text`), inside the probe only slice where every sign in is installed, so the owner runs nothing by hand. The reply
is read with the same checks as `panel.parse_verdict`; the line says only a fixed word: `verdict ok (accept)`, `silent (why WORD)`
(the words of `umwayi/verdictwhy.py`) or `failed (WORD)`. No reply text is ever printed or kept.

A probe turn is one fresh turn as the project user through the session probe's own `turn`: no stored session id, no record of the
helpers' kept sessions is read or written. It starts after the model rows, in the time the caller keeps for it (`SHARE`), at most
`TURN_S` seconds a helper. This file starts no program: the caller's `ask` does."""
from __future__ import annotations

import re

JUDGES = ("copilot", "droid", "opencode", "muse", "codex", "vibe", "agy", "cursor", "grok", "hermes")  # the helpers that can judge; never claude, kimi or amp
TURN_S = 60  # seconds for one judge probe turn
SHARE = 6  # an only-this run keeps one sixth of the slice for the judge probe, before the model rows take the rest
NONCE = "0123456789abcdef"  # the nonce of the fake vote: the probe has no secret to protect, it only checks the line shape
SUBJECT = "the plan of goal G-PROBE"
PLAN = ("T-01 proposed 30 min\nGoal: Add a function that returns the word hello.\nCheck 1: python3 -m unittest tests.test_hello passes\n"
        "Check 2: the function returns hello for no input\nFiles: tools/hello.py, tests/test_hello.py\n")
QUESTION = ("Accept only when each task is small, has a check that can fail, names its files, and no task touches a file only the owner "
            "decides. Lines that start with read by umwayi in the tree are facts about the files, read by code: reject with the code "
            "scope when the files a task lists cannot hold the change it names, and name that file in your line.")

LINE_OK = "Judge probe: %s verdict ok (%s)"
LINE_SILENT = "Judge probe: %s silent (why %s)"
LINE_FAILED = "Judge probe: %s failed (%s)"
LINE_AGAIN = "Judge probe: %s asking once more with the verdict line shape (why %s)."  # G-0428: the vote's own retry, so the probe predicts the vote
LINE_SKIPPED = "Judge probe: %s skipped (the probe time is used)"
LINE_UNFIT = "Judge probe: %s skipped (its session probe did not work)"
SUMMARY = "Judge probes: %d ok, %d silent, %d failed"
SPENT_LINE = "Spent: judge_probe %d requests (measured this slice)"
_WORD = re.compile(r"[a-z][a-z_]{0,23}")


def build_prompt(workdir) -> str:
    """The real plan vote prompt for the fake plan: `panelstep._vote_text` is run with a capturing runner that answers nothing, and the
    first prompt it was given is returned. `workdir` is a plain folder (the probe folder), so no goal of the project is read. Raises
    RuntimeError when no prompt was built."""
    import types

    from deploy import panelstep
    seen = []

    def capture(root, agent, prompt, *args, **kw):
        seen.append(prompt)
        return ""
    try:
        panelstep._vote_text(str(workdir), SUBJECT, QUESTION, types.SimpleNamespace(judges=("a", "b")), capture,
                             nonce=lambda: NONCE, data=PLAN)
    except Exception:  # noqa: BLE001  the capture is all that matters: the vote itself is not run
        pass
    if not seen:
        raise RuntimeError("no judge prompt was built")
    return seen[0]


def reply_of(cli, raw, nonce=NONCE) -> str:
    """The text of a helper's reply to look for the verdict line in. A JSON turn gives its reply field (`clisession.answer_text`);
    otherwise the raw output, also with escaped line ends read as line ends (Muse prints a JSON event stream). The first candidate that
    holds a well formed verdict wins; else the first non empty one."""
    from umwayi import clisession, panel
    raw = raw if isinstance(raw, str) else ""
    candidates = []
    try:
        answer = clisession.answer_text(cli, raw)
    except Exception:  # noqa: BLE001
        answer = None
    if answer:
        candidates.append(answer)
    candidates.append(raw)
    candidates.append(raw.replace("\\n", "\n").replace('\\"', '"'))
    best = None
    for text in candidates:
        if panel.parse_verdict(text, nonce) is not None:
            return text
        if best is None and text.strip():
            best = text
    return best or ""


def line_for(cli, ok, word, raw, nonce=NONCE) -> tuple:
    """`(kind, line)` of one probe turn. `ok`: the turn ended with exit 0 and no timeout; `word`: the fixed word of a failed turn. A
    well formed verdict wins whatever the exit code was. kind is `ok`, `silent` or `failed`. Never any reply text."""
    from umwayi import panel, verdictwhy
    reply = reply_of(cli, raw, nonce)
    verdict = panel.parse_verdict(reply, nonce)
    if verdict is not None:
        return "ok", LINE_OK % (cli, verdict.verdict)
    if not ok:
        fixed = word if isinstance(word, str) and _WORD.fullmatch(word) else "failed"
        return "failed", LINE_FAILED % (cli, fixed)
    return "silent", LINE_SILENT % (cli, verdictwhy.why_not(reply, nonce) or "no_tag_line")


def step(out, clis, found_of, argv_of, ask, now, left_s, prompt, unfit=(), record=None) -> dict:
    """One probe turn for each helper of JUDGES that is in `clis`, in the fixed order. `found_of(cli)` is its program (or None: no
    line), `argv_of(cli, found, prompt)` its turn command, `ask(cli, argv)` runs it as the project user and gives `(ok, word, text)`.
    A helper in `unfit` (its session probe did not work) is named and not asked. After `left_s` seconds every helper not yet asked
    gets one fixed line. A fault in one helper never stops the others. Returns the counts, with the number of turns asked.
    G-0724c: `record(cli, kind, word)` (when given) is told the outcome of each helper asked, `kind` ok, silent or failed and `word` the fixed word
    of its line, so a seat is not drawn for a helper whose probe did not pass in this slice (`roleseats.probe_gone`)."""
    counts = {"ok": 0, "silent": 0, "failed": 0, "turns": 0}
    started = now()
    for cli in JUDGES:
        if cli in unfit:
            out(LINE_UNFIT % cli)
            continue
        if cli not in clis:
            continue
        found = found_of(cli)
        if not found:
            continue
        if now() - started >= left_s:
            out(LINE_SKIPPED % cli)
            continue
        try:
            argv = argv_of(cli, found, prompt)
            counts["turns"] += 1
            ok, word, raw = ask(cli, argv)
            kind, line = line_for(cli, ok, word, raw)
            if kind == "silent" and ok and now() - started < left_s:  # one more ask, as the vote does (`deploy/judgelog.py`)
                from umwayi import verdictwhy
                why = line[line.rindex("(why ") + 5:-1]
                out(LINE_AGAIN % (cli, why))
                counts["turns"] += 1
                ok, word, raw = ask(cli, argv_of(cli, found, prompt + "\n\n" + verdictwhy.reminder(NONCE)))
                kind, line = line_for(cli, ok, word, raw)
        except Exception as exc:  # noqa: BLE001  one helper never stops the others
            kind, line = "failed", LINE_FAILED % (cli, "fault")
        counts[kind] += 1
        out(line)
        if record is not None:
            try:
                record(cli, kind, line[line.rindex("(") + 1:-1].split(" ", 1)[-1] if kind != "ok" and "(" in line else "")
            except Exception:  # noqa: BLE001  the record never stops the probe
                pass
    out(SUMMARY % (counts["ok"], counts["silent"], counts["failed"]))
    return counts
