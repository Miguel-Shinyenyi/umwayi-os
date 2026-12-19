"""Users and user accounts, part 9: the admin view (muse try 8).

Pure code: no network, and no clock except a passed `now` used only as the
audit stamp. The admin lists every user, every project, and every report.
Reads follow the part 1 isolation rules: every admin read of a user's data
appends one audit entry through the part 1 audit path, and the named user
reads those lines through `accounts.audit_for`. The part 1 audit set is
closed, so the entries reuse the words that exist: `list_users` for the
user list, `get_projects` for the project list, and `reports` for the
report list and the handoff.

Every function takes `store, session_user, admin_emails, now` first, except
`hand_off`, which is the part 8 function re-exported unchanged. A non admin
is refused with the part 1 fixed line: nothing of another user's is read
and nothing is audited. `all_users` returns no email field. The view writes
nothing but audit entries: a corrupt file fails closed with the part 1
fixed line for the whole call.
"""

from __future__ import annotations

import json

from umwayi import accounts
from umwayi import accountprojects
from umwayi import accountreports
from umwayi import fsutil
from umwayi.accountreports import hand_off

__all__ = [
    "REFUSED",
    "all_projects",
    "all_reports",
    "all_users",
    "hand_off",
    "require_admin",
]

REFUSED = accounts.REFUSED


def _refuse():
    """Refuse with the part 1 fixed line and no detail."""
    raise accounts.AccountsError(REFUSED)


def _admin_me(store: accounts.Store, session_user, admin_emails, now) -> dict:
    """The stored admin record for the session user, else a refusal.

    The stored role is authoritative, like every other part. The stored
    email must also sit in the passed admin list, so a stale role alone
    never passes once the owner drops the address. This is the part 8
    rule, repeated beside it so the admin view stays uniform.
    """
    if not isinstance(admin_emails, (list, tuple)) or any(
        not isinstance(entry, str) or entry != entry.lower()
        for entry in admin_emails
    ):
        _refuse()
    uid = session_user.get("id") if isinstance(session_user, dict) else None
    me = accounts.get_user(store, session_user, uid, now)
    if me["role"] != "admin" or me["email"] not in admin_emails:
        _refuse()
    return me


def require_admin(store: accounts.Store, session_user, admin_emails, now) -> dict:
    """The admin record of the session user, else the part 1 refusal (Q-0806: the self project routes use this)."""
    return _admin_me(store, session_user, admin_emails, now)


def all_users(store: accounts.Store, session_user, admin_emails, now) -> list:
    """Every user for the admin, without any email field.

    The list itself comes from `accounts.list_users`, so one `list_users`
    audit entry per listed user is appended there and the named user sees
    it through `audit_for`. Each entry is `{"id", "display_name", "role",
    "created", "projects"}` with the project count from the part 1 list.
    A corrupt user or project file fails closed with the part 1 fixed line
    for the whole call. A non admin is refused before anything is read.
    """
    _admin_me(store, session_user, admin_emails, now)
    users = accounts.list_users(store, session_user, now)
    with store.locked():
        out = []
        for user in users:
            projects = store.get_projects(user["id"])
            out.append(
                {
                    "id": user["id"],
                    "display_name": user["display_name"],
                    "role": user["role"],
                    "created": user["created"],
                    "projects": len(projects),
                }
            )
    return out


def _read_state(store: accounts.Store, uid: str, pid: str) -> str:
    """The derived state for one project file, else a refusal.

    Callers hold `store.locked()`. The project file is read directly, never
    through an audited read, so an `all_projects` call keeps exactly one
    audit entry per user. The shape is checked fail closed, then the state
    rule stays in part 3: `accountprojects._state_of` derives it, the way
    part 8 reuses the part 4 secret patterns instead of copying them.
    """
    try:
        data = fsutil.read_regular(
            store.project_dir(uid, pid) / "project.json",
            accountprojects.MAX_PROJECT_FILE_BYTES,
        )
    except OSError:
        _refuse()
    try:
        obj = json.loads(data.decode("utf-8"))
    except ValueError:
        _refuse()
    modules = obj.get("modules") if isinstance(obj, dict) else None
    if not isinstance(modules, list):
        _refuse()
    for module in modules:
        if (
            not isinstance(module, dict)
            or module.get("state") not in accountprojects.MODULE_STATES
        ):
            _refuse()
    return accountprojects._state_of(modules)


def all_projects(store: accounts.Store, session_user, admin_emails, now) -> list:
    """Every project for the admin, in user id order with list order per user.

    Each entry is `{"uid", "pid", "name", "state"}` with the part 3 derived
    state. One `get_projects` audit entry per user is appended after that
    user's projects have read cleanly, like the part 3 admin list, so a
    refused call logs nothing for users it never reached. A corrupt user,
    project list, or project file fails closed with the part 1 fixed line
    for the whole call. A non admin is refused before anything is read.
    """
    me = _admin_me(store, session_user, admin_emails, now)
    out = []
    with store.locked():
        for user in store.list():
            entries = store.get_projects(user["id"])
            for entry in entries:
                out.append(
                    {
                        "uid": user["id"],
                        "pid": entry["id"],
                        "name": entry["name"],
                        "state": _read_state(store, user["id"], entry["id"]),
                    }
                )
            store.append_audit(
                {"who": me["id"], "what": "get_projects", "user": user["id"], "when": now}
            )
    return out


def all_reports(
    store: accounts.Store, session_user, admin_emails, now, state=None
) -> list:
    """Every report for the admin, through the part 8 admin list.

    `now` is accepted for a uniform signature and unused: part 8 takes no
    clock and audits with when None, like the part 4 poll read. `state`
    keeps only that state when given. A non admin is refused with the part
    1 fixed line before anything is read.
    """
    return accountreports.admin_reports(store, session_user, admin_emails, state)
