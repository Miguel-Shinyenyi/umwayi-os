"""Users and user accounts, part 3: projects and modules (muse try 8).

Pure code: no network, and no clock except a passed `now`. This module grows
the part 1 project list into real projects. A project has one main goal, kept
as numbered versions so its growth shows, split into modules built
independently. Each module has its own main goal. Module goals are not
versioned.

The part 1 list stays the source of truth for membership and for the 10
project limit. `create_project` adds through `accounts.add_project`, so the
11th project is refused with the part 1 fixed line. A project is addressable
only through its entry in the owning user's list, so a pid that matches no
entry is refused before any path is touched, and only list held ids ever
reach a path.

Layout under the root given to FileStore.open::

    <root>/accounts/<uid>/projects/<pid>/project.json        id, owner, name, created, modules
    <root>/accounts/<uid>/projects/<pid>/goal-versions.jsonl one JSON object per line

A goal version holds n, the sha256 of the text, the size in bytes, when, by
(the session user id), and the text itself.

Isolation follows part 1. Every function takes the session user first. The
stored record is authoritative. Reads of another user's project need role
admin and append one audit entry (what "get_project") that the named user
reads through `audit_for`. Writes are the owner's only, so an admin write to
another user's project is refused, like part 1 self only writes. Every
refusal but the project limit carries the part 1 fixed line with no detail.
Corrupt files fail closed: bad JSON, a bad shape, a gapped numbering, or a
sha that misses the text all refuse.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import os
import re
from umwayi import accounts
from umwayi import fsutil

__all__ = [
    "MAX_GOAL_BYTES",
    "MAX_GOAL_VERSIONS_BYTES",
    "MAX_MODULES",
    "MAX_MODULE_GOAL_BYTES",
    "MAX_NAME_CHARS",
    "MAX_PROJECT_FILE_BYTES",
    "MODULE_STATES",
    "create_project",
    "get_project",
    "list_projects",
    "save_goal",
    "current_goal",
    "goal_history",
    "goal_at",
    "set_modules",
    "project_outline",
    "project_root",
]

MAX_MODULES = 12
MAX_GOAL_BYTES = 256 * 1024
MAX_MODULE_GOAL_BYTES = 8 * 1024
MAX_PROJECT_FILE_BYTES = 256 * 1024
MAX_GOAL_VERSIONS_BYTES = 8 * 1024 * 1024
MAX_NAME_CHARS = 80
MODULE_STATES = ("draft", "building", "done")

_SLUG_RE = re.compile(r"[a-z0-9-]{1,40}")


def _refuse():
    """Refuse with the part 1 fixed line and no detail."""
    raise accounts.AccountsError(accounts.REFUSED)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _has_control_chars(value: str) -> bool:
    return any(ord(char) < 0x20 or ord(char) == 0x7F for char in value)


def _me(store: accounts.Store, actor, now) -> dict:
    """The stored record for the session user, through part 1's own read.

    Reading the actor's own record logs nothing. A missing or bad actor is
    refused inside part 1, so this helper duplicates no check.
    """
    uid = actor.get("id") if isinstance(actor, dict) else None
    return accounts.get_user(store, actor, uid, now)


def _owner_of(store: accounts.Store, me: dict, pid) -> str:
    """The owning user id for pid. Callers hold `store.locked()`.

    The pid must sit in the owning user's part 1 list. The scan starts with
    the session user's own list. Other users' lists are scanned only for an
    admin. A pid of any other shape matches nothing and is refused here.
    """
    for entry in store.get_projects(me["id"]):
        if entry["id"] == pid:
            return me["id"]
    if me["role"] != "admin":
        _refuse()
    for user in store.list():
        if user["id"] == me["id"]:
            continue
        for entry in store.get_projects(user["id"]):
            if entry["id"] == pid:
                return user["id"]
    _refuse()


def _check_module(module) -> dict:
    """The module when its shape holds, else a refusal.

    A module is {id (a slug: a-z0-9-, max 40), name, main_goal (text, max
    8 KiB), state ("draft", "building" or "done")}. The name is stored as
    given: 1 to 80 chars with no control characters.
    """
    if not isinstance(module, dict):
        _refuse()
    slug = module.get("id")
    if not isinstance(slug, str) or _SLUG_RE.fullmatch(slug) is None:
        _refuse()
    name = module.get("name")
    if not isinstance(name, str) or not name or len(name) > MAX_NAME_CHARS:
        _refuse()
    if _has_control_chars(name):
        _refuse()
    goal = module.get("main_goal")
    if not isinstance(goal, str):
        _refuse()
    if len(goal.encode("utf-8")) > MAX_MODULE_GOAL_BYTES:
        _refuse()
    if module.get("state") not in MODULE_STATES:
        _refuse()
    return module


def _check_modules(modules) -> list:
    """The modules when the list holds: at most 12, with unique ids."""
    if not isinstance(modules, list) or len(modules) > MAX_MODULES:
        _refuse()
    seen = set()
    for module in modules:
        _check_module(module)
        if module["id"] in seen:
            _refuse()
        seen.add(module["id"])
    return modules


def _read_project(store: accounts.Store, uid: str, pid: str) -> dict:
    """The validated project.json. Callers hold `store.locked()`."""
    try:
        data = fsutil.read_regular(
            store.project_dir(uid, pid) / "project.json", MAX_PROJECT_FILE_BYTES
        )
    except OSError:
        _refuse()
    try:
        obj = json.loads(data.decode("utf-8"))
    except ValueError:
        _refuse()
    if (
        not isinstance(obj, dict)
        or obj.get("id") != pid
        or obj.get("owner") != uid
        or not isinstance(obj.get("name"), str)
        or "created" not in obj
        or not isinstance(obj.get("modules"), list)
    ):
        _refuse()
    _check_modules(obj["modules"])
    return obj


def _write_project(store: accounts.Store, uid: str, pid: str, project: dict) -> None:
    """Write project.json atomically. Callers hold `store.locked()`."""
    folder = store.project_dir(uid, pid)
    folder.mkdir(parents=True, exist_ok=True)
    try:
        data = (
            json.dumps(project, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        ).encode("utf-8")
    except (TypeError, ValueError):
        _refuse()
    if len(data) > MAX_PROJECT_FILE_BYTES:
        _refuse()
    fsutil.atomic_write(folder / "project.json", data)


def _read_versions(store: accounts.Store, uid: str, pid: str) -> list:
    """Every validated goal version, oldest first. Callers hold the lock.

    A missing versions file means no versions yet. Each line must parse,
    must number one past the last, and its sha and size must match its text,
    so a planted or half written line fails closed.
    """
    try:
        data = fsutil.read_regular(
            store.project_dir(uid, pid) / "goal-versions.jsonl",
            MAX_GOAL_VERSIONS_BYTES,
        )
    except FileNotFoundError:
        return []
    except OSError:
        _refuse()
    try:
        text = data.decode("utf-8")
    except ValueError:
        _refuse()
    versions = []
    for line in text.split("\n"):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            _refuse()
        if (
            not isinstance(obj, dict)
            or not _is_int(obj.get("n"))
            or obj.get("n") != len(versions) + 1
            or not isinstance(obj.get("text"), str)
            or not isinstance(obj.get("sha256"), str)
            or not _is_int(obj.get("size"))
            or "when" not in obj
            or obj.get("by") != uid
        ):
            _refuse()
        raw = obj["text"].encode("utf-8")
        if obj["size"] != len(raw):
            _refuse()
        if obj["sha256"] != hashlib.sha256(raw).hexdigest():
            _refuse()
        versions.append(obj)
    return versions


def _append_version(store: accounts.Store, uid: str, pid: str, version: dict) -> None:
    """Append one version line under the store lock. Callers hold the lock."""
    folder = store.project_dir(uid, pid)
    folder.mkdir(parents=True, exist_ok=True)
    line = json.dumps(version, ensure_ascii=False, sort_keys=True) + "\n"
    path = folder / "goal-versions.jsonl"
    try:
        size = path.stat().st_size
    except FileNotFoundError:
        size = 0
    except OSError:
        _refuse()
    if size + len(line.encode("utf-8")) > MAX_GOAL_VERSIONS_BYTES:
        _refuse()
    with open(path, "a", encoding="utf-8") as handle:
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())


def _state_of(modules: list) -> str:
    """The project state, derived from its modules.

    The project file holds no state of its own. No modules means draft. All
    done means done. All draft means draft. Anything between means building.
    """
    if not modules:
        return "draft"
    states = [module["state"] for module in modules]
    if all(state == "done" for state in states):
        return "done"
    if all(state == "draft" for state in states):
        return "draft"
    return "building"


def _record(uid: str, pid: str, project: dict, versions: list) -> dict:
    """The project record: the file plus the derived state and current goal."""
    current = versions[-1] if versions else None
    return {
        "id": pid,
        "owner": uid,
        "name": project["name"],
        "created": project["created"],
        "state": _state_of(project["modules"]),
        "modules": project["modules"],
        "goal_version": current["n"] if current else 0,
        "goal": current["text"] if current else None,
    }


def _read_for_view(store: accounts.Store, me: dict, pid, now):
    """The (owner, project, versions) for a read, audited for an admin.

    Callers hold `store.locked()`. The files are read first and the audit
    entry is appended after, so a refused read logs nothing, like part 1.
    """
    owner = _owner_of(store, me, pid)
    project = _read_project(store, owner, pid)
    versions = _read_versions(store, owner, pid)
    if owner != me["id"]:
        store.append_audit(
            {"who": me["id"], "what": "get_project", "user": owner, "when": now}
        )
    return owner, project, versions


def create_project(store: accounts.Store, session_user, name, now) -> dict:
    """Create a project for the session user and return its record.

    The name holds 1 to 80 chars with no control characters. The project
    joins the part 1 list through `accounts.add_project`, which cleans the
    name and refuses the 11th project with the part 1 fixed line. The stored
    name is the cleaned one, so the list and the project file agree.
    """
    if not isinstance(name, str) or _has_control_chars(name):
        _refuse()
    me = _me(store, session_user, now)
    entry = accounts.add_project(store, session_user, name, now)
    project = {
        "id": entry["id"],
        "owner": me["id"],
        "name": entry["name"],
        "created": entry["created"],
        "modules": [],
    }
    with store.locked():
        _write_project(store, me["id"], entry["id"], project)
    return _record(me["id"], entry["id"], project, [])


def get_project(store: accounts.Store, session_user, pid, now) -> dict:
    """The project record for pid: own freely, another's only for an admin."""
    me = _me(store, session_user, now)
    with store.locked():
        owner, project, versions = _read_for_view(store, me, pid, now)
        return _record(owner, pid, project, versions)


