"""G-0717x (owner order 2026-12-27: "prioritise merging green PRs; lets have a watcher that informs the merger to do it immediately").

In e2e 44 the pull request 584 was green and both judges had accepted its head, and nothing merged it. The watcher is the read half
of the fix. It is a pure function over what the driver already read (the checks, the kept vote, the veto window) plus one small file of
the project's home, `.umwayi/merge-now.json`, that tells the merge step to run now. A merge queue works the same way: the change
merges when the required checks pass and it has its approval (GitHub merge queue, Bors, Zuul gate); nobody has to look again.

No network, no process and no helper run in this module. The driver reads GitHub and calls `pick`; the driver writes and takes the file.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from umwayi import fsutil

FILE = (".umwayi", "merge-now.json")
MAX_ENTRIES = 20
_HEAD = re.compile(r"[0-9a-f]{40,64}")

LINE_NOW = "Merge watcher: pull request #{n} is green and accepted at head {head}, the merge step runs now"
LINE_WINDOW = "Merge watcher: the veto window of pull request #{n} ended at head {head}, the merge step runs now"
LINE_OFF = ("Merge watcher: pull request #{n} is green and accepted but panel_merges is off for this project; "
            "the owner decides")


def path(home) -> Path:
    return Path(home).joinpath(*FILE)


def ready(candidate: dict, now: float) -> bool:
    """True when one pull request is green, mergeable and accepted at its current head. A candidate holds `pr`, `head`, `word` (the
    word of `shadow.own_pr_word`: `ready` is open, not a draft, every check passed, merge state clean), `kept` (what the vote kept at
    this head decides: `merge` for two accepts) and `wait_at` (the end of an open veto window at this head, or None). A pull request
    inside its veto window is not ready: the window is waited for, then `finish` merges it. Pure."""
    if not isinstance(candidate, dict):
        return False
    number, head = candidate.get("pr"), candidate.get("head")
    if not isinstance(number, int) or isinstance(number, bool) or number <= 0:
        return False
    if not isinstance(head, str) or not _HEAD.fullmatch(head):
        return False
    if candidate.get("word") != "ready" or candidate.get("kept") != "merge":
        return False
    wait_at = candidate.get("wait_at")
    return not (isinstance(wait_at, (int, float)) and not isinstance(wait_at, bool) and now < wait_at)


def pick(candidates, now: float) -> list:
    """The ready candidates as `{"pr", "head"}`, the oldest pull request first, at most MAX_ENTRIES. Pure."""
    found = [{"pr": c["pr"], "head": c["head"]} for c in candidates or () if ready(c, now)]
    return sorted(found, key=lambda f: f["pr"])[:MAX_ENTRIES]


def write(home, found: list, now: float) -> bool:
    """Add what was found to the file: one entry for each pull request, the newest head winning. True when the file was written."""
    keep = {e["pr"]: e for e in read(home)}
    for f in found:
        keep[f["pr"]] = {"pr": f["pr"], "head": f["head"], "at": int(now)}
    try:
        target = path(home)
        target.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(target, json.dumps({"now": sorted(keep.values(), key=lambda e: e["pr"])[:MAX_ENTRIES]}).encode("utf-8"))
        return True
    except OSError:
        return False


def read(home) -> list:
    """The entries of the file: dicts with `pr`, `head` and `at`. Anything unreadable is an empty list."""
    try:
        data = json.loads(path(home).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows = data.get("now") if isinstance(data, dict) else None
    return [e for e in rows or () if isinstance(e, dict) and isinstance(e.get("pr"), int) and not isinstance(e.get("pr"), bool)
            and isinstance(e.get("head"), str)][:MAX_ENTRIES]


def take(home) -> list:
    """Read the entries and remove the file: the merge step that takes them runs once for each finding. Empty when there is none."""
    rows = read(home)
    if rows:
        try:
            path(home).unlink()
        except OSError:
            pass
    return rows
