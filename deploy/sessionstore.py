"""G-0450 (owner, 2026-12-22: "it needs to be outside the slice so that the slices starting and ending do not affect it"): the helper
session stores kept on the project Volume OUTSIDE the numbered snapshots.

What is kept (a unit each): the per agent OpenCode databases and id records and the umwayi ledgers of `<root>/.umwayi` (key: the agent
name), and the CLI session folders and state databases of `snapshot.SESSION_PATHS` and `snapshot.STATE_FILES` (key: the path). They run
on the container's own disk during a slice (file locks work there, SQLite never runs on the Volume) and are copied to
`<store>/sessions/` by a plain file copy: a temporary name, a flush, a rename; a SQLite file by `VACUUM INTO` (a consistent copy, never
a copy of an open database). A restore at the start of a slice runs AFTER the snapshot restore and puts the store's copy over what the
snapshot gave, so an old snapshot never rolls a session back. Copies go out after a change (the parent checks `changed` every minute, the
place that already sees the home while the driver runs), on the half hour and at the end of a slice.

Caps: a database 20 MB, a folder unit 50 MB, the whole store 400 MB (the oldest unit goes first). Never a login: nothing under
`snapshot.LOGIN_PATHS` that is not a session path is copied, and an OpenCode database with a `credential` or `account` table that has a
row is refused (the table names and a row count are read, never a value). Files are 0600, folders 0700. Fixed lines:
`Session store: restored N agents (X KB).` and `Session store: N unit(s) changed, M unchanged and skipped, K KB.`"""
from __future__ import annotations

import os
import hashlib
import re
import shutil
import sqlite3
import stat as _stat
import time
from pathlib import Path

from deploy import snapshot

STORE = "sessions"
DB_CAP = 20 * 1024 * 1024
FILE_CAP = 20 * 1024 * 1024  # G-0666c (e2e31, Q-1352: the store grew from 24 MB to 81 MB): one file of a folder unit over this is not saved; the pass says which
UNIT_CAP = 50 * 1024 * 1024
TOTAL_CAP = 400 * 1024 * 1024
PASS_CAP = 40 * 1024 * 1024  # G-0670j (Q-1352: one save wrote 81 MB with every file under FILE_CAP): one pass copies at most this many bytes; the rest waits for the next pass
LINE_PASS_CAP = "Session store: pass cap %d MB reached, %d unit(s) wait for the next pass: %s."  # G-0670j
LINE_BIG = "Session store: %s is %d KB, more than the %d MB one pass takes; a unit is never split, so it was saved alone."  # G-0686e (R3-16)
LINE_CAP_CLEARED = "Session store: the %d unit(s) that waited are saved now."  # G-0686e (R3-16)
LINE_RESTORED = "Session store: restored %d agents (%d KB)."
LINE_SAVED = "Session store: saved %s (%d KB)."  # kept for the record; a pass now prints LINE_SUMMARY
LINE_SUMMARY = "Session store: %d unit(s) changed, %d unchanged and skipped, %d KB."  # G-0724e (E49-18)  # G-0613: one line per pass (Buildkite style fold of repeated lines)
BIG_UNIT = 1024 * 1024  # G-0613: a unit over 1 MB is copied at most once in BIG_EVERY_S unless the slice ends
BIG_EVERY_S = 300
QUIET_GROWTH = 2 * 1024 * 1024  # G-0681f (e2e33: u-opencode, 16 MB, re-saved every 3 to 5 minutes for about 100 KB of change): a big unit that grew or shrank by less than this waits QUIET_EVERY_S
QUIET_EVERY_S = 1800
TAIL_BYTES = 8 * 1024 * 1024  # G-0681f (N7-E4: Copilot events.jsonl, 20510 KB, was never saved): a .jsonl log over FILE_CAP keeps its last TAIL_BYTES, cut at a line start
FIRST_UNITS = (".claude/projects",)  # G-0681f (RC-21: the guide's session store waited pass after pass): these units go first in every pass
LINE_TRIMMED = "Session store: %d log file(s) over the %d MB file cap were saved as their last %d MB, in %s: %s."
LINE_HELD = "Session store: %d small pass(es) before this one saved %d changed, %d KB in total."  # G-0672p (B11): small passes after the first say nothing; the next line carries their total
LINE_LARGEST = "Session store: largest saved: %s."  # G-0666c: folder or agent names and sizes in KB, never a file name
LINE_SKIPPED = "Session store: %d file(s) over the %d MB file cap were not saved, in %s: %s."  # G-0666c: the unit, then each file name and its size in KB
LINE_WHERE = "Session store: kept at %s, %d KB in %d files."  # G-0674c (Q-1342): the real folder and what a root read counts there
LINE_REFUSED = "Session store: %s not saved (it holds a sign in table with rows)."
LINE_TOTALS = "Session store: %d pass(es), %d unit(s) saved, %d skipped (unchanged by size, time or content hash, or held back), %d s."  # G-0715k (E41-51, Q-1673): one line for the slice
VOLATILE_FILES = (".log", ".lock", ".tmp", ".pid")  # G-0642: a file the CLI rewrites on every run; it never makes a unit "changed" by itself
VOLATILE_DIRS = ("logs", "log", "cache", "caches", "tmp", "debug")
_CRED_TABLES = ("credential", "account", "control_account")
_PREFIX_ROOT, _PREFIX_HOME = "root", "home"


