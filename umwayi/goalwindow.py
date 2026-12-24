"""G-0564: the window of a goal, the most tasks of ONE goal that may build at once.

Copied from the Zuul dependent pipeline (the window starts at a number, halves on a failure, grows by one per merge,
with a fixed floor and ceiling). Here it starts at 2, halves down to 1 on a failed task or a conflict, and grows by 1 up
to 4 on a clean merge or publish. It is kept in `window.json` in the goal folder: private (0600), written atomically, at
most MAX_BYTES, read strictly (anything else reads as the start value). Standard library only; no network."""

import json
import os
from pathlib import Path

from umwayi import fsutil
from umwayi import goalstate as gs
from umwayi.errors import UmwayiError

START, FLOOR, CEILING = 2, 1, 4
MAX_BYTES = 1024
MAX_KEYS = 16  # the events kept, so that several loops that see one merge count it once
NAME = "window.json"
FAIL, CONFLICT, MERGE, PUBLISH = "fail", "conflict", "merge", "publish"
GOOD = (MERGE, PUBLISH)  # words that grow the window
BAD = (FAIL, CONFLICT)  # words that halve it


def _path(root, goal):
    return gs.goal_dir(root, goal) / NAME


def _load(root, goal):
    """(window, recent event keys). Anything that is not the strict shape reads as the start value and no keys."""
    try:
        p = _path(root, goal)
        if os.path.islink(p) or not p.is_file():
            return START, []
        data = json.loads(fsutil.read_regular(p, MAX_BYTES).decode("utf-8"))
    except (UmwayiError, OSError, ValueError):
        return START, []
    if not isinstance(data, dict):
        return START, []
    n, keys = data.get("window"), data.get("keys", [])
    if isinstance(n, bool) or not isinstance(n, int) or not FLOOR <= n <= CEILING:
        return START, []
    if not isinstance(keys, list) or len(keys) > MAX_KEYS or not all(isinstance(k, str) and len(k) <= 48 for k in keys):
        keys = []
    return n, keys


def _read(root, goal):
    return _load(root, goal)[0]


def limit(root, goal) -> int:
    """The window of the goal: FLOOR to CEILING; START when nothing valid is kept."""
    return _read(root, goal)


def next_value(n, word):
    """The window after `word`, or None when the word changes nothing."""
    if word in BAD:
        return max(FLOOR, n // 2)
    if word in GOOD:
        return min(CEILING, n + 1)
    return None


def note(root, goal, word, key=None):
    """Apply `word` (fail, conflict, merge, publish). With `key` (one word for one event, such as merge:T-02) an event
    already counted is not counted again. Returns (old, new) when the window changed, else None. A write that fails
    changes nothing and returns None."""
    old, keys = _load(root, goal)
    if key is not None and key in keys:
        return None
    new = next_value(old, word)
    if new is None:
        return None
    if key is not None:
        keys = (keys + [key])[-MAX_KEYS:]
    try:
        data = json.dumps({"version": 1, "window": new, "reason": word, "keys": keys}, sort_keys=True).encode("utf-8")
        fsutil.atomic_write(Path(_path(root, goal)), data, 0o600)
    except (UmwayiError, OSError):
        return None
    return (old, new) if new != old else None


def line(goal, new, word) -> str:
    return f"Goal {goal} window {new} ({word})"
