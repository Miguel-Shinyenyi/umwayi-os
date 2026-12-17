"""Users and user accounts, part 7: linked tools (muse try 8).

Pure code: no network, and no clock except a passed `now`. A user links
the tools they use (google, github, vercel, neon, other). A tool account
may differ from the sign in account. Each link is one connection record
per user and tool, stored under the user's folder in `tools.json`.

A record holds the tool name, the account label the user typed, a state
of unverified or verified, and a `secret_ref`: a name into the HOST's
secret store where the host keeps the token. The value never passes
through this module. No record ever holds a token. For `other` the record
also holds a short tool name the user typed.

Verification is a proof call with the user's own token to the tool's own
whoami endpoint. The proof itself is injected: `verify` takes a `prove`
function that makes that call and returns `{"ok", "account"}`. The real
prover is wired in part 10. Tests pass fakes. This module holds no network
of its own. It only holds the WHOAMI table below as pure data: per tool
the endpoint URL, the response field that names the account, and the
header style. The part 10 prover reads this table to make its calls.

Isolation follows part 1. Every function takes the session user first.
Writes are the owner's only. An admin read of another user's tools appends
one audit entry (what "get_user", like the chat reusing "get_project", so
the part 1 audit set stays closed) that the named user reads through
`audit_for`. Every refusal but the secret guard and the verify line
carries the part 1 fixed line with no detail. Token shaped text is refused
with the part 4 secret line through the part 4 check itself. A failed
proof is refused with one fixed line. Corrupt files fail closed.
"""

from __future__ import annotations

import json
import re

from umwayi import accounts
from umwayi import accountchat
from umwayi import fsutil

__all__ = [
    "MAX_ACCOUNT_CHARS",
    "MAX_LABEL_CHARS",
    "MAX_NAME_CHARS",
    "MAX_PER_TOOL",
    "MAX_TOOLS",
    "REFUSED",
    "SECRET_REFUSED",
    "STATES",
    "TOOLS",
    "VERIFY_REFUSED",
    "WHOAMI",
    "link",
    "list_tools",
    "unlink",
    "verify",
]

TOOLS = ("google", "github", "vercel", "neon", "other")
STATES = ("unverified", "verified")
MAX_TOOLS = 16
MAX_PER_TOOL = 3
MAX_LABEL_CHARS = 80
MAX_NAME_CHARS = 40
MAX_ACCOUNT_CHARS = 80

REFUSED = accounts.REFUSED
SECRET_REFUSED = accountchat.SECRET_REFUSED
VERIFY_REFUSED = "The tool could not be verified."

_REF_RE = re.compile(r"[a-z0-9._-]{1,64}")
_UID_RE = re.compile(r"[0-9a-f]{16}")

# Pure data for the part 10 prover: per tool the whoami endpoint URL, the
# response field that names the account (first hit wins), and the header
# style. `other` has no endpoint, so its proof is always refused here.
# The vercel and neon fields are the most defensible guess from the public
# docs, not a checked fact. See the report.
WHOAMI = {
    "google": {
        "url": "https://openidconnect.googleapis.com/v1/userinfo",
        "account": ("email",),
        "auth": "Bearer",
    },
    "github": {
        "url": "https://api.github.com/user",
        "account": ("login",),
        "auth": "Bearer",
    },
    "vercel": {
        "url": "https://api.vercel.com/v2/user",
        "account": ("user.username", "user.email"),
        "auth": "Bearer",
    },
    "neon": {
        "url": "https://console.neon.tech/api/v2/users/me",
        "account": ("login", "email"),
        "auth": "Bearer",
    },
    "other": None,
}


def _refuse():
    """Refuse with the part 1 fixed line and no detail."""
    raise accounts.AccountsError(REFUSED)


def _refuse_verify():
    """Refuse a failed proof with one fixed line and no detail."""
    raise accounts.AccountsError(VERIFY_REFUSED)


def _has_control_chars(value: str) -> bool:
    return any(ord(char) < 0x20 or ord(char) == 0x7F for char in value)


