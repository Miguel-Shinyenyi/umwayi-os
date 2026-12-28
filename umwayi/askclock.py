"""G-0718c (E44-16): the ask clock. An ask (a task that needs an answer) is counted over the time the driver ran, not over the wall clock.

e2e44: the Modal app was stopped for hours, the wall clock went on, and asks reached `deadline_passed` before the panel had run once.
The driver marks the start and the end of every slice here (`mark`). A stretch between two marks longer than GAP_MIN_S is a stop: no
slice ran in it. `paused_s` is the length of the stops inside a window; the ask code subtracts it from the wall clock, so the 2 h wait and
the 6 h panel window are counted over the slices that ran. Kubernetes `activeDeadlineSeconds` and Temporal timeouts count in the same way
(see docs/research-g0718c.md). One small file, `.umwayi/goals/ask-clock.json`, no logbook entry, no change to the logbook format. A missing or bad
file means no stop, which is the old wall clock. Nothing here raises, makes a network call or starts a process.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from umwayi import fsutil

FILE = "ask-clock.json"
GAP_MIN_S = 3600  # a stretch longer than the longest `keep` pause (3600 s) with no mark is a stop, not a pause between two rounds
KEEP_S = 8 * 24 * 3600  # a stop older than this can no longer lie inside an ask window; it is dropped
MAX_GAPS = 64
MAX_PAUSE_S = 24 * 3600  # G-0719b: ONE stop holds an ask for at most this long; a dead run cannot keep an ask open for days (see docs/research-g0719b.md)
CAP_LINE = "Ask clock: the stop of %s h is counted for %s h only (cap of one pause), so the asks wait no longer for it."
END_LINE = "Ask clock: paused %s at the start of this slice, held for the asks."
LINE = "Ask clock: no slice ran for %s h %s min (%s to %s), so the waits of the asks are held for that time."


def _path(root) -> Path:
    return Path(root) / ".umwayi" / "goals" / FILE  # beside the goal state: ignored by git wherever the goals are


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def read(root) -> dict:
    """{"last": seconds or None, "gaps": [[start, end], ...]}. A missing, unreadable or odd file gives no stops."""
    try:
        data = json.loads(fsutil.read_regular(_path(root), 1 << 20).decode("utf-8"))
        last = data.get("last")
        gaps = [[int(g[0]), int(g[1])] for g in data.get("gaps", []) if isinstance(g, list) and len(g) == 2 and _num(g[0]) and _num(g[1]) and g[1] > g[0]]
        return {"last": int(last) if _num(last) else None, "gaps": gaps[-MAX_GAPS:]}
    except Exception:  # noqa: BLE001  closed: the wall clock
        return {"last": None, "gaps": []}


def mark(root, now):
    """The driver ran at `now` (a slice start, or its end). A stretch since the last mark longer than GAP_MIN_S is stored as a stop and
    returned as (start, end); else None. Never raises."""
    try:
        now = int(now)
        st = read(root)
        last, gaps, stop = st["last"], st["gaps"], None
        if last is not None and now - last > GAP_MIN_S:
            stop = (last, now)
            gaps.append([last, now])
        if last is not None and now < last:
            now = last  # the clock went back: the mark never moves back
        gaps = [g for g in gaps if g[1] >= now - KEEP_S][-MAX_GAPS:]
        os.makedirs(Path(root) / ".umwayi" / "goals", mode=0o700, exist_ok=True)
        fsutil.atomic_write(_path(root), (json.dumps({"last": now, "gaps": gaps}, sort_keys=True) + "\n").encode("utf-8"), 0o600)
        return stop
    except Exception:  # noqa: BLE001  a clock file never stops a slice
        return None


def paused_s(root, start, until) -> int:
    """Seconds of stops inside [start, until]. A stop that has begun and has no end yet counts too. 0 when nothing is known."""
    try:
        start, until = int(start), int(until)
        if until <= start:
            return 0
        st = read(root)
        spans = list(st["gaps"])
        if st["last"] is not None and until - st["last"] > GAP_MIN_S:
            spans.append([st["last"], until])  # the open stop: no slice has started since
        return sum(max(0, min(b, until, a + MAX_PAUSE_S) - max(a, start)) for a, b in spans)  # a stop counts for its first MAX_PAUSE_S only
    except Exception:  # noqa: BLE001
        return 0


def ran_now(root, start, now):
    """`now` less the stops since `start`: the clock an ask is judged by."""
    return now - paused_s(root, start, now)


RESTART_LINE = ("Ask clock: a restart redid the slice (the container was stopped inside it and the snapshot restored holds its older marks), so the marks of the lost "
                "slice are missing; the waits of the asks are held for %s h %s min (%s to %s), which includes the time the lost slice ran.")  # H04 (Q-1832, E49-26)
RESTART_ENV = "UMWAYI_RESTARTED"  # "1" when the container before this slice was stopped inside its slice (`deploy/container.py`)


def line(stop, restarted=False) -> str:
    """The log line for a stop returned by `mark`. With `restarted` (a restart after a preemption redid the slice) it says that, and not `no slice ran`."""
    from datetime import datetime, timezone
    a, b = stop
    secs = b - a
    f = lambda t: datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M")  # noqa: E731
    return (RESTART_LINE if restarted else LINE) % (secs // 3600, secs % 3600 // 60, f(a), f(b))


def _words(secs: int) -> str:
    return f"{secs // 3600} h" if secs >= 3600 else f"{secs // 60} min"


def cap_line(stop):
    """G-0719b: a line when the stop was longer than the cap (the cap bites), else ''."""
    secs = stop[1] - stop[0]
    return CAP_LINE % (secs // 3600, MAX_PAUSE_S // 3600) if secs > MAX_PAUSE_S else ""


def end_line(stop) -> str:
    """G-0719b: the slice END line: the paused time of the stop found at the start of this slice (minutes under an hour; capped), else ''."""
    if not stop:
        return ""
    return END_LINE % _words(min(stop[1] - stop[0], MAX_PAUSE_S))
