"""Q-0806: the admin sees umwayi-os itself as a live, interactive self building project.

The admin account shows umwayi-os as one more project, read from its own work folder, with the data the folder
holds: the board, the goal tree, the queue (every row, the private ones too), the driver, the day's calls, the open
pull requests, the last panel replies. The admin may add a queue task and talk with the panel from the page.
Everything else stays in the command line: this module has no function to approve a goal, mark one merged, stop or
run one, answer a queue row, seal the logbook or merge a pull request, and the routes name none.

Two sources, chosen by what the wiring puts on `ctx`:
  `ctx.self_root`   a folder. The page reads it live: queue.md, `.umwayi/goals`, `.umwayi/goal-tree.json`,
                    `main-goal.md`, and an optional `.umwayi/selfview-extra.json` (driver, calls, pull requests).
  `ctx.self_state`  a file `selfstate.json` that `deploy/selfstate.py` rewrites every 10 seconds from inside the
                    running slice. The web app cannot read a running container's disk, so it reads this file. The
                    file carries its own `written` stamp: older than 60 seconds reads as "the self build is not
                    running", with the age, and the last data stays visible.
Neither set: every route answers the fixed line `NOT_CONNECTED`.

Admin only. The admin check runs first, so a user who is not the admin learns nothing, not even whether the self
project is connected. Every successful read or send is one audit entry (`self_view`). Private items travel over
HTTPS to whoever holds the admin session: the limits page says so.

Pure code: no network, never starts a program, no clock (`now` is passed). The chat of the self project lives in the
admin's own account folder under a reserved id that is not in the project list, so the self project never shows
in anybody's project list.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from umwayi import accountboard
from umwayi import accountchat
from umwayi import accounts
from umwayi import fsutil

__all__ = [
    "FRESH_S",
    "NOT_CONNECTED",
    "NOT_RUNNING",
    "SELF_NAME",
    "SELF_PID",
    "UNREADABLE",
    "STATE_FILE",
    "add_task",
    "board",
    "bundle_of_root",
    "chat_history",
    "chat_send",
    "connected",
    "mindmap",
    "state",
]

REFUSED = accounts.REFUSED
NOT_CONNECTED = "The self project is not connected."
NOT_RUNNING = "The self build is not running."
UNREADABLE = "The self state could not be read."
STATE_FILE = "selfstate.json"
EXTRA_FILE = ".umwayi/selfview-extra.json"
MAX_STATE_BYTES = 1024 * 1024
MAX_EXTRA_BYTES = 64 * 1024
MAX_GOAL_BYTES = 64 * 1024
FRESH_S = 60
SELF_PID = "5e1f5e1f5e1f5e1f"  # the reserved chat id: a plain 16 hex id that is never in a project list
SELF_NAME = "umwayi-os (self)"
SELF_MODULE = "umwayi-os"
MAX_QUEUE = 400
MAX_TITLE = 200
GOAL_CHARS = 2000
NOTE_CHARS = 600
MAX_PRS = 30
MAX_BUDGET_LINES = 12
LINE_CHARS = 200
CHAT_SHOWN = 5


def _refuse():
    raise accounts.AccountsError(REFUSED)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _cut(value, limit: int) -> str:
    return value[:limit] if isinstance(value, str) else ""


def _admin_module(ctx):
    mod = getattr(ctx, "admin", None)
    if mod is None:
        from umwayi import accountadmin

        mod = accountadmin
    return mod


def _folder(value):
    """The folder as a Path when it is a real folder (never a link), else None."""
    if not isinstance(value, (str, os.PathLike)):
        return None
    path = Path(value)
    if os.path.islink(path) or not os.path.isdir(path):
        return None
    return path


def _file(value):
    """The state file as a Path when it is a regular file (never a link), else None."""
    if not isinstance(value, (str, os.PathLike)):
        return None
    path = Path(value)
    if os.path.islink(path) or not os.path.isfile(path):
        return None
    return path


def connected(ctx) -> bool:
    return _folder(getattr(ctx, "self_root", None)) is not None or _file(getattr(ctx, "self_state", None)) is not None


def _gate(ctx, store, actor, now) -> dict:
    """The admin record, else the part 1 refusal. Then the connection, then one audit entry."""
    me = _admin_module(ctx).require_admin(store, actor, ctx.admin_emails, now)
    if not connected(ctx):
        raise accounts.AccountsError(NOT_CONNECTED)
    store.append_audit({"who": me["id"], "what": "self_view", "user": me["id"], "when": now})
    return me


# ---------------------------------------------------------------- the clean up of what a file says


def _clean_pr(entry):
    if not isinstance(entry, dict) or not _is_int(entry.get("n")) or entry["n"] < 0:
        return None
    return {"n": entry["n"], "title": _cut(entry.get("title"), 120), "state": _cut(entry.get("state"), 20)}


def _clean_extras(obj) -> dict:
    """The extras block (driver, calls, pull requests, budget lines) with every field typed and cut."""
    if not isinstance(obj, dict):
        obj = {}
    prs = obj.get("prs")
    if isinstance(prs, list):
        cleaned = [pr for pr in (_clean_pr(entry) for entry in prs[:MAX_PRS]) if pr is not None]
    else:
        cleaned = _cut(prs, 80) or None
    lines = obj.get("budget_lines")
    lines = [_cut(line, LINE_CHARS) for line in lines[:MAX_BUDGET_LINES] if isinstance(line, str)] if isinstance(lines, list) else []
    driver = obj.get("driver")
    calls = obj.get("calls_today")
    limit = obj.get("calls_limit")
    return {
        "driver": driver if driver in ("running", "stopped") else "unknown",
        "calls_today": calls if _is_int(calls) and calls >= 0 else None,
        "calls_limit": limit if _is_int(limit) and limit >= 0 else None,
        "prs": cleaned,
        "budget_lines": lines,
        "inbox": [
            {"title": _cut(item.get("title"), MAX_TITLE), "result": _cut(item.get("result"), 40)}
            for item in obj.get("inbox", [])[:20]
            if isinstance(item, dict)
        ]
        if isinstance(obj.get("inbox"), list)
        else [],
    }


def _read_json(path, limit):
    """The parsed JSON of a regular file, or None when it cannot be read."""
    if os.path.islink(path):
        return None
    try:
        raw = fsutil.read_regular(Path(path), limit)
        return json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None


def _queue_view(work) -> list:
    """Every queue row, newest first, the private ones too (the admin sees all)."""
    rows_by_id, _unreadable = accountboard._read_rows(work)
    ordered = sorted(rows_by_id.values(), key=lambda row: row.id, reverse=True)[:MAX_QUEUE]
    return [
        {
            "id": row.id,
            "kind": _cut(row.kind, 20),
            "title": _cut(row.title, MAX_TITLE),
            "status": _cut(row.status, 20),
            "recommendation": _cut(row.recommendation, NOTE_CHARS),
            "answer": _cut(row.answer, NOTE_CHARS),
        }
        for row in ordered
    ]


def _goal_text(work):
    path = work / "main-goal.md"
    if os.path.islink(path) or not os.path.isfile(path):
        return None
    try:
        raw = fsutil.read_regular(path, MAX_GOAL_BYTES)
        return raw.decode("utf-8")[:GOAL_CHARS]
    except (OSError, UnicodeDecodeError):
        return None


def _modules_of(work, goal) -> list:
    """One module: the tree's own module name when a tree exists, else the plain project module."""
    try:
        tree = accountboard._read_tree(work)
    except accounts.AccountsError:
        tree = None
    name = tree["module"] if tree is not None else SELF_MODULE
    first = (goal or "").split("\n")[0][: accountboard.MAX_TITLE_CHARS]
    return [{"id": name, "name": name, "state": "active", "main_goal_first_line": first}]


