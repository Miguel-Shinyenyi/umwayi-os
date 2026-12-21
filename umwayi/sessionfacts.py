"""G-0435 (e2e five): the helper `opencode acp` answered session/new with `-32603 internal` in every slice run, though the same agent works
from the project shell. opencode 2.3.0 gives exactly that answer for a folder that is missing or cannot be read. When a session/new fails,
the run adds one line of yes or no facts about the folder the session was asked for and about the folders opencode writes its own state
into (HOME, `.local/share`, `.config`, `.cache`). Pure reads (stat, access). It never returns a path, a name or a word of the agent. Total:
any failure counts as no."""
from __future__ import annotations

import json
import os
import re
import time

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


# G-0436 (e2e five): the facts above all said yes in the replica tests, so the failing run must explain itself more. A second step adds, to
# the same private lines (the owner's why file, 0600; a direct `agent run` shows them on the owner's terminal), (a) more yes or no facts and
# numbers about the folder form, the process, the disk and the opencode database, and (b) the words of the agent's own error answer, scrubbed
# and cut. Nothing here is shown on the public log line. Every function is total.
ANSWERED = re.compile(r"^The agent answered .* with an error")
WORDS_MAX = 185  # one why line holds at most 200 characters (goalrun.TAIL_LINE_CHARS)
_DEEP_PATH = re.compile(r"(?:/[^\s/\"'\\,;:()\[\]{}<>|]+){3,}")
_PROC = "/proc"


def _page_size_free(path) -> str:
    try:
        st = os.statvfs(path)
        return f"{st.f_bavail * st.f_frsize // 1048576} MB"
    except (OSError, ValueError, TypeError):
        return "unknown"


def _cwd_form(path, home) -> str:
    try:
        ok = isinstance(path, str) and path.startswith("/") and "\x00" not in path
        real = os.path.realpath(path) if ok else ""
        inside = bool(ok and home and (real == home or real.startswith(home.rstrip("/") + "/")))
        parts = len([x for x in path.split("/") if x]) if ok else 0
        return (f"folder: full path {_yes(ok)}, real path {_yes(ok and real == path)}, link {_yes(ok and os.path.islink(path))}, "
                f"{parts} parts, in the home {_yes(inside)}")
    except (OSError, ValueError, TypeError):
        return "folder form unknown"


def _read(path, size=4096) -> str:
    try:
        with open(path, "rb") as f:
            return f.read(size).decode("utf-8", "replace")
    except (OSError, ValueError):
        return ""


def _start_seconds(pid, uptime, tick):
    """(seconds since process `pid` started, its parent pid), or (None, 0)."""
    text = _read(os.path.join(_PROC, str(pid), "stat"))
    try:
        fields = text[text.rindex(")") + 2:].split()
        return max(0.0, uptime - int(fields[19]) / tick), int(fields[1])
    except (ValueError, IndexError):
        return None, 0


def _ages() -> str:
    """This process's age and the age of its oldest parent that is not init (the slice's driver or the container start)."""
    try:
        uptime = float(_read(os.path.join(_PROC, "uptime")).split()[0])
        tick = os.sysconf("SC_CLK_TCK")
        own, parent = _start_seconds(os.getpid(), uptime, tick)
        oldest, levels, pid = own, 0, parent
        while pid > 1 and levels < 12:
            age, nxt = _start_seconds(pid, uptime, tick)
            if age is None:
                break
            oldest, levels, pid = age, levels + 1, nxt
        if own is None or oldest is None:
            return "ages unknown"
        return f"age {int(own)} s, oldest parent {int(oldest)} s ({levels} up)"
    except (OSError, ValueError, IndexError, AttributeError):
        return "ages unknown"


