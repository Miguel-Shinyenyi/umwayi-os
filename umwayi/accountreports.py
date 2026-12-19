"""Users and user accounts, part 8: issue reports and the admin handoff (muse try 8).

Pure code: no network, and no clock except a passed `now`. A user reports an
error or a gap in their own words. The text is redacted before it is stored,
so no token, key, email, long run, path, or control character ever lands in
a record. The admin side turns a report into a row in the self build queue,
but only through the queue's own add command: `hand_off` takes an injected
`queue_add(title)` function, and the real wiring (part 10) points that at
`python3 -m umwayi queue add --kind task --if-not-open TITLE`. This module
never touches the queue file itself.

Layout under the root given to FileStore.open::

    <root>/accounts/<uid>/reports.json      the user's reports, oldest first
    <root>/accounts/<uid>/report-rate.json  the rolling rate stamps

A report holds n (1 based, gapless), kind ("error", "gap" or "idea"), text
(the user's text after redaction, at most 500 chars), project (a pid the
user owns, or None), state ("new", "queued" or "closed"), queue_id (the
queue id the admin side got back, else None), and when (the passed `now`).
The stored record holds no user id and no email: the folder already says
whose it is, and the admin list adds the id only in memory.

Writes run under the part 1 store lock. Reads recheck gapless numbering, so
a planted line fails closed. Isolation follows part 1. Every function takes
the session user first. Writes are the owner's only. An admin list or handoff
needs role admin and appends one audit entry (what "reports") per user with
a listed report, which the named user reads through `audit_for`. Every
refusal but two carries the part 1 fixed line with no detail. The two own
lines are the empty text (`The report had no text after redaction.`) and the
failed handoff (`The report could not be handed off. It is still new.`).
Corrupt files fail closed.

The `report` `now` is seconds since the epoch (int or float). It stamps the
report and drives the rate limit. `my_reports` and `admin_reports` take no
clock, so an admin list is audited with when None, like the part 4 poll read.
"""

from __future__ import annotations

import json
import re

from umwayi import accounts
from umwayi import accountchat
from umwayi import fsutil

__all__ = [
    "EMPTY_REFUSED",
    "HANDOFF_FAILED",
    "KINDS",
    "MAX_RATE_FILE_BYTES",
    "MAX_REPORTS",
    "MAX_REPORTS_FILE_BYTES",
    "MAX_TEXT_CHARS",
    "RATE_MAX",
    "RATE_WINDOW_S",
    "REFUSED",
    "STATES",
    "TITLE_MAX",
    "admin_reports",
    "hand_off",
    "my_reports",
    "redact",
    "report",
]

KINDS = ("error", "gap", "idea")
STATES = ("new", "queued", "closed")
MAX_REPORTS = 200
MAX_REPORTS_FILE_BYTES = 256 * 1024
MAX_TEXT_CHARS = 500
RATE_MAX = 10
RATE_WINDOW_S = 3600
MAX_RATE_FILE_BYTES = 64 * 1024
TITLE_MAX = 200

REFUSED = accounts.REFUSED
EMPTY_REFUSED = "The report had no text after redaction."
HANDOFF_FAILED = "The report could not be handed off. It is still new."

_UID_RE = re.compile(r"[0-9a-f]{16}")
_QUEUE_ID_RE = re.compile(r"Q-[A-Z]?[0-9]{4,}")
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_LONG_RUN_RE = re.compile(r"[A-Za-z0-9+/=_-]{24,}")
_PATH_RE = re.compile(r"/(?:Users|home)/\S*")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_WS_RE = re.compile(r"\s+")