def _from_root(work, extras=None, written=None) -> dict:
    """The whole bundle of a live folder: state, board, mind map. `extras` and `written` are given by the publisher."""
    goal = _goal_text(work)
    brd = accountboard.board_of_root(work, SELF_NAME)
    extras = _clean_extras(extras if extras is not None else _read_json(work / EXTRA_FILE, MAX_EXTRA_BYTES))
    try:
        mind = accountboard.mindmap_of_root(work, SELF_NAME, _modules_of(work, goal))
    except accounts.AccountsError:
        mind = {"project": SELF_NAME, "modules": [], "error": UNREADABLE}
    return {
        "written": written,
        "state": {"goal": goal, "queue": _queue_view(work), "extras": extras},
        "board": brd,
        "mindmap": mind,
    }


def _from_file(path):
    """The bundle of the published file, or None when the file cannot be used."""
    obj = _read_json(path, MAX_STATE_BYTES)
    if not isinstance(obj, dict):
        return None
    written = obj.get("written")
    inner = obj.get("state")
    brd = obj.get("board")
    mind = obj.get("mindmap")
    if not (isinstance(written, (int, float)) and not isinstance(written, bool)):
        return None
    if not (isinstance(inner, dict) and isinstance(brd, dict) and isinstance(mind, dict)):
        return None
    if not isinstance(brd.get("tasks"), list) or not isinstance(mind.get("modules"), list):
        return None
    queue = inner.get("queue")
    clean_queue = []
    if isinstance(queue, list):
        for row in queue[:MAX_QUEUE]:
            if isinstance(row, dict):
                clean_queue.append(
                    {
                        "id": _cut(row.get("id"), 12),
                        "kind": _cut(row.get("kind"), 20),
                        "title": _cut(row.get("title"), MAX_TITLE),
                        "status": _cut(row.get("status"), 20),
                        "recommendation": _cut(row.get("recommendation"), NOTE_CHARS),
                        "answer": _cut(row.get("answer"), NOTE_CHARS),
                    }
                )
    goal = inner.get("goal")
    return {
        "written": float(written),
        "state": {
            "goal": _cut(goal, GOAL_CHARS) if isinstance(goal, str) else None,
            "queue": clean_queue,
            "extras": _clean_extras(inner.get("extras")),
        },
        "board": brd,
        "mindmap": mind,
    }