def list_projects(store: accounts.Store, session_user, now) -> list:
    """The session user's projects, or every project for an admin.

    One user's project is never listed to another. An admin lists all, in
    user id order with each user's projects in list order. Each listed
    project appends one audit entry, like part 1 `list_users`, after every
    project has read cleanly, so a refused list logs nothing.
    """
    me = _me(store, session_user, now)
    with store.locked():
        if me["role"] != "admin":
            wanted = [(me["id"], entry) for entry in store.get_projects(me["id"])]
        else:
            wanted = []
            for user in store.list():
                for entry in store.get_projects(user["id"]):
                    wanted.append((user["id"], entry))
        records = []
        for owner, entry in wanted:
            project = _read_project(store, owner, entry["id"])
            versions = _read_versions(store, owner, entry["id"])
            records.append(_record(owner, entry["id"], project, versions))
        if me["role"] == "admin":
            for owner, entry in wanted:
                store.append_audit(
                    {"who": me["id"], "what": "get_project", "user": owner, "when": now}
                )
        return records


def save_goal(store: accounts.Store, session_user, pid, text, now) -> int:
    """Save the main goal text. Returns the version number.

    A version is appended only when the text differs from the current one,
    compared by sha256. Saving the same text again returns the current
    number and writes nothing. Text over 256 KiB is refused. Only the owner
    saves: an admin save to another user's project is refused.
    """
    if not isinstance(text, str):
        _refuse()
    raw = text.encode("utf-8")
    if len(raw) > MAX_GOAL_BYTES:
        _refuse()
    digest = hashlib.sha256(raw).hexdigest()
    me = _me(store, session_user, now)
    with store.locked():
        if not any(entry["id"] == pid for entry in store.get_projects(me["id"])):
            _refuse()
        _read_project(store, me["id"], pid)
        versions = _read_versions(store, me["id"], pid)
        if versions and versions[-1]["sha256"] == digest:
            return versions[-1]["n"]
        version = {
            "n": len(versions) + 1,
            "sha256": digest,
            "size": len(raw),
            "when": now,
            "by": me["id"],
            "text": text,
        }
        _append_version(store, me["id"], pid, version)
        return version["n"]


