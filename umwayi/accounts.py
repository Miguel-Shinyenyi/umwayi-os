"""Users and user accounts, part 1: the accounts core (muse try 8).

Pure code: no network, and no clock except a passed `now`. The caller passes
`now` (a stamp string) to every function that writes, so tests use fixed stamps.

A user record is a dict with id, display_name, email, role and created. The id
is random 16 hex, validated everywhere it is used as a path part. An email
never goes in a path. The email is stored lowercase. The role is "admin" or
"user" and comes only from the admin list passed to create_user.

Layout under the root given to FileStore.open::

    <root>/accounts/<id>/user.json      one JSON file per user
    <root>/accounts/<id>/projects.json  the user's project list
    <root>/accounts/<id>/tools.json     the user's linked tools (part 7)
    <root>/accounts/<id>/reports.json   the user's issue reports (part 8)
    <root>/accounts/audit.jsonl         one JSON object per line

All writes use fsutil.atomic_write (or a locked append for the audit log) and
run under the store lock, which covers threads and processes.

Registration is open: create_user takes no session user. Every other function
takes the session user (the actor) and returns only that user's data, except
that an admin may read another user's data, and each such read appends an
audit entry the named user can read through audit_for. The stored record is
authoritative: the actor's role is read back from the store, never trusted
from the passed dict.

Every refusal carries one fixed line and no detail, so refusals leak nothing:
a bad id, an id that is not the session user's, a path trick, a corrupt file
(fail closed) or a file over 64 KiB all raise AccountsError(REFUSED). Only the
project limit has its own fixed line.
"""

from __future__ import annotations

import abc
import contextlib
import json
import os
import re
import secrets
import threading
from pathlib import Path

from umwayi import fsutil

__all__ = [
    "AccountsError",
    "Store",
    "FileStore",
    "MAX_PROJECTS",
    "AUDIT_READ_FILES",
    "RATE_LIMITED",
    "AUDIT_ROTATE_BYTES",
    "MAX_FILE_BYTES",
    "REFUSED",
    "TOO_MANY_PROJECTS",
    "new_id",
    "create_user",
    "get_user",
    "list_users",
    "add_project",
    "list_projects",
    "get_projects_of",
    "audit_for",
]

MAX_PROJECTS = 10
MAX_FILE_BYTES = 64 * 1024
RATE_LIMITED = "Too many attempts. Wait a little and try again."  # the one line of every rate refusal, answered 429 by the routes
AUDIT_ROTATE_BYTES = 48 * 1024  # a full audit log is moved aside, never refused (G-0306 point 4)
AUDIT_READ_FILES = 8  # rotated files a read looks back through, newest first
REFUSED = "The account request was refused."
TOO_MANY_PROJECTS = "A user has up to 10 projects for now."

_ID_RE = re.compile(r"[0-9a-f]{16}")
_AUDIT_FILE = re.compile(r"audit-([0-9]{6})\.jsonl")
_AUDIT_WHAT = ("get_user", "list_users", "get_projects", "get_project", "reports", "self_view")  # Q-0806: self_view
_NAME_LIMIT = 80


class AccountsError(Exception):
    """A refusal. The message is always one fixed line with no detail."""


def new_id() -> str:
    """A random account or project id: 16 lowercase hex chars."""
    return secrets.token_hex(8)


def _check_id(uid) -> str:
    """The id when it is a plain 16 hex id, else a refusal.

    This refuses every path trick (`..`, slash, absolute, email) because none
    of them match the shape, so an id interpolated into a path stays in place.
    """
    if not isinstance(uid, str) or _ID_RE.fullmatch(uid) is None:
        raise AccountsError(REFUSED)
    return uid


def _valid_id(uid) -> bool:
    return isinstance(uid, str) and _ID_RE.fullmatch(uid) is not None


def _clean_email(email) -> str:
    if not isinstance(email, str):
        raise AccountsError(REFUSED)
    cleaned = email.strip().lower()
    if len(cleaned) > 254 or len(cleaned) == 0:
        raise AccountsError(REFUSED)
    if any(ch.isspace() for ch in cleaned):
        raise AccountsError(REFUSED)
    local, sep, domain = cleaned.partition("@")
    if not sep or not local or not domain or "@" in domain or "." not in domain:
        raise AccountsError(REFUSED)
    return cleaned


def _clean_name(value) -> str:
    if not isinstance(value, str):
        raise AccountsError(REFUSED)
    cleaned = " ".join(value.split())
    if not cleaned or len(cleaned) > _NAME_LIMIT:
        raise AccountsError(REFUSED)
    return cleaned


