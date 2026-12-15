"""Things that went wrong between two runs, recorded so a later task can fix them (owner, 2026-12-11).

One line in `.umwayi/trouble.log` (owner only, capped) with the date, the time and a fixed word, and, where the queue can
be written, one open task row for that word. Fixed words only: no helper text, path or secret. It never raises and never
changes the outcome of the run that met the trouble.
"""
from __future__ import annotations

import os
import time
from pathlib import Path

from umwayi.errors import UmwayiError

LOG_REL = ".umwayi/trouble.log"
MAX_BYTES = 256 * 1024
KINDS = {
    "budget_race": "two runs asked for the same room under a day limit, and the later one was refused",
    "run_id_taken": "a run was given the id of a run that had a reservation already; it took a new id and counts for that run",
    "queue_busy": "queue.md stayed locked by another umwayi process, and a change was not made",
    "stale_stop_failed": "the stale goal stop met an error: a goal was not looked for, not stopped or its stop not logged",
    "stale_notify_failed": "the owner could not be told which stale goals were stopped",
    "stale_worktree_failed": "a worktree of a stopped stale goal could not be looked at or removed",
    "repair_first_fail_open": "the repair first gate could not read GitHub or met an error, so a task started without its hold",
}


def report(root, kind: str, when: str, queue: bool = True) -> bool:
    """True when the line was written. An unknown kind is not written."""
    if kind not in KINDS:
        return False
    line = f"{when} {time.strftime('%H:%M:%SZ', time.gmtime())} {kind}\n".encode("ascii", "replace")
    written = False
    try:
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(Path(root) / LOG_REL, flags, 0o600)
        try:
            if os.fstat(fd).st_size + len(line) <= MAX_BYTES:
                written = os.write(fd, line) == len(line)
        finally:
            os.close(fd)
    except OSError:
        pass
    if queue:
        from umwayi import taskqueue  # here: taskqueue reports to this module
        try:
            taskqueue.add_once(root, "task", f"Concurrency: {kind}",
                               f"What happened: {KINDS[kind]}. Times are in {LOG_REL}. Answering this item starts nothing.",
                               when)
        except UmwayiError:
            pass
    return written
