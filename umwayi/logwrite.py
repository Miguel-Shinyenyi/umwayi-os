"""G-0716o (E42-07, Q-1700): the one retry of a logbook write that finds the logbook lock busy.

e2e42 09:57:48: `umwayi could not write its record, so it stopped (exit 2)`. The cause was `LogbookBusy` at the open mode pass entry: another
umwayi command held `.umwayi/logbook.lock` for longer than the 3 s wait of `logbook._lock`. The lock clears by itself, so a run is not ended for it.
`LogbookBusy` is raised BEFORE anything is written, so a second try can never write twice. This module is the caller seam: `umwayi/logbook.py` is a
guard file and stays as it is.

Emulated: SQLite's busy handler (`sqlite3_busy_timeout`) sleeps and tries again while a lock is held by another connection, and gives up with
SQLITE_BUSY only after the time is spent. Here one more try after a short wait, then the old error goes up unchanged. Any other failure goes up at once.
"""
from __future__ import annotations

import time

from umwayi import logbook

RETRY_WAIT_S = 1.0  # the wait before the one retry; the lock itself already waited LOGBOOK lock wait (3 s) in the first try
_sleep = time.sleep


def append(root, entry, wait_s=None, sleep=None):
    """`logbook.append(root, entry)`, and one more try after `wait_s` seconds when the first raised `logbook.LogbookBusy`. The second `LogbookBusy`
    (and every other error) goes up as it came, so the caller ends the run as before. Returns what `logbook.append` returns."""
    try:
        return logbook.append(root, entry)
    except logbook.LogbookBusy:
        (sleep or _sleep)(RETRY_WAIT_S if wait_s is None else wait_s)
        return logbook.append(root, entry)
