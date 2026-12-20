"""G-0372: the session words of every signed in CLI, read from each CLI's own `--help` on 2026-12-20. Pure rules; it starts no
program and reads no network (`deploy/container.py` runs the turns).

Two kinds. GIVEN: umwayi names the session id (the same UUID every time for the project and helper, `helpersession.helper_session_id`)
and the CLI takes it: copilot `--session-id ID`, vibe `--session-id ID` to create and `--resume ID` to resume, opencode
`run -s ID` (the help says it creates the session when it does not exist). READ: the CLI has no way to set an id, so the id is read
from the output of the first turn, kept in the project's session record (`cli_id`) and passed back next time: codex
`exec resume ID`, droid `exec -s ID`, amp `threads continue ID`, kimi `-S ID`, agy `--conversation ID`. Whether a CLI prints its id
in the shape searched for here is NOT confirmed (no help text shows the output): an id that is not found is reported, never
guessed, and the helper stays in the probe in a fresh turn.

An id is accepted only when the whole value is a UUID (amp: `T-` and a UUID). Nothing else in an output is kept."""
from __future__ import annotations

import json
import re

GIVEN, READ = "given", "read"
KIND = {"opencode": READ, "copilot": GIVEN, "vibe": GIVEN, "grok": GIVEN, "gemini": GIVEN, "codex": READ, "droid": READ,
        "amp": READ, "kimi": READ, "agy": READ, "cursor": READ, "hermes": READ}
SHAPES = tuple(KIND)  # every CLI of the probe has a shape (cursor is the program `agent`, see routetable)
JSON_TURNS = ("grok", "cursor", "opencode")  # the turn prints JSON (`--format json` for opencode): the word `ready` anywhere counts
OPENCODE_MODEL = "opencode/big-pickle"  # the free model the platform probe already uses

_UUID = r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}"
ID_RE = re.compile(r"(?:T-)?" + _UUID)
OPENCODE_ID_RE = re.compile(r"ses_[A-Za-z0-9]{8,40}")  # G-0374: opencode makes its own ids; a UUID of ours was refused on Modal
_AMP_RE = re.compile(r"\bT-" + _UUID + r"\b")
_PLAIN_RE = re.compile(r"\b" + _UUID + r"\b")
_BANNER_RE = re.compile(r"(?im)^\s*(?:session|thread|conversation) id:\s*(" + _UUID + r")\s*$")
JSON_KEYS = ("session_id", "sessionId", "sessionID", "thread_id", "threadId", "conversation_id", "conversationId")
MAX_TEXT = 64 * 1024

RESUME_FAILED_LINE = "Session probe: %s resume failed, created again (%s)"
REASON_LINE = "Session probe: %s first turn failed (%s)"  # G-0374 (Q-1048): exit code and one scrubbed line, never an id
FRESH_TURN_LINE = "Session probe: %s session turn failed, probed in a fresh turn (%s)"
FLAG_REFUSED_LINE = "Session probe: %s created, its session flag was refused, probed in a fresh turn (%s)"
NOT_READABLE_LINE = "Session probe: %s created, session id not readable from its output, probed in a fresh turn (%s)"
KEPT_LINE = "Session probe: %s created (works), session id kept"

# What the help texts confirm and what they do not. The limits part and docs/modal-deploy.md say the second list.
CONFIRMED = ("copilot --session-id", "vibe --session-id and --resume", "opencode run -s", "grok -s and -r", "codex exec resume ID",
             "droid exec -s", "kimi -S", "agy --conversation", "agent create-chat and --resume", "gemini --session-id", "hermes --resume ID")
UNVERIFIED = ("opencode prints its id as sessionID in `run --format json` (its own ids are ses_ words, a UUID of ours was refused)",
              "why copilot refused --session-id with its other flags (the retry drops them)", "why muse failed the session turn "
              "(the fresh turn is the fallback)", "where codex, droid and amp print their id", "amp threads continue with -x",
              "kimi and agy print no id that is searched for", "kiro-cli is not a helper of the container",
              "gemini resumes by id (its help names only latest or an index)", "hermes prints its session id",
              "cursor --mode ask and --trust, grok --permission-mode plan, copilot --no-auto-update --no-color --silent, "
              "vibe --trust in a session turn (each is in the CLI's help, none was run)")


def valid_id(value, cli=None) -> bool:
    if not isinstance(value, str) or len(value) > 64:
        return False
    if cli == "opencode":
        return OPENCODE_ID_RE.fullmatch(value) is not None
    return ID_RE.fullmatch(value) is not None