def _opencode_count():
    """How many processes named opencode (or a bun or node run of it) are alive. Only names are read; nothing is returned but the count."""
    try:
        names = [n for n in os.listdir(_PROC) if n.isdigit()]
    except OSError:
        return None
    count = 0
    for pid in names:
        comm = _read(os.path.join(_PROC, pid, "comm"), 64).strip()
        cmd = [x for x in _read(os.path.join(_PROC, pid, "cmdline")).split("\x00")[:2] if x]  # the program and the script only; compared, never returned
        if comm.startswith("opencode") or (cmd and os.path.basename(cmd[0]).startswith("opencode")) or (comm in ("bun", "node") and any("opencode" in x for x in cmd)):
            count += 1
    return count


def _database(environ) -> str:
    home = environ.get("HOME", "")
    data = environ.get("XDG_DATA_HOME", "")
    base = data if isinstance(data, str) and data.startswith("/") else (os.path.join(home, ".local/share") if isinstance(home, str) and home.startswith("/") else "")
    folder = os.path.join(base, "opencode") if base else ""
    try:
        files = [os.path.join(folder, n) for n in os.listdir(folder) if n.endswith(".db")] if folder else []
        return f"database file {_yes(bool(files))}, writable {_yes(bool(files) and all(os.access(f, os.W_OK) for f in files))}"
    except (OSError, ValueError):
        return "database file no, writable no"


def more_facts(workdir, environ=None) -> list:
    """Two short lines (a why line holds 200 characters): the folder form and the process, then the disk and the opencode database."""
    environ = os.environ if environ is None else environ
    home = environ.get("HOME", "")
    home = home if isinstance(home, str) and home.startswith("/") and "\x00" not in home else ""
    try:
        here = os.path.isdir(os.getcwd())
    except OSError:
        here = False
    count = _opencode_count()
    folder = workdir if isinstance(workdir, str) and workdir.startswith("/") else ""
    return [f"More facts: {_cwd_form(workdir, home)}; process folder {_yes(here)}; opencode processes {'unknown' if count is None else count}; {_ages()}.",
            f"More facts: free space folder {_page_size_free(folder) if folder else 'unknown'}, home {_page_size_free(home) if home else 'unknown'}; "
            f"{_database(environ)}."]


def _scrub(value, home="", user="") -> str:
    """One line of printable text: control characters, emails, tokens, keys and home paths replaced (the repo's feedback filter), any
    other deep path cut to its last two parts, at most WORDS_MAX characters. Total: the filter failing gives a fixed word."""
    try:
        if isinstance(value, str):
            text = value
        elif value is None:
            return "none"
        else:
            text = json.dumps(value, default=str, ensure_ascii=True)
        from umwayi import feedback
        text = _DEEP_PATH.sub(lambda m: ".../" + "/".join(m.group(0).split("/")[-2:]), text[:2000])  # a path keeps its last two parts only
        text, _ = feedback.redact(text, home=home or None, user=user or None)
        text = "".join(c if c.isprintable() else " " for c in text)
        return " ".join(text.split())[:WORDS_MAX] or "none"
    except Exception:  # total: a scrub that fails shows nothing of the text
        return "unavailable"


def with_words(lines, error, workdir=None, environ=None) -> list:
    """`lines` and, when one of them is an `The agent answered ... with an error` line: the two more-facts lines and two lines that hold the
    agent's own error message and data, scrubbed and cut (private: the why file). `error` is the `error` object of the agent's answer."""
    out = list(lines)
    try:
        if not any(isinstance(x, str) and ANSWERED.match(x) for x in out):
            return out
        environ = os.environ if environ is None else environ
        home = environ.get("HOME", "")
        home = home if isinstance(home, str) else ""
        user = environ.get("USER", "")
        user = user if isinstance(user, str) else ""
        out.extend(more_facts(workdir, environ))
        err = error if isinstance(error, dict) else {}
        out.append("Agent message: " + _scrub(err.get("message"), home, user))
        out.append("Agent data: " + _scrub(err.get("data"), home, user))
    except Exception:  # total
        return list(lines)
    return out
