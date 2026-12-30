"""Keeps a project's home as numbered, checksummed snapshots on a volume, and restores the newest good one when a fresh container starts.

A project's home, kept between containers (G-0256 T-03): numbered snapshots on a volume.

The work happens on the container's own disk, where file locks behave as on any Linux. The volume holds whole snapshots
of the project's home, as a database keeps a checkpoint: each one is written under a temporary name, flushed, checked
by its SHA-256 and only then renamed to `snap-NNNNNNNN.tar`, so a container that dies in the middle leaves the earlier
snapshot whole. Restore takes the newest snapshot whose checksum matches and falls back to the one before it.

A snapshot is taken at the end of a slice, when the goal loop has ended, so nothing is being written, and every half
hour while a slice runs, so a container that dies loses at most that much. A snapshot of a running slice can hold a
file that was being written: the logbook has its own repair for a torn end, a task that was running is found lost and
goes on from its kept work, and `restore` takes away the lock files git leaves when it is cut (`clear_git_locks`: in a
new container nobody holds them). A snapshot never holds a helper's sign in (`LOGIN_PATHS`): they are left out when it is written and when it is unpacked.
Standard library only. Nothing here reads what the files say.
"""
from __future__ import annotations

import hashlib
import os
import time
import re
import stat
import tarfile
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None