def _is_user(obj, uid) -> bool:
    return (
        isinstance(obj, dict)
        and obj.get("id") == uid
        and isinstance(obj.get("display_name"), str)
        and isinstance(obj.get("email"), str)
        and obj.get("role") in ("admin", "user")
        and "created" in obj
    )


def _is_projects(obj) -> bool:
    if not isinstance(obj, list):
        return False
    seen = set()
    for entry in obj:
        if not isinstance(entry, dict):
            return False
        pid = entry.get("id")
        if not _valid_id(pid) or pid in seen:
            return False
        seen.add(pid)
        if not isinstance(entry.get("name"), str) or "created" not in entry:
            return False
    return True


def _is_audit(obj) -> bool:
    return (
        isinstance(obj, dict)
        and _valid_id(obj.get("who"))
        and obj.get("what") in _AUDIT_WHAT
        and _valid_id(obj.get("user"))
        and "when" in obj
    )


class Store(abc.ABC):
    """Persistence behind the accounts core. FileStore is the file backend."""

    @classmethod
    @abc.abstractmethod
    def open(cls, root) -> "Store":
        """Bind a store to root, creating what it needs."""

    @abc.abstractmethod
    def get(self, uid):
        """The user record for uid, or None when no such file exists."""

    @abc.abstractmethod
    def put(self, user) -> None:
        """Write the user record (validated, atomic)."""

    @abc.abstractmethod
    def list(self) -> list:
        """Every user record, sorted by id."""

    @abc.abstractmethod
    def get_projects(self, uid) -> list:
        """The project list for uid, or [] when no such file exists."""

    @abc.abstractmethod
    def put_projects(self, uid, projects) -> None:
        """Write the project list for uid (validated, atomic)."""

    @abc.abstractmethod
    def append_audit(self, entry) -> None:
        """Append one audit entry."""

    @abc.abstractmethod
    def read_audit(self) -> list:
        """Every audit entry, oldest first."""

    @abc.abstractmethod
    def locked(self):
        """A context manager holding the store lock (threads and processes).

        Reads and writes through one locked block are atomic. The get, put,
        list and project calls below take no lock themselves, so a locked
        block around them never nests.
        """

    def project_dir(self, uid, pid):
        """The folder for one project (part 3). Only FileStore serves files.

        Other backends override this when they serve projects. The default
        raises, so a backend without projects fails loudly instead of
        silently writing nowhere.
        """
        raise NotImplementedError("this store serves no project files")

    def counter_path(self, name):
        """The file for one store wide counter, such as the sign in attempt record (G-0306 point 6).

        Only FileStore serves files; the default raises."""
        raise NotImplementedError("this store serves no counter files")

    def reports_path(self, uid):
        """The file for one user's issue reports (part 8).

        Only FileStore serves files. Other backends override this when they
        serve reports. The default raises, so a backend without reports
        fails loudly instead of silently writing nowhere.
        """
        raise NotImplementedError("this store serves no report files")

    def tools_path(self, uid):
        """The file for one user's linked tools (part 7).

        Only FileStore serves files. Other backends override this when they
        serve tools. The default raises, so a backend without tools fails
        loudly instead of silently writing nowhere.
        """
        raise NotImplementedError("this store serves no tool files")


_LOCKS: dict = {}
_LOCKS_GUARD = threading.Lock()


def _thread_lock(key: str) -> threading.Lock:
    with _LOCKS_GUARD:
        lock = _LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _LOCKS[key] = lock
        return lock


