"""The sign ins of the helper CLIs, kept on their own private Volume and never in a project's snapshot (G-0304 PR 4).

The Volume `umwayi-cli-logins` keeps one folder per user, named by the user's id (16 hex characters, the id of
`umwayi/accounts.py`), and inside it a mirror of the home: `/logins/<id>/.codex/...` is what `~/.codex/...` should hold.
The admin's subscriptions are the admin's alone: a slice copies only the folder of the user who owns its project, and a
project whose owner has no folder gets nothing, never the admin's. Each user signs each CLI in by hand, in a container
that has the Volume (docs/modal-deploy.md). A slice then does this:

    install     copy only the folders named in `snapshot.LOGIN_PATHS` from the Volume into the project user's home
                (folders mode 0700, files mode 0600, owned by that user), before the sign in check;
    collect     when the slice ends, read the files that a CLI refreshed (a file that already exists on the Volume
                and now differs), up to 8 MiB each and 256 files per folder;
    write_back  keep them on the Volume, one file at a time under a temporary name, then a rename;
    remove      delete every copy from the home, before the snapshot is written and again on any way out.

For the CLIs whose credential file is known (`snapshot.LOGIN_FILES`: codex, muse, and opencode's export file) only that one file is copied,
read back and written back, not the folder around it: those folders also hold sessions, logs and caches, which made a
whole folder look too big. For every other CLI the whole folder rule stays. A refusal carries one word of a closed set
(`symlink`, `too_big`, `too_many`, `kind`), and the report names it per CLI; it never shows a file name or content.

A symlink is never followed and never written. A path with `..`, an absolute path or a name outside the list is
refused. Nothing here prints, logs or returns what a file holds, and no file name is returned: a report says only which
CLI folders were present, absent or refused, and the fixed reason word of each refusal. This is cooperative: the helper runs as the project's user and can read its
own copy while the slice runs (docs/modal-deploy.md says so). Standard library only; no `modal` here.
"""
from __future__ import annotations

import os
import re
import shutil
import stat

from deploy import snapshot

USER_ID = re.compile(r"[0-9a-f]{16}")  # the id format of umwayi/accounts.py (_ID_RE); a test keeps the two equal
MAX_FILE = 8 << 20  # bytes in one file (owner, 2026-12-18: was 1 MiB; a CLI folder holds more than its login)
MAX_FILES = 256  # files in one login folder (was 64)
# G-0666c (e2e31: agy refused `symlink`, grok refused `too_many`, then both read "not signed in" and the owner was told to sign in): the folders of
# Antigravity (`.gemini`) and Grok (`.grok`) hold caches and conversations beside the login, so they get a higher file count, 1024 (a count over it
# is still refused, MAX_FILE and MAX_TOTAL still apply), and a link whose target is inside the same folder is skipped (not followed, not copied: its
# target is copied under its own name). A link that points out of the folder, or one that is the login path itself, is still refused `symlink`.
FILES_CAP = {".gemini": 1024, ".grok": 1024}
LINK_INSIDE_OK = (".gemini", ".grok")
MAX_TOTAL = 64 << 20  # bytes in all the files of one folder: the copy goes into a home and through one Modal call
REFUSED = "login_refused"  # the one fixed word of every refusal here
REASONS = ("symlink", "too_big", "too_many", "kind", "missing_file")  # why a CLI was refused: a closed set of fixed words


class LoginRefused(Exception):
    """A path, a symlink or a size that may not be copied. The message is a fixed word, never a name or a value.
    `reason` is one of REASONS."""

    def __init__(self, message=REFUSED, reason="kind"):
        super().__init__(message)
        self.reason = reason if reason in REASONS else "kind"


def owner_base(mount, owner) -> str | None:
    """The folder of one user on the Volume: `mount/<owner>`, or None when `owner` is not a user id of exactly 16 hex
    characters (so no `..`, no slash, no other name), when `mount` is not a folder, or when the user's folder is a
    symlink. A folder that does not exist yet is still returned: it holds nothing, so the user has no sign in."""
    if not (isinstance(owner, str) and USER_ID.fullmatch(owner) and isinstance(mount, (str, os.PathLike))):
        return None
    base = os.path.join(os.fspath(mount), owner)
    st = _lstat(base)
    if st is not None and not stat.S_ISDIR(st.st_mode):
        return None
    return base