KEEP = 3
# G-0304 PR 4: where each helper CLI keeps its sign-in, relative to the home. Names only: nothing here opens any of
# them. A snapshot never holds one (`save` leaves them out, `restore` does not unpack them from an older snapshot): the
# sign-ins live on their own private Volume (`deploy/logins.py`). Every folder of a CLI is left out whole, because the
# names of the files inside differ by version; the cost is that a CLI's own history in these folders is not kept
# between slices (except the session paths of `SESSION_PATHS`, G-0364). Where each folder comes from: Muse Code from its own launcher script (`~/.config/muse/auth.json`), Codex
# from its docs (`~/.codex/auth.json`), OpenCode (v2 keeps a database in its data folder) from public docs and third party pages, Claude Code from its docs, and
# Copilot, Kimi, Amp, Droid and Vibe from the folder names that exist on the owner's Mac (names only, no file opened). None of
# these was read from a CLI on a container; the paths are unverified there.
LOGIN_PATHS = {
    "claude": (".claude", ".claude.json"),
    "codex": (".codex",),
    "muse": (".config/muse",),
    "opencode": (".config/opencode", ".local/share/opencode"),
    "copilot": (".copilot", ".config/github-copilot"),
    "kimi": (".kimi-code",),
    "amp": (".config/amp", ".local/share/amp"),
    "droid": (".factory",),
    "vibe": (".vibe",),
    "agy": (".gemini",),  # the owner confirmed on 2026-12-18 that Antigravity signs in under this folder in the container
    # G-0346: Cursor and Grok Build. Names from the owner's installs on Modal 2026-12-19 (`~/.cursor/mcp.json` was seen; `.grok` comes
    # from `~/.grok/config.toml` in Grok's own docs). UNVERIFIED as the folders where either keeps its sign in token. Whole folder
    # rule (no single credential file is known, so neither is in LOGIN_FILES). The cost: `.cursor/mcp.json` and `.grok/config.toml`
    # leave the snapshot and come from the Volume.
    # G-0406: the owner's login folder on the Volume (names only, 2026-12-21) holds Cursor's credential in `.config/cursor/auth.json`
    # and its settings in `.cursor`. A slice that copied only `.cursor` timed out on its first turn, so both are login paths.
    "cursor": (".cursor", ".config/cursor"),
    "grok": (".grok",),
    # G-0403: Hermes keeps its OAuth refresh token in `~/.hermes/auth.json` (the vendor's docs, read 2026-12-21; UNVERIFIED on
    # Modal). Whole folder rule, like Cursor and Grok.
    "hermes": (".hermes",),
    # G-0548: the AWS CLI v2 keeps what `aws configure` wrote in `~/.aws/credentials` and `~/.aws/config` (AWS docs, read 2026-12-23). Names only.
    "bedrock": (".aws",),
}
# The one credential file of a CLI, where it is known: only these files are copied into a slice and written back, never the
# folder around them (sessions, logs and caches). Names only. Sources: codex from its docs (UNVERIFIED on the image), muse
# from the owner's own login output ("Credential saved to .../.config/muse/auth.json"). OpenCode keeps its login inside a
# database (`.local/share/opencode/opencode.db`, which also holds the session history and is never copied: the owner's
# listing of 2026-12-18 showed there is no auth.json), so its file is an EXPORT the owner makes once with
# `opencode auth export` and the slice loads with `opencode auth import` (deploy/container.py, `import_opencode`).
# Every path here lies under a path of LOGIN_PATHS, and LOGIN_EXCLUDES still keeps the whole folders out of a snapshot. A CLI
# not listed keeps the whole-folder rule of deploy/logins.py.
LOGIN_FILES = {
    "codex": (".codex/auth.json",),
    "muse": (".config/muse/auth.json",),
    "opencode": (".config/opencode/export.json",),
    # droid: the two files that its own `droid doctor` read as the stored credential, from the owner's listing of
    # `.factory` on 2026-12-18 (no system keychain in a container, so the key sits beside the file). Both are needed.
    "droid": (".factory/auth.v2.file", ".factory/auth.v2.key"),
    "bedrock": (".aws/credentials", ".aws/config"),  # G-0548
}
LOGIN_EXCLUDES = tuple(path for paths in LOGIN_PATHS.values() for path in paths)
# G-0364 (the owner, 2026-12-18: one session per helper and project, kept for the whole build): the SESSION history of a CLI is
# not a sign in, so it stays in the snapshot while its credentials stay out. Only a path that the repo itself names is listed:
# Claude Code keeps one `ID.jsonl` per session under `.claude/projects/*/` (`umwayi/helpersession.py`,
# `docs/helper-sessions.md`). The session store of every other CLI is NOT known from a source in this repo, so its whole folder
# stays out (unverified: Muse takes `--session-id` but where it keeps the history is not known here). Names only.
# G-0380 (Q-1082): the history folders that the owner's own Mac showed by name on 2026-12-20 (names only, no file opened, none of
# them holds a file named like a credential): droid `.factory/sessions`, copilot `.copilot/session-state`, kimi `.kimi-code/sessions`,
# grok `.grok/sessions`. NOT kept, and why: codex (no sessions folder was found, its state is a database next to `auth.json`), vibe (`.vibe/logs/session` holds `.install-keys.json`: a hard stop), agy and amp
# (the session store was not found by name), opencode (its history is in the database that also holds its login, owner rule).
# Whether a resume then works on a container is unverified.
# G-0383 (Q-1112, the seventh Modal run): agy said "conversation not found" on a resume because its conversations are not kept. On the
# owner's Mac its own folder `.gemini/antigravity-cli/conversations` holds one sqlite file per conversation (names only, no file opened);
# the sign in files of agy sit one level up in `.gemini` (`oauth_creds.json`, `google_accounts.json`), not in this folder. Whether a
# resume then works on Modal is unproven until a run.
# G-0383 (Q-1111): `codex exec resume` says "no rollout found" although the state database is kept. Its own help says `--ephemeral` runs
# "without persisting session files to disk", so a normal run does persist them, and `rollout` is its word for such a file. On a
# container they sit under `.codex/sessions` (the folder is absent on the owner's Mac, which shows only the database). The folder is
# kept as a whole path; `auth.json` sits beside it, not in it. UNPROVEN: the next run prints the folder names after a failed resume.
# G-0409 (the owner's Modal run 9, 2026-12-21): vibe created a session in one slice and could not resume it in the next, because
# `.vibe` is a sign in path and a NEW session file made in a slice never reached the Volume. The owner's listing of
# `.vibe/logs/session` (names only) shows `continue-pointers`, `plugins` and `unified`; the session folders of vibe are in `unified`.
# Only that sub folder is kept, never `.vibe/logs/session` whole: G-0380 found `.install-keys.json` directly in it (a hard stop), so the
# whole folder stays a sign in path. A file under `.vibe` with a credential like name is also left out of the snapshot (`_session_filter`).
# Whether `unified` holds everything `vibe --resume ID` needs is unproven until a run.
# G-0442 (owner order 2026-12-22, from the owner's Mac, folder names only, no file opened): Muse keeps one folder per session under
# `.local/share/muse/sessions/YYYY/MM/DD/ID` (its login sits in `.config/muse/auth.json`, a different tree); Cursor keeps one folder per
# chat under `.cursor/chats/HASH/ID` with `meta.json` and `store.db`. No file name in either holds auth, token, credential, key or
# secret. Not kept: Muse `session-index.db` (an index, whether a resume needs it is unproven) and Cursor `.cursor/projects/*/agent-transcripts`
# (a log). Whether a resume then works on Modal is unproven until a run.
SESSION_PATHS = (".claude/projects", ".factory/sessions", ".copilot/session-state", ".kimi-code/sessions", ".grok/sessions",
                 ".gemini/antigravity-cli/conversations", ".codex/sessions", ".vibe/logs/session/unified", ".hermes/sessions",
                 ".local/share/muse/sessions", ".cursor/chats")
