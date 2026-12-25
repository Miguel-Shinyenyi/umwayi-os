"""One run at a time: the run lock, .umwayi/run.lock.

Every AI helper (steward, social), every job (`umwayi run`) and every workflow
(`umwayi workflow run`) holds this lock for its whole run, so two of them can
never write at the same time. The lock is fcntl.flock with LOCK_EX | LOCK_NB:

  * held by another run  -> RunLockBusy        (the caller answers Ask me first, exit 3)
  * not available here   -> RunLockUnavailable (fail closed: the caller answers Ask me first)

It never waits. The lock is released when the `with` block ends, on every exit
path, and the operating system releases it if the process dies. The file is
never deleted, because deleting a flock file lets two processes lock two
different files with the same name.

This is separate from .umwayi/logbook.lock, which only guards one logbook append.

G-0256 (L-01), readers and writers: an AI helper that a goal supervisor started takes the lock SHARED (LOCK_SH), so the
helpers of two goal runs (a planning run beside a task run) may go at once, each in its own worktree. Each of them
also holds an exclusive lock named after its worktree (`work_lock_name`), so no two helpers are ever in one worktree.
Everything else (a job, a workflow, a chat, a plain `agent run`, `budget settle-lost`) still takes the lock exclusive:
it starts only when no helper runs, and no goal helper starts while it runs.
"""

from __future__ import annotations

import errno
import hashlib
import os
from contextlib import contextmanager
from pathlib import Path

from umwayi.errors import UmwayiError

try:
    import fcntl
except ImportError:  # for example on Windows
    fcntl = None

STATE_DIR = ".umwayi"
LOCK_NAME = "run.lock"
LOCK_REL = f"{STATE_DIR}/{LOCK_NAME}"
_BUSY = {errno.EWOULDBLOCK, errno.EAGAIN, errno.EACCES}


class RunLockBusy(UmwayiError):
    """Another run holds the lock. `holder` is the short note the exclusive holder left in the lock file ("" when none)."""
    holder = ""


class RunLockUnavailable(UmwayiError):
    """The lock cannot be taken here, so nothing may run."""


BUSY_REASON = (
    f"Another umwayi run (an AI helper, a job or a workflow) holds the run lock ({LOCK_REL}). "
    "Nothing was done. Try again when it has finished."
)


def unavailable_reason(e: Exception) -> str:
    return f"The run lock {LOCK_REL} could not be taken ({e}), so nothing runs."


HOLDER_MAX = 120  # G-0681d: the holder note is a short line, never longer


def _holder_note() -> str:
    """G-0681d (emulates `lslocks`: who holds which lock): pid and the first words of the command of an exclusive holder, one line."""
    import sys
    words = " ".join(str(a) for a in sys.argv[1:5]).replace("\n", " ").replace("\r", " ")
    return f"pid {os.getpid()} {words}"[:HOLDER_MAX]


def read_holder(fd) -> str:
    """The note of the exclusive holder, or "" (a shared holder leaves none; a read that fails says nothing)."""
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        return os.read(fd, HOLDER_MAX + 8).decode("utf-8", "replace").split("\n")[0].strip()[:HOLDER_MAX]
    except OSError:
        return ""


def work_lock_name(workdir) -> str:
    """The lock file of one worktree: a name made from its real path, so two spellings of one folder are one lock."""
    real = os.path.realpath(str(workdir))
    return f"work-{hashlib.sha256(real.encode('utf-8', 'surrogateescape')).hexdigest()[:16]}.lock"


@contextmanager
def held(root: Path, name: str = LOCK_NAME, shared: bool = False):
    """Hold the run lock for the whole block, or raise at once. `name` is another lock file of the same folder with the
    same rules (W6: .umwayi/serve.lock, one `umwayi serve` for a root); the default is the run lock. `shared` takes it
    as a reader: beside other readers, never beside an exclusive holder."""
    if fcntl is None:
        raise RunLockUnavailable("file locking is not available on this platform")
    d = Path(root) / STATE_DIR
    if d.is_symlink() or (d.exists() and not d.is_dir()):
        raise RunLockUnavailable(f"{STATE_DIR} is not a normal folder")
    try:
        d.mkdir(exist_ok=True)
        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
        fd = os.open(d / name, flags, 0o666)
    except OSError:
        raise RunLockUnavailable(f"{STATE_DIR}/{name} cannot be opened (is it a link or a folder?)") from None
    try:
        try:
            fcntl.flock(fd, (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | fcntl.LOCK_NB)
        except OSError as e:
            if e.errno in _BUSY:
                busy = RunLockBusy(BUSY_REASON)
                busy.holder = read_holder(fd)  # G-0681d: a refused run names the holder of the lock
                raise busy from None
            raise RunLockUnavailable("the operating system refused the lock") from None
        noted = False
        if not shared:  # G-0681d: an exclusive holder is the only one that can refuse a reader, so it is the only one that leaves a note
            try:
                os.ftruncate(fd, 0)
                os.write(fd, (_holder_note() + "\n").encode("utf-8", "replace"))
                noted = True
            except OSError:
                pass
        try:
            yield
        finally:
            if noted:
                try:
                    os.ftruncate(fd, 0)
                except OSError:
                    pass
            try:
                fcntl.flock(fd, fcntl.LOCK_UN)
            except OSError:
                pass  # closing the file below releases it too
    finally:
        os.close(fd)