def safe_rel(rel) -> bool:
    """True for a relative path that stays inside its folder: no `..`, not absolute, no empty part, no NUL, no backslash."""
    if not isinstance(rel, str) or not rel or rel.startswith("/") or "\x00" in rel or "\\" in rel:
        return False
    parts = rel.split("/")
    return all(part not in ("", ".", "..") for part in parts)


def _top_of(rel: str) -> str | None:
    """The login path (one of `snapshot.LOGIN_EXCLUDES`) that `rel` is or lies under, else None."""
    for path in snapshot.LOGIN_EXCLUDES:
        if rel == path or rel.startswith(path + "/"):
            return path
    return None


def _cli_of(top: str) -> str | None:
    for cli, paths in snapshot.LOGIN_PATHS.items():
        if top in paths:
            return cli
    return None


def allowed(rel: str) -> bool:
    """True when `rel` may be kept or written back: it lies under a login path and, for a CLI with a known credential
    file (`snapshot.LOGIN_FILES`), is exactly one of those files."""
    top = _top_of(rel)
    if top is None or snapshot.is_session_path(rel):  # G-0364: a session is kept in the snapshot, never on the sign in Volume
        return False
    cli = _cli_of(top)
    return rel in snapshot.LOGIN_FILES[cli] if cli in snapshot.LOGIN_FILES else True


def _lstat(path):
    try:
        return os.lstat(path)
    except OSError:
        return None


def _no_link_on_the_way(base: str, rel: str) -> bool:
    """True when no component of `base/rel` that exists is a symlink."""
    current = base
    for part in rel.split("/"):
        current = os.path.join(current, part)
        st = _lstat(current)
        if st is None:
            return True
        if stat.S_ISLNK(st.st_mode):
            return False
    return True


def present(mount) -> dict:
    """For each CLI, whether any of its login paths is in `mount` (a user's folder, or None for no folder). A symlink does
    not count. Names of CLIs only."""
    out = {}
    for cli, paths in snapshot.LOGIN_PATHS.items():
        paths = snapshot.LOGIN_FILES.get(cli, paths)
        out[cli] = mount is not None and any((st := _lstat(os.path.join(mount, path))) is not None and not stat.S_ISLNK(st.st_mode)
                       for path in paths)
    return out


def _file_of(base: str, rel: str) -> list:
    """`[rel]` when `base/rel` is a plain regular file of at most MAX_FILE bytes with no symlink on the way, `[]` when it
    is missing. Raises LoginRefused with a reason otherwise. Used for the known credential files."""
    if not _no_link_on_the_way(base, rel):
        raise LoginRefused(REFUSED, "symlink")
    st = _lstat(os.path.join(base, rel))
    if st is None:
        return []
    if not stat.S_ISREG(st.st_mode):
        raise LoginRefused(REFUSED, "kind")
    if st.st_size > MAX_FILE:
        raise LoginRefused(REFUSED, "too_big")
    return [rel]