_VIBE_CRED_NAME = re.compile(r"(?i)auth|cred|token|secret|key|oauth|password")
# G-0382 (the owner, 2026-12-20): codex keeps its thread state in a sqlite database inside `.codex`, beside its sign in file, and a
# resume on Modal failed with "no rollout found" because nothing of it was kept. These three FILES (by name, the database and its
# write ahead log and shared memory file) are kept; the folder around them stays a sign in path, so `auth.json`, its locks,
# `config.toml` and `installation_id` stay out. A name with auth, token, credential or key never belongs here. Whether a resume
# then works on Modal is unproven until a run.
# G-0410: Hermes keeps its session database in `state.db` (with the write ahead log and the shared memory file) beside its sign in
# files, and a new file is never collected by the login write back, so a Hermes session could never resume in the next slice. The
# three files are kept like Codex's; `auth.json`, `config.yaml` and `shared/` stay sign in files and are never in a snapshot.
STATE_FILES = (".codex/state_5.sqlite", ".codex/state_5.sqlite-wal", ".codex/state_5.sqlite-shm",
               ".hermes/state.db", ".hermes/state.db-wal", ".hermes/state.db-shm")
STATE_PARENTS = tuple(sorted({path.rsplit("/", 1)[0] for path in STATE_FILES}))
SESSION_MAX_FILE = 50 * 1024 * 1024  # a session file over this is left out, so one runaway transcript cannot fill the Volume
LEASE = "LEASE"
SHELL_MARK = "LEASE.shell"  # G-0717z (E44-01): written by the owner's shell after it took the lease, so a slice that finds the lease held can say who holds it; a new holder takes it away
SESSION_PROBE_ONLY = "SESSION_PROBE_ONLY"  # next to the snapshots: the next slice runs the session probe and ends (G-0370)
FINISH = "FINISH"  # G-0723a: the owner's finish flag, copied into the home like STOP (no new work, the pipeline runs to its end)
STOP = "STOP"  # next to the snapshots: the owner's stop flag for the project, copied into its home before a slice
_NAME = re.compile(r"snap-([0-9]{8})\.tar")
CHUNK = 1 << 20


def _sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


class _HashingWriter:
    """N35 (Q-1937): a file wrapper that hashes every byte on its way out, so a tar is not read back from the Volume to get its checksum.
    A tar writer only ever appends, so the running hash equals the hash of the finished file; `write` and `tell` are all the writer calls."""

    def __init__(self, f, clock=time.monotonic):
        self.f, self.clock, self.hash_s = f, clock, 0.0
        self.h = hashlib.sha256()

    def write(self, data):
        began = self.clock()
        self.h.update(data)
        self.hash_s += self.clock() - began
        return self.f.write(data)

    def tell(self):
        return self.f.tell()

    def flush(self):
        self.f.flush()

    def hexdigest(self) -> str:
        return self.h.hexdigest()


TOP_SHOWN = 10  # N35: the biggest top level folders named in the one line of a save
LINE_SAVED = "Snapshot %d saved: %d MB, %d files, tar %d s, hash %d s; biggest folders: %s."
LINE_LEFT_OUT = " %d session folder(s) are kept by the session store, not in this tar."  # N50 (Q-1938)


def _top_of(name: str) -> str:
    parts = [x for x in str(name).split("/") if x not in ("", ".")]
    return parts[0] if len(parts) > 1 else (parts[0] if parts else ".")


def _count_sizes(t, sizes: dict) -> None:
    """Wrap `t.addfile` so the bytes and the count of each top level folder are kept as the tar is written (no second walk of the home)."""
    real = t.addfile

    def counted(info, fileobj=None):
        if info.isreg():
            top = _top_of(info.name)
            row = sizes.setdefault(top, [0, 0])
            row[0] += info.size
            row[1] += 1
        return real(info, fileobj)
    t.addfile = counted


def saved_line(n: int, sizes: dict, total_bytes: int, tar_s: float, hash_s: float, left_out: int = 0) -> str:
    """The fixed line of one save: MB, file count, tar seconds, hash seconds and the TOP_SHOWN biggest top level folders (name and MB)."""
    big = sorted(sizes.items(), key=lambda kv: (-kv[1][0], kv[0]))[:TOP_SHOWN]
    names = ", ".join("%s %d MB" % (k, round(v[0] / 1048576)) for k, v in big) or "none"
    line = LINE_SAVED % (n, round(total_bytes / 1048576), sum(v[1] for v in sizes.values()), round(tar_s), round(hash_s), names)
    return line + (LINE_LEFT_OUT % left_out if left_out else "")


