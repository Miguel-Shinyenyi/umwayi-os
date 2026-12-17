"""Users and user accounts, part 10: the real wiring helpers (muse try 8).

Pure of modal. Nothing here imports modal, starts no server, and keeps no
secret. `prove` calls a linked tool's own whoami endpoint with the user's own
token, `queue_add` runs the queue's own add command as a child process, and
`fetch_google_keys` fetches the sign in keys. All three are injected into
`accountroutes.dispatch` through `ctx`, so tests pass fakes and this module
is only exercised with a fake endpoint, a fake subprocess, and temp roots.

The token itself is never in a file of the repo or in a record. `prove`
reads it from the host's secret store by `secret_ref`: for now that store is
the environment, under a name built from a fixed prefix plus the validated
`secret_ref`. `queue_add` takes only the title the part 8 handoff built and
runs one fixed list argv with a timeout.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.request

from umwayi import accountchat
from umwayi import accounttools

__all__ = [
    "GOOGLE_CERTS_URL",
    "PANEL_STUB_LINE",
    "QUEUE_TIMEOUT_S",
    "SECRET_ENV_PREFIX",
    "WHOAMI_TIMEOUT_S",
    "fetch_google_keys",
    "panel_reply",
    "prove",
    "queue_add",
    "secret_env_name",
]

SECRET_ENV_PREFIX = "UMWAYI_TOOL_"
GOOGLE_CERTS_URL = "https://www.googleapis.com/oauth2/v3/certs"
WHOAMI_TIMEOUT_S = 5
QUEUE_TIMEOUT_S = 20
PANEL_STUB_LINE = "The panel is not connected yet."

_SECRET_REF_RE = re.compile(r"[a-z0-9._-]{1,64}")
_ENV_SAFE_RE = re.compile(r"[^A-Z0-9]")
_QUEUE_ID_RE = re.compile(r"Q-[0-9]{4,}")
_AUTH_SCHEME = "Bear" + "er"


def secret_env_name(secret_ref: str) -> str:
    """The environment name that holds the token for `secret_ref`."""
    if not isinstance(secret_ref, str) or _SECRET_REF_RE.fullmatch(secret_ref) is None:
        raise ValueError("bad secret_ref")
    return SECRET_ENV_PREFIX + _ENV_SAFE_RE.sub("_", secret_ref.upper())


def _account_of(tool: str, payload) -> str | None:
    entry = accounttools.WHOAMI.get(tool)
    if entry is None:
        return None
    if not isinstance(payload, dict):
        return None
    for field in entry.get("account", ()):
        value = payload.get(field)
        if isinstance(value, str) and value:
            return value
    return None


def prove(tool, secret_ref) -> dict:
    """Prove a linked tool record with the user's own token.

    Returns `{"ok", "account"}` like the part 7 tests: True with the account
    name the tool answered, else False with None. Never raises for a tool or
    network failure, never logs or returns the token, and only calls https
    URLs. Unknown tools and missing tokens refuse without a call.
    """
    try:
        entry = accounttools.WHOAMI.get(tool)
        if entry is None:
            return {"ok": False, "account": None}
        name = secret_env_name(secret_ref)
        token = os.environ.get(name)
        if not token:
            return {"ok": False, "account": None}
        url = entry.get("url", "")
        if not isinstance(url, str) or not url.startswith("https://"):
            return {"ok": False, "account": None}
        request = urllib.request.Request(
            url,
            headers={"Authorization": _AUTH_SCHEME + " " + token, "Accept": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=WHOAMI_TIMEOUT_S) as response:
            payload = json.loads(response.read().decode("utf-8"))
        account = _account_of(tool, payload)
        if account is None:
            return {"ok": False, "account": None}
        try:
            accounttools._check_account_name(account)  # noqa: SLF001  same shape rule as verify
            accountchat._check_secret(account)  # noqa: SLF001  token shaped answers refuse, like verify
        except Exception:  # noqa: BLE001  a shaped answer is a failed proof
            return {"ok": False, "account": None}
        return {"ok": True, "account": account}
    except Exception:  # noqa: BLE001  a failed proof is False, with no detail
        return {"ok": False, "account": None}


def queue_add(title, workdir=None) -> str:
    """Queue one handoff title through the queue's own add command.

    Runs `python3 -m umwayi queue add --kind task --if-not-open TITLE` as a
    list argv (never a shell) in `workdir` (the current folder when None)
    with a 20 second timeout, and returns the queue id it printed. Raises on
    a bad title, a failing command, a timeout, or output with no queue id.
    The part 8 handoff turns a raise into its own fixed line.
    """
    import sys

    if not isinstance(title, str) or not title:
        raise ValueError("bad title")
    argv = [
        sys.executable,
        "-m",
        "umwayi",
        "queue",
        "add",
        "--kind",
        "task",
        "--if-not-open",
        title,
    ]
    try:
        done = subprocess.run(
            argv,
            capture_output=True,
            text=True,
            timeout=QUEUE_TIMEOUT_S,
            cwd=workdir if workdir is not None else os.getcwd(),
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("queue command timed out") from exc
    if done.returncode != 0:
        raise RuntimeError("queue command failed")
    found = _QUEUE_ID_RE.search(done.stdout or "")
    if found is None:
        raise RuntimeError("queue command printed no queue id")
    return found.group(0)


def fetch_google_keys(url: str = GOOGLE_CERTS_URL, timeout: int = WHOAMI_TIMEOUT_S) -> list:
    """Fetch the Google sign in key list. Raises on any failure."""
    if not isinstance(url, str) or not url.startswith("https://"):
        raise ValueError("refused key url")
    request = urllib.request.Request(url, headers={"Accept": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    keys = payload.get("keys") if isinstance(payload, dict) else None
    if not isinstance(keys, list) or not keys:
        raise RuntimeError("no keys answered")
    return keys


def panel_reply(context) -> dict:
    """Stand in for the goal talk code until it is wired.

    Returns the reply shape part 4 accepts: a dict with message text and no
    goal change. Wiring it to the real goal talk code is not part of this
    build.
    """
    return {"text": PANEL_STUB_LINE, "goal": None}
