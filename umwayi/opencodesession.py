"""G-0450 (owner, 2026-12-22: "we need agents that can hold sessions"): an OpenCode agent over ACP keeps one session per agent.

Measured on the Mac with opencode 2.3.0 in a temp HOME (no login at all): `opencode acp` answers `initialize` with `loadSession: true`;
`session/load` of an id made by another `opencode acp` process on the same database works and keeps the context; an unknown id is
the error -32602 `session not found` (the client then makes a new session, `acp.Chat._try_load`). So each agent has its OWN database
(`OPENCODE_DB`, so two agents never share a lock and the sessions of one agent are never mixed with the sign in tables of the owner's
database) and a record of its last session id and the folder it was made for. The session is loaded only for the same folder, because
`session/load` needs the session's own directory. Pure file reads and writes: no program is started here."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from umwayi import fsutil

DB_DIR = ".umwayi/opencode"  # <root>/.umwayi/opencode/NAME.db, one database per agent (never a credential: a fresh database has no sign in)
REC_DIR = ".umwayi/sessions"
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
_SID = re.compile(r"ses_[A-Za-z0-9]{8,40}")  # the form of an OpenCode id; a newline or any other character is refused (opencode issue 74060)


def _name_ok(name) -> bool:
    return isinstance(name, str) and _NAME.fullmatch(name) is not None


def db_path(root, name):
    """The absolute database path of the agent, or None for a name that is not a plain agent name."""
    if not _name_ok(name):
        return None
    return os.path.join(os.path.realpath(str(root)), DB_DIR, name + ".db")


def ensure_dir(root) -> bool:
    try:
        folder = Path(os.path.realpath(str(root))) / DB_DIR
        os.makedirs(folder, mode=0o700, exist_ok=True)  # a new folder is private; one that exists keeps its mode
        return True
    except OSError:
        return False


def _rec(root, name) -> Path:
    return Path(root) / REC_DIR / (name + ".opencode.json")


def saved_id(root, name, workdir):
    """The session id to load: the saved one when its database still exists and it was made for this folder, else None."""
    try:
        if not _name_ok(name) or not Path(db_path(root, name)).is_file():
            return None
        data = json.loads(_rec(root, name).read_text(encoding="utf-8"))
        sid, cwd = data.get("id"), data.get("cwd")
        if isinstance(sid, str) and _SID.fullmatch(sid) and cwd == str(workdir):
            return sid
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    return None


def save_id(root, name, sid, workdir) -> bool:
    """Keep the id of the session this run used. False when it cannot be written (the next run then makes a new session)."""
    try:
        if not (_name_ok(name) and isinstance(sid, str) and _SID.fullmatch(sid) and isinstance(workdir, str)):
            return False
        _rec(root, name).parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(_rec(root, name), (json.dumps({"id": sid, "cwd": workdir}, sort_keys=True) + "\n").encode("utf-8"), 0o600)
        return True
    except (OSError, ValueError, TypeError):
        return False
