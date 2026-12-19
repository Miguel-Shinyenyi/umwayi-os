"""umwayi-os accounts on Modal (muse try 8, part 10): the deployed web app.

    modal deploy deploy/modal_web.py                     the owner's step: serve the accounts web app

The app is the part 10 routes over the parts 1 to 9 modules. The Modal
client is used only by this file: it builds the image like
`deploy/modal_projects.py` (the repo ships to /opt/umwayi-os), mounts one
Volume that holds the store root, and reads one Modal Secret the owner sets.
The repository's deploy guard still names the two older Modal files, so it
fails on this third one until the owner updates it to name three (see the
open item in the part 10 status part). Tests read this file as source and
never import it.

Secrets: this file names one Modal Secret and never reads what it holds.
The owner creates it; it sets the environment variables listed next to it:

    umwayi-accounts  UMWAYI_GOOGLE_CLIENT_ID  the Google OAuth client id the sign in page verifies against
    umwayi-accounts  UMWAYI_SESSION_KEY       the random session key the routes sign sessions with

The admin list is a file `admins.txt` in the store root: one lowercase email
per line, owner only. Static pages come from the repository's `accounts-ui/`
folder when it exists (part 11); without it the API routes still serve.
"""

from __future__ import annotations

import os
import pathlib
import time

import modal

APP_NAME = "umwayi-os-web"
TOOL = "/opt/umwayi-os"
STORE_MOUNT = "/vol/accounts"
VOLUME_NAME = "umwayi-accounts"
SELF_VOLUME_NAME = "umwayi-self-state"  # Q-0806: the folder the self build publishes its live state to
SELF_MOUNT = "/vol/selfstate"
SELF_STATE_ENV = "UMWAYI_SELF_STATE"  # a state file path; the default is selfstate.json in SELF_MOUNT
SELF_ROOT_ENV = "UMWAYI_SELF_ROOT"  # a work folder the page reads live (a local run); unset on Modal
SECRET_NAMES = ("umwayi-accounts",)
CLIENT_ID_ENV = "UMWAYI_GOOGLE_CLIENT_ID"
SESSION_KEY_ENV = "UMWAYI_SESSION_KEY"
ADMINS_FILE = "admins.txt"
KEYS_TTL_S = 3600
REPO = pathlib.Path(__file__).resolve().parent.parent


app = modal.App(APP_NAME)
image = modal.Image.debian_slim(python_version="3.12").add_local_dir(
    REPO,
    remote_path=TOOL,
    ignore=[".git", "**/.git", "**/node_modules", "**/__pycache__", ".umwayi", "memory/private"],
)
volume = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)
self_volume = modal.Volume.from_name(SELF_VOLUME_NAME, create_if_missing=True)
secrets = [modal.Secret.from_name(name) for name in SECRET_NAMES]


def _load_admin_emails(root) -> list:
    """The lowercase admin emails from the owner's file, or none."""
    try:
        text = pathlib.Path(root, ADMINS_FILE).read_text(encoding="utf-8")
    except OSError:
        return []
    found = []
    for line in text.splitlines():
        cleaned = line.strip().lower()
        if cleaned and "@" in cleaned and cleaned not in found:
            found.append(cleaned)
    return found


def _load_static() -> dict:
    """The part 11 pages as path to bytes, or empty when not shipped yet."""
    folder = REPO / "accounts-ui"
    found = {}
    if folder.is_dir():
        for path in sorted(folder.iterdir()):
            if path.is_file() and path.suffix in (".html", ".js", ".css"):
                found[path.name] = path.read_bytes()
    return found


def _log(line) -> None:
    """One fixed line to stderr, which Modal collects. The routes pass lines that hold no secret."""
    import sys

    print(str(line), file=sys.stderr, flush=True)


class _Ctx:
    pass


def _source_of(scope, headers) -> str:
    """The source of a request for the sign in limit: the last x-forwarded-for entry (the one the proxy in front
    appended, which a client cannot write), else the connection's own address, else a shared bucket."""
    forwarded = str(headers.get("x-forwarded-for", "")).split(",")[-1].strip()
    if forwarded:
        return forwarded[:64]
    client = scope.get("client")
    if isinstance(client, (list, tuple)) and client and isinstance(client[0], str) and client[0]:
        return client[0][:64]
    return "unknown"