def _files_of(base: str, path: str) -> list:
    """The relative paths of the regular files under `base/path` (the path itself when it is a file). Raises
    LoginRefused for a symlink anywhere, a file over MAX_FILE or files that add up to more than MAX_TOTAL, a kind that is
    not file or folder, or more than MAX_FILES, with the reason `symlink`, `too_big`, `kind` or `too_many`."""
    top = os.path.join(base, path)
    st = _lstat(top)
    if st is None:
        return []
    if stat.S_ISLNK(st.st_mode):
        raise LoginRefused(REFUSED, "symlink")
    if stat.S_ISREG(st.st_mode):
        if st.st_size > MAX_FILE:
            raise LoginRefused(REFUSED, "too_big")
        return [path]
    if not stat.S_ISDIR(st.st_mode):
        raise LoginRefused(REFUSED, "kind")
    found = []
    total = 0
    cap = FILES_CAP.get(path, MAX_FILES)
    for folder, dirs, files in os.walk(top, followlinks=False):
        # G-0364: a session path is not a sign in. It is not read, copied or counted here.
        dirs[:] = [d for d in dirs if not snapshot.is_session_path(os.path.relpath(os.path.join(folder, d), base))]
        files = [f for f in files if not snapshot.is_session_path(os.path.relpath(os.path.join(folder, f), base))]
        for name in list(dirs) + list(files):
            full = os.path.join(folder, name)
            info = _lstat(full)
            if info is not None and stat.S_ISLNK(info.st_mode) and path in LINK_INSIDE_OK and _link_stays_inside(top, full):
                continue
            if info is None or stat.S_ISLNK(info.st_mode):
                raise LoginRefused(REFUSED, "symlink")
            if stat.S_ISDIR(info.st_mode):
                continue
            if not stat.S_ISREG(info.st_mode):
                raise LoginRefused(REFUSED, "kind")
            total += info.st_size
            if info.st_size > MAX_FILE or total > MAX_TOTAL:
                raise LoginRefused(REFUSED, "too_big")
            rel = os.path.relpath(full, base).replace(os.sep, "/")
            if not safe_rel(rel):
                raise LoginRefused(REFUSED, "kind")
            found.append(rel)
            if len(found) > cap:
                raise LoginRefused(REFUSED, "too_many")
    return found


def _link_stays_inside(top: str, link: str) -> bool:
    """True when the symlink `link` points at something that exists inside the folder `top`. Only the path is resolved; the target is not read."""
    try:
        real_top = os.path.realpath(top)
        real = os.path.realpath(link)
    except OSError:
        return False
    return real != real_top and real.startswith(real_top + os.sep) and os.path.exists(real)


def _plan(base: str, cli: str, paths) -> list:
    """What to copy or collect for one CLI: the known credential files, or the files of its whole folders. A CLI whose
    allowlist names several files and has only some of them is refused with `missing_file`: copying one half of a login
    would read as not signed in with no reason (G-0321). None of them present is simply absent."""
    if cli in snapshot.LOGIN_FILES:
        wanted = snapshot.LOGIN_FILES[cli]
        found = [item for rel in wanted for item in _file_of(base, rel)]
        if found and len(found) < len(wanted):
            raise LoginRefused(REFUSED, "missing_file")
        return found
    return [rel for path in paths for rel in _files_of(base, path)]


def precheck(mount) -> dict:
    """G-0666c: `{cli: reason word}` for each CLI whose login files `install` would refuse (nothing is read or copied). The first login line
    of a slice uses it, so a file is not said to be `present` before the copy that refuses it."""
    found = {}
    if mount is None:
        return found
    for cli, paths in snapshot.LOGIN_PATHS.items():
        try:
            _plan(str(mount), cli, paths)
        except LoginRefused as e:
            found[cli] = e.reason
    return found


def _read(path: str) -> bytes:
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise LoginRefused(REFUSED, "kind")
        with os.fdopen(fd, "rb", closefd=False) as f:
            return f.read(MAX_FILE + 1)
    finally:
        os.close(fd)


def _own(path: str, owner, chown) -> None:
    if owner is not None:
        chown(path, owner[0], owner[1])


def _make_dirs(home: str, rel_dir: str, owner, chown) -> None:
    """Make `home/rel_dir` and any parent that is missing, each mode 0700 and owned by the project user."""
    current = home
    for part in [p for p in rel_dir.split("/") if p]:
        current = os.path.join(current, part)
        if not os.path.isdir(current):
            os.mkdir(current, 0o700)
            os.chmod(current, 0o700)
            _own(current, owner, chown)


def _put(home: str, rel: str, data: bytes, owner, chown) -> None:
    dest = os.path.join(home, rel)
    _make_dirs(home, os.path.dirname(rel), owner, chown)
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
    try:
        os.write(fd, data)
        os.fchmod(fd, 0o600)
    finally:
        os.close(fd)
    _own(dest, owner, chown)