def _bundle(ctx, now):
    """(bundle, live, age_s, running, message). A live folder has no age. A file older than FRESH_S is not running."""
    root = _folder(getattr(ctx, "self_root", None))
    if root is not None:
        return _from_root(root), True, None, None, None
    reload = getattr(ctx, "self_reload", None)
    if callable(reload):
        try:
            reload()  # a shared Volume shows a newer file only after a reload
        except Exception:  # noqa: BLE001  a failed reload reads the file as it is
            pass
    path = _file(getattr(ctx, "self_state", None))
    found = _from_file(path) if path is not None else None
    if found is None:
        return None, False, None, False, UNREADABLE
    age = max(0, int(float(now) - found["written"]))
    if age > FRESH_S:
        return found, False, age, False, NOT_RUNNING
    return found, False, age, True, None


def bundle_of_root(work, extras=None, written=None) -> dict:
    """The published bundle of a work folder, for `deploy/selfstate.py`: the same read model the live page uses."""
    return _from_root(Path(work), extras=extras, written=written)


# ---------------------------------------------------------------- the routes' functions


def state(ctx, store, actor, now) -> dict:
    """The strip and the lists of the self page. Live mode has no age; a published file has one."""
    me = _gate(ctx, store, actor, now)
    found, live, age, running, message = _bundle(ctx, now)
    out = {
        "name": SELF_NAME,
        "mode": "live" if live else "published",
        "age_s": age,
        "running": running,
        "message": message,
        "chat": _chat_tail(store, me["id"]),
    }
    if found is None:
        out.update({"goal": None, "queue": [], "counts": {}, "driver": "unknown", "calls_today": None,
                    "calls_limit": None, "prs": None, "budget_lines": [], "inbox": []})
        return out
    inner = found["state"]
    extras = inner["extras"]
    if running is None:
        running = extras["driver"] == "running" if extras["driver"] != "unknown" else None
        out["running"] = running
    out.update(
        {
            "goal": inner["goal"],
            "queue": inner["queue"],
            "counts": found["board"].get("counts", {}),
            "driver": extras["driver"],
            "calls_today": extras["calls_today"],
            "calls_limit": extras["calls_limit"],
            "prs": extras["prs"],
            "budget_lines": extras["budget_lines"],
            "inbox": extras["inbox"],
        }
    )
    return out


def board(ctx, store, actor, now) -> dict:
    _gate(ctx, store, actor, now)
    found, _live, _age, _running, _message = _bundle(ctx, now)
    if found is None:
        raise accounts.AccountsError(UNREADABLE)
    return found["board"]