_KEYS = {"at": 0.0, "keys": []}


def _google_keys():
    """The Google sign in keys, refetched at most once an hour."""
    import sys

    sys.path.insert(0, TOOL)
    from deploy import accountwire

    now = time.time()
    if _KEYS["keys"] and now - _KEYS["at"] < KEYS_TTL_S:
        return _KEYS["keys"]
    try:
        keys = accountwire.fetch_google_keys()
    except Exception:  # noqa: BLE001  a failed fetch refuses the sign in below
        return []
    _KEYS["at"] = now
    _KEYS["keys"] = keys
    return keys


def build_ctx(root=None):
    """Build the routes ctx from the environment. Nothing is read but env."""
    import sys

    sys.path.insert(0, TOOL)
    from umwayi import accounts
    from deploy import accountwire

    store_root = root if root is not None else STORE_MOUNT
    ctx = _Ctx()
    ctx.store = accounts.FileStore.open(store_root)
    ctx.admin_emails = _load_admin_emails(store_root)
    ctx.session_key = os.environ[SESSION_KEY_ENV].encode("utf-8")
    ctx.client_id = os.environ[CLIENT_ID_ENV]
    ctx.google_keys = _google_keys
    ctx.panel_reply = accountwire.panel_reply_from_env()
    ctx.prove = accountwire.prove
    ctx.queue_add = accountwire.queue_add
    _wire_self(ctx)
    ctx.static = _load_static()
    ctx.log = _log
    ctx.admin = None  # the routes import accountadmin lazily per admin call
    return ctx


def _wire_self(ctx):
    """Q-0806: the self project's source and its queue inbox. Nothing is set when neither is configured."""
    from deploy import selfstate

    ctx.self_root = os.environ.get(SELF_ROOT_ENV) or None
    ctx.self_state = os.environ.get(SELF_STATE_ENV) or os.path.join(SELF_MOUNT, selfstate.STATE_FILE)
    ctx.self_reload = self_volume.reload

    def self_queue_add(title):
        result = selfstate.append_inbox(SELF_MOUNT, title, time.time())
        try:
            self_volume.commit()
        except Exception:  # noqa: BLE001  the next write commits it
            pass
        return result

    ctx.self_queue_add = self_queue_add


_CTXS = {}


def _ctx_once():
    if "ctx" not in _CTXS:
        _CTXS["ctx"] = build_ctx()
    return _CTXS["ctx"]


@app.function(image=image, volumes={STORE_MOUNT: volume, SELF_MOUNT: self_volume}, secrets=secrets, timeout=60)
@modal.asgi_app()
def web():
    """Serve the accounts routes as an ASGI app."""
    import json as _json

    import sys

    sys.path.insert(0, TOOL)
    from umwayi import accountroutes

    async def asgi(scope, receive, send):
        if scope.get("type") != "http":
            return
        method = scope.get("method", "GET")
        path = scope.get("path", "/")
        query = (scope.get("query_string") or b"").decode("latin-1")
        if query:
            path = path + "?" + query
        headers = {}
        for key, value in scope.get("headers", []):
            headers[key.decode("latin-1").lower()] = value.decode("latin-1")
        headers["x-umwayi-source"] = _source_of(scope, headers)  # always set here: a client sent value is replaced
        body = b""
        while True:
            event = await receive()
            body = body + event.get("body", b"")
            if not event.get("more_body"):
                break
        now = time.time()
        try:
            status, out_headers, out_body = accountroutes.dispatch(
                _ctx_once(), method, path, headers, body, now
            )
        except Exception:  # noqa: BLE001  a bug is a 500, never a leak
            status, out_headers, out_body = (
                500,
                {"Content-Type": "application/json"},
                _json.dumps({"error": "The account request was refused."}).encode("utf-8"),
            )
        lines = [(b"content-length", str(len(out_body)).encode("latin-1"))]
        for key, value in out_headers.items():
            lines.append((key.lower().encode("latin-1"), str(value).encode("latin-1")))
        await send({"type": "http.response.start", "status": status, "headers": lines})
        await send({"type": "http.response.body", "body": out_body})

    return asgi
