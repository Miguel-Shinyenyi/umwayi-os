"""A project's home, kept between containers (G-0256 T-03): numbered snapshots on a volume.

The work happens on the container's own disk, where file locks behave as on any Linux. The volume holds whole snapshots
of the project's home, as a database keeps a checkpoint: each one is written under a temporary name, flushed, checked
by its SHA-256 and only then renamed to `snap-NNNNNNNN.tar`, so a container that dies in the middle leaves the earlier
snapshot whole. Restore takes the newest snapshot whose checksum matches and falls back to the one before it.

A snapshot is taken at the end of a slice, when the goal loop has ended, so nothing is being written. Standard library
only. Nothing here reads what the files say.
"""
from __future__ import annotations

import hashlib
import os
import re
import tarfile
from pathlib import Path

KEEP = 2
LEASE = "LEASE"
STOP = "STOP"  # next to the snapshots: the owner's stop flag for the project, copied into its home before a slice
_NAME = re.compile(r"snap-([0-9]{8})\.tar")
CHUNK = 1 << 20


def _sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def numbers(store) -> list:
    """The sequence numbers of the snapshots in `store`, oldest first."""
    try:
        return sorted(int(m.group(1)) for m in map(_NAME.fullmatch, os.listdir(store)) if m)
    except OSError:
        return []


def _paths(store, n: int) -> tuple:
    tar = Path(store) / f"snap-{n:08d}.tar"
    return tar, Path(str(tar) + ".sha256")


def save(home, store, keep: int = KEEP) -> int | None:
    """Write the next snapshot of `home` into `store` and drop all but the newest `keep`. The new number, or None when
    it could not be written (the earlier snapshots are untouched)."""
    home, store = Path(home), Path(store)
    if not home.is_dir():
        return None
    n = (numbers(store) or [0])[-1] + 1
    tar, sums = _paths(store, n)
    tmp = Path(str(tar) + ".tmp")
    try:
        store.mkdir(parents=True, exist_ok=True)
        with open(tmp, "wb") as f:
            with tarfile.open(fileobj=f, mode="w", format=tarfile.PAX_FORMAT) as t:
                t.add(home, arcname=".", recursive=True)
            f.flush()
            os.fsync(f.fileno())
        digest = _sha256(tmp)
        with open(str(sums) + ".tmp", "w", encoding="ascii") as f:
            f.write(digest + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(sums) + ".tmp", sums)  # the checksum first: a tar without one is never trusted
        os.replace(tmp, tar)
    except (OSError, tarfile.TarError):
        for leftover in (tmp, Path(str(sums) + ".tmp")):
            try:
                leftover.unlink()
            except OSError:
                pass
        return None
    for old in numbers(store)[:-keep] if keep >= 1 else []:
        for path in _paths(store, old):
            try:
                path.unlink()
            except OSError:
                pass
    return n


def valid(store, n: int) -> bool:
    tar, sums = _paths(store, n)
    try:
        return sums.read_text(encoding="ascii").strip() == _sha256(tar)
    except (OSError, UnicodeDecodeError):
        return False


def _inside(member: tarfile.TarInfo) -> bool:
    """True for a member that stays inside the folder it is unpacked into."""
    name = member.name
    if name.startswith("/") or ".." in Path(name).parts:
        return False
    if member.islnk() and (member.linkname.startswith("/") or ".." in Path(member.linkname).parts):
        return False
    return member.isfile() or member.isdir() or member.issym() or member.islnk()


def restore(store, home) -> int | None:
    """Unpack the newest good snapshot into `home`, which must not hold anything yet. The number restored, or None when
    there is no good snapshot or `home` is in use (nothing is changed then)."""
    home = Path(home)
    try:
        if home.exists() and any(home.iterdir()):
            return None
    except OSError:
        return None
    for n in reversed(numbers(store)):
        if not valid(store, n):
            continue
        try:
            home.mkdir(parents=True, exist_ok=True)
            with tarfile.open(_paths(store, n)[0], mode="r") as t:
                members = t.getmembers()
                if not all(_inside(m) for m in members):
                    continue
                kw = {"filter": "tar"} if hasattr(tarfile, "tar_filter") else {}  # newer Pythons check once more
                t.extractall(home, members=members, numeric_owner=True, **kw)  # noqa: S202  every member was checked above
            return n
        except (OSError, tarfile.TarError):
            continue
    return None


def take_lease(store, now: int, ttl_s: int) -> bool:
    """Say that a container works on this project until `now + ttl_s`. False when another container's lease has not run
    out yet: then this one must not restore or save. A lease has an end, so a container that died is told from one that
    is slow, and its lease is taken over when it has run out. The file is written whole and renamed.

    Two containers that look at the same moment can both get it: a Volume is not a lock. It narrows the window, and the
    numbered snapshots keep the loser's work from being half written over."""
    store = Path(store)
    path = store / LEASE
    try:
        until = int(path.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        until = 0
    if until > now:
        return False
    try:
        store.mkdir(parents=True, exist_ok=True)
        tmp = Path(str(path) + ".tmp")
        tmp.write_text(f"{int(now) + int(ttl_s)}\n", encoding="ascii")
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def release(store) -> None:
    try:
        (Path(store) / LEASE).unlink()
    except OSError:
        pass


def stop_asked(store) -> bool:
    return (Path(store) / STOP).exists()
