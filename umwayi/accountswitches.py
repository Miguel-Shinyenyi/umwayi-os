"""G-0318: a user lists and answers the waiting route switches of their own projects.

A route switch (kept by the helper switch, seen through `umwayi/seats.py`) replaces a helper that reached its limit. It never
waits for a person, but the project's user and the admin may say whether they agree. This module is the account side:

  - the user lists and answers the switches of the projects they own; the answer is stored as the party "user";
  - the admin lists and answers the switches of any project (the read is audited by the existing `get_project` row of
    `accountprojects.project_root`, so the user sees it through `audit_for`) and of the self project when the wiring
    passes its folder; the answer is stored as the party "admin";
  - another user's project is refused with the one fixed line of the accounts core.

The answer is one word of a fixed set (`ANSWERS`), never free text. What is stored is the switch's own fixed fields:
the party, the word as a boolean and the time. At most 20 answers a minute per user. No key, no run text and no helper
output pass through here; the folder of the project is only read and written through `seats`.
Standard library and the accounts parts only: no network, no program start, no `deploy` import.
"""
from __future__ import annotations

import json

from umwayi import accountprojects as projects
from umwayi import accounts
from umwayi import fsutil
from umwayi import seats

__all__ = ["ANSWERS", "RATE_MAX", "RATE_WINDOW_S", "answer", "answer_root", "list_root", "list_waiting"]

ANSWERS = {"agree": True, "disagree": False}
RATE_MAX = 20
RATE_WINDOW_S = 60
MAX_RATE_FILE_BYTES = 64 * 1024


def _refuse():
    raise accounts.AccountsError(accounts.REFUSED)


def _is_stamp(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _party(store, session_user, now) -> str:
    """"admin" for an admin, else "user", from the stored record (never from the request)."""
    uid = session_user.get("id") if isinstance(session_user, dict) else None
    me = accounts.get_user(store, session_user, uid, now)
    return "admin" if me["role"] == "admin" else "user"


def list_root(root, by: str) -> list:
    """The switches `by` has not answered in this folder, newest first, fixed fields only."""
    return seats.waiting(root, by)


def answer_root(root, n, word, by: str, now) -> dict:
    """Store the answer of `by` to switch n in this folder. Refused with the fixed line for a word outside the set, a
    bad number, a missing switch or a routes file that cannot be read."""
    if not isinstance(word, str) or word not in ANSWERS:
        _refuse()
    if not isinstance(n, int) or isinstance(n, bool) or n < 1 or not _is_stamp(now):
        _refuse()
    done = seats.answer(root, n, by, ANSWERS[word], int(now))
    if not done.get("ok"):
        _refuse()
    return {"ok": True}


def list_waiting(store: accounts.Store, session_user, pid, now=None) -> list:
    """The waiting switches of project `pid` for the session user (the party follows their role)."""
    by = _party(store, session_user, now)
    work = projects.project_root(store, session_user, pid)
    return list_root(work, by)


def _rate_path(store, uid):
    return store.project_dir(uid, uid).parent.parent / "switch-rate.json"


def _read_rate(store, uid) -> list:
    """The stored stamps. A missing file reads as none; a corrupt one fails closed. Callers hold the lock."""
    try:
        data = fsutil.read_regular(_rate_path(store, uid), MAX_RATE_FILE_BYTES)
    except FileNotFoundError:
        return []
    except OSError:
        _refuse()
    try:
        obj = json.loads(data.decode("utf-8"))
    except ValueError:
        _refuse()
    if not isinstance(obj, list) or any(not _is_stamp(x) for x in obj):
        _refuse()
    return [float(x) for x in obj]


def check_rate(store, uid, now) -> None:
    """Count one answer for `uid` and refuse the 21st in a minute with the accounts core's rate line."""
    if not _is_stamp(now):
        _refuse()
    tick = float(now)
    with store.locked():
        stamps = [x for x in _read_rate(store, uid) if tick - RATE_WINDOW_S < x <= tick]
        if len(stamps) >= RATE_MAX:
            raise accounts.AccountsError(accounts.RATE_LIMITED)
        stamps.append(tick)
        fsutil.atomic_write(_rate_path(store, uid), (json.dumps(stamps) + "\n").encode("utf-8"))


def answer(store: accounts.Store, session_user, pid, n, word, now) -> dict:
    """The session user's answer to switch n of project `pid`. The folder is reached through `project_root`, so a
    user reaches only their own projects and an admin read of another user's project is audited."""
    if not isinstance(word, str) or word not in ANSWERS:
        _refuse()
    by = _party(store, session_user, now)
    work = projects.project_root(store, session_user, pid)
    check_rate(store, session_user["id"], now)
    return answer_root(work, n, word, by, now)