def _units(home) -> list:
    """(key, kind, source Path, relative path under the store) of everything that may be kept. Names only."""
    home = Path(home)
    out = []
    umw = home / "root" / ".umwayi"
    for sub in ("opencode", "sessions"):
        folder = umw / sub
        try:
            names = sorted(p for p in folder.iterdir() if p.is_file() and not p.is_symlink() and not p.name.endswith((".tmp", "-wal", "-shm")))
        except OSError:
            continue
        for p in names:
            key = p.name.split(".", 1)[0]
            out.append((key, "db" if p.suffix == ".db" else "file", p, Path(_PREFIX_ROOT) / ".umwayi" / sub / p.name))
    for rel in snapshot.SESSION_PATHS:
        p = home / rel
        if p.is_dir() and not p.is_symlink():
            out.append((rel, "tree", p, Path(_PREFIX_HOME) / rel))
    for rel in snapshot.STATE_FILES:
        p = home / rel
        if not rel.endswith(("-wal", "-shm")) and p.is_file() and not p.is_symlink():
            out.append((rel, "db", p, Path(_PREFIX_HOME) / rel))
    return out


def stamped(line: str, tag=None, clock=time.time) -> str:
    """G-0642: `2026-12-25T03:48:18Z [self] line` like the other lines of the slice; the bare line when there is no `tag`."""
    if not tag:
        return line
    return f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(clock()))} [{tag}] {line}"


def tree_digest(path: Path):
    """G-0642: a hash of the CONTENT of a folder unit (relative names, sizes, bytes), leaving out the volatile files (logs, locks, caches). rsync and
    restic first compare size and mtime, and only a file whose metadata differs is read; borg and restic skip what their exclude patterns name. Here
    the metadata check is `_signature`; when it differs, this digest tells a real change from a touch (a CLI that rewrites the same bytes, a log line)."""
    h = hashlib.sha256()
    try:
        for dirpath, dirs, files in os.walk(path, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not os.path.islink(os.path.join(dirpath, d)) and d.lower() not in VOLATILE_DIRS)
            for f in sorted(files):
                if f.lower().endswith(VOLATILE_FILES):
                    continue
                full = os.path.join(dirpath, f)
                try:
                    st = os.lstat(full)
                    if not _stat.S_ISREG(st.st_mode):
                        continue
                    h.update(os.path.relpath(full, path).encode() + b"\0" + str(st.st_size).encode() + b"\0")
                    with open(full, "rb") as fh:
                        for block in iter(lambda: fh.read(1 << 20), b""):
                            h.update(block)
                except OSError:
                    continue
    except OSError:
        return None
    return h.hexdigest()


def prime(home, store, seen: dict, now=time.monotonic) -> int:
    """G-0642: after `restore`, note the signature of every unit whose copy the store already holds, so the first pass does not copy back what it
    just restored (e2e29: the first pass saved 132 changed, 189 MB, straight after the restore). Returns how many units were noted."""
    count = 0
    try:
        stamp = now()
        for key, kind, src, rel in _units(home):
            if not (Path(store) / STORE / rel).exists():
                continue
            sig = _signature(src, kind)
            if sig is None:
                continue
            seen[str(rel)] = sig
            seen["t:" + str(rel)] = stamp
            seen["d:" + str(rel)] = tree_digest(src) if kind == "tree" else file_digest(src)  # G-0655: a database or file has a digest too
            count += 1
    except Exception:  # noqa: BLE001
        pass
    return count


