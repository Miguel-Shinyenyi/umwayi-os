"""G-0435 (e2e five): the helper `opencode acp` answered session/new with `-32603 internal` in every slice run, though the same agent works
from the project shell. opencode 2.3.0 gives exactly that answer for a folder that is missing or cannot be read. When a session/new fails,
the run adds one line of yes or no facts about the folder the session was asked for and about the folders opencode writes its own state
into (HOME, `.local/share`, `.config`, `.cache`). Pure reads (stat, access). It never returns a path, a name or a word of the agent. Total:
any failure counts as no."""
from __future__ import annotations

import os

MARK = "answered session/new with an error"  # the words of the line umwayi/acp.py prints; the facts follow it


def _yes(flag) -> str:
    return "yes" if flag else "no"


def facts(workdir, environ=None) -> str:
    environ = os.environ if environ is None else environ
    try:
        path = workdir if isinstance(workdir, str) and workdir.startswith("/") and "\x00" not in workdir else None
        exists = path is not None and os.path.isdir(path)
        readable = exists and os.access(path, os.R_OK | os.X_OK)
        owned = exists and os.stat(path).st_uid == os.geteuid()
    except (OSError, ValueError, AttributeError):
        exists = readable = owned = False
    home = environ.get("HOME", "")
    home = home if isinstance(home, str) and home.startswith("/") and "\x00" not in home else ""
    state = []
    for var, tail in (("XDG_DATA_HOME", ".local/share"), ("XDG_CONFIG_HOME", ".config"), ("XDG_CACHE_HOME", ".cache")):
        base = environ.get(var, "")
        base = base if isinstance(base, str) and base.startswith("/") and "\x00" not in base else (os.path.join(home, tail) if home else "")
        state.append(os.path.join(base, "opencode") if base else "")
    try:
        home_ok = bool(home) and os.access(home, os.W_OK | os.X_OK)
        found = [d for d in state if d and os.path.isdir(d)]
        writable = all(os.access(d, os.W_OK | os.X_OK) for d in found)
        mine = all(os.stat(d).st_uid == os.geteuid() for d in found)
    except (OSError, ValueError):
        home_ok = writable = mine = False
        found = []
    return (f"Facts of the run: the folder exists {_yes(exists)}, can be read {_yes(readable)}, belongs to the user of this run {_yes(owned)}; "
            f"the home can be written {_yes(home_ok)}; {len(found)} of 3 state folders exist, can be written {_yes(writable)}, "
            f"belong to the user of this run {_yes(mine)}.")


def with_facts(lines, workdir, environ=None) -> list:
    """`lines` and, after them, the facts line when one of them is the failed session/new line. Otherwise `lines` as they are."""
    out = list(lines)
    if any(isinstance(x, str) and MARK in x for x in out):
        out.append(facts(workdir, environ))
    return out