def current_goal(store: accounts.Store, session_user, pid, now):
    """The current goal version with its text, or None when no version exists."""
    me = _me(store, session_user, now)
    with store.locked():
        _owner, _project, versions = _read_for_view(store, me, pid, now)
        if not versions:
            return None
        found = versions[-1]
        return {
            "n": found["n"],
            "sha256": found["sha256"],
            "size": found["size"],
            "when": found["when"],
            "by": found["by"],
            "text": found["text"],
        }


def _line_counts(previous: list, current: list):
    """The (added, removed) line counts of current against previous."""
    added = 0
    removed = 0
    matcher = difflib.SequenceMatcher(None, previous, current)
    for tag, before_start, before_end, after_start, after_end in matcher.get_opcodes():
        if tag == "insert":
            added += after_end - after_start
        elif tag == "delete":
            removed += before_end - before_start
        elif tag == "replace":
            added += after_end - after_start
            removed += before_end - before_start
    return added, removed


def goal_history(store: accounts.Store, session_user, pid, now) -> list:
    """Every goal version oldest first, without text, with growth counts.

    Each entry holds n, sha256, size, when, by, added_lines and
    removed_lines against the previous version, so a page can show how the
    main goal grows. Lines split on newline. The first version counts every
    line as added.
    """
    me = _me(store, session_user, now)
    with store.locked():
        _owner, _project, versions = _read_for_view(store, me, pid, now)
        history = []
        previous = []
        for found in versions:
            lines = found["text"].split("\n")
            if history:
                added, removed = _line_counts(previous, lines)
            else:
                added, removed = len(lines), 0
            history.append(
                {
                    "n": found["n"],
                    "sha256": found["sha256"],
                    "size": found["size"],
                    "when": found["when"],
                    "by": found["by"],
                    "added_lines": added,
                    "removed_lines": removed,
                }
            )
            previous = lines
        return history