def _check_uid(uid) -> str:
    """The user id when it is a plain 16 hex id, else a refusal before any path."""
    if not isinstance(uid, str) or _UID_RE.fullmatch(uid) is None:
        _refuse()
    return uid


def _check_tool(tool) -> str:
    if tool not in TOOLS:
        _refuse()
    return tool


def _check_label(label) -> str:
    if not isinstance(label, str):
        _refuse()
    if not label.strip() or len(label) > MAX_LABEL_CHARS:
        _refuse()
    if _has_control_chars(label):
        _refuse()
    return label


def _check_name(name) -> str:
    if not isinstance(name, str):
        _refuse()
    if not name.strip() or len(name) > MAX_NAME_CHARS:
        _refuse()
    if _has_control_chars(name):
        _refuse()
    return name


def _check_secret_ref(secret_ref) -> str:
    if not isinstance(secret_ref, str):
        _refuse()
    if _REF_RE.fullmatch(secret_ref) is None:
        _refuse()
    return secret_ref


def _check_account_name(value) -> str:
    """The account name a tool answered, when it is storable, else a refusal."""
    if not isinstance(value, str):
        _refuse()
    if not value.strip() or len(value) > MAX_ACCOUNT_CHARS:
        _refuse()
    if _has_control_chars(value):
        _refuse()
    return value


def _is_record(obj) -> bool:
    if not isinstance(obj, dict):
        return False
    if obj.get("tool") not in TOOLS:
        return False
    try:
        _check_label(obj.get("label"))
        _check_secret_ref(obj.get("secret_ref"))
    except accounts.AccountsError:
        return False
    if obj.get("tool") == "other":
        try:
            _check_name(obj.get("name"))
        except accounts.AccountsError:
            return False
    elif "name" in obj:
        return False
    if obj.get("state") not in STATES:
        return False
    account = obj.get("account")
    if account is not None:
        try:
            _check_account_name(account)
        except accounts.AccountsError:
            return False
    if "verified_at" not in obj or "added" not in obj:
        return False
    return True


def _me(store: accounts.Store, actor, now) -> dict:
    """The stored record for the session user, through part 1's own read."""
    uid = actor.get("id") if isinstance(actor, dict) else None
    return accounts.get_user(store, actor, uid, now)


def _read_tools(store: accounts.Store, uid: str) -> list:
    """Every validated tool record for uid, oldest first. Callers hold the lock."""
    try:
        data = fsutil.read_regular(store.tools_path(uid), accounts.MAX_FILE_BYTES)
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
    seen = set()
    for record in obj:
        if not _is_record(record):
            _refuse()
        key = (record["tool"], record["label"])
        if key in seen:
            _refuse()
        seen.add(key)
    return obj