class FileStore(Store):
    """The file backend: one JSON file per user, projects per user, one audit log."""

    def __init__(self, root) -> None:
        self._root = Path(root).resolve()
        self._accounts = self._root / "accounts"

    @classmethod
    def open(cls, root) -> "FileStore":
        store = cls(root)
        store._accounts.mkdir(parents=True, exist_ok=True)
        return store

    @contextlib.contextmanager
    def locked(self):
        with _thread_lock(str(self._root)):
            with fsutil.file_lock(self._accounts / ".lock"):
                yield

    def counter_path(self, name):
        if not isinstance(name, str) or re.fullmatch(r"[a-z][a-z0-9-]{0,40}", name) is None:
            raise AccountsError(REFUSED)
        return self._accounts / ("%s.json" % name)

    def project_dir(self, uid, pid):
        """The folder `<root>/accounts/<uid>/projects/<pid>/` (part 3).

        Both ids pass the same check as user ids, so a path trick never
        reaches the path. The folder is returned, not created: readers must
        not create, and writers make parents themselves.
        """
        _check_id(uid)
        _check_id(pid)
        return self._accounts / uid / "projects" / pid

    def tools_path(self, uid):
        """The file `<root>/accounts/<uid>/tools.json` (part 7).

        The id passes the same check as user ids, so a path trick never
        reaches the path. The file is returned, not created: readers must
        not create, and writers make parents themselves.
        """
        _check_id(uid)
        return self._accounts / uid / "tools.json"

    def reports_path(self, uid):
        """The file `<root>/accounts/<uid>/reports.json` (part 8).

        The id passes the same check as user ids, so a path trick never
        reaches the path. The file is returned, not created: readers must
        not create, and writers make parents themselves.
        """
        _check_id(uid)
        return self._accounts / uid / "reports.json"

    def _read_json(self, path: Path):
        try:
            data = fsutil.read_regular(path, MAX_FILE_BYTES)
        except FileNotFoundError:
            return None
        except OSError:
            raise AccountsError(REFUSED)
        try:
            return json.loads(data.decode("utf-8"))
        except ValueError:
            raise AccountsError(REFUSED)

    def _write_json(self, path: Path, obj) -> None:
        try:
            data = (json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")
        except (TypeError, ValueError):
            raise AccountsError(REFUSED)
        if len(data) > MAX_FILE_BYTES:
            raise AccountsError(REFUSED)
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, data)

    def get(self, uid):
        _check_id(uid)
        found = self._read_json(self._accounts / uid / "user.json")
        if found is None:
            return None
        if not _is_user(found, uid):
            raise AccountsError(REFUSED)
        return found

    def put(self, user) -> None:
        if not isinstance(user, dict):
            raise AccountsError(REFUSED)
        uid = _check_id(user.get("id"))
        if not _is_user(user, uid):
            raise AccountsError(REFUSED)
        self._write_json(self._accounts / uid / "user.json", user)

    def list(self) -> list:
        try:
            names = sorted(p.name for p in self._accounts.iterdir() if p.is_dir())
        except FileNotFoundError:
            return []
        except OSError:
            raise AccountsError(REFUSED)
        out = []
        for name in names:
            if not _valid_id(name):
                continue
            found = self._read_json(self._accounts / name / "user.json")
            if found is None or not _is_user(found, name):
                raise AccountsError(REFUSED)
            out.append(found)
        return out

    def get_projects(self, uid) -> list:
        _check_id(uid)
        found = self._read_json(self._accounts / uid / "projects.json")
        if found is None:
            return []
        if not _is_projects(found):
            raise AccountsError(REFUSED)
        return found

    def put_projects(self, uid, projects) -> None:
        _check_id(uid)
        if not _is_projects(projects):
            raise AccountsError(REFUSED)
        self._write_json(self._accounts / uid / "projects.json", projects)

    def _audit_rotations(self) -> int:
        """How often the audit log was rotated: the larger of the stored count and the highest rotated file on disk.
        The files are the truth (G-0307 point 1): a missing, unreadable or low count never makes a later rotation land
        on a file that already holds history."""
        stored = 0
        try:
            obj = json.loads(fsutil.read_regular(self._accounts / "audit-count.json", 1024).decode("utf-8"))
            n = obj.get("rotations") if isinstance(obj, dict) else None
            if isinstance(n, int) and not isinstance(n, bool) and n >= 0:
                stored = n
        except (OSError, ValueError):
            stored = 0
        on_disk = 0
        try:
            for entry in os.listdir(str(self._accounts)):
                m = _AUDIT_FILE.fullmatch(entry)
                if m:
                    on_disk = max(on_disk, int(m.group(1)))
        except OSError:
            pass
        return max(stored, on_disk)

    def _rotate_audit(self) -> None:
        """Move the full audit log to audit-NNNNNN.jsonl and count the rotation. Callers hold the lock. A rotated file
        is never overwritten: the number goes up until the name is free."""
        current = self._accounts / "audit.jsonl"
        n = self._audit_rotations() + 1
        while (self._accounts / ("audit-%06d.jsonl" % n)).exists():
            n += 1
        os.replace(str(current), str(self._accounts / ("audit-%06d.jsonl" % n)))
        fsutil.atomic_write(self._accounts / "audit-count.json", (json.dumps({"rotations": n}) + "\n").encode("utf-8"))

    def append_audit(self, entry) -> None:
        if not _is_audit(entry):
            raise AccountsError(REFUSED)
        self._accounts.mkdir(parents=True, exist_ok=True)
        path = self._accounts / "audit.jsonl"
        try:
            if path.stat().st_size >= AUDIT_ROTATE_BYTES:
                self._rotate_audit()
        except FileNotFoundError:
            pass
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    def _read_audit_file(self, path) -> list:
        """The entries of one audit file. A file larger than the cap (one written before rotation existed) is read
        from its tail, so a read is never refused for size; a bad line still refuses."""
        try:
            size = path.stat().st_size
            with open(path, "rb") as handle:
                if size > MAX_FILE_BYTES:
                    handle.seek(size - MAX_FILE_BYTES)
                    handle.readline()  # drop the cut first line
                data = handle.read()
        except FileNotFoundError:
            return []
        except OSError:
            raise AccountsError(REFUSED)
        try:
            text = data.decode("utf-8")
        except ValueError:
            raise AccountsError(REFUSED)
        entries = []
        for line in text.split("\n"):
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except ValueError:
                raise AccountsError(REFUSED)
            if not _is_audit(obj):
                raise AccountsError(REFUSED)
            entries.append(obj)
        return entries

    def read_audit(self) -> list:
        """The newest AUDIT_READ_FILES rotated files, then the current one, oldest entry first."""
        last = self._audit_rotations()
        entries = []
        for n in range(max(1, last - AUDIT_READ_FILES + 1), last + 1):
            entries += self._read_audit_file(self._accounts / ("audit-%06d.jsonl" % n))
        return entries + self._read_audit_file(self._accounts / "audit.jsonl")