def remove(home) -> int:
    """Delete every login path from `home`. A symlink is unlinked, never followed. Returns how many paths were removed."""
    removed = 0
    for path in snapshot.LOGIN_EXCLUDES:
        target = os.path.join(str(home), path)
        st = _lstat(target)
        if st is None:
            continue
        try:
            if stat.S_ISDIR(st.st_mode):
                if path in snapshot.session_parents():
                    _remove_but_sessions(target, path)  # G-0364: the session history of a helper stays in the home
                    try:
                        os.rmdir(target)  # an empty folder (no session was there) goes too, as before
                    except OSError:
                        pass
                else:
                    shutil.rmtree(target, ignore_errors=True)
            else:
                os.unlink(target)
            removed += 1
        except OSError:
            pass
    return removed


def _remove_but_sessions(target: str, rel: str) -> None:
    """Delete what is under `target` (the home's `rel`) except the folders that lead to a session path and the session paths
    themselves. A symlink is unlinked, never followed."""
    try:
        names = os.listdir(target)
    except OSError:
        return
    for name in names:
        child, child_rel = os.path.join(target, name), rel + "/" + name
        if snapshot.is_session_path(child_rel):
            continue
        st = _lstat(child)
        if st is None:
            continue
        if stat.S_ISDIR(st.st_mode) and child_rel in snapshot.session_parents():
            _remove_but_sessions(child, child_rel)
        elif stat.S_ISDIR(st.st_mode):
            shutil.rmtree(child, ignore_errors=True)
        else:
            os.unlink(child)


def install(mount, home, owner=None, chown=os.chown, off=()) -> dict:
    """Copy the login folders of one user's folder `mount` (see `owner_base`) into `home`. `owner` is (uid, gid) of the
    project user. A CLI whose
    folder holds a symlink, an oversize file or too many files is refused whole: none of its files are copied. Returns
    `{"present": [...], "absent": [...], "refused": [...], "off": [...]}` of CLI names. G-0553: a CLI named in `off` (the Bedrock
    route while the owner has not switched it on) is not read and not copied at all; the report names it under `off`."""
    home = str(home)
    remove(home)  # nothing from an earlier unpack stays, whatever put it there
    report = {"present": [], "absent": [], "refused": [], "reasons": {}, "off": [c for c in snapshot.LOGIN_PATHS if c in off]}
    if mount is None:  # no folder for this project's owner: nothing is copied, from anyone
        report["absent"] = [c for c in snapshot.LOGIN_PATHS if c not in off]
        return report
    mount = str(mount)
    for cli, paths in snapshot.LOGIN_PATHS.items():
        if cli in off:  # G-0553: the one line that keeps a switched off route's files out of the slice
            continue
        try:
            planned = [(rel, os.path.join(mount, rel)) for rel in _plan(mount, cli, paths)]
        except LoginRefused as e:
            report["refused"].append(cli)
            report["reasons"][cli] = e.reason
            continue
        if not planned:
            report["absent"].append(cli)
            continue
        try:
            payload = [(rel, _read(src)) for rel, src in planned]
            if any(len(data) > MAX_FILE for _, data in payload):
                raise LoginRefused(REFUSED, "too_big")
            for rel, data in payload:
                _put(home, rel, data, owner, chown)
        except (LoginRefused, OSError) as e:
            for path in paths:
                target = os.path.join(home, path)
                if os.path.isdir(target) and not os.path.islink(target):
                    if path in snapshot.session_parents():
                        _remove_but_sessions(target, path)  # G-0382: the kept codex state files stay
                    else:
                        shutil.rmtree(target, ignore_errors=True)
                elif _lstat(target) is not None:
                    try:
                        os.unlink(target)
                    except OSError:
                        pass
            report["refused"].append(cli)
            report["reasons"][cli] = getattr(e, "reason", "kind")
            continue
        report["present"].append(cli)
    return report


