"""Users and user accounts, part 10: the web routes (muse try 8).

Pure code: no network, no clock except a passed `now`, no modal, no secret.
`dispatch` serves every row of `docs/accounts-routes.md` and holds no account
logic of its own: each route calls its part 1 to 9 function and maps that
function's fixed line to a status. Part 9 (`umwayi/accountadmin.py`) is
built in parallel: `dispatch` never imports it directly but calls it through
`ctx.admin`, which the real wiring sets to that module and tests set to a
fake with the same four function names. The import below stays lazy so this
module loads with part 9 absent.

`ctx` is an object the wiring builds with: `store`, `admin_emails`,
`session_key` (bytes), `client_id`, `google_keys` (a callable returning the
key list), `panel_reply` (the injected function of part 4), `prove` (the
injected proof function of part 7), `queue_add` (part 8), `static` (a mapping
of page path to bytes), and `admin` (the part 9 module or a fake).

Errors are JSON `{"error": "<the module's fixed line>"}`. The status follows
the exception or the line: `AuthRefused` is 401; an `AccountsError` with a
content line (the part 4 secret line, the empty report line, the failed proof
line, the failed handoff line) is 400; every other `AccountsError` is 403,
because parts 1 to 9 deliberately use one fixed line for a bad id, another
user's data, a path trick, a corrupt or oversize file, a full chat, a full
project list, and a passed rate window alike, so a missing thing reads as
forbidden rather than as 404. A not-your-project line is therefore 403, not
404. Route level faults (bad JSON, a missing field, a bad path or query
value) are 400 with the part 1 fixed line; a body past 64 KiB is 413; a
known path under a wrong method is 405; an unknown path is 404.
"""

from __future__ import annotations

import json
import re

from umwayi import accountagents
from umwayi import accountauth
from umwayi import accountboard
from umwayi import accountchat
from umwayi import accountprojects
from umwayi import accountreports
from umwayi import accounts
from umwayi import selfview
from umwayi import accountstory
from umwayi import accountswitches
from umwayi import accounttools

__all__ = ["BODY_MAX", "ROUTES", "dispatch"]

BODY_MAX = 64 * 1024
SESSION_TTL_S = 86400

REFUSED = accounts.REFUSED
_PID_RE = re.compile(r"[0-9a-f]{16}")
_GOAL_RE = re.compile(r"G-[A-Z]?[0-9]{4}")
_TASK_RE = re.compile(r"T-[0-9]{2}")
_N_RE = re.compile(r"[0-9]+")

ROUTES = (
    ("POST", "/api/signin"),
    ("POST", "/api/signout"),
    ("GET", "/api/me"),
    ("GET", "/api/audit"),
    ("GET", "/api/projects"),
    ("POST", "/api/projects"),
    ("GET", "/api/projects/{pid}"),
    ("GET", "/api/projects/{pid}/outline"),
    ("PUT", "/api/projects/{pid}/modules"),
    ("GET", "/api/projects/{pid}/goal"),
    ("PUT", "/api/projects/{pid}/goal"),
    ("GET", "/api/projects/{pid}/goal/history"),
    ("GET", "/api/projects/{pid}/goal/{n}"),
    ("GET", "/api/projects/{pid}/agents"),
    ("PUT", "/api/projects/{pid}/agents"),
    ("GET", "/api/projects/{pid}/chat"),
    ("POST", "/api/projects/{pid}/chat"),
    ("GET", "/api/projects/{pid}/board"),
    ("GET", "/api/projects/{pid}/mindmap"),
    ("GET", "/api/projects/{pid}/stories"),
    ("GET", "/api/projects/{pid}/stories/{goal}/{task}"),
    ("GET", "/api/projects/{pid}/bible"),
    ("GET", "/api/projects/{pid}/switches"),
    ("POST", "/api/projects/{pid}/switches/{n}/answer"),
    ("GET", "/api/tools"),
    ("POST", "/api/tools"),
    ("POST", "/api/tools/verify"),
    ("DELETE", "/api/tools"),
    ("GET", "/api/reports"),
    ("POST", "/api/reports"),
    ("GET", "/api/self/state"),
    ("GET", "/api/self/board"),
    ("GET", "/api/self/mindmap"),
    ("POST", "/api/self/queue"),
    ("GET", "/api/self/chat"),
    ("POST", "/api/self/chat"),
    ("GET", "/api/admin/users"),
    ("GET", "/api/admin/projects"),
    ("GET", "/api/admin/reports"),
    ("GET", "/api/admin/switches"),
    ("POST", "/api/admin/switches/{n}/answer"),
    ("POST", "/api/admin/reports/{n}/handoff"),
    ("GET", "/"),
    ("GET", "/{page}.html"),
    ("GET", "/static/{file}"),
)

