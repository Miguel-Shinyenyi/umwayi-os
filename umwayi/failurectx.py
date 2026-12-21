"""G-0400 (Q-1154): the failure context record.

The owner's order (2026-12-21): umwayi-os deals with issues on its own when it is given the full context: the main goal, the repo
docs, the code map and the reason for the earlier failures. This file keeps the last: one fixed-words row for each failure
that already prints a fixed line (a refused plan, a silent judge, a failed run or warm up, a gate refusal, Boot stopping
its own goal), and the one reader that gives the newest rows to the guide's planning prompt and to the panel's vote prompts.

A row holds a day, a source word, a goal id or none, an agent name, a class word, an exit code, seconds and whether usage
limit words were seen. It never holds a reply, an account, a path or a line of text from a helper. The file is append only and
trimmed to the last MAX_ROWS rows. Pure file input and output: no network, no process. A write or a read that fails says
nothing and changes nothing: a record about a failure never causes one."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

FILE = ".umwayi/failure-context.jsonl"
MAX_ROWS = 40
MAX_LINES = 30
MAX_FILE = 64 * 1024  # a file larger than this reads as empty and is replaced by the next write
SOURCES = ("refused_plan", "silent_judge", "failed_run", "warmup", "gate", "boot_stop")
CLASSES = ("not_signed_in", "no_session", "timeout", "exit_code", "refused_workspace", "no_answer", "usage_limit",
           "never_ran", "gate_refused", "no_plan", "other")
_GOAL = re.compile(r"G-[A-Z0-9]{1,8}\Z")
_AGENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,39}\Z")
_DAY = re.compile(r"\d{4}-\d{2}-\d{2}\Z")
LINE = "Earlier failure: {source}, {agent}, {cls}, exit {code}, {secs} s, limit words {limit}."
HEADER = "Earlier failures of this root, newest last (fixed words and numbers, never a helper's text):"


def _clean_int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) and -1000 <= value <= 100000 else None


def _row(source, goal, agent, cls, code, seconds, limit, day) -> dict | None:
    if source not in SOURCES:
        return None
    goal = goal if isinstance(goal, str) and _GOAL.match(goal) else ""
    agent = agent if isinstance(agent, str) and _AGENT.match(agent) else "none"
    cls = cls if cls in CLASSES else "other"
    secs = _clean_int(round(seconds)) if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) else None
    day = day if isinstance(day, str) and _DAY.match(day) else time.strftime("%Y-%m-%d", time.gmtime())
    return {"day": day, "source": source, "goal": goal, "agent": agent, "class": cls, "exit": _clean_int(code),
            "seconds": secs, "limit": bool(limit)}


def read_rows(root) -> list:
    """The rows of the file, oldest first. Anything wrong with the file or with a row reads as fewer rows, never as an error."""
    try:
        path = Path(root) / FILE
        st = os.lstat(path)
        if not os.path.isfile(path) or os.path.islink(path) or st.st_size > MAX_FILE:
            return []
        rows = []
        for raw in path.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(raw)
            except ValueError:
                continue
            if isinstance(r, dict) and r.get("source") in SOURCES:
                rows.append(_row(r.get("source"), r.get("goal"), r.get("agent"), r.get("class"), r.get("exit"),
                                 r.get("seconds"), r.get("limit"), r.get("day")))
        return [r for r in rows if r][-MAX_ROWS:]
    except Exception:  # noqa: BLE001  a record about a failure never causes one
        return []


def note(root, source, *, goal="", agent="", cls="other", code=None, seconds=None, limit=False, day=None) -> bool:
    """Append one row; True when it was written. The file keeps its last MAX_ROWS rows. Never raises."""
    try:
        row = _row(source, goal, agent, cls, code, seconds, limit, day)
        if row is None:
            return False
        path = Path(root) / FILE
        if path.is_symlink():
            return False
        rows = read_rows(root)[-(MAX_ROWS - 1):] + [row]
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".new")
        temp.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows), encoding="utf-8")
        os.replace(temp, path)
        return True
    except Exception:  # noqa: BLE001
        return False


def line_of(row) -> str:
    return LINE.format(source=row["source"], agent=row["agent"], cls=row["class"],
                       code="none" if row["exit"] is None else row["exit"],
                       secs="unknown" if row["seconds"] is None else row["seconds"], limit="yes" if row["limit"] else "no")


def lines(root, limit=MAX_LINES) -> list:
    """The newest rows as fixed lines, oldest first, at most `limit` (never above MAX_LINES)."""
    n = limit if isinstance(limit, int) and not isinstance(limit, bool) and 0 < limit <= MAX_LINES else MAX_LINES
    return [line_of(r) for r in read_rows(root)[-n:]]


def text(root, limit=MAX_LINES) -> str:
    """The block for a prompt: a header and the lines, or the empty string when there is nothing to say."""
    got = lines(root, limit)
    return (HEADER + "\n" + "\n".join(got)) if got else ""