def is_login_path(name: str) -> bool:
    """True when a path inside a home (as a tar names it: `./.codex/x`, `.codex/x` or `.codex`) is one of the sign in
    paths or lies under one."""
    rel = _rel(name)
    if is_session_path(rel):
        return False
    return any(rel == path or rel.startswith(path + "/") for path in LOGIN_EXCLUDES)


def _rel(name: str) -> str:
    rel = str(name)
    while rel.startswith("./"):
        rel = rel[2:]
    return rel.strip("/")


def is_session_path(name: str) -> bool:
    """True when a path inside a home is a kept session path (`SESSION_PATHS`) or lies under one."""
    rel = _rel(name)
    return rel in STATE_FILES or any(rel == path or rel.startswith(path + "/") for path in SESSION_PATHS)


def session_parents() -> tuple:
    """The folders above the session paths (`.claude`): a snapshot keeps the folder entry itself, never what else is in it."""
    out = []
    for path in SESSION_PATHS:
        parts = path.split("/")
        for i in range(1, len(parts)):
            parent = "/".join(parts[:i])
            if parent not in out:
                out.append(parent)
    for path in STATE_FILES:
        parent = path.rsplit("/", 1)[0]
        if parent not in out:
            out.append(parent)
    return tuple(out)


STORE_ONLY = ("root/.umwayi/opencode",)  # G-0450: the per agent OpenCode databases live in the session store (`deploy/sessionstore.py`), never in a snapshot


def is_store_only(name: str) -> bool:
    """True for a path that only the session store keeps (a database of 15 MB or more per agent, never a login)."""
    rel = _rel(name)
    return any(rel == path or rel.startswith(path + "/") for path in STORE_ONLY)


def _without_logins(info: tarfile.TarInfo):
    return None if is_login_path(info.name) or is_store_only(info.name) else info


def _session_filter(info: tarfile.TarInfo):
    """Plain folders and files only, each at most SESSION_MAX_FILE: a link, a device or a huge file is left out."""
    if _rel(info.name).startswith(".vibe/") and _VIBE_CRED_NAME.search(info.name.rsplit("/", 1)[-1]):
        return None  # G-0409: a file of the vibe session folder named like a credential never enters a snapshot
    if info.isdir():
        return info
    if info.isreg() and info.size <= SESSION_MAX_FILE:
        return info
    return None


def _add_sessions(t, home, skip=()) -> int:
    """Add the session paths that exist in `home` (the folder entry above them, not what else is in it). Returns how many
    paths were added. A path that is a link or not a folder is skipped. N50 (Q-1938): a path named in `skip` is held whole by the
    session store (`sessionstore.covered_paths`), so the tar leaves it out; the state files stay."""
    added = 0
    for path in SESSION_PATHS:
        if path in skip:
            continue
        folder = Path(home) / path
        try:
            if folder.is_symlink() or not folder.is_dir():
                continue
            if any((Path(home) / parent).is_symlink() for parent in session_parents()):
                continue
            for parent in session_parents():
                if path == parent or path.startswith(parent + "/"):
                    t.add(Path(home) / parent, arcname="./" + parent, recursive=False)
            t.add(folder, arcname="./" + path, recursive=True, filter=_session_filter)
            added += 1
        except OSError:
            continue
    return added + _add_state_files(t, home)


def _add_state_files(t, home) -> int:
    """Add the `STATE_FILES` that exist in `home` as plain files (the folder entry above them, not what else is in it). A link,
    a file over SESSION_MAX_FILE or a parent that is a link is skipped. Returns how many files were added."""
    added = 0
    for path in STATE_FILES:
        full = Path(home) / path
        parent = path.rsplit("/", 1)[0]
        try:
            if full.is_symlink() or not full.is_file() or (Path(home) / parent).is_symlink():
                continue
            if full.stat().st_size > SESSION_MAX_FILE:
                continue
            t.add(Path(home) / parent, arcname="./" + parent, recursive=False)
            t.add(full, arcname="./" + path, recursive=False)
            added += 1
        except OSError:
            continue
    return added


SESSION_CAP_LINE = "Session files over 50 MiB were left out of the snapshot: %d."


def sessions_over_cap(home) -> int:
    """G-0344 point 1: how many regular files under the session paths of `home` are over SESSION_MAX_FILE and so are left out of
    a snapshot. Reads sizes only, never a file. Links are not followed. 0 when there is none or the path is missing."""
    count = 0
    for path in SESSION_PATHS:
        folder = Path(home) / path
        try:
            if folder.is_symlink() or not folder.is_dir():
                continue
            for dirpath, dirs, files in os.walk(folder, followlinks=False):
                dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(dirpath, d))]
                for name in files:
                    full = os.path.join(dirpath, name)
                    try:
                        st = os.lstat(full)
                    except OSError:
                        continue
                    if stat.S_ISREG(st.st_mode) and st.st_size > SESSION_MAX_FILE:
                        count += 1
        except OSError:
            continue
    return count