def _write_tools(store: accounts.Store, uid: str, records: list) -> None:
    """Write the tool records atomically. Callers hold the lock."""
    path = store.tools_path(uid)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = (
            json.dumps(records, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        ).encode("utf-8")
    except (TypeError, ValueError):
        _refuse()
    if len(data) > accounts.MAX_FILE_BYTES:
        _refuse()
    fsutil.atomic_write(path, data)


def link(store, session_user, tool, label, secret_ref, now, name=None) -> dict:
    """Link a tool for the session user. The record starts unverified.

    `secret_ref` only names where the host keeps the token. The value never
    passes through here. Text that looks like a token is refused with the
    part 4 secret line and nothing is stored. `name` is required for
    `other` and refused for the rest. A duplicate (tool, label), a fourth
    record for one tool, or a 17th record is refused with the part 1 line.

    Like parts 3 and 4, the session user is read before the locked block,
    so the part 1 read never nests inside this module's lock.
    """
    _check_tool(tool)
    _check_label(label)
    _check_secret_ref(secret_ref)
    accountchat._check_secret(label)
    accountchat._check_secret(secret_ref)
    if tool == "other":
        _check_name(name)
    elif name is not None:
        _refuse()
    me = _me(store, session_user, now)
    with store.locked():
        records = _read_tools(store, me["id"])
        if any(entry["tool"] == tool and entry["label"] == label for entry in records):
            _refuse()
        if sum(1 for entry in records if entry["tool"] == tool) >= MAX_PER_TOOL:
            _refuse()
        if len(records) >= MAX_TOOLS:
            _refuse()
        record = {
            "tool": tool,
            "label": label,
            "state": "unverified",
            "secret_ref": secret_ref,
            "account": None,
            "verified_at": None,
            "added": now,
        }
        if tool == "other":
            record["name"] = name
        _write_tools(store, me["id"], [*records, record])
        return dict(record)


def list_tools(store, session_user, uid=None, now=None) -> list:
    """The tool records for uid (the session user when uid is None).

    Another user's tools need role admin and append one audit entry (what
    "get_user") that the named user reads through `audit_for`. The audit
    stamp is `now`, which may be None like the part 4 poll read.

    Like parts 3 and 4, the session user is read before the locked block,
    so the part 1 read never nests inside this module's lock.
    """
    me = _me(store, session_user, now)
    if uid is None:
        target = me["id"]
    else:
        target = _check_uid(uid)
    with store.locked():
        if target != me["id"]:
            if me["role"] != "admin":
                _refuse()
            if store.get(target) is None:
                _refuse()
            store.append_audit(
                {"who": me["id"], "what": "get_user", "user": target, "when": now}
            )
        return [dict(entry) for entry in _read_tools(store, target)]


def unlink(store, session_user, tool, label) -> dict:
    """Remove the session user's own record for (tool, label). Own only.

    Like parts 3 and 4, the session user is read before the locked block,
    so the part 1 read never nests inside this module's lock.
    """
    _check_tool(tool)
    if not isinstance(label, str):
        _refuse()
    me = _me(store, session_user, None)
    with store.locked():
        records = _read_tools(store, me["id"])
        kept = [
            entry
            for entry in records
            if not (entry["tool"] == tool and entry["label"] == label)
        ]
        if len(kept) == len(records):
            _refuse()
        removed = next(
            entry
            for entry in records
            if entry["tool"] == tool and entry["label"] == label
        )
        _write_tools(store, me["id"], kept)
        return dict(removed)


def verify(store, session_user, tool, label, now, prove) -> dict:
    """Prove the session user's own record for (tool, label) and flip it.

    `prove(tool, secret_ref)` makes the proof call with the user's own
    token to the tool's own whoami endpoint and returns `{"ok", "account"}`.
    A good proof flips the record to verified and stores the account name
    the tool answered (it may differ from the label: both are kept). A bad
    proof, a raising prover, or a bad shape leaves an unverified record
    unchanged and raises one fixed line. A verified record whose proof
    later fails is set back to unverified (account and stamp cleared) with
    the same line. `other` has no endpoint, so its proof is always refused.

    Like parts 3 and 4, the session user is read before the locked block,
    so the part 1 read never nests inside this module's lock.
    """
    if not callable(prove):
        _refuse()
    _check_tool(tool)
    if not isinstance(label, str):
        _refuse()
    me = _me(store, session_user, now)
    with store.locked():
        records = _read_tools(store, me["id"])
        found = next(
            (
                entry
                for entry in records
                if entry["tool"] == tool and entry["label"] == label
            ),
            None,
        )
        if found is None:
            _refuse()
        if WHOAMI.get(tool) is None:
            _refuse_verify()
        try:
            proof = prove(tool, found["secret_ref"])
        except Exception:  # noqa: BLE001  a failing prover refuses, with no detail
            proof = None
        account = None
        if isinstance(proof, dict) and proof.get("ok") is True:
            try:
                account = _check_account_name(proof.get("account"))
                accountchat._check_secret(account)
            except accounts.AccountsError:
                account = None
        if account is None:
            if found["state"] == "verified":
                found["state"] = "unverified"
                found["account"] = None
                found["verified_at"] = None
                _write_tools(store, me["id"], records)
            _refuse_verify()
        found["state"] = "verified"
        found["account"] = account
        found["verified_at"] = now
        _write_tools(store, me["id"], records)
        return dict(found)