def _signature(path: Path, kind: str):
    try:
        if kind != "tree":
            st = path.stat()
            wal = path.with_name(path.name + "-wal")
            return (st.st_size, st.st_mtime_ns, wal.stat().st_mtime_ns if wal.exists() else 0)
        size, newest, total = 0, 0, 0
        for dirpath, dirs, files in os.walk(path, followlinks=False):
            dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(dirpath, d))]
            for f in files:
                try:
                    st = os.lstat(os.path.join(dirpath, f))
                except OSError:
                    continue
                size += st.st_size
                newest = max(newest, st.st_mtime_ns)
                total += st.st_mtime_ns  # G-0642: a file edited to the same size under a newer file still moves the signature
        return (size, newest, total % (1 << 62))
    except OSError:
        return None


def file_digest(path: Path):
    """G-0655: a hash of the bytes of a database or file unit, with its `-wal` file when there is one (a SQLite change may sit there).
    rsync reads only a file whose size or mtime moved; this is that second look: a unit whose metadata moved but whose bytes did
    not (a database opened and closed, a `touch`) is not copied. None when it cannot be read."""
    h = hashlib.sha256()
    try:
        for p in (path, path.with_name(path.name + "-wal")):
            if not p.is_file():
                continue
            with open(p, "rb") as fh:
                for block in iter(lambda: fh.read(1 << 20), b""):
                    h.update(block)
            h.update(b"\0")
    except OSError:
        return None
    return h.hexdigest()


def credential_rows(db: Path) -> int:
    """How many rows the sign in tables of a database hold: table names and a count, never a value. -1 when it cannot be read."""
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
        try:
            names = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            return sum(con.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in _CRED_TABLES if t in names)
        finally:
            con.close()
    except (sqlite3.Error, OSError):
        return -1


_CRED_NAME = re.compile(r"(?i)auth|token|key|secret|credential|password|account")


def credential_report(root) -> list:
    """G-0473 (guide G-0364 point 5): for each `<root>/.umwayi/opencode/*.db`, opened read only, `{"db": file name, "tables": [names],
    "columns": ["table.column" whose name looks like auth, token, key, secret, credential or password], "rows": how many rows hold a value
    in such a column, "error": bool}`. Names and counts only, never a value. A database that cannot be read has `error` true and rows 0."""
    out = []
    folder = Path(root) / ".umwayi" / "opencode"
    try:
        dbs = sorted(p for p in folder.glob("*.db") if p.is_file() and not p.is_symlink())
    except OSError:
        return out
    for db in dbs:
        item = {"db": db.name, "tables": [], "columns": [], "rows": 0, "error": False}
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
            try:
                item["tables"] = sorted(r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'"))
                for t in item["tables"]:
                    cols = [r[1] for r in con.execute(f'PRAGMA table_info("{t}")') if _CRED_NAME.search(str(r[1]))]
                    item["columns"] += [f"{t}.{c}" for c in cols]
                    if _CRED_NAME.search(t):  # a table named like a sign in table: every row counts
                        item["rows"] += con.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0]
                    elif cols:
                        where = " OR ".join(f'"{c}" IS NOT NULL AND "{c}" != \'\'' for c in cols)
                        item["rows"] += con.execute(f'SELECT count(*) FROM "{t}" WHERE {where}').fetchone()[0]
            finally:
                con.close()
        except (sqlite3.Error, OSError):
            item["error"] = True
        out.append(item)
    return out


