"""G-0387 (the owner, 2026-12-21): a route CLI as an AGENT PLATFORM, like OpenCode and Muse. Pure rules: this module starts no
program and reads no network; `umwayi/agents.py` starts the run.

The route table (`umwayi/routetable.py`) already holds every route CLI as data: its program word, its non interactive words and
its limit patterns. This module adds what a platform run needs on top: the argument list of one run with the CLI's own session
words (one shared session per helper CLI and project, `umwayi/helpersession.py`), the read only or write words of the role, and
how the reply and the session id are read from the output (`umwayi/clisession.py`).

Stage 1: only the CLIs in `BUILT` can be started. Every other route CLI is declared as a platform name, so an agent row names it
and `agent check` says so plainly, but a start is refused with the fixed sentence `NOT_BUILT`. A CLI is added to `BUILT` only when
its create and resume shape, its reply reader and its read only words are written here and tested; it is never half wired.

A route run is cooperative: no hook runs inside the CLI. A reader (judge, guide, tester) is started with the CLI's own words that
deny tools; a builder gets the write words only when its agent row says `writes: true`. See docs/helper-sessions.md."""
from __future__ import annotations

import re

from umwayi import clisession
from umwayi import routetable

BUILT = ("copilot",)
SKIPPED = ("ollama", "ollama-modal")  # local model servers, not helper CLIs of this kind
NOT_BUILT = "agent: this route CLI is not built as a platform yet. Nothing was started."
NO_SHAPE = "agent: this route CLI is not built as a platform yet (no session shape). Nothing was started."
NOT_BUILT_WORD = "not built yet"
NO_SHAPE_WORD = "not built yet (no session shape)"
SHAPE_OF = {"antigravity": "agy"}  # the route name of a CLI whose session shape has another word (`umwayi/clisession.py`)
MAX_REPLY = 64 * 1024

# Words of a copilot run, each one read from `copilot --help` (1.0.128) on 2026-12-21: `--no-ask-user` removes the question form
# (a headless run cannot answer it), `--deny-tool=KIND` is refused whatever allows it, `--allow-tool=KIND` allows a kind without a
# prompt. A reader may not write or run a command; a builder may write and run commands but not push.
_COPILOT_BASE = ("--no-auto-update", "--no-color", "--no-ask-user")
_COPILOT_READ = ("--deny-tool=write", "--deny-tool=shell")
_COPILOT_WRITE = ("--allow-tool=write", "--allow-tool=shell", "--deny-tool=shell(git push)")


def declared() -> tuple:
    """Every route CLI that has a platform name: the route table's names without the local model servers."""
    return tuple(n for n in routetable.names() if n not in SKIPPED)


def has_shape(name) -> bool:
    """True when the CLI has a create and resume shape in `clisession.SHAPES`. A CLI with none (auggie, qwen) is never built."""
    return isinstance(name, str) and SHAPE_OF.get(name, name) in clisession.SHAPES


def refusal(name) -> str:
    """The fixed sentence for a start of a route CLI that is not built: `NO_SHAPE` when it has no session shape, else `NOT_BUILT`."""
    return NOT_BUILT if has_shape(name) else NO_SHAPE


def refusal_word(name) -> str:
    return NOT_BUILT_WORD if has_shape(name) else NO_SHAPE_WORD


def is_route_platform(name) -> bool:
    return isinstance(name, str) and name in declared()


def is_built(name) -> bool:
    return isinstance(name, str) and name in BUILT


def command_of(name):
    """The program word of a route CLI, from the route table, or None."""
    route = routetable.get(name)
    return None if route is None else route.command


def exec_argv(cli, command_path, prompt, session_id=None, resume=False, write=False) -> list:
    """The argument list of one run of a BUILT CLI, the prompt last (the caller passes `skip=len(argv) - 1` to the flag guard).
    `session_id` is the id the CLI printed in its first turn (never one of ours); `resume` says to continue it. A reader gets the
    deny words, a builder the write words. Raises ValueError for a CLI that is not built."""
    if cli not in BUILT:
        raise ValueError(NOT_BUILT)
    if cli == "copilot":
        words = list(_COPILOT_BASE) + list(_COPILOT_WRITE if write else _COPILOT_READ)
        words += ["--output-format", "json"]
        if resume and isinstance(session_id, str) and clisession.valid_id(session_id, cli):
            words += ["--resume", session_id]
        return [command_path] + words + ["-p", prompt]
    raise ValueError(NOT_BUILT)


def reply_text(cli, stdout):
    """The reply of a run as plain text, or None when the output has no reply field (copilot: `data.content` of the last
    `assistant.message` line). The echo of the prompt never counts."""
    if not isinstance(stdout, str):
        return None
    text = clisession.answer_text(cli, stdout[:clisession.MAX_TEXT])
    return None if text is None else text[:MAX_REPLY]


def session_id(cli, stdout):
    """The session id a run printed, only when it is a whole UUID, else None."""
    return clisession.read_id(cli, stdout) if isinstance(stdout, str) else None


def limit_hit(cli, text) -> bool:
    """True when the output holds one of the route's own limit patterns. Never raises; only a yes or no leaves."""
    route = routetable.get(cli)
    if route is None or not isinstance(text, str):
        return False
    for pattern in route.limit_patterns:
        try:
            if re.search(pattern, text[:clisession.MAX_TEXT]):
                return True
        except re.error:
            continue
    return False