def _refuse():
    """Refuse with the part 1 fixed line and no detail."""
    raise accounts.AccountsError(REFUSED)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_stamp(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _clock(now) -> float:
    """The passed `now` as seconds. Anything else is refused fail closed."""
    if not _is_stamp(now):
        _refuse()
    return float(now)


def _check_id(uid) -> str:
    """The id when it is a plain 16 hex id, else a refusal before any path."""
    if not isinstance(uid, str) or _UID_RE.fullmatch(uid) is None:
        _refuse()
    return uid


def redact(text: str) -> str:
    """The redacted report text: secrets, emails, runs, paths and controls out.

    Token and key shapes (the part 4 patterns, reused, never copied here),
    email addresses, and long hex or base64 runs of 24 or more chars become
    `[removed]`. Absolute paths under `/Users/` or `/home/` become `[path]`.
    Control chars are dropped, whitespace is collapsed to single spaces, and
    the result is cut at 500 chars. Nothing is refused: a text that redacts
    to nothing returns "" and the caller refuses it with one fixed line.
    """
    if not isinstance(text, str):
        _refuse()
    cleaned = text
    for shaped in accountchat._SECRET_RES:
        cleaned = shaped.sub("[removed]", cleaned)
    cleaned = _EMAIL_RE.sub("[removed]", cleaned)
    cleaned = _LONG_RUN_RE.sub("[removed]", cleaned)
    cleaned = _PATH_RE.sub("[path]", cleaned)
    cleaned = _CONTROL_RE.sub("", cleaned)
    cleaned = _WS_RE.sub(" ", cleaned).strip()
    return cleaned[:MAX_TEXT_CHARS]


def _is_report(obj) -> bool:
    if not isinstance(obj, dict):
        return False
    if "user" in obj or "uid" in obj or "email" in obj:
        return False
    if not _is_int(obj.get("n")) or obj["n"] < 1:
        return False
    if obj.get("kind") not in KINDS:
        return False
    text = obj.get("text")
    if not isinstance(text, str) or not text or len(text) > MAX_TEXT_CHARS:
        return False
    project = obj.get("project")
    if project is not None and (
        not isinstance(project, str) or _UID_RE.fullmatch(project) is None
    ):
        return False
    if obj.get("state") not in STATES:
        return False
    queue_id = obj.get("queue_id")
    if queue_id is not None and (
        not isinstance(queue_id, str) or _QUEUE_ID_RE.fullmatch(queue_id) is None
    ):
        return False
    if "when" not in obj:
        return False
    return True


def _me(store: accounts.Store, actor, now) -> dict:
    """The stored record for the session user, through part 1's own read."""
    uid = actor.get("id") if isinstance(actor, dict) else None
    return accounts.get_user(store, actor, uid, now)


def _admin_me(store: accounts.Store, actor, admin_emails, now) -> dict:
    """The stored admin record for the session user, else a refusal.

    The stored role is authoritative, like every other part. The stored
    email must also sit in the passed admin list, so a stale role alone
    never passes once the owner drops the address.
    """
    if not isinstance(admin_emails, (list, tuple)) or any(
        not isinstance(entry, str) or entry != entry.lower()
        for entry in admin_emails
    ):
        _refuse()
    me = _me(store, actor, now)
    if me["role"] != "admin" or me["email"] not in admin_emails:
        _refuse()
    return me


def _user_dir(store: accounts.Store, uid: str):
    """The `<root>/accounts/<uid>/` folder, through the store interface."""
    return store.reports_path(uid).parent


def _read_reports(store: accounts.Store, uid: str) -> list:
    """Every validated report for uid, oldest first. Callers hold the lock."""
    try:
        data = fsutil.read_regular(store.reports_path(uid), MAX_REPORTS_FILE_BYTES)
    except FileNotFoundError:
        return []
    except OSError:
        _refuse()
    try:
        obj = json.loads(data.decode("utf-8"))
    except ValueError:
        _refuse()
    if not isinstance(obj, list):
        _refuse()
    for index, record in enumerate(obj, 1):
        if not _is_report(record) or record["n"] != index:
            _refuse()
    return obj


def _write_reports(store: accounts.Store, uid: str, records: list) -> None:
    """Write the reports atomically. Callers hold the lock."""
    path = store.reports_path(uid)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = (
            json.dumps(records, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        ).encode("utf-8")
    except (TypeError, ValueError):
        _refuse()
    if len(data) > MAX_REPORTS_FILE_BYTES:
        _refuse()
    fsutil.atomic_write(path, data)


def _read_rate(store: accounts.Store, uid: str) -> list:
    """The stored rate stamps. A missing file reads as no stamps.

    Callers hold the lock. A corrupt file fails closed: the limit cannot be
    checked, so the report is refused instead of running uncounted.
    """
    try:
        data = fsutil.read_regular(_user_dir(store, uid) / "report-rate.json", MAX_RATE_FILE_BYTES)
    except FileNotFoundError:
        return []
    except OSError:
        _refuse()
    try:
        obj = json.loads(data.decode("utf-8"))
    except ValueError:
        _refuse()
    if not isinstance(obj, list) or any(not _is_stamp(entry) for entry in obj):
        _refuse()
    return [float(entry) for entry in obj]


def _write_rate(store: accounts.Store, uid: str, stamps: list) -> None:
    """Write the rate stamps atomically. Callers hold the lock."""
    path = _user_dir(store, uid) / "report-rate.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = (json.dumps(stamps, ensure_ascii=False, sort_keys=True) + "\n").encode("utf-8")
    except (TypeError, ValueError):
        _refuse()
    fsutil.atomic_write(path, data)


def report(store: accounts.Store, session_user, kind, text, project, now) -> dict:
    """File one issue report for the session user. Returns the stored record.

    `kind` is "error", "gap" or "idea". `text` is redacted before anything
    is stored and cut at 500 chars; a text that redacts to nothing is refused
    with one fixed line. `project` is a pid from the user's own project list,
    or None. At most 10 reports per rolling hour per user pass (stamps live
    in `report-rate.json` beside the user), and at most 200 reports per user
    are kept. The record holds no user id and no email.

    Like parts 3 and 4, the session user is read before the locked block,
    so the part 1 read never nests inside this module's lock.
    """
    if kind not in KINDS:
        _refuse()
    if not isinstance(text, str):
        _refuse()
    cleaned = redact(text)
    if not cleaned:
        raise accounts.AccountsError(EMPTY_REFUSED)
    tick = _clock(now)
    if project is not None:
        _check_id(project)
    me = _me(store, session_user, now)
    with store.locked():
        if project is not None and not any(
            entry["id"] == project for entry in store.get_projects(me["id"])
        ):
            _refuse()
        records = _read_reports(store, me["id"])
        if len(records) >= MAX_REPORTS:
            _refuse()
        stamps = [
            entry for entry in _read_rate(store, me["id"])
            if tick - RATE_WINDOW_S < entry <= tick
        ]
        if len(stamps) >= RATE_MAX:
            raise accounts.AccountsError(accounts.RATE_LIMITED)
        record = {
            "n": len(records) + 1,
            "kind": kind,
            "text": cleaned,
            "project": project,
            "state": "new",
            "queue_id": None,
            "when": now,
        }
        _write_reports(store, me["id"], [*records, record])
        _write_rate(store, me["id"], [*stamps, tick])
        return dict(record)


def my_reports(store: accounts.Store, session_user) -> list:
    """The session user's own reports, oldest first, with no user id field."""
    me = _me(store, session_user, None)
    with store.locked():
        return [dict(record) for record in _read_reports(store, me["id"])]


def admin_reports(store: accounts.Store, session_user, admin_emails, state=None) -> list:
    """Every report, oldest first per user, each WITH the user id. Admin only.

    A non admin is refused with the part 1 fixed line. Each user with a
    listed report appends one audit entry (what "reports") that the named
    user reads through `audit_for`. `state` keeps only that state when given.
    This call takes no clock, so the audit stamp is None, like the part 4
    poll read.
    """
    if state is not None and state not in STATES:
        _refuse()
    me = _admin_me(store, session_user, admin_emails, None)
    out = []
    with store.locked():
        for user in store.list():
            records = _read_reports(store, user["id"])
            picked = [record for record in records if state is None or record["state"] == state]
            if picked:
                store.append_audit(
                    {"who": me["id"], "what": "reports", "user": user["id"], "when": None}
                )
            out.extend([{**record, "user": user["id"]} for record in picked])
    return out


def _queue_title(kind: str, text: str) -> str:
    """The queue title from the REDACTED text only: one line, 200 chars max.

    The queue's own add command refuses `|` and line breaks, so pipes become
    spaces here. The text is already one line from redaction; the prefix
    names the kind and the body is cut to fit.
    """
    prefix = "User report (" + kind + "): "
    body = _WS_RE.sub(" ", text.replace("|", " ")).strip()
    return prefix + body[: max(0, TITLE_MAX - len(prefix))].rstrip()


def hand_off(
    store: accounts.Store, session_user, admin_emails, report_ref, queue_add
) -> dict:
    """Hand one report to the self build queue through the injected writer.

    `report_ref` names the report as {"user": uid, "n": n}. `queue_add(title)`
    is the only writer: it runs once with the title from `_queue_title` and
    returns the queue id (like `Q-0001`). The returned id is stored on the
    report and the state flips to `queued`. Only a `new` report passes: a report
    already queued is never queued twice, and a closed one never reopens
    here. A raising `queue_add` or a bad return leaves the report `new` with
    one fixed line. A good handoff appends one audit entry (what "reports").
    """
    if not callable(queue_add):
        _refuse()
    if not isinstance(report_ref, dict):
        _refuse()
    uid = report_ref.get("user")
    number = report_ref.get("n")
    _check_id(uid)
    if not _is_int(number) or number < 1:
        _refuse()
    me = _admin_me(store, session_user, admin_emails, None)
    with store.locked():
        if store.get(uid) is None:
            _refuse()
        records = _read_reports(store, uid)
        if number > len(records):
            _refuse()
        title = _queue_title(records[number - 1]["kind"], records[number - 1]["text"])
        if records[number - 1]["state"] != "new":
            _refuse()
    try:
        queue_id = queue_add(title)
    except Exception:  # noqa: BLE001  a failing writer changes nothing
        raise accounts.AccountsError(HANDOFF_FAILED)
    if not isinstance(queue_id, str) or _QUEUE_ID_RE.fullmatch(queue_id) is None:
        raise accounts.AccountsError(HANDOFF_FAILED)
    with store.locked():
        records = _read_reports(store, uid)
        if number > len(records) or records[number - 1]["state"] != "new":
            _refuse()
        records[number - 1]["state"] = "queued"
        records[number - 1]["queue_id"] = queue_id
        _write_reports(store, uid, records)
        store.append_audit({"who": me["id"], "what": "reports", "user": uid, "when": None})
        return {**records[number - 1], "user": uid}