def collect(mount, home) -> dict:
    """The files a CLI refreshed during the slice: a regular file under a login path of `home` that also exists as a
    regular file on the Volume and whose bytes now differ. `{relative path: bytes}`. A new file is not collected: a new
    sign in is the user's step, done by hand. A symlink, an oversize file or a path that is not safe is skipped."""
    mount, home = str(mount), str(home)
    changed = {}
    for cli, paths in snapshot.LOGIN_PATHS.items():
        try:
            rels = _plan(home, cli, paths)
        except LoginRefused:
            continue
        for rel in rels:
            if not safe_rel(rel) or not allowed(rel):
                continue
            old = os.path.join(mount, rel)
            old_st = _lstat(old)
            if old_st is None or not stat.S_ISREG(old_st.st_mode) or not _no_link_on_the_way(mount, rel):
                continue
            try:
                new_data, old_data = _read(os.path.join(home, rel)), _read(old)
            except (OSError, LoginRefused):
                continue
            if len(new_data) <= MAX_FILE and new_data != old_data:
                changed[rel] = new_data
    return changed


def _refusal(mount, rel, data, per_top) -> str | None:
    """G-0409: the fixed word of why `write_back` would refuse one path, or None when it would write it. Reads nothing of a file."""
    top = _top_of(rel) if safe_rel(rel) and allowed(rel) else None
    if top is None:
        return "path"
    if not isinstance(data, (bytes, bytearray)):
        return "kind"
    if len(data) > MAX_FILE:
        return "too_big"
    if per_top.get(top, 0) >= FILES_CAP.get(top, MAX_FILES):
        return "too_many"
    if not _no_link_on_the_way(mount, rel):
        return "symlink"
    st = _lstat(os.path.join(str(mount), rel))
    if st is None or not stat.S_ISREG(st.st_mode):
        return "missing_file"
    return None


def refusals(mount, payload) -> list:
    """G-0409: `["cli (reason)", ...]`, one entry per CLI and reason, for the paths of `payload` that `write_back` would refuse
    (the rules are the same function). It names a CLI and a fixed word, never a file name or a value. A refusal that only shows
    when the write itself fails (a full Volume) is not seen here."""
    out, per_top = [], {}
    items = payload.items() if isinstance(payload, dict) else ()
    for rel, data in items:
        why = _refusal(mount, rel, data, per_top)
        if why is None:
            top = _top_of(rel)
            per_top[top] = per_top.get(top, 0) + 1
            continue
        top = _top_of(rel) if isinstance(rel, str) and safe_rel(rel) else None
        entry = f"{_cli_of(top) or 'unknown'} ({why})" if top else f"unknown ({why})"
        if entry not in out:
            out.append(entry)
    return sorted(out)


WRITE_REASONS = ("permission", "no_space", "exists", "missing_parent", "too_big", "too_many", "not_allowed", "os_error")
# G-0412: why `write_back` refused one path, a closed set of fixed words. `permission`: the Volume said no (mode, owner, read only);
# `no_space`: it is full or over quota; `exists`: a temporary file was in the way and could not be cleared; `missing_parent`: the
# file or its folder is not there; `too_big`, `too_many`: the caps; `not_allowed`: the path, kind or a symlink the rules forbid;
# `os_error`: any other failure of the system call. A word never carries a file name, an error text or a value.
_PRE_WORDS = {"path": "not_allowed", "kind": "not_allowed", "symlink": "not_allowed", "missing_file": "missing_parent",
              "too_big": "too_big", "too_many": "too_many"}


def _errno_word(e: OSError) -> str:
    """The fixed word of one failed system call."""
    import errno
    code = getattr(e, "errno", None)
    if code in (errno.EACCES, errno.EPERM, errno.EROFS):
        return "permission"
    if code in (errno.ENOSPC, getattr(errno, "EDQUOT", -1), errno.EFBIG):
        return "no_space"
    if code == errno.EEXIST:
        return "exists"
    if code in (errno.ENOENT, errno.ENOTDIR):
        return "missing_parent"
    return "os_error"