def numbers(store) -> list:
    """The sequence numbers of the snapshots in `store`, oldest first."""
    try:
        return sorted(int(m.group(1)) for m in map(_NAME.fullmatch, os.listdir(store)) if m)
    except OSError:
        return []


def saved_at(store, n: int):
    """G-0724e: the wall clock time (seconds) the snapshot `n` was written, or None."""
    try:
        return os.stat(_paths(store, n)[0]).st_mtime
    except OSError:
        return None


def _paths(store, n: int) -> tuple:
    tar = Path(store) / f"snap-{n:08d}.tar"
    return tar, Path(str(tar) + ".sha256")


# G-0717z (Q-1745, e2e42: the half hour snapshot held LOGBOOK.md one entry longer than `.umwayi/logbook.sha256`, written 1.2 s apart): the logbook is
# a file and its hash record, written one after the other under `.umwayi/logbook.lock` (`umwayi/logbook.py`). A tar walk reads each file at its own time, so it can
# read the new entry and the old record. These names are left out of the walk and added afterwards while this process holds the same lock (flock on the same
# file, so a logbook writer waits and a snapshot waits for a writer). The names are repeated here because this module takes no import of `umwayi`;
# `tests/test_g0717z_judges_snapshot.py` pins them against `umwayi.logbook`.
LOGBOOK_FILE = "LOGBOOK.md"
LOGBOOK_STATE = ".umwayi"
LOGBOOK_STATE_FILES = ("logbook.pending", "logbook.sha256", "logbook.verified")
LOGBOOK_LOCK = "logbook.lock"
LOGBOOK_LOCK_WAIT_S = 30


def _logbook_root(name: str):
    """The folder (relative to the home, "" for the home itself) whose logbook file `name` is, else None. Names only."""
    rel = _rel(name)
    base = rel.rsplit("/", 1)[-1]
    head = rel[:-len(base)].rstrip("/") if "/" in rel else ""
    if base == LOGBOOK_FILE:
        return head
    if base in LOGBOOK_STATE_FILES and head.rsplit("/", 1)[-1] == LOGBOOK_STATE:
        return head[:-len(LOGBOOK_STATE)].rstrip("/")
    return None


def _take_logbook_lock(folder: Path, wait_s: float = LOGBOOK_LOCK_WAIT_S, sleep=time.sleep, clock=time.monotonic):
    """The open file holding the logbook lock of `folder`, or None when there is no lock file, no flock, or a writer held it for `wait_s`
    (the snapshot is then taken as before: a late snapshot of a busy logbook is better than none)."""
    if fcntl is None:
        return None
    path = folder / LOGBOOK_STATE / LOGBOOK_LOCK
    try:
        if path.is_symlink() or not path.is_file():
            return None
        fd = os.open(str(path), os.O_RDONLY | getattr(os, "O_CLOEXEC", 0))
    except OSError:
        return None
    end = clock() + wait_s
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except OSError:
            if clock() >= end:
                os.close(fd)
                return None
            sleep(0.05)


def _add_logbooks(t, home, roots, wait_s: float = LOGBOOK_LOCK_WAIT_S) -> int:
    """Add the logbook files of each folder in `roots`, all of one folder while its logbook lock is held. Returns the files added."""
    added = 0
    for root in sorted(roots):
        folder = Path(home) / root if root else Path(home)
        fd = _take_logbook_lock(folder, wait_s)
        try:
            for rel in [f"{LOGBOOK_STATE}/{n}" for n in LOGBOOK_STATE_FILES] + [LOGBOOK_FILE]:
                full = folder / rel
                try:
                    if full.is_symlink() or not full.is_file():
                        continue
                    t.add(full, arcname="./" + (root + "/" if root else "") + rel, recursive=False)
                    added += 1
                except OSError:
                    continue
        finally:
            if fd is not None:
                os.close(fd)  # lets go of the lock
    return added