_CONTENT_LINES = frozenset(
    [
        accountchat.SECRET_REFUSED,
        accountreports.EMPTY_REFUSED,
        accounttools.VERIFY_REFUSED,
        accountreports.HANDOFF_FAILED,
    ]
)


def _admin_module(ctx):
    mod = getattr(ctx, "admin", None)
    if mod is None:
        from umwayi import accountadmin

        mod = accountadmin
    return mod


def _status_of(exc) -> tuple:
    if isinstance(exc, accountauth.AuthRefused):
        return 401, str(exc) or accountauth.AUTH_REFUSED
    if isinstance(exc, accounts.AccountsError):
        line = str(exc) or REFUSED
        if line == accounts.RATE_LIMITED:
            return 429, line
        if line == selfview.NOT_CONNECTED:
            return 404, line  # Q-0806: only the admin gets this far, so the line leaks nothing
        if line == selfview.UNREADABLE:
            return 503, line
        if line in _CONTENT_LINES:
            return 400, line
        return 403, line
    raise exc


def _json(status, value, extra=None) -> tuple:
    headers = {"Content-Type": "application/json"}
    if extra:
        headers.update(extra)
    return status, headers, json.dumps(value).encode("utf-8")


def _refused(status) -> tuple:
    return _json(status, {"error": REFUSED})


def _headers_of(headers) -> dict:
    if isinstance(headers, dict):
        return {str(key).lower(): value for key, value in headers.items()}
    found = {}
    for key, value in headers:
        found[str(key).lower()] = value
    return found


def _cookie_value(headers, name: str):
    fields = _headers_of(headers)
    cookie = fields.get("cookie")
    if not isinstance(cookie, str):
        return None
    for chunk in cookie.split(";"):
        key, sep, value = chunk.partition("=")
        if sep and key.strip() == name:
            return value.strip()
    return None


def _session_uid(ctx, headers, now) -> str:
    token = _cookie_value(headers, "session")
    if token is None:
        raise accountauth.AuthRefused(accountauth.AUTH_REFUSED)
    return accountauth.read_session(token, ctx.session_key, now)


def _session_user(ctx, headers, now) -> dict:
    return {"id": _session_uid(ctx, headers, now)}


def _set_cookie(token=None) -> str:
    if token is None:
        return "session=; Path=/; Expires=Thu, 01 Jan 1970 00:00:00 GMT; Max-Age=0; HttpOnly; SameSite=Strict; Secure"
    return (
        "session="
        + token
        + "; Path=/; Max-Age="
        + str(SESSION_TTL_S)
        + "; HttpOnly; SameSite=Strict; Secure"
    )