def _actor_record(store: Store, actor) -> dict:
    """The stored record for the session user. The store wins over the dict."""
    if not isinstance(actor, dict):
        raise AccountsError(REFUSED)
    record = store.get(actor.get("id"))
    if record is None:
        raise AccountsError(REFUSED)
    return record


def _fresh_id(store: Store, taken) -> str:
    for _ in range(3):
        uid = new_id()
        if uid not in taken and store.get(uid) is None:
            return uid
    raise AccountsError(REFUSED)


def create_user(store: Store, email, display_name, admin_emails, now) -> dict:
    """Open an account. Admin is only for an email in admin_emails (lowercase)."""
    cleaned_email = _clean_email(email)
    cleaned_name = _clean_name(display_name)
    if (
        not isinstance(admin_emails, (list, tuple))
        or any(not isinstance(entry, str) or entry != entry.lower() for entry in admin_emails)
    ):
        raise AccountsError(REFUSED)
    with store.locked():
        for existing in store.list():
            if existing["email"] == cleaned_email:
                raise AccountsError(REFUSED)
        user = {
            "id": _fresh_id(store, set()),
            "display_name": cleaned_name,
            "email": cleaned_email,
            "role": "admin" if cleaned_email in admin_emails else "user",
            "created": now,
        }
        store.put(user)
        return user


def get_user(store: Store, actor, uid, now) -> dict:
    """The user record for uid: own record freely, another's only for an admin."""
    _check_id(uid)
    with store.locked():
        me = _actor_record(store, actor)
        target = store.get(uid)
        if target is None:
            raise AccountsError(REFUSED)
        if uid != me["id"]:
            if me["role"] != "admin":
                raise AccountsError(REFUSED)
            store.append_audit({"who": me["id"], "what": "get_user", "user": uid, "when": now})
        return target


def list_users(store: Store, actor, now) -> list:
    """Every user, admin only. One audit entry per listed user."""
    with store.locked():
        me = _actor_record(store, actor)
        if me["role"] != "admin":
            raise AccountsError(REFUSED)
        users = store.list()
        for target in users:
            store.append_audit({"who": me["id"], "what": "list_users", "user": target["id"], "when": now})
        return users


def add_project(store: Store, actor, name, now) -> dict:
    """Add a project to the session user's own list (up to MAX_PROJECTS)."""
    cleaned = _clean_name(name)
    with store.locked():
        me = _actor_record(store, actor)
        projects = store.get_projects(me["id"])
        if len(projects) >= MAX_PROJECTS:
            raise AccountsError(TOO_MANY_PROJECTS)
        project = {"id": _fresh_id(store, {entry["id"] for entry in projects}), "name": cleaned, "created": now}
        store.put_projects(me["id"], [*projects, project])
        return project


def list_projects(store: Store, actor) -> list:
    """The session user's own projects."""
    with store.locked():
        me = _actor_record(store, actor)
        return store.get_projects(me["id"])


def get_projects_of(store: Store, actor, uid, now) -> list:
    """The projects for uid: own freely, another user's only for an admin."""
    _check_id(uid)
    with store.locked():
        me = _actor_record(store, actor)
        if uid != me["id"]:
            if me["role"] != "admin":
                raise AccountsError(REFUSED)
            if store.get(uid) is None:
                raise AccountsError(REFUSED)
            store.append_audit({"who": me["id"], "what": "get_projects", "user": uid, "when": now})
        return store.get_projects(uid)


def audit_for(store: Store, actor) -> list:
    """The audit entries naming the session user. Reading them logs nothing."""
    with store.locked():
        me = _actor_record(store, actor)
        return [entry for entry in store.read_audit() if entry["user"] == me["id"]]
