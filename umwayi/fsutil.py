"""Small file helpers shared by layers that write files."""

from __future__ import annotations

import contextlib
import errno
import os
import shutil
import stat
import tempfile
from pathlib import Path

try:
    import fcntl
except ImportError:  # a platform without fcntl: file_lock yields at once and locks nothing
    fcntl = None


LOCK_WAIT_S = 120
LOCK_BUSY_TEXT = "The goal tree is locked by another process. Nothing was changed."


class TreeLocked(OSError):
    """The tree lock could not be taken within the wait: another process holds it."""


def _umask() -> int:
    mask = os.umask(0)
    os.umask(mask)
    return mask


class NotRegular(OSError):
    """The path is not a regular file (a folder, a device such as /dev/zero, a FIFO)."""


class TooBig(OSError):
    """The file is larger than the reader allows."""


def read_regular(path: Path, limit: int) -> bytes:
    """The bytes of a regular file of at most `limit` bytes (S.2: a file that is /dev/zero, a FIFO or a folder, or
    a link to one, never hangs a reader or fills its memory). A link to a regular file is followed. Never blocks
    on open: O_NONBLOCK, which a regular file ignores."""
    fd = os.open(str(path), os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0))
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise NotRegular(f"{path} is not a regular file")
        if st.st_size > limit:
            raise TooBig(f"{path} is larger than {limit} bytes")
        chunks, left = [], limit + 1
        while left > 0:
            chunk = os.read(fd, min(left, 1 << 16))
            if not chunk:
                break
            chunks.append(chunk)
            left -= len(chunk)
        data = b"".join(chunks)
        if len(data) > limit:
            raise TooBig(f"{path} is larger than {limit} bytes")
        return data
    finally:
        os.close(fd)


def atomic_write(path: Path, data: bytes, mode: int | None = None) -> None:
    """Write data to path through a temporary file in the same folder.

    Either the whole new content is in place or the old file is untouched.
    With mode, the file gets exactly that mode (a private file, S-Q9). Without
    it, an existing file keeps its permissions and a new file gets the normal
    permissions for the current umask (not the private mode of a temp file).
    """
    path = Path(path)
    fd, tmp = tempfile.mkstemp(prefix=".umwayi-", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        if mode is not None:
            os.chmod(tmp, mode)
        elif path.exists():
            shutil.copymode(path, tmp)
        else:
            os.chmod(tmp, 0o666 & ~_umask())
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def fsync_dir(path: Path) -> None:
    """Make a rename or removal in this folder durable (a power cut cannot undo it after this returns).

    A file system that cannot fsync a folder (EINVAL) is skipped: there is nothing more to do there.
    """
    fd = os.open(str(path), os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        try:
            os.fsync(fd)
        except OSError as e:
            if e.errno not in (errno.EINVAL, getattr(errno, "ENOTSUP", errno.EINVAL)):
                raise
    finally:
        os.close(fd)


@contextlib.contextmanager
def file_lock(path, wait_s=LOCK_WAIT_S):
    """An advisory exclusive lock on `path`, as a context manager (muse try 7, growrunner).

    The lock is held on an open descriptor of `path`, which is created when missing, so two
    processes or two threads cannot hold it at once; the second waits up to `wait_s` seconds
    (LOCK_WAIT_S, 120) until the first leaves the block, then raises TreeLocked with one fixed
    line. It is advisory: only holders of this same lock wait for each other, and a reader that
    takes no lock reads straight through. On a platform without fcntl it yields at once and locks
    nothing. The lock file is left behind for the next holder."""
    if fcntl is None:
        yield
        return
    import time as _time
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(target), os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            wait = float(wait_s)
        except (TypeError, ValueError):
            wait = float(LOCK_WAIT_S)
        if wait < 0:
            wait = 0
        deadline = _time.monotonic() + wait
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as e:
                if e.errno not in (errno.EWOULDBLOCK, errno.EAGAIN, getattr(errno, "EACCES", errno.EAGAIN)):
                    raise
                if _time.monotonic() >= deadline:
                    raise TreeLocked(LOCK_BUSY_TEXT) from None
                _time.sleep(0.05)
        try:
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
    finally:
        os.close(fd)
