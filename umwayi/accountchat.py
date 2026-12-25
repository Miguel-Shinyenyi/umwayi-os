"""Users and user accounts, part 4: the project chat with the panel (muse try 8).

Pure code: no network, and no clock except a passed `now`. This module hangs
a conversation off a part 3 project. Each project keeps one JSON line per
message, so a page can show the history and a poll can fetch what is new. The
panel answers through an injected `panel_reply` function, so the fake in tests
and the real panel (the goal talk code, wired in part 10) are the same call.
A continued conversation updates the main goal through part 3 `save_goal`.

Layout under the root given to FileStore.open::

    <root>/accounts/<uid>/projects/<pid>/chat.jsonl      one JSON object per line
    <root>/accounts/<uid>/chat-rate.json                 the rolling rate stamps

A message holds n (1 based, gapless), role ("user", "panel" or "system"),
text, when (the passed `now`), and, for a panel message that saved a new main
goal, the `goal_version` the part 3 save produced.

Writes run under the part 1 store lock. Each message is appended as one full
JSON line with a single write followed by fsync, like the part 3 versions file
and the part 1 audit log. Readers re-read the whole file under the same lock
and refuse on any half line, so a crash mid write fails closed on the next
read instead of silently passing a torn line.

Isolation follows part 1. Every function takes the session user first. The
pid must sit in a project list (the caller's own for writes, any user's for
an admin read), so a path trick matches nothing and reaches no path. An admin
read of another user's chat appends one audit entry (what "get_project") that
the named user reads through `audit_for`. Writes stay owner only. Every
refusal but two carries the part 1 fixed line with no detail. The two own
lines are the full chat (`This chat is full for now.`) and the secret guard
(`That looks like a secret. ...`). Corrupt files fail closed.

The `send` `now` is seconds since the epoch (int or float). It stamps the
messages and drives the rate limit. `history` takes no clock: it reads only,
so an admin poll read is audited with when None.
"""

from __future__ import annotations

import json
import os
import re

from umwayi import accounts
from umwayi import accountagents
from umwayi import accountprojects as projects
from umwayi import fsutil

__all__ = [
    "CHAT_FULL",
    "MAX_CHAT_FILE_BYTES",
    "MAX_HISTORY",
    "MAX_MESSAGES",
    "MAX_MESSAGE_BYTES",
    "MAX_RATE_FILE_BYTES",
    "PANEL_FAILED",
    "RATE_MAX",
    "RATE_WINDOW_S",
    "REFUSED",
    "SECRET_REFUSED",
    "history",
    "send",
]

MAX_MESSAGE_BYTES = 8 * 1024
MAX_MESSAGES = 2000
MAX_HISTORY = 200
RATE_MAX = 30
RATE_WINDOW_S = 60
MAX_CHAT_FILE_BYTES = 24 * 1024 * 1024
MAX_RATE_FILE_BYTES = 64 * 1024

REFUSED = accounts.REFUSED
CHAT_FULL = "This chat is full for now."
SECRET_REFUSED = (
    "That looks like a secret. It was not saved. "
    "Keep secrets in the host's settings."
)
PANEL_FAILED = "The panel could not answer. Nothing was changed."

_ROLES = ("user", "panel", "system")
_PID_RE = re.compile(r"[0-9a-f]{16}")

# The shapes below are built from pieces so this file holds no literal secret
# shape. A guard test fails if one appears under umwayi/.
_GOOGLE_PREFIX = "GOC" + "SPX-"
_KEY_OPEN = "-----" + "BEGIN"
_KEY_CLOSE = "PRIVATE " + "KEY" + "-----"
_SECRET_RES = (
    re.compile(re.escape(_GOOGLE_PREFIX) + r"[A-Za-z0-9_\-]{4,}"),
    re.compile(r"ghp_[A-Za-z0-9]{8,}"),
    re.compile(r"github_pat_[A-Za-z0-9_]{8,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{18,}"),
    re.compile(r"(?i)authorization\s*:\s*bearer\s+\S+"),
    re.compile(re.escape(_KEY_OPEN) + r"[ A-Z0-9\-]*" + re.escape(_KEY_CLOSE)),
    re.compile(r"AKIA[0-9A-Z]{16}"),
)


def _refuse():
    """Refuse with the part 1 fixed line and no detail."""
    raise accounts.AccountsError(REFUSED)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _is_stamp(value) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool))


def clock(now) -> float:
    """The passed `now` as seconds. Anything else is refused fail closed."""
    if not _is_stamp(now):
        _refuse()
    return float(now)


def _check_pid(pid) -> str:
    """The pid when it is a plain 16 hex id, else a refusal before any path."""
    if not isinstance(pid, str) or _PID_RE.fullmatch(pid) is None:
        _refuse()
    return pid


