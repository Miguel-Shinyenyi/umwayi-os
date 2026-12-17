"""Users and user accounts, part 12: which helpers may see a project (muse try 8, owner order 2026-12-17).

The user's chat text, project goal and outline sit in one central place that every helper can reach. A user may
block some helpers from one project. This module keeps that block list and answers one question for the panel: may
this helper see this project.

Pure code: no network, no clock but the passed `now`. The list lives in `agents.json` next to `project.json`:
{"blocked": ["name", ...]}. A missing file means nothing is blocked. A file that cannot be read, is too large, or has
a bad shape fails closed: every helper is blocked until the owner saves a good list.

Only the owner of a project changes its list. An admin may read it, which is audited like any admin read.
"""

from __future__ import annotations

import json
import re

from umwayi import accountprojects as projects
from umwayi import accounts, fsutil

__all__ = ["MAX_BLOCKED", "MAX_FILE_BYTES", "blocked_for", "get_blocked", "set_blocked"]

MAX_BLOCKED = 32
MAX_FILE_BYTES = 8 * 1024
_NAME_RE = re.compile(r"[A-Za-z0-9._-]{1,40}")
ALL = None  # blocked_for returns this when the list cannot be trusted: every helper is blocked


def _check_names(names) -> list:
    if not isinstance(names, list) or len(names) > MAX_BLOCKED:
        projects._refuse()
    out = []
    for name in names:
        if not isinstance(name, str) or _NAME_RE.fullmatch(name) is None:
            projects._refuse()
        if name not in out:
            out.append(name)
    return sorted(out)


def blocked_for(store: accounts.Store, uid: str, pid: str):
    """The sorted blocked helper names for this project, or None (ALL) when the file cannot be trusted.

    Callers hold no lock and have already shown that uid owns pid."""
    path = store.project_dir(uid, pid) / "agents.json"
    with store.locked():
        if not path.exists() and not path.is_symlink():
            return []
        try:
            raw = fsutil.read_regular(path, MAX_FILE_BYTES)
            obj = json.loads(raw.decode("utf-8"))
            if not isinstance(obj, dict) or set(obj) != {"blocked"}:
                return ALL
            return _check_names(obj["blocked"])
        except (OSError, ValueError, accounts.AccountsError):
            return ALL


def get_blocked(store: accounts.Store, session_user, pid, now) -> dict:
    """{"blocked": [...], "all_blocked": bool} for a project the user owns, or any project for an admin."""
    me = projects._me(store, session_user, now)
    with store.locked():
        owner, _project, _versions = projects._read_for_view(store, me, pid, now)
    names = blocked_for(store, owner, pid)
    return {"blocked": [] if names is None else names, "all_blocked": names is None}


def set_blocked(store: accounts.Store, session_user, pid, names, now) -> dict:
    """Save the block list. Only the owner saves: an admin save to another user's project is refused."""
    checked = _check_names(names)
    me = projects._me(store, session_user, now)
    with store.locked():
        if not any(entry["id"] == pid for entry in store.get_projects(me["id"])):
            projects._refuse()
        projects._read_project(store, me["id"], pid)
        data = (json.dumps({"blocked": checked}, indent=2, sort_keys=True) + "\n").encode("utf-8")
        fsutil.atomic_write(store.project_dir(me["id"], pid) / "agents.json", data)
    return {"blocked": checked, "all_blocked": False}
