"""G-0714e (Q-1614, owner 2026-12-27: umwayi-os avoids unnecessary memory growth itself, on this device and in the Modal volume): the bounded
housekeeping of a slice. A fixed allow list of kinds, each with its own age or count rule; nothing else is ever touched.

Kinds (the only ones):
  sessions   files of `<store>/sessions` not changed for UMWAYI_PRUNE_SESSION_DAYS days (default 30). A session is copied out again when it changes,
             so a file this old belongs to a helper session nobody resumed. Emulates a log rotation: age is the rule, not size.
  snapshots  snapshot files of `<store>` beyond the newest KEEP (3), with their checksum files, and leftover `.tmp` files older than a day.
  outside    `T-NN.outside*.patch` files (and the folder of the same name) of `<root>/.umwayi/goals/G-*` older than UMWAYI_PRUNE_PATCH_DAYS days (14).
  crashes    `*.txt` files of `<root>/.umwayi/crashes` (the frames `umwayi/cli.py` saves, mode 0600) older than UMWAYI_PRUNE_CRASH_DAYS days (30,
             like the panel backups).
  docker     `docker image prune -f` (dangling images) and `docker builder prune -f --filter until=168h` (build cache older than a week), only on a
             host that has docker and is not the Modal container (`MODAL_IS_REMOTE`); skipped silently otherwise. The only subprocess here.
Never touched: a login (anything under `snapshot.LOGIN_PATHS` that is not a session path, any name with auth, credential, token or secret in it), a
volume, the logbook, a task worktree (a worktree given back is already gone; one that is in use stays), a path outside the roots given.

`UMWAYI_PRUNE=0` turns all of it off. `plan_*` functions list what would go (the dry run the tests use); `run_*` remove it. One line per kind that
removed something: `Prune: removed N files M MB (B bytes) of kind K`; the slice end line `Pruned: M MB` is the total (`take`). Standard library only."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

ENV = "UMWAYI_PRUNE"
SESSION_DAYS_ENV = "UMWAYI_PRUNE_SESSION_DAYS"
PATCH_DAYS_ENV = "UMWAYI_PRUNE_PATCH_DAYS"
CRASH_DAYS_ENV = "UMWAYI_PRUNE_CRASH_DAYS"
SESSION_DAYS = 30
PATCH_DAYS = 14
CRASH_DAYS = 30
KEEP_SNAPSHOTS = 3
TMP_DAYS = 1
MAX_REMOVE = 5000  # files in one pass of one kind: the step is bounded, the rest waits for the next slice
DOCKER_TIMEOUT_S = 120
TOTAL_FILE = ".prune-slice.json"  # in the project home: the bytes pruned so far in this slice, read by the slice end line
LINE = "Prune: removed %d files %s MB (%d bytes) of kind %s"
LINE_TOTAL = "Pruned: %s MB"
_SNAP = re.compile(r"snap-(\d{8})\.tar(?:\.sha256)?")
_SECRET = re.compile(r"(?i)auth|credential|token|secret|password|\.pem$|\.key$")
_PATCH = re.compile(r"T-\d{2,3}\.outside(?:-\d+)?\.patch")
_CRASH = re.compile(r"\d{8}T\d{6}Z-\d+\.txt")
_GOAL = re.compile(r"G-[A-Za-z0-9]{3,12}")


def on(environ=None) -> bool:
    """True unless `UMWAYI_PRUNE=0`."""
    return str((os.environ if environ is None else environ).get(ENV, "1")).strip() != "0"


def _days(environ, name, default) -> int:
    try:
        return max(1, min(3650, int((os.environ if environ is None else environ).get(name, default))))
    except (TypeError, ValueError):
        return default


def mb(nbytes) -> str:
    """Megabytes with one decimal, rounded up from 0 so a small removal does not read `0.0`."""
    return f"{max(nbytes, 0) / (1024 * 1024):.1f}"


def _size(path) -> int:
    try:
        if os.path.islink(path) or os.path.isfile(path):
            return os.lstat(path).st_size
        total = 0
        for base, _dirs, files in os.walk(path):
            for f in files:
                try:
                    total += os.lstat(os.path.join(base, f)).st_size
                except OSError:
                    pass
        return total
    except OSError:
        return 0


def _files_under(path):
    for base, _dirs, files in os.walk(path):
        for f in files:
            yield os.path.join(base, f)


def plan_sessions(store, now=None, environ=None) -> list:
    """`[(path, bytes)]` of the plain files under `<store>/sessions` older than the session days. Dry run: removes nothing."""
    top = Path(store) / "sessions"
    cutoff = (time.time() if now is None else now) - _days(environ, SESSION_DAYS_ENV, SESSION_DAYS) * 86400
    out = []
    if not top.is_dir() or top.is_symlink():
        return out
    for path in _files_under(top):
        try:
            st = os.lstat(path)
        except OSError:
            continue
        if not os.path.isfile(path) or os.path.islink(path) or st.st_mtime >= cutoff or _SECRET.search(os.path.basename(path)):
            continue
        out.append((path, st.st_size))
        if len(out) >= MAX_REMOVE:
            break
    return out


def plan_snapshots(store, now=None) -> list:
    """The snapshot files beyond the newest KEEP_SNAPSHOTS and the `.tmp` leftovers older than a day."""
    store = Path(store)
    out = []
    try:
        names = os.listdir(store)
    except OSError:
        return out
    numbers = sorted({int(m.group(1)) for m in map(_SNAP.fullmatch, names) if m})
    old = set(numbers[:-KEEP_SNAPSHOTS]) if len(numbers) > KEEP_SNAPSHOTS else set()
    cutoff = (time.time() if now is None else now) - TMP_DAYS * 86400
    for name in sorted(names):
        path = store / name
        m = _SNAP.fullmatch(name)
        try:
            st = os.lstat(path)
        except OSError:
            continue
        if not os.path.isfile(path) or os.path.islink(path):
            continue
        if (m and int(m.group(1)) in old) or (name.startswith("snap-") and name.endswith(".tmp") and st.st_mtime < cutoff):
            out.append((str(path), st.st_size))
    return out


def plan_outside(root, now=None, environ=None) -> list:
    """The `T-NN.outside*.patch` files of the goals of `root`, and the folders of the same name, older than the patch days."""
    goals = Path(root) / ".umwayi" / "goals"
    cutoff = (time.time() if now is None else now) - _days(environ, PATCH_DAYS_ENV, PATCH_DAYS) * 86400
    out = []
    try:
        gdirs = [g for g in sorted(goals.iterdir()) if _GOAL.fullmatch(g.name) and g.is_dir() and not g.is_symlink()]
    except OSError:
        return out
    for g in gdirs:
        try:
            names = sorted(os.listdir(g))
        except OSError:
            continue
        for name in names:
            if not _PATCH.fullmatch(name):
                continue
            path = g / name
            try:
                st = os.lstat(path)
            except OSError:
                continue
            if not os.path.isfile(path) or os.path.islink(path) or st.st_mtime >= cutoff:
                continue
            out.append((str(path), st.st_size))
            folder = g / name[:-len(".patch")]
            if folder.is_dir() and not folder.is_symlink():
                out.append((str(folder), _size(folder)))
    return out[:MAX_REMOVE]


def plan_crashes(root, now=None, environ=None) -> list:
    """The crash files (`<UTC>-<pid>.txt`) of `<root>/.umwayi/crashes` older than the crash days (G-0720a, guide note 6)."""
    top = Path(root) / ".umwayi" / "crashes"
    cutoff = (time.time() if now is None else now) - _days(environ, CRASH_DAYS_ENV, CRASH_DAYS) * 86400
    out = []
    if not top.is_dir() or top.is_symlink():
        return out
    try:
        names = sorted(os.listdir(top))
    except OSError:
        return out
    for name in names:
        path = top / name
        try:
            st = os.lstat(path)
        except OSError:
            continue
        if _CRASH.fullmatch(name) and os.path.isfile(path) and not os.path.islink(path) and st.st_mtime < cutoff:
            out.append((str(path), st.st_size))
    return out[:MAX_REMOVE]


def _remove(items) -> tuple:
    """Remove each `(path, bytes)`; `(files, bytes)` of what was removed. A fault on one path leaves it and goes on."""
    files = total = 0
    for path, nbytes in items:
        try:
            if os.path.isdir(path) and not os.path.islink(path):
                n = sum(1 for _ in _files_under(path))
                shutil.rmtree(path)
                files += n
            else:
                os.unlink(path)
                files += 1
            total += nbytes
        except OSError:
            continue
    return files, total


def _drop_empty_dirs(top) -> None:
    for base, dirs, files in os.walk(top, topdown=False):
        if base != str(top) and not dirs and not files:
            try:
                os.rmdir(base)
            except OSError:
                pass


def run_kind(kind, items, out, dry=False) -> int:
    """Remove `items` of one kind and say one line when something went. Bytes removed. `dry` removes nothing and says nothing."""
    if dry or not items:
        return 0
    files, total = _remove(items)
    if files:
        out(LINE % (files, mb(total), total, kind))
    return total


def _docker_ready(environ=None) -> bool:
    env = os.environ if environ is None else environ
    return env.get("MODAL_IS_REMOTE") != "1" and shutil.which("docker") is not None


_RECLAIMED = re.compile(r"Total reclaimed space:\s*([0-9.]+)\s*([kKMGT]?B)")
_UNITS = {"B": 1, "KB": 1000, "MB": 1000 ** 2, "GB": 1000 ** 3, "TB": 1000 ** 4}


def run_docker(out, environ=None, runner=None) -> int:
    """`docker image prune -f` and `docker builder prune -f --filter until=168h`, only where docker is. Bytes reclaimed (from docker's own words).
    Silent when there is no docker or this is the Modal container. A fault, a timeout or a bad answer is silent too: housekeeping never stops a slice."""
    if not _docker_ready(environ):
        return 0
    run = runner or (lambda argv: subprocess.run(argv, capture_output=True, text=True, timeout=DOCKER_TIMEOUT_S, check=False).stdout)
    total = 0
    for argv in (["docker", "image", "prune", "-f"], ["docker", "builder", "prune", "-f", "--filter", "until=168h"]):
        try:
            text = run(argv) or ""
        except (OSError, subprocess.SubprocessError):
            continue
        m = _RECLAIMED.search(text)
        if m:
            total += int(float(m.group(1)) * _UNITS.get(m.group(2).upper(), 1))
    if total:
        out(f"Prune: removed unused docker images and build cache {mb(total)} MB ({total} bytes) of kind docker")
    return total


def note(home, nbytes) -> None:
    """Add `nbytes` to the slice total in the project home. Never raises."""
    if not nbytes:
        return
    try:
        path = Path(home) / TOTAL_FILE
        try:
            old = int(json.loads(path.read_text(encoding="utf-8")).get("bytes", 0))
        except (OSError, ValueError, AttributeError):
            old = 0
        path.write_text(json.dumps({"bytes": old + int(nbytes)}) + "\n", encoding="utf-8")
    except OSError:
        pass


def take(home) -> int:
    """The bytes noted in this slice, and the note is cleared. 0 when none. Never raises."""
    path = Path(home) / TOTAL_FILE
    try:
        got = int(json.loads(path.read_text(encoding="utf-8")).get("bytes", 0))
        path.unlink()
        return max(got, 0)
    except (OSError, ValueError, AttributeError):
        return 0


def run_store(store, home, out, now=None, environ=None) -> int:
    """The Volume side (the container calls this before the restore): sessions and snapshots of `store`. Bytes removed. Off with UMWAYI_PRUNE=0."""
    if not on(environ):
        return 0
    total = 0
    try:
        total += run_kind("sessions", plan_sessions(store, now, environ), out)
        _drop_empty_dirs(Path(store) / "sessions")
        total += run_kind("snapshots", plan_snapshots(store, now), out)
    except Exception:  # noqa: BLE001  housekeeping never stops a slice
        pass
    note(home, total)
    return total


def run_home(root, home, out, now=None, environ=None) -> int:
    """The driver side: the old outside patches of the root and the docker leftovers of a host that has docker. Bytes removed."""
    if not on(environ):
        return 0
    total = 0
    try:
        total += run_kind("outside", plan_outside(root, now, environ), out)
        total += run_kind("crashes", plan_crashes(root, now, environ), out)
        total += run_docker(out, environ)
    except Exception:  # noqa: BLE001
        pass
    note(home, total)
    return total