def _walk(node, depth=0, cli=None):
    if depth > 6:
        return None
    if isinstance(node, dict):
        for key in JSON_KEYS:
            if valid_id(node.get(key), cli):
                return node[key]
        for value in node.values():
            found = _walk(value, depth + 1, cli)
            if found:
                return found
    elif isinstance(node, list):
        for value in node[:50]:
            found = _walk(value, depth + 1, cli)
            if found:
                return found
    return None


def read_id(cli, text):
    """The session id a turn printed, or None. amp: the `T-UUID` of the thread URL `amp threads new` prints. Others: a JSON
    value under one of JSON_KEYS (a line of JSON, or the whole output) or a line `session id: UUID`. Anything that is not a UUID
    is dropped."""
    if not isinstance(text, str):
        return None
    text = text[:MAX_TEXT]
    if cli == "amp":
        match = _AMP_RE.search(text)
        return match.group(0) if match else None
    if cli == "cursor":  # `agent create-chat` prints the new chat id
        match = _PLAIN_RE.search(text)
        return match.group(0) if match else None
    chunks = [text] + text.splitlines()
    for chunk in chunks:
        chunk = chunk.strip()
        if chunk[:1] in ("{", "["):
            try:
                found = _walk(json.loads(chunk), 0, cli)
            except ValueError:
                continue
            if found:
                return found
    match = _BANNER_RE.search(text)
    return match.group(1) if match else None


def loose_ok(code, timed_out, text) -> bool:
    """A turn whose output is JSON cannot hold the `ready` line alone: exit code 0, no time out and the word somewhere in it."""
    return code == 0 and not timed_out and isinstance(text, str) and re.search(r"(?i)\bready\b", text) is not None


def pre_argv(cli, found):
    """The command that creates the session before the turn, for the CLI that has one (amp: `threads new` prints the URL; cursor: `agent create-chat` prints the chat id), else None."""
    return {"amp": [found, "threads", "new"], "cursor": [found, "create-chat"]}.get(cli)


MINIMAL = ("copilot", "vibe", "gemini")  # G-0374: CLIs whose session turn also carries optional flags; the retry drops them


def turn_argv(cli, found, prompt, sid=None, resume=False, minimal=False):
    """One turn of `cli` in its session. `sid` is the id given (GIVEN) or the id read (READ); `resume` says to continue it.
    A READ CLI with no id yet gets a plain turn. The route words are the ones `umwayi/routetable.py` holds for the CLI."""
    if cli == "opencode":
        # G-0374: opencode makes its own `ses_` id (read from the JSON of the first turn) and continues it with `-s`
        return [found, "run", "--standalone", "-m", OPENCODE_MODEL, "--format", "json"] + (["-s", sid] if resume and sid else []) + [prompt]
    if cli == "copilot":
        return [found] + ([] if minimal else ["--no-auto-update", "--no-color", "--silent"]) + ["-p", prompt, "--session-id", sid]
    if cli == "vibe":
        return [found] + ([] if minimal else ["--trust"]) + ["-p", prompt] + (["--resume", sid] if resume else ["--session-id", sid])
    if cli == "gemini":  # G-0373: `--session-id UUID` starts a new session; the help names no resume by id, `-r latest` is the nearest
        return [found] + ([] if minimal else ["--skip-trust"]) + ["-p", prompt] + (["-r", "latest"] if resume else ["--session-id", sid])
    if cli == "hermes":  # G-0373: `chat --oneshot -q PROMPT`, `--resume SESSION_ID`; no flag sets an id
        return [found, "chat", "--oneshot"] + (["--resume", sid] if resume and sid else []) + ["-q", prompt]
    if cli == "codex":
        if resume and sid:
            return [found, "exec", "resume", "--skip-git-repo-check", "--json", sid, prompt]
        return [found, "exec", "--skip-git-repo-check", "--json", prompt]
    if cli == "droid":
        return [found, "exec", "-o", "json"] + (["-s", sid] if resume and sid else []) + [prompt]
    if cli == "amp":
        return [found, "threads", "continue", sid, "-x", prompt] if sid else [found, "-x", prompt]
    if cli == "grok":
        return [found, "--output-format", "json", "--permission-mode", "plan"] + (["-r", sid] if resume else ["-s", sid]) + ["-p", prompt]
    if cli == "cursor":
        return [found, "--trust", "--mode", "ask", "-p", prompt, "--output-format", "json"] + (["--resume", sid] if sid else [])
    if cli == "kimi":
        return [found] + (["-S", sid] if resume and sid else []) + ["-p", prompt]
    if cli == "agy":
        return [found, "--mode", "plan"] + (["--conversation", sid] if resume and sid else []) + ["-p", prompt]  # G-0375: plan mode, that it is read only is unverified (G-0376)
    raise ValueError("no session shape for this CLI")