def _write_atomic(dest: Path, writer) -> bool:
    dest.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(dest.parent, 0o700)
    tmp = dest.with_name(dest.name + ".tmp")
    try:
        tmp.unlink()
    except OSError:
        pass
    writer(tmp)
    fd = os.open(tmp, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    os.chmod(tmp, 0o600)
    os.replace(tmp, dest)
    return True


def _copy_db(src: Path, dest: Path) -> bool:
    """A consistent copy of a SQLite file: VACUUM INTO a temporary name, then a rename."""
    def writer(tmp):
        con = sqlite3.connect(f"file:{src}?mode=ro", uri=True, timeout=10)
        try:
            con.execute("VACUUM INTO ?", (str(tmp),))
        finally:
            con.close()
    return _write_atomic(dest, writer)


def _copy_tree(src: Path, dest: Path, cap: int, skipped: list | None = None, base: Path | None = None, trimmed: list | None = None) -> int:
    """Copy the plain files of a folder (no link, no file over the unit cap or FILE_CAP, a file named like a credential never). Bytes copied, or -1 over the cap.
    A file over FILE_CAP is added to `skipped` as `(name, size)`. G-0666c: a file that the source no longer holds is deleted from `dest` only by `_prune`."""
    total = 0
    files = []
    unreadable = []
    for dirpath, dirs, names in os.walk(src, followlinks=False, onerror=unreadable.append):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(dirpath, d))]
        for n in names:
            full = Path(dirpath) / n
            try:
                st = os.lstat(full)
            except OSError:
                continue
            if not stat_regular(st) or st.st_size > snapshot.SESSION_MAX_FILE:
                continue
            if st.st_size > FILE_CAP and n.endswith(".jsonl"):
                if trimmed is not None:
                    trimmed.append((n, st.st_size))
                files.append((full, min(st.st_size, TAIL_BYTES)))  # G-0681f: only the tail is kept
                total += min(st.st_size, TAIL_BYTES)
                continue
            if st.st_size > FILE_CAP:
                if skipped is not None:
                    skipped.append((n, st.st_size))
                continue
            files.append((full, st.st_size))
            total += st.st_size
    if total > cap:
        return -1
    written, keep = 0, set()
    for full, size in files:
        rel = full.relative_to(src)
        keep.add(rel)
        target = dest / rel
        try:  # G-0655: the copy keeps the mtime (`copystat`), so a file with the same size and mtime is the one already stored
            have, now = target.stat(), full.stat()
            if have.st_mtime_ns == now.st_mtime_ns and (have.st_size == now.st_size or now.st_size > FILE_CAP):
                continue
        except OSError:
            pass
        _write_atomic(target, lambda tmp, f=full: (_copy_tail(f, tmp) if size == TAIL_BYTES and f.stat().st_size > FILE_CAP else shutil.copyfile(f, tmp), shutil.copystat(f, tmp)))
        written += size
    if (files or skipped) and not unreadable:  # G-0666c: a source that is empty or could not be read deletes nothing (it would have emptied the copy)
        _prune(dest, keep, base)
    return written


def _copy_tail(src: Path, tmp) -> None:
    """G-0681f: the last TAIL_BYTES of `src`, from the first line start inside them (a log is read line by line, so a cut line is dropped)."""
    with open(src, "rb") as f:
        f.seek(0, os.SEEK_END)
        f.seek(max(0, f.tell() - TAIL_BYTES))
        data = f.read()
    cut = data.find(b"\n")
    with open(tmp, "wb") as out:
        out.write(data[cut + 1:] if cut >= 0 else data)


def _prune(dest: Path, keep: set, base: Path | None) -> int:
    """G-0666c (the guide's ask 1): delete from the stored copy `dest` the plain files that the source no longer holds (`keep` is the set of paths, relative to
    `dest`, that it holds). It deletes only inside `base` (the store's `sessions` folder), only files and links (a link is unlinked, never followed), and
    never when `dest` is a link or lies outside `base`. It never touches `/logins`, the ledger, the logbook or rules.yaml: those are not under the store.
    Returns how many files were deleted."""
    if base is None:
        return 0
    try:
        real_base = os.path.realpath(base)
        if dest.is_symlink() or not dest.is_dir() or not (os.path.realpath(dest) + os.sep).startswith(real_base + os.sep):
            return 0
    except OSError:
        return 0
    gone = 0
    for dirpath, _dirs, names in os.walk(dest, followlinks=False):  # a file the source no longer holds goes, as the old rmtree did
        for n in names:
            old = Path(dirpath) / n
            if old.relative_to(dest) not in keep:
                try:
                    old.unlink()
                    gone += 1
                except OSError:
                    pass
    return gone


def stored_state(store, rel):
    """G-0716q (E42-57): (bytes, newest mtime in seconds) of the stored copy of a unit, or None when there is none. The mtime of a file or of a folder
    that took an atomic rename is the time of the save, so it is read across the copy; it does not depend on the memory of one program (the lanes of a
    slice are programs of their own and each kept its own `seen`, so one lane re-saved a 15 MB judge session the other had just saved). Never raises."""
    try:
        dest = Path(store) / STORE / rel
        st = dest.lstat()
        if not _stat.S_ISDIR(st.st_mode):
            return (st.st_size, st.st_mtime)
        size, newest = 0, st.st_mtime
        for dirpath, dirs, files in os.walk(dest, followlinks=False):
            newest = max(newest, os.lstat(dirpath).st_mtime)
            for f in files:
                one = os.lstat(os.path.join(dirpath, f))
                size += one.st_size
                newest = max(newest, one.st_mtime)
        return (size, newest)
    except OSError:
        return None