def _write_one(dest: str, data) -> str | None:
    """Write `data` over the regular file `dest`: under a temporary name in its folder, then a rename. None when it worked, else the
    fixed word of the first failure. A Volume that will not rename (or cannot make the temporary file) gets one more try: the bytes
    are written into `dest` itself, and the old bytes are put back when that write breaks off, so a refresh is never half kept."""
    tmp = os.path.join(os.path.dirname(dest), "." + os.path.basename(dest) + ".tmp")
    try:
        os.unlink(tmp)  # G-0410: a leftover temporary file of an earlier write that stopped would make the exclusive open below fail for ever
    except OSError:
        pass
    first = None
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            os.write(fd, bytes(data))
            try:
                os.fsync(fd)  # G-0412: a Volume that cannot sync is no reason to refuse the bytes; `commit` makes them durable
            except OSError:
                pass
        finally:
            os.close(fd)
        os.replace(tmp, dest)
        return None
    except OSError as e:
        first = _errno_word(e)
        try:
            os.unlink(tmp)
        except OSError:
            pass
    if first == "no_space":
        return first
    try:
        with open(dest, "rb") as f:
            old = f.read()
    except OSError:
        return first
    try:
        fd = os.open(dest, os.O_WRONLY | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0))
        try:
            os.write(fd, bytes(data))
        finally:
            os.close(fd)
        return None
    except OSError:
        try:
            with open(dest, "wb") as f:
                f.write(old)
        except OSError:
            pass
        return first


def write_back_reasons(mount, payload) -> tuple:
    """`(written, refused, reasons)`. `reasons` is a sorted list of `"cli (word)"`, one per CLI and word (WRITE_REASONS), for the
    paths that were refused or failed to write. Names no file and shows no value. A file is written only when its path is safe,
    lies under a login path, already exists on the Volume as a regular file, has no symlink on the way, is at most MAX_FILE
    bytes, and its folder gets at most MAX_FILES in one call."""
    mount = str(mount)
    written = refused = 0
    per_top = {}
    why = []
    items = payload.items() if isinstance(payload, dict) else ()

    def note(rel, word):
        top = _top_of(rel) if isinstance(rel, str) and safe_rel(rel) else None
        entry = f"{(_cli_of(top) if top else None) or 'unknown'} ({word})"
        if entry not in why:
            why.append(entry)

    for rel, data in items:
        pre = _refusal(mount, rel, data, per_top)
        word = _PRE_WORDS.get(pre, "not_allowed") if pre is not None else None
        if pre is None:
            try:
                word = _write_one(os.path.join(mount, rel), data)
            except Exception:  # noqa: BLE001  one file never stops the others
                word = "os_error"
        if word is not None:
            refused += 1
            note(rel, word)
            continue
        top = _top_of(rel)
        per_top[top] = per_top.get(top, 0) + 1
        written += 1
    return written, refused, sorted(why)


def write_back(mount, payload) -> tuple:
    """Keep refreshed files on the Volume: `(written, refused)`, counts only (the rules and the words are in `write_back_reasons`)."""
    written, refused, _ = write_back_reasons(mount, payload)
    return written, refused


def line(project_id, report) -> str:
    """One line for the slice's output: CLI names only."""
    reasons = report.get("reasons") or {}
    parts = [f"{cli} {state}" + (f" ({reasons[cli]})" if state == "refused" and reasons.get(cli) in REASONS else "")
             for state in ("present", "absent", "refused", "off") for cli in report.get(state, ())]
    return f"project {project_id}: login files on the private Volume (a file is not proof that a sign in works; the probe is): {', '.join(parts) or 'none'}."


def owner_for_project(projects, project_id) -> str | None:
    """The owner id of the project named `project_id`, from the projects list (`projects.json`), or None. `save_logins`
    uses it so the owner is never taken from the caller: the slice names its project and the function looks the owner up
    here (G-0310 point 2). None for an unknown project, a project with no owner and a project id that is not a string."""
    if not isinstance(project_id, str):
        return None
    for project in projects:
        if getattr(project, "id", None) == project_id:
            owner = getattr(project, "owner", None)
            return owner if isinstance(owner, str) and USER_ID.fullmatch(owner) else None
    return None


def bound_base(mount, projects, project_id, claimed_owner=None):
    """The owner's login folder for a save, bound to the calling project. `claimed_owner` (what a caller says) is never
    used to choose a folder: when it is given and differs from the project's real owner the save is refused (None)."""
    owner = owner_for_project(projects, project_id)
    if owner is None or (claimed_owner is not None and claimed_owner != owner):
        return None
    return owner_base(mount, owner)
