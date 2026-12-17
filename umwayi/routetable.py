"""G-0304 PR 1: the free CLI routes, as data.

One frozen entry per route. Nothing here starts a program. A route is disabled until two things exist: a
recorded probe (`.umwayi/probes.json`, written by `umwayi agent probe NAME`) and the owner's acceptance line
(`accept NAME` in `.umwayi/routes-accepted.txt`, typed by the owner). Anything unreadable or odd means disabled.

Every fact about a CLI that was not checked against that CLI's own --help on this machine is marked
`verified: False`. The table is a claim to test with a probe, never a fact to rely on.

The four existing platforms (claude-code, kiro, opencode, muse) stay in `agents.PLATFORMS` and are not here.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

NAME_RE = re.compile(r"[a-z][a-z0-9-]{1,31}")
DATA_USE = ("unverified", "no_training", "may_train", "local")
ROLES = ("builder", "reviewer", "guide", "tester")
PROBES_FILE = Path(".umwayi") / "probes.json"
ACCEPT_FILE = Path(".umwayi") / "routes-accepted.txt"
MAX_FILE = 256 * 1024


@dataclass(frozen=True)
class Route:
    name: str
    label: str
    command: str           # the one program word
    noninteractive: tuple  # argv words before the prompt
    roles: tuple
    limit_exit_codes: tuple  # exit codes that mean "limit reached"
    limit_patterns: tuple    # regexes over output; an unknown limit message counts as a limit in the switch (PR 2)
    reset_rule: str
    data_use: str            # one of DATA_USE
    verified: bool = False   # True only when every field was checked against the CLI's own --help
    modal_step: bool = False  # True: no probe until the Modal step (PR 4)


def _r(name, label, command, flags, roles, patterns, reset, data="unverified", codes=(), modal=False):
    return Route(name, label, command, tuple(flags), tuple(roles), tuple(codes), tuple(patterns), reset, data,
                 False, modal)


_ALL = ("builder", "reviewer", "guide", "tester")
_RATE = (r"(?i)rate.?limit", r"(?i)quota", r"(?i)too many requests", r"\b429\b")

ROUTES = {
    "gemini": _r("gemini", "Gemini CLI", "gemini", ("-p",), _ALL, _RATE + (r"(?i)resource.?exhausted",),
                 "unverified: daily window"),
    "antigravity": _r("antigravity", "Antigravity CLI", "agy", ("-p",), ("reviewer", "guide", "tester"), _RATE,
                      "unverified"),
    "codex": _r("codex", "Codex CLI", "codex", ("exec",), _ALL, _RATE + (r"(?i)usage limit",),
                "unverified: rolling window"),
    "copilot": _r("copilot", "GitHub Copilot CLI", "copilot", ("-p",), _ALL, _RATE + (r"(?i)premium request",),
                  "unverified: monthly allowance"),
    "vibe": _r("vibe", "Mistral Vibe", "vibe", ("-p",), _ALL, _RATE, "unverified"),
    "kimi": _r("kimi", "Kimi Code", "kimi", ("--print", "-p"), _ALL, _RATE, "unverified"),
    "hermes": _r("hermes", "Hermes Agent", "hermes", ("chat", "-q"), ("reviewer", "tester"), _RATE, "unverified"),
    "amp": _r("amp", "Amp", "amp", ("-x",), ("reviewer", "tester"), _RATE + (r"(?i)out of credits",), "unverified"),
    "droid": _r("droid", "Droid", "droid", ("exec",), _ALL, _RATE, "unverified"),
    "ollama": _r("ollama", "Ollama (laptop)", "ollama", ("run", "qwen2.5-coder:7b"), ("reviewer", "tester"),
                 (r"(?i)out of memory", r"(?i)model.*not found"), "never: runs on this machine", data="local"),
    "ollama-modal": _r("ollama-modal", "Ollama on Modal", "ollama", ("run", "qwen2.5-coder:7b"), ("reviewer", "tester"),
                       _RATE, "hard cap on container hours (PR 4)", modal=True),
}


def validate(routes=None) -> list:
    """Problems in a route table, fail closed. Empty list means usable."""
    routes = ROUTES if routes is None else routes
    bad = []
    if not isinstance(routes, dict) or not routes:
        return ["the route table is empty or not a mapping"]
    for key, r in routes.items():
        where = "route %r" % (key,)
        if not isinstance(r, Route) or r.name != key or not NAME_RE.fullmatch(str(key)):
            bad.append("%s: name is not valid or does not match its key" % where)
            continue
        if not re.fullmatch(r"[a-z][a-z0-9-]*", r.command):
            bad.append("%s: command must be one plain word" % where)
        if not r.noninteractive or not all(isinstance(w, str) and w and " " not in w for w in r.noninteractive):
            bad.append("%s: noninteractive must be plain argv words" % where)
        if not r.roles or any(x not in ROLES for x in r.roles):
            bad.append("%s: roles must be from %s" % (where, ", ".join(ROLES)))
        if r.data_use not in DATA_USE:
            bad.append("%s: data_use must be one of %s" % (where, ", ".join(DATA_USE)))
        if not r.limit_patterns:
            bad.append("%s: a limit signal is required" % where)
        for p in r.limit_patterns:
            try:
                re.compile(p)
            except re.error:
                bad.append("%s: a limit pattern does not compile" % where)
        if r.verified and r.data_use == "unverified":
            bad.append("%s: verified cannot be true while data use is unverified" % where)
    return bad


def names() -> tuple:
    """Route names, sorted. Fails closed: an invalid table has no names."""
    return tuple(sorted(ROUTES)) if not validate() else ()


def get(name):
    """The route of this name or None."""
    return ROUTES.get(name) if isinstance(name, str) and not validate() else None


def _read_json(path: Path):
    try:
        if path.stat().st_size > MAX_FILE:
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def probe_ok(root, name) -> bool:
    """A probe is recorded for this route and the program ran (not missing, not timed out)."""
    data = _read_json(Path(root) / PROBES_FILE)
    rec = (data or {}).get("probes", {}).get(name) if data else None
    return isinstance(rec, dict) and rec.get("ran") is True and rec.get("timed_out") is False


def accepted(root, name) -> bool:
    """The owner's line `accept NAME` is in the acceptance file. Unreadable means no."""
    try:
        p = Path(root) / ACCEPT_FILE
        if p.stat().st_size > MAX_FILE:
            return False
        lines = p.read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    return ("accept " + name) in (ln.strip() for ln in lines)


def enabled(root, name) -> bool:
    """A route runs only with a known name, a valid table, a recorded probe and the owner's acceptance line."""
    r = get(name)
    if r is None or r.modal_step:
        return False
    return probe_ok(root, name) and accepted(root, name)