def stat_regular(st) -> bool:
    return _stat.S_ISREG(st.st_mode)


def _save_unit(store, unit, skipped: list | None = None, trimmed: list | None = None):
    key, kind, src, rel = unit
    dest = Path(store) / STORE / rel
    if kind == "db":
        if src.stat().st_size > DB_CAP * 2:
            return None
        if rel.parts[:3] == (_PREFIX_ROOT, ".umwayi", "opencode") and credential_rows(src) != 0:
            return "refused"
        _copy_db(src, dest)
        got = dest.stat().st_size
        if got > DB_CAP:
            dest.unlink()
            return None
        return got
    if kind == "file":
        _write_atomic(dest, lambda tmp: shutil.copyfile(src, tmp))
        return dest.stat().st_size
    got = _copy_tree(src, dest, UNIT_CAP, skipped, Path(store) / STORE, trimmed)  # G-0655: no rmtree first: a file that did not change is not written again
    if got < 0:
        shutil.rmtree(dest, ignore_errors=True)  # over the cap: nothing of it is kept, as before
    return None if got < 0 else got


def idle_prefixes(clis) -> tuple:
    """Q-1884: the store paths (`home/...`) under the login folders of the helpers `clis` (CLI words as `snapshot.LOGIN_PATHS` names them). Pure."""
    out = []
    for cli in clis or ():
        for rel in snapshot.LOGIN_PATHS.get(cli, ()):
            out.append(_PREFIX_HOME + "/" + rel.rstrip("/"))
    return tuple(out)


def _idle(rel, idle) -> bool:
    text = str(rel).replace(os.sep, "/")
    return any(text == p or text.startswith(p + "/") for p in idle)


