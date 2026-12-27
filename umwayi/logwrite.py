"""G-0716o (E42-07, Q-1700): the one retry of a logbook write that finds the logbook lock busy.

e2e42 09:57:48: `umwayi could not write its record, so it stopped (exit 2)`. The cause was `LogbookBusy` at the open mode pass entry: another
umwayi command held `.umwayi/logbook.lock` for longer than the 3 s wait of `logbook._lock`. The lock clears by itself, so a run is not ended for it.
`LogbookBusy` is raised BEFORE anything is written, so a second try can never write twice. This module is the caller seam: `umwayi/logbook.py` is a
guard file and stays as it is.

Emulated: SQLite's busy handler (`sqlite3_busy_timeout`) sleeps and tries again while a lock is held by another connection, and gives up with
SQLITE_BUSY only after the time is spent. Here one more try after a short wait, then the old error goes up unchanged. Any other failure goes up at once.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

from umwayi import logbook

RETRY_WAIT_S = 1.0  # the wait before the one retry; the lock itself already waited LOGBOOK lock wait (3 s) in the first try
_sleep = time.sleep


def pause(wait_s=None, sleep=None):
    """G-0716s (E42-61): the one wait before a second try, for a caller that retries something other than `append` (a judge ask whose end record met the lock)."""
    (sleep or _sleep)(RETRY_WAIT_S if wait_s is None else wait_s)


def append(root, entry, wait_s=None, sleep=None):
    """`logbook.append(root, entry)`, and one more try after `wait_s` seconds when the first raised `logbook.LogbookBusy`. The second `LogbookBusy`
    (and every other error) goes up as it came, so the caller ends the run as before. Returns what `logbook.append` returns."""
    try:
        return logbook.append(root, entry)
    except logbook.LogbookBusy:
        (sleep or _sleep)(RETRY_WAIT_S if wait_s is None else wait_s)
        return logbook.append(root, entry)


# G-0716r (E42-03, the part the retry cannot reach): a settle that met a busy lock twice. Nothing was written (LogbookBusy is raised before anything is),
# so the three strings of the entry are kept in a private file, one per run, and the next run's `_reserve` writes them (`agents._flush_settles`). The file
# is made only by the supervisor, after the run's process ended, so the record itself proves the end. Emulated: a write ahead journal that is replayed
# at the next start (SQLite WAL recovery); not emulated: a replay by a separate daemon.
PENDING_DIR = ".umwayi/settle-pending"
_RUN = re.compile(r"[A-Za-z0-9]{8,40}")
MAX_PENDING = 20
_KEYS = ("run", "added", "checked", "not_done", "tag", "micros")


def keep_pending(root, run, added, checked, not_done, tag, micros) -> bool:
    """Keep the settle entry of `run` for the next start. True when the file was written. Never raises."""
    try:
        if not isinstance(run, str) or not _RUN.fullmatch(run) or not all(isinstance(x, str) and x for x in (added, checked, not_done, tag)):
            return False
        if isinstance(micros, bool) or not isinstance(micros, int) or micros < 0:
            return False
        folder = Path(root) / PENDING_DIR
        folder.mkdir(parents=True, exist_ok=True)
        if len(list(folder.glob("*.json"))) >= MAX_PENDING:
            return False
        data = json.dumps({"run": run, "added": added, "checked": checked, "not_done": not_done, "tag": tag, "micros": micros}, sort_keys=True)
        tmp = folder / (run + ".tmp")
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(data)
        os.replace(str(tmp), str(folder / (run + ".json")))
        return True
    except (OSError, ValueError, TypeError):
        return False


def pending(root) -> list:
    """The kept settle entries, oldest name first, each a dict of the keys run, added, checked, not_done, tag, micros. A bad file is left out. Never raises."""
    out = []
    try:
        for path in sorted((Path(root) / PENDING_DIR).glob("*.json"))[:MAX_PENDING]:
            try:
                d = json.loads(path.read_text(encoding="utf-8")[:65536])
            except (OSError, ValueError):
                continue
            if isinstance(d, dict) and all(k in d for k in _KEYS) and d["run"] == path.stem and keep_shape(d):
                out.append(d)
    except OSError:
        return []
    return out


def keep_shape(d) -> bool:
    return (all(isinstance(d[k], str) and d[k] for k in ("run", "added", "checked", "not_done", "tag"))
            and isinstance(d["micros"], int) and not isinstance(d["micros"], bool) and d["micros"] >= 0)


def drop_pending(root, run) -> None:
    """Remove the kept entry of `run`. Never raises."""
    try:
        if isinstance(run, str) and _RUN.fullmatch(run):
            (Path(root) / PENDING_DIR / (run + ".json")).unlink()
    except OSError:
        pass