def _body_of(body_bytes) -> dict:
    if body_bytes is None or body_bytes == b"":
        return {}
    if not isinstance(body_bytes, (bytes, bytearray)):
        raise _BadInput
    if len(body_bytes) > BODY_MAX:
        raise _TooLarge
    try:
        value = json.loads(bytes(body_bytes).decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise _BadInput
    if not isinstance(value, dict):
        raise _BadInput
    return value


class _TooLarge(Exception):
    pass


class _BadInput(Exception):
    """A route level fault: bad JSON, a missing field, a bad path value."""


def _need(body, *names) -> list:
    values = []
    for name in names:
        if not isinstance(body, dict) or body.get(name) is None:
            raise _BadInput
        values.append(body[name])
    return values


def _answer_word(body_bytes) -> str:
    """The one word of an answer: the body holds exactly the key `answer`, a string (the set is checked by the part)."""
    body = _body_of(body_bytes)
    if set(body) != {"answer"} or not isinstance(body["answer"], str) or body["answer"] not in accountswitches.ANSWERS:
        raise _BadInput
    return body["answer"]


def _self_root(ctx, actor, now):
    """The folder of the self project for an admin, or None when the wiring gave none. A user who is not an admin is
    refused with the fixed line, whether or not a folder is wired."""
    me = accounts.get_user(ctx.store, actor, actor["id"], now)
    if me["role"] != "admin":
        raise accounts.AccountsError(REFUSED)
    return getattr(ctx, "self_root", None)


def _check_pid(pid) -> str:
    if not isinstance(pid, str) or _PID_RE.fullmatch(pid) is None:
        raise _BadInput
    return pid


def _check_goal(goal) -> str:
    if not isinstance(goal, str) or _GOAL_RE.fullmatch(goal) is None:
        raise _BadInput
    return goal


def _check_task(task) -> str:
    if not isinstance(task, str) or _TASK_RE.fullmatch(task) is None:
        raise _BadInput
    return task


def _check_n(raw) -> int:
    if not isinstance(raw, str) or _N_RE.fullmatch(raw) is None:
        raise _BadInput
    return int(raw, 10)


def _split(path):
    text = path if isinstance(path, str) else ""
    query = ""
    if "?" in text:
        text, _, query = text.partition("?")
    args = {}
    if query:
        for chunk in query.split("&"):
            key, sep, value = chunk.partition("=")
            if sep and key not in args:
                args[key] = value
    return text, args


def _match(route_path, parts) -> dict | None:
    want = route_path.split("/")
    if len(want) != len(parts):
        return None
    found = {}
    for have, cell in zip(parts, want):
        if cell.startswith("{") and cell.endswith("}"):
            found[cell[1:-1]] = have
        elif have != cell:
            return None
    return found


def _csrf_problem(headers):
    """The refusing status for a state changing request that fails the cross site rules, or None.

    The rule: the content type must be application/json (a plain HTML form cannot send it without a script, and a
    script from another site is stopped by the Origin rule). When an Origin header is present its host must equal
    the Host header; when Sec-Fetch-Site is present it must be same-origin or none. A request with neither header is
    a non browser caller (a script or curl): it is accepted, because a cross site request from a browser always
    carries Origin or Sec-Fetch-Site. SameSite=Strict on the cookie stays the second defence."""
    found = _headers_of(headers)
    kind = str(found.get("content-type", "")).split(";", 1)[0].strip().lower()
    if kind != "application/json":
        return 415
    site = found.get("sec-fetch-site")
    if site is not None and str(site).strip().lower() not in ("same-origin", "none"):
        return 403
    origin = found.get("origin")
    if origin is not None:
        host = str(found.get("host", "")).strip().lower()
        text = str(origin).strip().lower()
        for scheme in ("https://", "http://"):
            if text.startswith(scheme):
                text = text[len(scheme):]
                break
        else:
            return 403
        if not host or text.rstrip("/") != host:
            return 403
    return None


def dispatch(ctx, method, path, headers, body_bytes, now) -> tuple:
    """Run one request against the parts and return (status, headers, body)."""
    if not isinstance(method, str):
        return _refused(400)
    text, args = _split(path)
    parts = text.split("/")
    allowed = set()
    for route_method, route_path in ROUTES:
        if route_path in ("/", "/{page}.html", "/static/{file}"):
            continue
        if _match(route_path, parts) is not None:
            allowed.add(route_method)
    static_hit = (
        text == "/"
        or (len(parts) == 2 and parts[1].endswith(".html"))
        or (len(parts) == 3 and parts[1] == "static")
    )
    if static_hit:
        allowed.add("GET")
    if not allowed and not static_hit:
        if text.startswith("/api/"):
            return _refused(404)
        return _refused(404)
    if method not in allowed:
        return _refused(405)
    if method in ("POST", "PUT", "DELETE") and text.startswith("/api/"):
        problem = _csrf_problem(headers)
        if problem is not None:
            return _refused(problem)
    if body_bytes and len(body_bytes) > BODY_MAX:
        return _refused(413)
    try:
        return _run(ctx, method, text, args, headers, body_bytes, now, parts)
    except _TooLarge:
        return _refused(413)
    except _BadInput:
        return _refused(400)
    except (accounts.AccountsError, accountauth.AuthRefused) as exc:
        status, line = _status_of(exc)
        return _json(status, {"error": line})
    except ImportError:
        return _json(500, {"error": REFUSED})


def _run(ctx, method, text, args, headers, body_bytes, now, parts) -> tuple:
    if text == "/" or (len(parts) == 2 and parts[1].endswith(".html")) or (
        len(parts) == 3 and parts[1] == "static"
    ):
        return _static(ctx, text)
    if method == "POST" and text == "/api/signin":
        return _signin(ctx, body_bytes, now, headers)
    actor = _session_user(ctx, headers, now)
    if method == "POST" and text == "/api/signout":
        return _json(200, {}, {"Set-Cookie": _set_cookie(None)})
    if method == "GET" and text == "/api/me":
        return _json(200, {"user": accounts.get_user(ctx.store, actor, actor["id"], now)})
    if method == "GET" and text == "/api/audit":
        return _json(200, {"entries": accounts.audit_for(ctx.store, actor)})
    if text == "/api/projects" and method == "GET":
        return _json(200, {"projects": accountprojects.list_projects(ctx.store, actor, now)})
    if text == "/api/projects" and method == "POST":
        (name,) = _need(_body_of(body_bytes), "name")
        if not isinstance(name, str):
            raise _BadInput
        return _json(
            200, {"project": accountprojects.create_project(ctx.store, actor, name, now)}
        )
    found = _match("/api/projects/{pid}", parts)
    if found is not None and method == "GET":
        pid = _check_pid(found["pid"])
        return _json(200, {"project": accountprojects.get_project(ctx.store, actor, pid, now)})
    found = _match("/api/projects/{pid}/outline", parts)
    if found is not None:
        pid = _check_pid(found["pid"])
        return _json(200, {"outline": accountprojects.project_outline(ctx.store, actor, pid, now)})
    found = _match("/api/projects/{pid}/modules", parts)
    if found is not None:
        pid = _check_pid(found["pid"])
        (modules,) = _need(_body_of(body_bytes), "modules")
        if not isinstance(modules, list):
            raise _BadInput
        return _json(
            200, {"project": accountprojects.set_modules(ctx.store, actor, pid, modules, now)}
        )
    found = _match("/api/projects/{pid}/goal", parts)
    if found is not None and method == "GET":
        pid = _check_pid(found["pid"])
        return _json(200, {"goal": accountprojects.current_goal(ctx.store, actor, pid, now)})
    if found is not None and method == "PUT":
        pid = _check_pid(found["pid"])
        (goal_text,) = _need(_body_of(body_bytes), "text")
        if not isinstance(goal_text, str):
            raise _BadInput
        return _json(
            200, {"version": accountprojects.save_goal(ctx.store, actor, pid, goal_text, now)}
        )
    found = _match("/api/projects/{pid}/agents", parts)
    if found is not None and method == "GET":
        pid = _check_pid(found["pid"])
        return _json(200, accountagents.get_blocked(ctx.store, actor, pid, now))
    if found is not None and method == "PUT":
        pid = _check_pid(found["pid"])
        (blocked,) = _need(_body_of(body_bytes), "blocked")
        if not isinstance(blocked, list):
            raise _BadInput
        return _json(200, accountagents.set_blocked(ctx.store, actor, pid, blocked, now))
    found = _match("/api/projects/{pid}/goal/history", parts)
    if found is not None:
        pid = _check_pid(found["pid"])
        return _json(200, {"versions": accountprojects.goal_history(ctx.store, actor, pid, now)})
    found = _match("/api/projects/{pid}/goal/{n}", parts)
    if found is not None:
        pid = _check_pid(found["pid"])
        number = _check_n(found["n"])
        return _json(200, {"goal": accountprojects.goal_at(ctx.store, actor, pid, number, now)})
    found = _match("/api/projects/{pid}/switches", parts)
    if found is not None:
        pid = _check_pid(found["pid"])
        return _json(200, {"switches": accountswitches.list_waiting(ctx.store, actor, pid, now)})
    found = _match("/api/projects/{pid}/switches/{n}/answer", parts)
    if found is not None:
        pid = _check_pid(found["pid"])
        number = _check_n(found["n"])
        return _json(200, accountswitches.answer(ctx.store, actor, pid, number, _answer_word(body_bytes), now))
    found = _match("/api/projects/{pid}/chat", parts)
    if found is not None and method == "GET":
        pid = _check_pid(found["pid"])
        after = 0
        if "after" in args:
            if _N_RE.fullmatch(args["after"] or "") is None:
                raise _BadInput
            after = int(args["after"], 10)
        return _json(200, accountchat.history(ctx.store, actor, pid, after=after))
    if found is not None and method == "POST":
        pid = _check_pid(found["pid"])
        (chat_text,) = _need(_body_of(body_bytes), "text")
        if not isinstance(chat_text, str):
            raise _BadInput
        return _json(
            200,
            {"messages": [accountchat.send(ctx.store, actor, pid, chat_text, now, ctx.panel_reply)]},
        )
    found = _match("/api/projects/{pid}/board", parts)
    if found is not None:
        pid = _check_pid(found["pid"])
        return _json(200, accountboard.board(ctx.store, actor, pid))
    found = _match("/api/projects/{pid}/mindmap", parts)
    if found is not None:
        pid = _check_pid(found["pid"])
        return _json(200, accountboard.mindmap(ctx.store, actor, pid))
    found = _match("/api/projects/{pid}/stories", parts)
    if found is not None:
        pid = _check_pid(found["pid"])
        return _json(200, {"stories": accountstory.stories(ctx.store, actor, pid)})
    found = _match("/api/projects/{pid}/stories/{goal}/{task}", parts)
    if found is not None:
        pid = _check_pid(found["pid"])
        goal = _check_goal(found["goal"])
        task = _check_task(found["task"])
        return _json(200, {"story": accountstory.story(ctx.store, actor, pid, goal, task)})
    found = _match("/api/projects/{pid}/bible", parts)
    if found is not None:
        pid = _check_pid(found["pid"])
        return _json(200, {"bible": accountstory.bible(ctx.store, actor, pid)})
    if text == "/api/tools" and method == "GET":
        return _json(200, {"tools": accounttools.list_tools(ctx.store, actor)})
    if text == "/api/tools" and method == "POST":
        body = _body_of(body_bytes)
        (tool, label, secret_ref) = _need(body, "tool", "label", "secret_ref")
        name = body.get("name")
        return _json(
            200,
            {"tool": accounttools.link(ctx.store, actor, tool, label, secret_ref, now, name=name)},
        )
    if text == "/api/tools/verify" and method == "POST":
        (tool, label) = _need(_body_of(body_bytes), "tool", "label")
        return _json(
            200, {"tool": accounttools.verify(ctx.store, actor, tool, label, now, ctx.prove)}
        )
    if text == "/api/tools" and method == "DELETE":
        (tool, label) = _need(_body_of(body_bytes), "tool", "label")
        accounttools.unlink(ctx.store, actor, tool, label)
        return _json(200, {})
    if text == "/api/reports" and method == "GET":
        return _json(200, {"reports": accountreports.my_reports(ctx.store, actor)})
    if text == "/api/reports" and method == "POST":
        body = _body_of(body_bytes)
        (kind, report_text) = _need(body, "kind", "text")
        project = body.get("project")
        return _json(
            200,
            {"report": accountreports.report(ctx.store, actor, kind, report_text, project, now)},
        )
    if text == "/api/admin/switches" and method == "GET":
        root = _self_root(ctx, actor, now)
        return _json(200, {"switches": [] if root is None else accountswitches.list_root(root, "admin")})
    found = _match("/api/admin/switches/{n}/answer", parts)
    if found is not None:
        number = _check_n(found["n"])
        word = _answer_word(body_bytes)
        root = _self_root(ctx, actor, now)
        if root is None:
            raise accounts.AccountsError(REFUSED)
        accountswitches.check_rate(ctx.store, actor["id"], now)
        return _json(200, accountswitches.answer_root(root, number, word, "admin", now))
    if text == "/api/self/state" and method == "GET":
        return _json(200, {"self": selfview.state(ctx, ctx.store, actor, now)})
    if text == "/api/self/board" and method == "GET":
        return _json(200, selfview.board(ctx, ctx.store, actor, now))
    if text == "/api/self/mindmap" and method == "GET":
        return _json(200, selfview.mindmap(ctx, ctx.store, actor, now))
    if text == "/api/self/queue" and method == "POST":
        (title,) = _need(_body_of(body_bytes), "title")
        return _json(200, {"task": selfview.add_task(ctx, ctx.store, actor, title, now)})
    if text == "/api/self/chat" and method == "GET":
        after = 0
        if "after" in args:
            if _N_RE.fullmatch(args["after"] or "") is None:
                raise _BadInput
            after = int(args["after"], 10)
        return _json(200, selfview.chat_history(ctx, ctx.store, actor, now, after=after))
    if text == "/api/self/chat" and method == "POST":
        (chat_text,) = _need(_body_of(body_bytes), "text")
        if not isinstance(chat_text, str):
            raise _BadInput
        return _json(200, {"messages": [selfview.chat_send(ctx, ctx.store, actor, chat_text, now)]})
    admin = _admin_module(ctx)
    if text == "/api/admin/users" and method == "GET":
        return _json(
            200, {"users": admin.all_users(ctx.store, actor, ctx.admin_emails, now)}
        )
    if text == "/api/admin/projects" and method == "GET":
        return _json(
            200, {"projects": admin.all_projects(ctx.store, actor, ctx.admin_emails, now)}
        )
    if text == "/api/admin/reports" and method == "GET":
        state = args.get("state")
        if state is not None and state not in accountreports.STATES:
            raise _BadInput
        return _json(
            200,
            {"reports": admin.all_reports(ctx.store, actor, ctx.admin_emails, now, state=state)},
        )
    found = _match("/api/admin/reports/{n}/handoff", parts)
    if found is not None:
        number = _check_n(found["n"])
        (uid,) = _need(_body_of(body_bytes), "uid")
        return _json(
            200,
            {
                "report": admin.hand_off(
                    ctx.store, actor, ctx.admin_emails, {"user": uid, "n": number}, ctx.queue_add
                )
            },
        )
    return _refused(404)


def _signin(ctx, body_bytes, now, headers=None) -> tuple:
    # the attempt is counted before the token is read, so a flood of bad tokens is limited too. The source header is
    # set by the web entry from the connection (it replaces any value a client sends); without it all share one bucket
    # G-0338 point 1: a corrupt record locks every sign in for SIGNIN_LOCK_S and ctx.log gets one fixed line (no source, no record)
    accountauth.check_signin_rate(ctx.store, _headers_of(headers or {}).get("x-umwayi-source"), now,
                                  getattr(ctx, "log", None))
    (id_token,) = _need(_body_of(body_bytes), "id_token")
    if not isinstance(id_token, str):
        raise _BadInput
    identity = accountauth.verify_id_token(id_token, ctx.google_keys(), ctx.client_id, now)
    user = accountauth.sign_in(ctx.store, ctx.admin_emails, identity, now)
    token = accountauth.make_session(user["id"], ctx.session_key, now)
    shown = {"id": user["id"], "display_name": user["display_name"], "role": user["role"]}
    return _json(200, {"user": shown}, {"Set-Cookie": _set_cookie(token)})


_STATIC_TYPES = {
    ".html": "text/html",
    ".js": "text/javascript",
    ".css": "text/css",
    ".json": "application/json",
    ".png": "image/png",
    ".svg": "image/svg+xml",
}


def _static(ctx, text) -> tuple:
    if text == "/":
        key = "index.html"
    elif len(text.split("/")) == 3 and text.startswith("/static/"):
        key = text[len("/static/"):]  # the static mapping is keyed by bare file name, as deploy/modal_web.py loads it
    elif len(text.split("/")) == 2 and text.endswith(".html"):
        key = text.lstrip("/")
    else:
        return _refused(404)  # G-0307 point 3: a bare /app.js or /style.css is never a key, only a page or /static/NAME
    if not key or ".." in key.split("/") or "\\" in key or not key.strip("/"):
        return _refused(404)
    if key.startswith("/") or "\x00" in key:
        return _refused(404)
    static = ctx.static if isinstance(getattr(ctx, "static", None), dict) else {}
    if key not in static:
        return _refused(404)
    suffix = "." + key.rsplit(".", 1)[-1] if "." in key else ""
    kind = _STATIC_TYPES.get(suffix, "application/octet-stream")
    return 200, {"Content-Type": kind}, bytes(static[key])