def check_text(text) -> str:
    """The message text when its shape holds, else a refusal.

    The text is a str with at least one non blank char, at most 8 KiB, and no
    control characters except newline and tab. Multiline chat text stays
    usable, while blank and binary text is refused.
    """
    if not isinstance(text, str):
        _refuse()
    if not text.strip():
        _refuse()
    if len(text.encode("utf-8")) > MAX_MESSAGE_BYTES:
        _refuse()
    for char in text:
        code = ord(char)
        if code == 0x7F or (code < 0x20 and char not in ("\n", "\t")):
            _refuse()
    return text


def check_secret(text: str) -> None:
    """Refuse text that looks like a secret. Such text is never stored."""
    for shaped in _SECRET_RES:
        if shaped.search(text):
            raise accounts.AccountsError(SECRET_REFUSED)


def _me(store: accounts.Store, actor, now) -> dict:
    """The stored record for the session user, through part 1's own read."""
    uid = actor.get("id") if isinstance(actor, dict) else None
    return accounts.get_user(store, actor, uid, now)


def _check_message(obj, n: int) -> dict:
    """The stored message when its shape holds, else a refusal.

    Each line numbers one past the last, so a planted or half written line
    fails closed. A panel line may carry a `goal_version` of at least 1.
    """
    if (
        not isinstance(obj, dict)
        or not _is_int(obj.get("n"))
        or obj.get("n") != n
        or obj.get("role") not in _ROLES
        or not isinstance(obj.get("text"), str)
        or "when" not in obj
    ):
        _refuse()
    check_text(obj["text"])
    version = obj.get("goal_version")
    if version is not None and (not _is_int(version) or version < 1):
        _refuse()
    if obj["role"] != "panel" and version is not None:
        _refuse()
    return obj


def read_chat(store: accounts.Store, uid: str, pid: str) -> list:
    """Every validated message, oldest first. Callers hold the lock."""
    try:
        data = fsutil.read_regular(
            store.project_dir(uid, pid) / "chat.jsonl", MAX_CHAT_FILE_BYTES
        )
    except FileNotFoundError:
        return []
    except OSError:
        _refuse()
    try:
        text = data.decode("utf-8")
    except ValueError:
        _refuse()
    messages = []
    for line in text.split("\n"):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            _refuse()
        messages.append(_check_message(obj, len(messages) + 1))
    return messages


def append_message(store: accounts.Store, uid: str, pid: str, message: dict) -> None:
    """Append one message line under the store lock. Callers hold the lock."""
    folder = store.project_dir(uid, pid)
    folder.mkdir(parents=True, exist_ok=True)
    line = json.dumps(message, ensure_ascii=False, sort_keys=True) + "\n"
    with open(folder / "chat.jsonl", "a", encoding="utf-8") as handle:
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())


def _user_dir(store: accounts.Store, uid: str):
    """The `<root>/accounts/<uid>/` folder, through the store interface."""
    return store.project_dir(uid, uid).parent.parent


def read_rate(store: accounts.Store, uid: str) -> list:
    """The stored rate stamps. A missing file reads as no stamps.

    Callers hold the lock. A corrupt file fails closed: the limit cannot be
    checked, so the send is refused instead of running uncounted.
    """
    path = _user_dir(store, uid) / "chat-rate.json"
    try:
        data = fsutil.read_regular(path, MAX_RATE_FILE_BYTES)
    except FileNotFoundError:
        return []
    except OSError:
        _refuse()
    try:
        obj = json.loads(data.decode("utf-8"))
    except ValueError:
        _refuse()
    if not isinstance(obj, list) or any(
        not _is_stamp(entry) for entry in obj
    ):
        _refuse()
    return [float(entry) for entry in obj]


def write_rate(store: accounts.Store, uid: str, stamps: list) -> None:
    """Write the rate stamps atomically. Callers hold the lock."""
    path = _user_dir(store, uid) / "chat-rate.json"
    try:
        data = (
            json.dumps(stamps, ensure_ascii=False, sort_keys=True) + "\n"
        ).encode("utf-8")
    except (TypeError, ValueError):
        _refuse()
    fsutil.atomic_write(path, data)


def check_reply(reply):
    """The (text, goal) of a panel reply, or None for a bad shape.

    A good reply is a dict with a message shaped `text` and a `goal` that is
    missing, None, or a str. A blank goal counts as no goal.
    """
    if not isinstance(reply, dict):
        return None
    try:
        check_text(reply.get("text"))
    except accounts.AccountsError:
        return None
    goal = reply.get("goal", None)
    if goal is not None and not isinstance(goal, str):
        return None
    if isinstance(goal, str) and not goal:
        goal = None
    return reply["text"], goal