def mindmap(ctx, store, actor, now) -> dict:
    _gate(ctx, store, actor, now)
    found, _live, _age, _running, _message = _bundle(ctx, now)
    if found is None:
        raise accounts.AccountsError(UNREADABLE)
    return found["mindmap"]


def _check_title(title) -> str:
    if not isinstance(title, str):
        _refuse()
    clean = title.strip()
    if not clean or len(clean) > MAX_TITLE or "|" in clean:
        _refuse()
    for char in clean:
        if ord(char) < 0x20 or ord(char) == 0x7F:
            _refuse()
    accountchat._check_secret(clean)
    return clean


def add_task(ctx, store, actor, title, now) -> dict:
    """Queue one task row through the queue's own add (`ctx.self_queue_add(title)`), never a raw command.

    The title is at most 200 chars, has no `|` and no control character, and is refused when it looks like a secret.
    A refused call or a failing add answers the fixed line and changes nothing. The page cannot answer, close or
    approve anything: only `queue add --kind task --if-not-open` is reachable from here.
    """
    me = _gate(ctx, store, actor, now)
    clean = _check_title(title)
    adder = getattr(ctx, "self_queue_add", None)
    if not callable(adder):
        raise accounts.AccountsError(NOT_CONNECTED)
    try:
        result = adder(clean)
    except Exception:
        _refuse()
    if not isinstance(result, str) or not result or len(result) > 40:
        _refuse()
    return {"title": clean, "result": result, "by": me["id"]}


# ---------------------------------------------------------------- the chat of the self project


def _chat_tail(store, uid) -> list:
    with store.locked():
        try:
            messages = accountchat._read_chat(store, uid, SELF_PID)
        except accounts.AccountsError:
            return []
    return messages[-CHAT_SHOWN:]


def chat_history(ctx, store, actor, now, after=0, limit=50) -> dict:
    me = _gate(ctx, store, actor, now)
    if not _is_int(after) or after < 0 or not _is_int(limit):
        _refuse()
    shown = max(0, min(limit, accountchat.MAX_HISTORY))
    with store.locked():
        messages = accountchat._read_chat(store, me["id"], SELF_PID)
    picked = [found for found in messages if found["n"] > after][:shown]
    return {"messages": picked, "last_n": messages[-1]["n"] if messages else 0}


def chat_send(ctx, store, actor, text, now) -> dict:
    """One user message and the panel reply, kept in the admin's own folder under the reserved id.

    The same checks as a project chat: the text shape, the secret refusal, the rate window, the full chat. The panel
    function is `ctx.panel_reply`, so the data rule of the wiring applies: a helper on a free route never receives
    this text. A reply goal is ignored here: the self project's goal is `main-goal.md`, which only the owner changes.
    """
    me = _gate(ctx, store, actor, now)
    tick = accountchat._clock(now)
    accountchat._check_text(text)
    accountchat._check_secret(text)
    uid = me["id"]
    with store.locked():
        messages = accountchat._read_chat(store, uid, SELF_PID)
        stamps = [entry for entry in accountchat._read_rate(store, uid)
                  if tick - accountchat.RATE_WINDOW_S < entry <= tick]
        if len(stamps) >= accountchat.RATE_MAX:
            raise accounts.AccountsError(accounts.RATE_LIMITED)
        if len(messages) >= accountchat.MAX_MESSAGES:
            raise accounts.AccountsError(accountchat.CHAT_FULL)
        accountchat._append_message(
            store, uid, SELF_PID, {"n": len(messages) + 1, "role": "user", "text": text, "when": now}
        )
        accountchat._write_rate(store, uid, [*stamps, tick])
        fresh = accountchat._read_chat(store, uid, SELF_PID)
    found, _live, _age, _running, _message = _bundle(ctx, now)
    goal = found["state"]["goal"] if found is not None else None
    context = {
        "project": SELF_NAME,
        "outline": {"project": SELF_NAME, "modules": []},
        "goal": goal,
        "recent": fresh[-10:],
        "blocked_agents": [],
    }
    try:
        reply = ctx.panel_reply(context)
    except Exception:
        reply = None
    checked = accountchat._check_reply(reply)
    if checked is None:
        return accountchat._store_reply(store, uid, SELF_PID, "system", accountchat.PANEL_FAILED, now)
    return accountchat._store_reply(store, uid, SELF_PID, "panel", checked[0], now)