def save_changed(store, home, seen: dict, out=print, force: bool = False, now=time.monotonic, tag=None, clock=time.time, idle=()) -> int:
    """Copy every unit whose signature changed since `seen` (a dict the caller keeps), or all with `force`. Returns how many were saved.
    G-0613: one summary line per pass that saved something (`saved N changed, M unchanged, K KB`), a
    refused unit still gets its own line, and a unit over BIG_UNIT that changed again within BIG_EVERY_S waits for a later pass (the
    slice end, `force`, never waits). G-0642: `force` still skips a unit whose signature or, for a folder, whose content digest is the one
    last copied (the slice end resaved 189 MB that had not changed), and a folder whose files were only touched is not copied. With a `tag`
    each line gets the time and `[tag]`. Q-1884: `idle` (from `idle_prefixes`) names the store paths of helpers that are benched or out of usage; a
    unit under one of them is skipped while the store already holds a copy of it, even at `force`. The pass cap above is unchanged.
    Never raises: a unit that cannot be copied is left as the store had it."""
    saved, unchanged, kb, saved_quiet = 0, 0, 0, False
    cut_logs = []
    sizes, over, waiting, spent = [], [], [], 0  # G-0666c: (unit name, KB) of what was saved, and (unit name, [(file, bytes)]) of what the file cap left out
    say = lambda line: out(stamped(line, tag, clock))  # noqa: E731
    try:
        stamp = now()
        before = set(seen.get("q:waiting", ()))  # G-0677r (e2e32: u-opencode, 16 MB, took the pass cap 17 times and starved .claude/projects): what waited last pass goes first, as a fair queue serves the oldest waiter
        waited = dict(seen.get("q:wait", {}))  # G-0716q (E42-34): passes each unit has waited, so the OLDEST waiter goes first, not every waiter of the last pass alike
        age = lambda u: waited.get(str(u[3]), 1 if str(u[3]) in before else 0)  # noqa: E731
        for unit in sorted(_units(home), key=lambda u: (u[0] not in FIRST_UNITS, -age(u))):
            key, kind, src, rel = unit
            sig = _signature(src, kind)
            if sig is None:
                continue
            if seen.get(str(rel)) == sig:
                unchanged += 1
                continue
            if idle and _idle(rel, idle) and stored_state(store, rel) is not None:
                unchanged += 1  # Q-1884: a helper that is benched or out of usage ran nothing this slice, and the store already holds its unit (e2e51: 50 MB of agy saved alone each slice)
                continue
            digest = None
            if "d:" + str(rel) in seen:  # the metadata differs: read the bytes before copying 50 MB (G-0655: also a database or file)
                digest = tree_digest(src) if kind == "tree" else file_digest(src)
                if digest is not None and digest == seen["d:" + str(rel)]:
                    seen[str(rel)] = sig
                    unchanged += 1
                    continue
            last = seen.get("t:" + str(rel))
            if not force and last is not None and sig[0] > BIG_UNIT and stamp - last < BIG_EVERY_S:
                unchanged += 1  # changed, but copied a moment ago: the next pass or the slice end takes it
                continue
            if (not force and last is not None and sig[0] > BIG_UNIT and stamp - last < QUIET_EVERY_S
                    and abs(sig[0] - seen.get("z:" + str(rel), sig[0])) < QUIET_GROWTH):
                unchanged += 1  # G-0681f: changed by a few KB; the slice end (force) still saves it
                continue
            if not force and last is None and sig[0] > BIG_UNIT:  # G-0716q (E42-57): the stored copy is what a re-save would replace; a unit that this program has not saved yet (another lane did) and that moved by less than QUIET_GROWTH since that save, a short while ago, waits (the slice end still saves it)
                kept = stored_state(store, rel)
                if kept is not None and clock() - kept[1] < QUIET_EVERY_S and abs(sig[0] - kept[0]) < QUIET_GROWTH:
                    unchanged += 1
                    continue
            if not force and saved and spent + sig[0] > PASS_CAP:  # G-0670j: the pass has written its share; the unit stays unseen, so the next pass takes it (a slice end `force` never waits)
                waiting.append(key)
                seen.setdefault("q:next", set()).add(str(rel))
                continue
            if digest is None:
                digest = tree_digest(src) if kind == "tree" else file_digest(src)  # G-0655: read before the copy, so a change during it is saved next pass
            skipped, trimmed = [], []
            try:
                got = _save_unit(store, unit, skipped, trimmed)
            except (OSError, sqlite3.Error, ValueError):
                continue
            if skipped:
                over.append((key, skipped))
            if trimmed:
                cut_logs.append((key, trimmed))
            seen[str(rel)] = sig
            seen["t:" + str(rel)] = stamp
            seen["z:" + str(rel)] = sig[0]
            seen["d:" + str(rel)] = digest
            if got == "refused":
                say(LINE_REFUSED % key)
            elif got is not None:
                saved += 1
                kb += max(1, int(got) // 1024)
                spent += int(got)
                sizes.append((key, max(1, int(got) // 1024)))
        if saved:
            held = seen.get("q:held", (0, 0, 0))
            if seen.get("q:said") and kb < 1024 and not force:
                seen["q:held"] = (held[0] + 1, held[1] + saved, held[2] + kb)  # G-0672p (e2e28: ten `saved 1 changed` lines): counted, said with the next line
                saved_quiet = True
            else:
                saved_quiet = False
                if held[0]:
                    say(LINE_HELD % held)
                    seen.pop("q:held", None)
                seen["q:said"] = True
        if saved and not saved_quiet:
            say(LINE_SUMMARY % (saved, unchanged, kb))
            top = sorted(sizes, key=lambda item: -item[1])[:3]
            if kb >= 1024 and top:  # G-0666c: only a pass that wrote a megabyte or more says where it went
                say(LINE_LARGEST % ", ".join(f"{name} {size} KB" for name, size in top))
        seen["q:waiting"] = seen.pop("q:next", set())
        seen["q:wait"] = {rel: age_of + 1 for rel in seen["q:waiting"] for age_of in [waited.get(rel, 1 if rel in before else 0)]}  # G-0716q (E42-34)
        said_big = seen.setdefault("q:big", set())  # G-0686e (R3-16): one unit over the pass cap is saved alone (a unit is never split); say so once for it
        for name, size in sizes:
            if size * 1024 > PASS_CAP and name not in said_big:
                said_big.add(name)
                say(LINE_BIG % (name, size, PASS_CAP >> 20))
        if waiting:
            waiting = list(dict.fromkeys(waiting))  # G-0686e (R3-16: u-bedrock-opencode-gptoss120b named twice): each unit once
            if seen.get("q:capsaid") != tuple(waiting):  # the same units waiting again say nothing new
                seen["q:capsaid"] = tuple(waiting)
                say(LINE_PASS_CAP % (PASS_CAP >> 20, len(waiting), ", ".join(waiting[:5]) + (f" and {len(waiting) - 5} more" if len(waiting) > 5 else "")))
        elif seen.get("q:capsaid"):
            say(LINE_CAP_CLEARED % len(seen.pop("q:capsaid")))  # G-0686e: the units that waited are saved now
        said_over = seen.setdefault("q:overs", set())  # G-0677r: a file over the cap is named once, not every pass (e2e32: Muse 49 MB, Copilot 20.5 MB)
        for name, files in over:
            files = [f for f in files if (name, f[0]) not in said_over]
            said_over.update((name, f[0]) for f in files)
            if not files:
                continue
            say(LINE_SKIPPED % (len(files), FILE_CAP >> 20, name, ", ".join(f"{n} {size // 1024} KB" for n, size in files[:5])
                                + (f" and {len(files) - 5} more" if len(files) > 5 else "")))
        said_cut = seen.setdefault("q:cuts", set())  # said once per file, as the over cap files are
        for name, files in cut_logs:
            files = [f for f in files if (name, f[0]) not in said_cut]
            said_cut.update((name, f[0]) for f in files)
            if files:
                say(LINE_TRIMMED % (len(files), FILE_CAP >> 20, TAIL_BYTES >> 20, name, ", ".join(f"{n} {size // 1024} KB" for n, size in files[:5])))
        _trim(store)
    except Exception:  # noqa: BLE001  a copy that cannot be made never stops a slice
        pass
    try:  # G-0715k (E41-51: 59 passes took 76 s and nothing said so): the counts of the slice, said once at the slice end (`force`)
        tot = seen.setdefault("q:tot", [0, 0, 0, 0.0])
        tot[0] += 1
        tot[1] += saved
        tot[2] += unchanged
        tot[3] += max(0.0, now() - stamp)
    except Exception:  # noqa: BLE001
        pass
    return saved


def say_totals(seen: dict, out=print, tag=None, clock=time.time) -> bool:
    """G-0715k (E41-51): the one totals line of the slice, called by the container after the slice end pass (not inside `save_changed`, so the pinned
    lines of a pass stay as they were). Counts start again after it. True when a line was said. Never raises."""
    try:
        tot = seen.get("q:tot") or [0, 0, 0, 0.0]
        seen["q:tot"] = [0, 0, 0, 0.0]
        if not tot[0]:
            return False
        out(stamped(LINE_TOTALS % (tot[0], tot[1], tot[2], int(round(tot[3]))), tag, clock))
        return True
    except Exception:  # noqa: BLE001
        return False


def _trim(store) -> None:
    """The whole store is at most TOTAL_CAP: the oldest files go first."""
    base = Path(store) / STORE
    files = []
    for dirpath, _dirs, names in os.walk(base):
        for n in names:
            p = Path(dirpath) / n
            try:
                st = p.stat()
            except OSError:
                continue
            files.append((st.st_mtime, st.st_size, p))
    total = sum(f[1] for f in files)
    for _m, size, p in sorted(files):
        if total <= TOTAL_CAP:
            break
        try:
            p.unlink()
            total -= size
        except OSError:
            pass


def _unit_of(rel: Path) -> str:
    """G-0666c (e2e31 F10: `restored 268 agents` while the saves counted 132 units): the unit a stored file belongs to, as `_units` makes them:
    a folder of `snapshot.SESSION_PATHS` is one unit, every other stored file is one unit."""
    inside = "/".join(rel.parts[1:]) if rel.parts and rel.parts[0] == _PREFIX_HOME else None
    if inside is not None:
        for path in snapshot.SESSION_PATHS:
            if inside == path or inside.startswith(path + "/"):
                return _PREFIX_HOME + "/" + path
    return rel.as_posix()


def covered_paths(home, store, seen=None) -> tuple:
    """N50 (Q-1938, e2e56: a snapshot tarred 308 MB of session folders that the store already holds; each save took about 140 s): the
    `snapshot.SESSION_PATHS` whose folder in `home` the store holds, so a snapshot may leave them out. A restore puts the store over the
    snapshot (see the head of this file), so nothing is lost. A path is NOT covered when the store has no file of it, when the unit waits for
    a later pass (`seen["q:waiting"]`) or when a file of it is over FILE_CAP (the store keeps no copy or only a tail). One walk of
    file sizes, never a file read. Never raises: a path that cannot be judged stays in the tar."""
    waiting = {str(r) for r in ((seen or {}).get("q:waiting") or ())}
    out = []
    for rel in snapshot.SESSION_PATHS:
        try:
            src = Path(home) / rel
            kept = Path(store) / STORE / _PREFIX_HOME / rel
            if not src.is_dir() or src.is_symlink() or not kept.is_dir() or rel in waiting or str(Path(_PREFIX_HOME) / rel) in waiting:
                continue
            if not any(files for _d, _s, files in os.walk(kept)):
                continue
            big = False
            for dirpath, dirs, names in os.walk(src, followlinks=False):
                dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(dirpath, d))]
                if any(os.lstat(os.path.join(dirpath, n)).st_size > FILE_CAP for n in names if not os.path.islink(os.path.join(dirpath, n))):
                    big = True
                    break
            if not big:
                out.append(rel)
        except OSError:
            continue
    return tuple(out)


def _agent_key(rel: Path) -> str:
    """G-0666c (e2e31 F10: `restored 268 agents` while the saves counted 132 units): a file inside a session folder of `snapshot.SESSION_PATHS`
    counts as that folder, any other stored file as its name before the first dot (the old rule: `oc-a.db` and `oc-a.json` are one agent)."""
    unit = _unit_of(rel)
    return unit if unit != rel.as_posix() else rel.name.split(".", 1)[0]


def store_path(store) -> Path:
    """G-0674c (Q-1342, e2e31 volume test: `0 KB in 0 files from /vol/self/sessions`): the one folder of the store, `<store>/sessions`; on Modal the
    store of project `self` is `/vol/self`. The path is the one the code writes. Its folders are 0700 and its files 0600 (`_write_atomic`), owned by the process that
    saved them, so a shell as the project user most likely lists nothing there and `find ... 2>/dev/null` counts 0 (read from the code; not proven on a live Volume). Only the saving process reads it."""
    return Path(store) / STORE


def facts(store) -> tuple:
    """G-0674c (Q-1342): (path text, KB, files) of the store, counted by the process that owns it (a `.tmp` leftover is not counted). Never raises;
    a missing folder is (path, 0, 0). restic stats reports the same two numbers (files and total size) of a repository."""
    base = store_path(store)
    total, count = 0, 0
    try:
        for dirpath, _dirs, names in os.walk(base):
            for n in names:
                if n.endswith(".tmp"):
                    continue
                try:
                    st = os.lstat(os.path.join(dirpath, n))
                except OSError:
                    continue
                if _stat.S_ISREG(st.st_mode):
                    total += st.st_size
                    count += 1
    except OSError:
        pass
    return str(base), total // 1024, count


def restore(store, home, owner=None, chown=None, out=print, tag=None, clock=time.time, seen=None) -> int:
    """Copy the store into `home` over whatever the snapshot gave, at the start of a slice and before any helper runs. Returns how many
    agents (units) came back. `owner` is (uid, gid) for `chown`, both optional. Never raises."""
    base = Path(store) / STORE
    count, total, units = 0, 0, set()
    try:
        if not base.is_dir():
            return 0
        for dirpath, _dirs, names in os.walk(base):
            for n in names:
                if n.endswith(".tmp"):
                    continue
                src = Path(dirpath) / n
                rel = src.relative_to(base)
                dest = Path(home) / rel.relative_to(rel.parts[0]) if rel.parts[0] == _PREFIX_HOME else Path(home) / "root" / rel.relative_to(_PREFIX_ROOT)
                if snapshot.is_login_path(str(dest.relative_to(home))) or src.is_symlink():
                    continue
                try:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    tmp = dest.with_name(dest.name + ".restore")
                    shutil.copyfile(src, tmp)
                    os.chmod(tmp, 0o600)
                    os.replace(tmp, dest)
                    if owner is not None and chown is not None:
                        part = dest
                        while part != Path(home) and Path(home) in part.parents:
                            chown(part, *owner)
                            part = part.parent
                    count += 1
                    units.add(_agent_key(rel))  # G-0666c: the agents that really came back (one session folder is one agent; other files by their stem as before)
                    total += dest.stat().st_size
                except OSError:
                    continue
        agents = units
        if count:
            out(stamped(LINE_RESTORED % (len(agents), max(1, total // 1024)), tag, clock))
            out(stamped(LINE_WHERE % facts(store), tag, clock))  # G-0674c (Q-1342)
        if seen is not None:
            prime(home, store, seen)
        return len(agents) if count else 0
    except Exception:  # noqa: BLE001
        return 0