def save(home, store, keep: int = KEEP, log=None, clock=time.monotonic, skip_sessions=()) -> int | None:
    """Write the next snapshot of `home` into `store` and drop all but the newest `keep`. The new number, or None when
    it could not be written (the earlier snapshots are untouched). N35 (Q-1937): the checksum is taken while the tar is written
    (no read back of the whole file from the Volume), and `log`, when given, gets ONE line: MB, files, tar and hash seconds, biggest folders.
    N50 (Q-1938): `skip_sessions` names the `SESSION_PATHS` folders the session store holds whole; the tar leaves them out and the line says how many."""
    home, store = Path(home), Path(store)
    if not home.is_dir():
        return None
    n = (numbers(store) or [0])[-1] + 1
    tar, sums = _paths(store, n)
    tmp = Path(str(tar) + ".tmp")
    sizes, began, writer = {}, clock(), None
    try:
        store.mkdir(parents=True, exist_ok=True)
        with open(tmp, "wb") as f:
            roots = set()
            writer = _HashingWriter(f, clock)

            def walk_filter(info):
                got = _without_logins(info)
                if got is not None and not info.isdir() and _logbook_root(info.name) is not None:
                    roots.add(_logbook_root(info.name))
                    return None  # added below under the logbook lock
                return got

            with tarfile.open(fileobj=writer, mode="w", format=tarfile.PAX_FORMAT) as t:
                _count_sizes(t, sizes)
                t.add(home, arcname=".", recursive=True, filter=walk_filter)
                _add_logbooks(t, home, roots)
                _add_sessions(t, home, tuple(skip_sessions))
            f.flush()
            os.fsync(f.fileno())
            total = f.tell()
        digest = writer.hexdigest()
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
    if log is not None:
        try:
            log(saved_line(n, sizes, total, clock() - began - writer.hash_s, writer.hash_s, len(skip_sessions)))
        except Exception:  # noqa: BLE001  a line about a save never fails it
            pass
    for old in numbers(store)[:-keep] if keep >= 1 else []:
        for path in _paths(store, old) + _delta_paths(store, old):
            try:
                path.unlink()
            except OSError:
                pass
    for older in [m for m in numbers(store) if m != n]:  # H04: a delta belongs to the snapshot it was taken after; a newer snapshot makes it stale
        for path in _delta_paths(store, older):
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
            if not _unpack(_paths(store, n)[0], home):
                continue
            if valid_delta(store, n):  # H04 (Q-1831): what the container saved in its grace period after SIGTERM goes on top of its base
                try:
                    _unpack(_delta_paths(store, n)[0], home)
                except (OSError, tarfile.TarError):  # Q-1849: a delta that cannot be read leaves the good base as it is, never an older snapshot over it
                    pass
            clear_git_locks(home)
            return n
        except (OSError, tarfile.TarError):
            continue
    return None


def _unpack(tar_path, home) -> bool:
    """Unpack the members of `tar_path` that may be restored into `home`. False (nothing unpacked) when a member would leave the folder."""
    with tarfile.open(tar_path, mode="r") as t:
        members = t.getmembers()
        if not all(_inside(m) for m in members):
            return False
        # a snapshot written before the sign ins moved off it may hold one: it is not unpacked
        # (G-0364: the plain folder entry above a session path, `.claude`, is kept; what else is in it is not)
        # G-0382: the `.codex` entry is kept only with a state file inside it (an empty one is a sign in folder)
        state_dirs = {_rel(m.name).rsplit("/", 1)[0] for m in members if _rel(m.name) in STATE_FILES}
        members = [m for m in members if not is_store_only(m.name)]
        members = [m for m in members if (not is_login_path(m.name) or (m.isdir() and _rel(m.name) in session_parents()
                                          and (_rel(m.name) in state_dirs or _rel(m.name) not in STATE_PARENTS)))
                   and not (m.islnk() and is_login_path(m.linkname))]
        # G-0310 point 6: no symbolic link is unpacked. A link in a snapshot could point out of the home, and a
        # later member could then be written through it. Hard links are refused by `_inside` when they leave the
        # home. The cost: a link a project made (a `node_modules/.bin` entry, say) is not restored.
        members = [m for m in members if not m.issym()]
        kw = {"filter": "tar"} if hasattr(tarfile, "tar_filter") else {}  # newer Pythons check once more
        t.extractall(home, members=members, numeric_owner=True, **kw)  # noqa: S202  every member was checked above
    return True


# H04 (Q-1831, E49-25): Modal gives a preempted container 30 s (the exit handler "is given a grace period of 30 seconds", modal.com/docs/guide/lifecycle-functions),
# and the full save took 96 s. A delta holds only the files that changed after the base snapshot was written, in the time that is left. It sits beside its base as
# `snap-NNNNNNNN.delta.tar` (+ `.sha256`); `restore` unpacks the base, then the delta of the same number when its checksum matches.
DELTA_BUDGET_S = 15.0  # of the 30 s: the rest is for the Volume commit, the lease and the sign in copies that the end steps remove
DELTA_WALK_BACK_S = 300  # a full save walks for minutes: a file changed in that walk may be missing from the base, so the delta starts this long before the base's time