def store_reply(store: accounts.Store, uid: str, pid: str, role, text, now,
                 goal_version=None) -> dict:
    """Append one panel or system message and return it. Callers hold no lock."""
    with store.locked():
        messages = read_chat(store, uid, pid)
        if len(messages) >= MAX_MESSAGES:
            raise accounts.AccountsError(CHAT_FULL)
        message = {"n": len(messages) + 1, "role": role, "text": text, "when": now}
        if goal_version is not None:
            message["goal_version"] = goal_version
        _check_message(message, len(messages) + 1)
        append_message(store, uid, pid, message)
        return message


def history(store: accounts.Store, session_user, pid, after=0, limit=50) -> dict:
    """The messages with n past `after`, oldest first, plus `last_n`.

    At most `limit` messages are returned (50 by default, 200 at most), so a
    page polls with the last seen n as `after`. An admin read of another
    user's chat is audited with what `get_project` and stays visible to that
    user through `audit_for`. This call takes no clock, so the audit stamp for
    an admin poll read is None.
    """
    if not _is_int(after) or after < 0:
        _refuse()
    if not _is_int(limit):
        _refuse()
    shown = max(0, min(limit, MAX_HISTORY))
    _check_pid(pid)
    record = projects.get_project(store, session_user, pid, None)
    with store.locked():
        messages = read_chat(store, record["owner"], pid)
    picked = [found for found in messages if found["n"] > after][:shown]
    last_n = messages[-1]["n"] if messages else 0
    return {"messages": picked, "last_n": last_n}


def send(store: accounts.Store, session_user, pid, text, now, panel_reply) -> dict:
    """Send one user message and store the panel reply. Returns what was stored.

    The user message is stored first, then `panel_reply` runs with a context
    of {"project", "outline", "goal", "recent", "blocked_agents"}: the project name, the part 3
    outline, the current main goal text (or None), and the last 10 messages
    with the new one last. Only the owner sends: an admin send to another
    user's project is refused, like part 3 writes.

    When the panel function raises or returns a bad shape, one system message
    (`The panel could not answer. Nothing was changed.`) is stored and
    returned; the user message stays. When the reply carries a `goal` that
    differs from the current one, it is saved through part 3 `save_goal` and
    the new version number is kept on the panel message. An identical goal
    saves nothing and the panel message carries no version. When the save is
    refused (an oversize goal), the panel message is stored without a version
    and one system message with the fixed refusal line follows it; the call
    returns the system message and the goal is unchanged.
    """
    tick = clock(now)
    _check_pid(pid)
    me = _me(store, session_user, now)
    check_text(text)
    check_secret(text)
    with store.locked():
        own = store.get_projects(me["id"])
        if not any(entry["id"] == pid for entry in own):
            _refuse()
        messages = read_chat(store, me["id"], pid)
        stamps = [entry for entry in read_rate(store, me["id"])
                  if tick - RATE_WINDOW_S < entry <= tick]
        if len(stamps) >= RATE_MAX:
            raise accounts.AccountsError(accounts.RATE_LIMITED)
        if len(messages) >= MAX_MESSAGES:
            raise accounts.AccountsError(CHAT_FULL)
        user_message = {
            "n": len(messages) + 1,
            "role": "user",
            "text": text,
            "when": now,
        }
        append_message(store, me["id"], pid, user_message)
        write_rate(store, me["id"], [*stamps, tick])
    record = projects.get_project(store, session_user, pid, now)
    outline = projects.project_outline(store, session_user, pid, now)
    with store.locked():
        fresh = read_chat(store, me["id"], pid)
    context = {
        "project": record["name"],
        "outline": outline,
        "goal": record["goal"],
        "recent": fresh[-10:],
        "blocked_agents": accountagents.blocked_for(store, me["id"], pid),
    }
    try:  # G-0682c: the work folder, so the chat can absorb a project with code and carry an agreed goal to main-goal.md
        context["work_root"] = str(projects.project_root(store, session_user, pid))
    except Exception:  # noqa: BLE001  a folder that cannot be made is a chat with no file bridge
        context["work_root"] = None
    try:
        reply = panel_reply(context)
    except Exception:
        reply = None
    checked = check_reply(reply)
    if checked is None:
        return store_reply(store, me["id"], pid, "system", PANEL_FAILED, now)
    reply_text, goal = checked
    if goal is None or goal == record["goal"]:
        return store_reply(store, me["id"], pid, "panel", reply_text, now)
    try:
        version = projects.save_goal(store, session_user, pid, goal, now)
    except accounts.AccountsError:
        store_reply(store, me["id"], pid, "panel", reply_text, now)
        return store_reply(store, me["id"], pid, "system", REFUSED, now)
    return store_reply(
        store, me["id"], pid, "panel", reply_text, now, goal_version=version
    )