def goal_at(store: accounts.Store, session_user, pid, n, now) -> dict:
    """Goal version n with its text. A missing number is refused."""
    if not _is_int(n) or n < 1:
        _refuse()
    me = _me(store, session_user, now)
    with store.locked():
        _owner, _project, versions = _read_for_view(store, me, pid, now)
        if n > len(versions):
            _refuse()
        found = versions[n - 1]
        return {
            "n": found["n"],
            "sha256": found["sha256"],
            "size": found["size"],
            "when": found["when"],
            "by": found["by"],
            "text": found["text"],
        }


def set_modules(store: accounts.Store, session_user, pid, modules, now) -> dict:
    """Store the module list for pid and return the project record.

    At most 12 modules with unique ids. Only the owner sets modules: an
    admin write to another user's project is refused.
    """
    checked = _check_modules(modules)
    me = _me(store, session_user, now)
    with store.locked():
        if not any(entry["id"] == pid for entry in store.get_projects(me["id"])):
            _refuse()
        project = _read_project(store, me["id"], pid)
        updated = {
            "id": pid,
            "owner": me["id"],
            "name": project["name"],
            "created": project["created"],
            "modules": checked,
        }
        _write_project(store, me["id"], pid, updated)
        versions = _read_versions(store, me["id"], pid)
        return _record(me["id"], pid, updated, versions)


def project_outline(store: accounts.Store, session_user, pid, now) -> dict:
    """The project as a plain tree a page can draw as a mind map.

    The shape is {"project": name, "main_goal_first_line": ..., "modules":
    [{"id", "name", "state", "main_goal_first_line"}]}. A missing goal reads
    as an empty first line.
    """
    me = _me(store, session_user, now)
    with store.locked():
        _owner, project, versions = _read_for_view(store, me, pid, now)
        goal = versions[-1]["text"] if versions else ""
        return {
            "project": project["name"],
            "main_goal_first_line": goal.split("\n")[0],
            "modules": [
                {
                    "id": module["id"],
                    "name": module["name"],
                    "state": module["state"],
                    "main_goal_first_line": module["main_goal"].split("\n")[0],
                }
                for module in project["modules"]
            ],
        }


def project_root(store: accounts.Store, session_user, pid):
    """The work folder of one project, created on demand.

    The folder is `<root>/accounts/<uid>/projects/<pid>/work/`, derived from
    the store root and the validated ids, never from user text. The pid must
    sit in the owning user's part 1 list, like part 3 reads, so a bad pid, a
    path trick or another user's pid is refused before any path is touched.
    Only the owner reaches their own folder. An admin read of another user's
    folder is audited with what `get_project` and when None (this helper
    takes no clock), and the named user reads it through `audit_for`, like
    the part 3 chat history. A work path that is a link or not a folder is
    refused, so a planted link is never followed.
    """
    me = _me(store, session_user, None)
    with store.locked():
        owner = _owner_of(store, me, pid)
        work = store.project_dir(owner, pid) / "work"
        if os.path.islink(work):
            _refuse()
        if os.path.lexists(work) and not os.path.isdir(work):
            _refuse()
        work.mkdir(parents=True, exist_ok=True)
        if owner != me["id"]:
            store.append_audit(
                {"who": me["id"], "what": "get_project", "user": owner, "when": None}
            )
        return work