def _delta_paths(store, n: int) -> tuple:
    tar = Path(store) / f"snap-{n:08d}.delta.tar"
    return tar, Path(str(tar) + ".sha256")


def valid_delta(store, n: int) -> bool:
    tar, sums = _delta_paths(store, n)
    try:
        return sums.read_text(encoding="ascii").strip() == _sha256(tar)
    except (OSError, UnicodeDecodeError):
        return False


def save_delta(home, store, budget_s: float = DELTA_BUDGET_S, clock=time.monotonic) -> int | None:
    """Write `snap-N.delta.tar` for the newest good snapshot N: the plain files of `home` changed since N was written (less DELTA_WALK_BACK_S), with the logins and
    store only paths left out as in `save`, and stop adding files when `budget_s` seconds have passed. A file deleted since N stays in the restored home. Returns N, or
    None when there is no good base or nothing could be written (a delta that does not exist changes nothing)."""
    home, store = Path(home), Path(store)
    base = next((n for n in reversed(numbers(store)) if valid(store, n)), None)
    if base is None or not home.is_dir():
        return None
    since = (saved_at(store, base) or 0) - DELTA_WALK_BACK_S
    end = clock() + budget_s
    tar, sums = _delta_paths(store, base)
    tmp = Path(str(tar) + ".tmp")
    try:
        with open(tmp, "wb") as f:
            roots = set()
            writer = _HashingWriter(f)
            with tarfile.open(fileobj=writer, mode="w", format=tarfile.PAX_FORMAT) as t:
                for folder, dirs, names in os.walk(str(home)):
                    dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(folder, d))]
                    for name in names:
                        if clock() >= end:
                            break
                        full = os.path.join(folder, name)
                        try:
                            st = os.lstat(full)
                            if not stat.S_ISREG(st.st_mode) or st.st_mtime < since:
                                continue
                            info = t.gettarinfo(full, arcname="./" + os.path.relpath(full, str(home)))
                            if _without_logins(info) is None or info.size > SESSION_MAX_FILE:
                                continue
                            if _logbook_root(info.name) is not None:
                                roots.add(_logbook_root(info.name))
                                continue
                            with open(full, "rb") as src:
                                t.addfile(info, src)
                        except OSError:
                            continue
                    if clock() >= end:
                        break
                _add_logbooks(t, home, roots, wait_s=2.0)
            f.flush()
            os.fsync(f.fileno())
        digest = writer.hexdigest()
        with open(str(sums) + ".tmp", "w", encoding="ascii") as f:
            f.write(digest + "\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(str(sums) + ".tmp", sums)
        os.replace(tmp, tar)
    except (OSError, tarfile.TarError):
        for leftover in (tmp, Path(str(sums) + ".tmp")):
            try:
                leftover.unlink()
            except OSError:
                pass
        return None
    return base


def clear_git_locks(home) -> int:
    """Remove the `*.lock` files inside the `.git` folders under `home`: what a git that was cut in the middle leaves
    (index.lock, HEAD.lock, a ref's lock), which would refuse every later git command. Only for a home that was just
    unpacked in a new container, where no git is running. umwayi's own lock files (`.umwayi/*.lock`) are not touched:
    those are held with flock and are never stale. Returns how many were removed."""
    removed = 0
    for folder, dirs, files in os.walk(str(home)):
        parts = Path(folder).parts
        if ".git" not in parts:
            continue
        for name in files:
            if name.endswith(".lock"):
                try:
                    os.unlink(os.path.join(folder, name))
                    removed += 1
                except OSError:
                    pass
    return removed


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
        try:
            (store / SHELL_MARK).unlink()  # a new holder: the mark of the one before it is gone
        except OSError:
            pass
        return True
    except OSError:
        return False


CUT = "CUT"  # H04 (Q-1832): written when a container got SIGTERM (a Modal preemption); the next container reads it once and removes it


def mark_cut(store) -> bool:
    """H04: this container was told to stop while its slice ran. False when the mark could not be written."""
    try:
        Path(store).mkdir(parents=True, exist_ok=True)
        (Path(store) / CUT).write_text("cut\n", encoding="ascii")
        return True
    except OSError:
        return False


def was_cut(store, now: int) -> bool:
    """H04: True when the container before this one did not end its slice: the CUT mark is there, or a lease file is there that has run out (a container killed
    with no time to give it back). Read it BEFORE `take_lease`. Never raises."""
    try:
        if (Path(store) / CUT).is_file():
            return True
        end = lease_end(store)
        return end is not None and end <= now
    except Exception:  # noqa: BLE001
        return False


def clear_cut(store) -> None:
    try:
        (Path(store) / CUT).unlink()
    except OSError:
        pass


def mark_shell(store) -> bool:
    """G-0717z (E44-01): the lease just taken belongs to the owner's shell (`container.open_shell`). False when the mark could not be written."""
    try:
        (Path(store) / SHELL_MARK).write_text("shell\n", encoding="ascii")
        return True
    except OSError:
        return False


def shell_holds(store) -> bool:
    """G-0717z: True when the mark of an owner's shell is there. Never raises."""
    try:
        return (Path(store) / SHELL_MARK).is_file()
    except Exception:  # noqa: BLE001
        return False


def lease_end(store):
    """The end of the lease, in seconds since 1970, or None when there is no lease file or it holds no whole number. Only that
    number is read; nothing else of the file is ever shown."""
    try:
        return int((Path(store) / LEASE).read_text(encoding="ascii").strip())
    except Exception:  # noqa: BLE001  never raises: a store that cannot be read (a Mock in a test, no folder) has no lease end
        return None


def release(store) -> None:
    for name in (LEASE, SHELL_MARK):
        try:
            (Path(store) / name).unlink()
        except OSError:
            pass


def stop_asked(store) -> bool:
    return (Path(store) / STOP).exists()


def finish_asked(store) -> bool:
    return (Path(store) / FINISH).exists()


def session_probe_only_asked(store) -> bool:
    """True when `session-probe-now` put the SESSION_PROBE_ONLY flag next to the snapshots (G-0370)."""
    return store is not None and (Path(store) / SESSION_PROBE_ONLY).exists()


def session_probe_again(store) -> bool:
    """G-0377: True when the only-this flag was put with `--again` (the flag file says `again`): the slice clears the day record."""
    try:
        return store is not None and "again" in (Path(store) / SESSION_PROBE_ONLY).read_text(encoding="ascii")
    except (OSError, ValueError):
        return False


def set_session_probe_only(store, on: bool, again: bool = False) -> bool:
    """Put the flag, or take it away. False when the folder cannot be written. `again`: the owner also wants the day record cleared."""
    path = Path(store) / SESSION_PROBE_ONLY
    try:
        if on:
            Path(store).mkdir(parents=True, exist_ok=True)
            path.write_text("session probe only again\n" if again else "session probe only\n", encoding="ascii")
        elif path.exists():
            path.unlink()
        return True
    except OSError:
        return False


def switches_asked(store) -> set:
    """G-0375: the names of the spend switches the owner turned on (a flag file `SWITCH_<NAME>` next to the snapshots)."""
    from umwayi import switches
    if store is None:
        return set()
    return {n for n in switches.ALL_NAMES if (Path(store) / switches.flag_name(n)).exists()}  # G-0390: the shared sessions flag is read too


def limits_word(store) -> str:
    """G-0396: the word the owner kept for limits_paused (`on` or `off`), or "" when none (the default is on)."""
    from umwayi import switches
    if store is None:
        return ""
    try:
        return (Path(store) / switches.flag_name(switches.LIMITS_NAME)).read_text(encoding="ascii").strip()[:24]  # G-0399: `on YYYY-MM-DD` or `off`
    except (OSError, ValueError):
        return ""


def needs_you_word(store) -> str:
    """G-0439: the word the owner kept for needs_you_panel (`on` or `off`), or "" when none (the default is on)."""
    from umwayi import switches
    if store is None:
        return ""
    try:
        return (Path(store) / switches.flag_name(switches.NEEDS_YOU_NAME)).read_text(encoding="ascii").strip()[:8]
    except (OSError, ValueError):
        return ""


def set_switch(store, name, on: bool, today=None) -> bool:
    """Put the switch flag, or take it away. False when the name is unknown or the folder cannot be written. `today` (a date) is
    written with `on` of limits_paused (G-0399): the pause ends LIMITS_DAYS days after it."""
    from umwayi import switches
    if name not in switches.ALL_NAMES:
        return False
    path = Path(store) / switches.flag_name(name)
    try:
        if name == switches.NEEDS_YOU_NAME:  # G-0439: on by default, so the owner's choice is kept as a word, on or off
            Path(store).mkdir(parents=True, exist_ok=True)
            path.write_text(("on" if on else "off") + "\n", encoding="ascii")
        elif name == switches.LIMITS_NAME:  # G-0396: on by default, so the owner's choice is kept as a word, on or off
            Path(store).mkdir(parents=True, exist_ok=True)
            word = ("on" + (" " + today.isoformat() if on and today is not None else "")) if on else "off"
            path.write_text(word + "\n", encoding="ascii")
        elif on:
            Path(store).mkdir(parents=True, exist_ok=True)
            path.write_text("on\n", encoding="ascii")
        elif path.exists():
            path.unlink()
        return True
    except OSError:
        return False
