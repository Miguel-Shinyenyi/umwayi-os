"""Layer 10 part 6: a small ACP v1 client over stdio, for `umwayi agent chat` with Kiro (transport acp).

Only the messages written down in adapters/NOTES-layer10.md, nothing else:

  * line-delimited JSON-RPC 2.0 on the agent's stdin and stdout (one JSON object per line);
  * initialize (protocol version 1, no client capabilities: no fs, no terminal, so the agent can
    never ask umwayi to read, write or run anything), session/new, session/prompt per owner line,
    session/cancel on Ctrl-C;
  * session/update: agent text and tool call lines are printed through safe_text; every other
    update type is ignored and never fails the session;
  * session/request_permission: answered through a callback (the rules, in agents.py) and, for
    Ask me first, the owner. Only allow_once or reject_once is ever selected, never an *_always
    option, never an option the agent did not offer; when in doubt reject_once, or cancelled if
    there is no reject_once option;
  * any other request from the agent gets JSON-RPC error -32601 and nothing is done;
  * a line that is not one JSON object (or longer than 4 MB), an error answer, another protocol
    version or a dropped connection ends the chat. A prompt is never sent twice.
  * part 7 (Claude Code), three options, all off for Kiro: session_meta is sent as _meta of
    session/new; gate_ready is polled after session/new for up to 30 s, and the chat ends before
    any owner line is sent if it never says True; set_mode is sent as session/set_mode before
    the first owner line, and an error answer ends the chat.

This module starts no program and imports nothing from umwayi: agents.py starts the agent, owns
the rules, the logbook and the stop, and calls Chat.run().
"""

from __future__ import annotations

import json
import os
import queue
import re
import threading
import time
from collections import deque

PROTOCOL_VERSION = 1
MAX_LINE = 4 * 1024 * 1024  # bytes in one line from the agent
CANCEL_WAIT = 10.0  # seconds to wait for the prompt answer after session/cancel
POLL = 0.1  # seconds between looks at the events
METHOD_NOT_FOUND = -32601
AUTH_REQUIRED = -32000
ALLOW, REJECT, ASK = "allow", "reject", "ask"
SIGN_IN = "Sign in with kiro-cli login, then try again."
LOAD_NOTE = "Session: opencode load failed (%s), a new session was made"  # G-0423: the one fixed line of a load that did not work
LOAD_GATE_WAIT = 8.0  # G-0454: seconds a LOADED session gets to confirm the gate; a load fires no session start event, so the plugin may stay silent, and then a new session is made
GATE_WAIT = 30.0  # seconds after session/new for gate_ready (part 7: the Claude Code canary)
GATE_NOT_CONFIRMED = "the first gate could not be confirmed in the ACP session"
MODEL_USED_UP = "the agent's model is used up for now"  # a fixed text; the agent's own error text is never logged
_LIMIT_WORDS = ("usage limit", "limit reached", "rate limit", "quota")
MODE_REFUSED = "the agent did not accept the default permission mode"
MODEL_OPTION = "model"  # part 8 (10.R13.11): the config option of the session/new answer that names the model
MODEL_MISMATCH = "the agent reported another model than the one of the agent"
AUTH_UPDATE = "_auth/status_update"  # part 7c (10.R12.8): the Claude adapter's push when who pays changes
_AUTH_KIND = re.compile(r"^[a-z][a-z0-9_]{0,39}$")  # params.authStatus.kind: only a short plain word is read

_INVISIBLE = ({0x061C, 0x200E, 0x200F, 0x2028, 0x2029, 0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF, 0x180E}
              | set(range(0x202A, 0x202F)) | set(range(0x2066, 0x206A)) | set(range(0x2061, 0x2065)))
_SESSION_ID = re.compile(r"^[A-Za-z0-9_.:@/+=-]{1,200}$")


def safe_text(text) -> str:
    """Agent text made safe for a terminal.

    C0 and C1 control characters (other than newline and tab), DEL, and bidirectional,
    zero-width and tag characters are shown as \\uXXXX (\\UXXXXXXXX above U+FFFF), so they can
    neither move the cursor nor hide or reorder what the owner reads.
    """
    out = []
    for ch in str(text):
        o = ord(ch)
        if ch in "\n\t":
            out.append(ch)
        elif o < 0x20 or 0x7F <= o <= 0x9F or o in _INVISIBLE or 0xE0000 <= o <= 0xE007F:
            out.append(f"\\u{o:04x}" if o <= 0xFFFF else f"\\U{o:08x}")
        else:
            out.append(ch)
    return "".join(out)


def select_outcome(options, want: str) -> dict:
    """The permission outcome for `want` (allow_once or reject_once). Never an *_always option, never invented.

    No option of the wanted kind: reject_once if offered, else cancelled.
    """
    def first(kind):
        if isinstance(options, list):
            for o in options:
                if isinstance(o, dict) and o.get("kind") == kind and isinstance(o.get("optionId"), str):
                    return o["optionId"]
        return None

    for kind in ((want, "reject_once") if want == "allow_once" else ("reject_once",)):
        chosen = first(kind)
        if chosen is not None:
            return {"outcome": "selected", "optionId": chosen}
    return {"outcome": "cancelled"}


def read_lines(fd: int, limit: int):
    """Lines (with their newline) from a file descriptor, read with os.read.

    Raw reads take no buffer lock, so a thread blocked here never stops the interpreter from
    exiting and never blocks a close. A line longer than `limit` is given as it is, so the caller
    can refuse it; the last piece without a newline is given at the end.
    """
    buf = b""
    while True:
        i = buf.find(b"\n")
        if i >= 0:
            yield buf[:i + 1]
            buf = buf[i + 1:]
            continue
        if len(buf) > limit:
            yield buf
            return
        chunk = os.read(fd, 65536)
        if not chunk:
            if buf:
                yield buf
            return
        buf += chunk


class _Stop(Exception):
    """The watcher said stop (kill switch, logbook, timeout). token is what the watcher returned."""

    def __init__(self, token):
        super().__init__("stop")
        self.token = token


# G-0431 (e2e four): `opencode acp` answered session/new with an error on Modal and the line named nothing. The line now adds the JSON-RPC
# error code (an integer) and ONE fixed class word from the error's message words. The message itself is never printed or kept.
_ERROR_CLASSES = (
    ("catalog_not_ready", ("catalognotready", "no models are available", "catalog not ready")),  # G-0438 (e2e six)
    ("auth_required", ("auth", "login", "log in", "sign in", "sign-in", "unauthorized", "credential", "api key")),
    ("rate_limited", ("rate limit", "rate-limit", "quota", "usage limit", "too many requests", "limit reached")),
    ("model_not_found", ("model not found", "unknown model", "no such model", "model is not available", "providermodelnotfound",
                         "model_not_found")),
    ("invalid_cwd", ("cwd", "directory", "no such file", "enoent", "not a git")),
    ("bad_params", ("param", "invalid", "schema", "validation", "required")),
    ("internal", ("internal",)),
)


def error_tag(msg) -> str:
    """` (code N, class WORD)` for the error of an answer: the integer code (or `none`) and a word of _ERROR_CLASSES or `other`.
    Pure and total. Nothing of the message or data is returned."""
    err = msg.get("error") if isinstance(msg, dict) else None
    if not isinstance(err, dict):
        return ""
    code = err.get("code")
    shown = str(code) if isinstance(code, int) and not isinstance(code, bool) and abs(code) < 10**9 else "none"
    try:
        text = json.dumps([err.get("message"), err.get("data")])[:4000].lower()
    except (TypeError, ValueError):
        text = ""
    word = next((w for w, needles in _ERROR_CLASSES if any(n in text for n in needles)), "other")
    return f" (code {shown}, class {word})"


# G-0438 (e2e six): `opencode acp` loads its model catalog in the background after it starts. A `session/new` that arrives first is
# answered with `No models are available` and the error name `CatalogNotReady`. A cold process in a slice hits it; a warm shell does not.
# The client waits and asks again, six times at most; each wait is one fixed line. No agent text is printed or kept.
CATALOG_WAITS = (2, 4, 6, 8, 10, 12)  # seconds before each of the six new asks (42 s in all)
CATALOG_LINE = "The agent said its model catalog is not ready (try {n} of 6), waiting {s} s.\n"
CATALOG_GIVE_UP = "The model catalog never became ready (6 tries)."
CATALOG_FACTS = "Catalog facts: initialize answered in %.1f s, session/new asked %d times over %.1f s, last error name %s."  # G-0446: numbers and one plain word


def catalog_not_ready(msg) -> bool:
    """True when an answer is the error of a model catalog that is not loaded yet: the error name CatalogNotReady in its data or the words
    `No models are available` in its message. Pure and total."""
    err = msg.get("error") if isinstance(msg, dict) else None
    if not isinstance(err, dict):
        return False
    data = err.get("data")
    if isinstance(data, dict) and data.get("errorName") == "CatalogNotReady":
        return True
    message = err.get("message")
    return isinstance(message, str) and "no models are available" in message.lower()


def _is_limit_error(msg: dict) -> bool:
    """True when the error of an answer says that the model's usage limit is reached (seen with OpenCode's free
    models, 2026-12-12: `Free usage limit reached`). Only these words are looked for, in the message and the data."""
    err = msg.get("error")
    if not isinstance(err, dict):
        return False
    try:
        text = json.dumps([err.get("message"), err.get("data")])[:4000].lower()
    except (TypeError, ValueError):
        return False
    return any(word in text for word in _LIMIT_WORDS)


class _Failed(Exception):
    """The chat cannot go on. why is for the logbook (fixed text, never agent text); lines are for the owner."""

    def __init__(self, why: str, lines: list):
        super().__init__(why)
        self.why = why
        self.lines = lines


class Chat:
    """One ACP chat. run() returns ("done", how) | ("failed", why, lines) | ("stopped", token)."""

    def __init__(self, proc, out, owner, workdir: str, permission, tick, queue_lines, client_version: str,
                 tick_interval: float = 1.0, session_meta=None, gate_ready=None, set_mode=None, on_auth=None,
                 expect_model=None, sign_in=None, load_id=None):
        self.proc = proc
        self.out = out  # the owner's screen
        self.owner = owner  # the owner's input, a file descriptor (stdin)
        self.workdir = workdir
        self.permission = permission  # callback(tool_call dict) -> ALLOW | REJECT | ASK
        self.tick = tick  # callback() -> None, or a token that means stop now
        self.queue_lines = queue_lines  # callback() -> lines for :queue
        self.client_version = client_version
        self.events = queue.Queue()
        self.wlock = threading.Lock()
        self.next_id = 0
        self.responses = {}
        self.lines = deque()  # owner lines not used yet
        self.owner_done = False
        self.perms = deque()  # permission requests not answered yet
        self.turn = None  # the id of the session/prompt in flight
        self.abandoned = set()  # prompt ids whose answer is no longer awaited
        self.sid = None
        self.last_error = None  # G-0436: the `error` object of the last failed answer, for the run's private why lines (never printed here)
        self.interrupted = False
        self.mid_line = False
        self.tick_interval = tick_interval  # the same interval as the watcher in agents.py
        self.last_tick = time.monotonic()
        # part 7 (Claude Code); all None for Kiro: no _meta, no waiting, no session/set_mode
        self.session_meta = session_meta  # a dict sent as _meta of session/new
        self.gate_ready = gate_ready  # callback() -> True once the first gate is confirmed
        self.set_mode = set_mode  # a mode id sent with session/set_mode once the gate is confirmed
        # part 7c (10.R12.8); None for Kiro: callback(kind) -> None, or a token that stops the chat
        self.on_auth = on_auth
        # part 8 (OpenCode, 10.R13.11 and 10.R13.12); both None for Kiro and Claude Code
        self.expect_model = expect_model  # the model the session/new answer must name (option "model")
        self.sign_in = sign_in  # the line for an auth_required error, instead of the Kiro one
        # G-0423: an id a session/new gave before; used with session/load only when the agent advertises loadSession
        self.load_id = load_id if isinstance(load_id, str) and _SESSION_ID.match(load_id) else None
        self.replaying = False  # True while session/load runs: the agent replays the old turns, and none of that is shown
        self.loaded = False  # True when this chat took its session from session/load
        self.load_note = None  # one fixed line when a load was tried and a new session was made instead
        self.pause = None  # G-0438: a test replaces the wait of the catalog retry (a function of the seconds)
        self.catalog_gave_up = False
        self.catalog_facts = []  # G-0446: one fixed line of numbers when the catalog never became ready (private why file)
        self.catalog_notes = []  # G-0438: the fixed retry lines (a Run prints only the agent's text, so agents.py reads these)

    # ------------------------------------------------------------ called from the SIGINT handler

    def interrupt(self) -> None:
        self.interrupted = True

    # ------------------------------------------------------------ output

    def say(self, text: str) -> None:
        if self.mid_line and not text.startswith("\n"):
            text = "\n" + text
        self.out.write(text)
        self.out.flush()
        self.mid_line = not text.endswith("\n")

    # ------------------------------------------------------------ writing to the agent

    def _send(self, msg: dict) -> None:
        line = json.dumps(msg, ensure_ascii=False, separators=(",", ":")) + "\n"  # never an embedded newline
        try:
            with self.wlock:
                self.proc.stdin.write(line.encode("utf-8"))
                self.proc.stdin.flush()
        except (OSError, ValueError):
            raise _Failed("the connection to the agent was lost",
                          ["The connection to the agent was lost. The chat ended (exit 2)."]) from None

    def _request(self, method: str, params: dict) -> int:
        self.next_id += 1
        self._send({"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params})
        return self.next_id

    def _notify(self, method: str, params: dict) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def _answer(self, req_id, result: dict) -> None:
        self._send({"jsonrpc": "2.0", "id": req_id, "result": result})

    # ------------------------------------------------------------ the two readers

    def _read_agent(self) -> None:
        try:
            for raw in read_lines(self.proc.stdout.fileno(), MAX_LINE):
                if len(raw) > MAX_LINE + 1 or (len(raw) > MAX_LINE and not raw.endswith(b"\n")):
                    self.events.put(("bad", "a line longer than 4 MB"))
                    return
                try:
                    msg = json.loads(raw.decode("utf-8"))
                except (UnicodeDecodeError, ValueError, RecursionError):
                    msg = None
                if not isinstance(msg, dict):
                    self.events.put(("bad", "a line that is not one JSON object"))
                    return
                if "method" in msg and "id" in msg:
                    if msg.get("method") == "session/request_permission":
                        self.events.put(("permission", msg))
                    else:  # fs/*, terminal/*, anything else: refused, nothing is read or run
                        try:
                            with self.wlock:
                                self.proc.stdin.write((json.dumps({"jsonrpc": "2.0", "id": msg["id"], "error": {
                                    "code": METHOD_NOT_FOUND, "message": "Method not found"}}) + "\n").encode("utf-8"))
                                self.proc.stdin.flush()
                        except (OSError, ValueError, TypeError):
                            pass
                elif "method" in msg:
                    self.events.put(("notify", msg))
                elif "id" in msg:
                    self.events.put(("response", msg))
                else:
                    self.events.put(("bad", "a message that is not a request, an answer or a notification"))
                    return
        except (OSError, ValueError):
            pass
        self.events.put(("eof",))

    def _read_owner(self) -> None:
        try:
            for raw in read_lines(self.owner, 1024 * 1024):
                self.events.put(("owner", raw.decode("utf-8", "replace").rstrip("\r\n")))
        except (OSError, ValueError):
            pass
        self.events.put(("owner_eof",))

    # ------------------------------------------------------------ events

    def _pump(self):
        """Handle at most one event; run the watcher once a second. Raises _Stop or _Failed."""
        now = time.monotonic()
        if now - self.last_tick >= self.tick_interval:
            self.last_tick = now
            token = self.tick()
            if token is not None:
                raise _Stop(token)
        try:
            ev = self.events.get(timeout=POLL)
        except queue.Empty:
            return
        kind = ev[0]
        if kind == "owner":
            self.lines.append(ev[1])
        elif kind == "owner_eof":
            self.owner_done = True
        elif kind == "notify":
            self._update(ev[1])
        elif kind == "permission":
            self.perms.append(ev[1])
        elif kind == "response":
            self.responses[ev[1].get("id")] = ev[1]
        elif kind == "eof":
            raise _Failed("the agent closed the connection",
                          ["The agent closed the connection. The chat ended (exit 2); no prompt is sent again."])
        else:
            raise _Failed(f"the agent sent {ev[1]}", [f"The agent sent {ev[1]}. The chat ended (exit 2)."])

    def _call(self, method: str, params: dict) -> dict:
        rid = self._request(method, params)
        while rid not in self.responses:
            self._pump()
            self.interrupted = False  # nothing to cancel before the session exists
        return self.responses.pop(rid)

    def _update(self, msg: dict) -> None:
        params = msg.get("params")
        if msg.get("method") == AUTH_UPDATE:
            # only params.authStatus.kind, and only a short plain word; the label, account, plan and email are not
            # read. No readable kind is ignored: the adapter sends "cannot tell" as silence.
            status = params.get("authStatus") if isinstance(params, dict) else None
            kind = status.get("kind") if isinstance(status, dict) else None
            if self.on_auth is not None and isinstance(kind, str) and _AUTH_KIND.match(kind):
                token = self.on_auth(kind)
                if token is not None:
                    raise _Stop(token)
            return
        if msg.get("method") != "session/update" or not isinstance(params, dict) or self.replaying:
            return
        u = params.get("update")
        if not isinstance(u, dict):
            return
        kind = u.get("sessionUpdate")
        if kind == "agent_message_chunk":
            c = u.get("content")
            if isinstance(c, dict) and c.get("type") == "text" and isinstance(c.get("text"), str):
                text = safe_text(c["text"])
                self.out.write(text)
                self.out.flush()
                self.mid_line = bool(text) and not text.endswith("\n") or (self.mid_line and not text)
        elif kind == "tool_call":
            title = u.get("title") if isinstance(u.get("title"), str) else "(no title)"
            tkind = u.get("kind") if isinstance(u.get("kind"), str) else "other"
            self.say(f"tool: {safe_text(title)} [{safe_text(tkind)}]\n")
        # every other update type is ignored

    # ------------------------------------------------------------ permission requests

    def _owner_answer(self) -> str | None:
        """The next owner line, '' at the end of input, None after Ctrl-C."""
        while True:
            if self.interrupted:
                return None
            if self.lines:
                return self.lines.popleft()
            if self.owner_done:
                return ""
            self._pump()

    def _serve_permission(self, msg: dict, cancel: bool = False) -> None:
        req_id = msg.get("id")
        params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
        options = params.get("options")
        tool_call = params.get("toolCall") if isinstance(params.get("toolCall"), dict) else {}
        cancel_turn = False
        if cancel:
            outcome = {"outcome": "cancelled"}
        else:
            try:
                verdict = self.permission(tool_call)
            except Exception:
                verdict = REJECT
            if verdict == ALLOW:
                outcome = select_outcome(options, "allow_once")
            elif verdict == ASK:
                title = tool_call.get("title") if isinstance(tool_call.get("title"), str) else "(no title)"
                tkind = tool_call.get("kind") if isinstance(tool_call.get("kind"), str) else "other"
                self.say(f"The agent asks to use a tool: {safe_text(title)} [{safe_text(tkind)}]\n"
                         "The rules say Ask me first. Allow once? [y/N] ")
                answer = self._owner_answer()
                if answer is None:  # Ctrl-C: this request is answered cancelled first, then the turn is cancelled
                    self.say("\n")
                    outcome = {"outcome": "cancelled"}
                    cancel_turn = True
                else:
                    self.mid_line = False
                    outcome = select_outcome(options, "allow_once" if answer.strip() == "y" else "reject_once")
            else:  # REJECT, or anything unknown
                outcome = select_outcome(options, "reject_once")
        if req_id is not None:
            self._answer(req_id, {"outcome": outcome})
        if cancel_turn:
            self._cancel_turn()

    # ------------------------------------------------------------ Ctrl-C

    def _cancel_turn(self) -> None:
        """session/cancel, every open permission answered cancelled, then up to CANCEL_WAIT for the prompt answer."""
        self.interrupted = False
        if self.turn is None:
            self.say("(Ctrl-C: no turn is running. Type :quit to end the chat.)\n")
            return
        self._notify("session/cancel", {"sessionId": self.sid})
        deadline = time.monotonic() + CANCEL_WAIT
        while self.turn not in self.responses and time.monotonic() < deadline:
            while self.perms:
                self._serve_permission(self.perms.popleft(), cancel=True)
            self._pump()
            self.interrupted = False
        while self.perms:
            self._serve_permission(self.perms.popleft(), cancel=True)
        if self.turn in self.responses:
            self._end_turn()
        else:
            self.say(f"The agent did not answer the cancel within {CANCEL_WAIT:.0f} s. Back to you.\n")
            self.abandoned.add(self.turn)
            self.turn = None

    def _end_turn(self) -> None:
        msg = self.responses.pop(self.turn)
        self.turn = None
        if "error" in msg:
            self.last_error = msg.get("error")
            if self.sign_in is not None and self._is_auth_error(msg):
                raise _Failed("the agent needs a sign in", [self.sign_in])
            raise _Failed("the agent answered a prompt with an error",
                          [f"The agent answered the prompt with an error{error_tag(msg)}. The chat ended (exit 2)."])
        result = msg.get("result") if isinstance(msg.get("result"), dict) else {}
        reason = result.get("stopReason") if isinstance(result.get("stopReason"), str) else "(none)"
        self.say(f"[stop reason: {safe_text(reason)}]\n")

    def _cleanup(self) -> None:
        """Before a stop: cancel the turn, answer open permissions cancelled, close the agent's stdin. Best effort."""
        try:
            if self.turn is not None and self.sid is not None:
                self._notify("session/cancel", {"sessionId": self.sid})
            while self.perms:
                self._serve_permission(self.perms.popleft(), cancel=True)
        except _Failed:
            pass
        try:
            self.proc.stdin.close()
        except (OSError, ValueError):
            pass

    # ------------------------------------------------------------ the chat

    def _start_session(self) -> None:
        began = time.monotonic()
        init = self._call("initialize", {"protocolVersion": PROTOCOL_VERSION, "clientCapabilities": {},
                                         "clientInfo": {"name": "umwayi", "version": self.client_version}})
        init_s = time.monotonic() - began
        self._check_error(init, "initialize")
        version = (init.get("result") or {}).get("protocolVersion") if isinstance(init.get("result"), dict) else None
        if not (isinstance(version, int) and not isinstance(version, bool) and version == PROTOCOL_VERSION):
            raise _Failed("the agent answered another protocol version than 1",
                          [f"The agent answered protocol version {safe_text(repr(version)[:40])}; umwayi speaks only "
                           "version 1. The chat ended (exit 2)."])
        params = {"cwd": self.workdir, "mcpServers": []}
        if self.session_meta is not None:
            params["_meta"] = self.session_meta
        new = self._try_load(init, params) if self.load_id else None
        if new is not None and self.gate_ready is not None:  # G-0454: a loaded session must confirm the gate too, or a new one is made in this run
            self.sid = self.load_id
            if not self._gate_within(LOAD_GATE_WAIT):
                self.loaded = False
                self.sid = None
                self.load_note = LOAD_NOTE % "gate_not_confirmed"
                new = None
        if new is None:
            first_ask = time.monotonic()
            new = self._call("session/new", params)
            for number, seconds in enumerate(CATALOG_WAITS, 1):  # G-0438: the catalog loads in the background
                if not catalog_not_ready(new):
                    break
                self.catalog_notes.append(CATALOG_LINE.format(n=number, s=seconds).rstrip("\n"))
                self.say(CATALOG_LINE.format(n=number, s=seconds))
                self._wait(seconds)
                new = self._call("session/new", params)
            self.catalog_gave_up = catalog_not_ready(new)
            if self.catalog_gave_up:  # G-0446: what the next Modal run must show: how long, how often, and the error name
                data = (new.get("error") or {}).get("data")
                name = data.get("errorName") if isinstance(data, dict) else None
                word = name if isinstance(name, str) and re.fullmatch(r"[A-Za-z]{1,40}", name) else "other"
                self.catalog_facts.append(CATALOG_FACTS % (init_s, len(CATALOG_WAITS) + 1, time.monotonic() - first_ask, word))
            self._check_error(new, "session/new")
        sid = (new.get("result") or {}).get("sessionId") if isinstance(new.get("result"), dict) else None
        if not (isinstance(sid, str) and _SESSION_ID.match(sid)):
            raise _Failed("the agent gave no usable session id",
                          ["The agent gave no usable session id. The chat ended (exit 2)."])
        self.sid = sid
        if self.expect_model is not None:  # before anything of the owner is sent
            if self.loaded:  # G-0466 (opencode issue 70825): a loaded session may drop the chosen model, so it is chosen again
                new = {"result": self._choose_model_again(new["result"])}
            self._check_model(new["result"])
        if self.gate_ready is not None:  # nothing of the owner is sent before the gate is confirmed
            if not self._gate_within(GATE_WAIT):
                raise _Failed(GATE_NOT_CONFIRMED, ["The first gate could not be confirmed in the ACP session. "
                                                   "Nothing was sent."])
        if self.set_mode is not None:
            answer = self._call("session/set_mode", {"sessionId": self.sid, "modeId": self.set_mode})
            if "error" in answer:
                raise _Failed(MODE_REFUSED, ["The agent did not accept the default permission mode."])

    def _gate_within(self, seconds: float) -> bool:
        """True once gate_ready says yes, False after `seconds`. The watcher still runs; owner lines wait in self.lines."""
        deadline = time.monotonic() + seconds
        while not self.gate_ready():
            if time.monotonic() >= deadline:
                return False
            self._pump()
            self.interrupted = False
        return True

    def _try_load(self, init: dict, params: dict):
        """G-0423: `session/load` of the saved id, when the initialize answer advertises `loadSession: true`. Returns the answer shaped
        like a session/new answer (with the saved id) or None, and then the caller makes a new session; `load_note` holds the one
        fixed line that says why. Any error is a load failure; a real sign in fault shows again at session/new."""
        caps = (init.get("result") or {}).get("agentCapabilities") if isinstance(init.get("result"), dict) else None
        if not (isinstance(caps, dict) and caps.get("loadSession") is True):
            self.load_note = LOAD_NOTE % "not_advertised"
            return None
        self.replaying = True
        try:
            answer = self._call("session/load", dict(params, sessionId=self.load_id))
        finally:
            self.replaying = False
        if "error" in answer:  # an auth error shows again at session/new, which ends the chat as before
            self.load_note = LOAD_NOTE % "refused"
            return None
        result = answer.get("result") if isinstance(answer.get("result"), dict) else {}
        self.loaded = True
        return {"result": dict(result, sessionId=self.load_id)}

    def _choose_model_again(self, result: dict) -> dict:
        """G-0466: after `session/load`, send the model choice again when the answer does not already name the agent's model. The
        stable `session/set_config_option` (configId `model`) when the answer lists the `model` option or no `models` block; the older
        `session/set_model` (modelId) when the answer has only a `models` block. Returns the answer's result with the new option list
        (or a `model` option made from the accepted choice). A refusal ends the chat like a wrong model (MODEL_MISMATCH)."""
        options = result.get("configOptions")
        for o in options if isinstance(options, list) else []:
            if isinstance(o, dict) and o.get("id") == MODEL_OPTION and o.get("currentValue") == self.expect_model:
                return result
        if not isinstance(options, list) and isinstance(result.get("models"), dict):
            if result["models"].get("currentModelId") == self.expect_model:
                return dict(result, configOptions=[{"id": MODEL_OPTION, "currentValue": self.expect_model}])
            answer = self._call("session/set_model", {"sessionId": self.sid, "modelId": self.expect_model})
        else:
            answer = self._call("session/set_config_option", {"sessionId": self.sid, "configId": MODEL_OPTION, "value": self.expect_model})
        if "error" in answer:
            raise _Failed(MODEL_MISMATCH, [f"The agent did not take the model {safe_text(self.expect_model)} after loading the session. "
                                           "The chat ended (exit 2)."])
        got = answer.get("result") if isinstance(answer.get("result"), dict) else {}
        if isinstance(got.get("configOptions"), list):
            return dict(result, configOptions=got["configOptions"])
        return dict(result, configOptions=[{"id": MODEL_OPTION, "currentValue": self.expect_model}])  # accepted without a list: the choice stands

    def _check_model(self, result: dict) -> None:
        """The `model` config option must be there and its currentValue must be exactly the agent's model."""
        options = result.get("configOptions")
        current = None
        if isinstance(options, list):
            for o in options:
                if isinstance(o, dict) and o.get("id") == MODEL_OPTION:
                    current = o.get("currentValue")
                    break
        if not (isinstance(current, str) and current == self.expect_model):
            raise _Failed(MODEL_MISMATCH, [f"The agent reported another model than {safe_text(self.expect_model)}. "
                                           "The chat ended (exit 2)."])

    @staticmethod
    def _is_auth_error(msg: dict) -> bool:
        err = msg.get("error")
        code = err.get("code") if isinstance(err, dict) else None
        text = err.get("message") if isinstance(err, dict) and isinstance(err.get("message"), str) else ""
        return code == AUTH_REQUIRED or "auth" in text.lower()

    def _wait(self, seconds: float) -> None:
        """G-0438: wait `seconds` while the watcher still runs (the kill switch and the time limit are looked at every second)."""
        if self.pause is not None:
            self.pause(seconds)
            return
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self._pump()
            self.interrupted = False

    def _check_error(self, msg: dict, method: str) -> None:
        if msg.get("error") is None:
            return
        self.last_error = msg.get("error")
        if self._is_auth_error(msg):
            raise _Failed("the agent needs a sign in", [self.sign_in or SIGN_IN])
        lines = [f"The agent answered {method} with an error{error_tag(msg)}. The chat ended (exit 2)."]
        if method == "session/new" and getattr(self, "catalog_gave_up", False):
            lines.append(CATALOG_GIVE_UP)
        raise _Failed(f"the agent answered {method} with an error", lines)

    def run(self):
        threading.Thread(target=self._read_agent, name="umwayi-acp-agent", daemon=True).start()
        threading.Thread(target=self._read_owner, name="umwayi-acp-owner", daemon=True).start()
        try:
            self._start_session()
            self.say("Connected. Type a message, :queue to see the queue, or :quit to end the chat.\n")
            while True:
                if self.interrupted:
                    self._cancel_turn()
                    continue
                if self.perms:
                    self._serve_permission(self.perms.popleft())
                    continue
                if self.turn is not None and self.turn in self.responses:
                    self._end_turn()
                    continue
                for rid in [r for r in self.responses if r in self.abandoned]:
                    self.responses.pop(rid)  # a late answer to a cancelled turn
                    self.abandoned.discard(rid)
                if self.turn is None and self.lines:
                    line = self.lines.popleft()
                    if line.startswith(":"):
                        cmd = line.strip()
                        if cmd == ":quit":
                            return ("done", "quit")
                        if cmd == ":queue":
                            self.say("\n".join(self.queue_lines()) + "\n")
                        else:
                            self.say("Unknown umwayi command. Use :queue or :quit.\n")
                    elif line.strip():
                        self.turn = self._request("session/prompt", {
                            "sessionId": self.sid, "prompt": [{"type": "text", "text": line}]})
                    continue
                if self.turn is None and self.owner_done:
                    return ("done", "end of input")
                self._pump()
        except _Stop as s:
            self._cleanup()
            return ("stopped", s.token)
        except _Failed as f:
            self._cleanup()
            return ("failed", f.why, f.lines)


def _usage_of(result):
    """G-0557: `(input, output)` token counts from the `usage` object of a `session/prompt` result (`inputTokens`, `outputTokens`; also under `_meta`), or None
    when the answer has none or the numbers are not plain non negative integers. Only numbers are read, never text."""
    for holder in (result, result.get("_meta") if isinstance(result.get("_meta"), dict) else {}):
        u = holder.get("usage")
        if isinstance(u, dict):
            a, b = u.get("inputTokens"), u.get("outputTokens")
            if all(isinstance(n, int) and not isinstance(n, bool) and 0 <= n < 10 ** 9 for n in (a, b)):
                return (a, b)
    return None


class Run(Chat):
    """W9.13: one non-interactive turn of an OpenCode agent, for a goal helper.

    The same client as `Chat` (initialize, session/new with the model compared, the canary waited for, permission requests
    asked of the rules), with the owner taken out: the prompt is given, nobody answers, so an Ask me first is rejected.
    Only the agent's message text goes to `out` (the last line of it carries the tag the supervisor reads); a tool line,
    "Connected" and the stop reason are never printed. One `session/prompt`, no second one, ended at its first answer.
    run() returns ("done", stopReason) | ("failed", why, lines) | ("stopped", token)."""

    def __init__(self, proc, out, workdir: str, permission, tick, client_version: str, prompt: str,
                 tick_interval: float = 1.0, gate_ready=None, expect_model=None, sign_in=None, load_id=None):
        def no_ask(tool_call):  # R6: nobody is at the terminal, so Ask me first is a reject, never an allow
            verdict = permission(tool_call)
            return REJECT if verdict == ASK else verdict

        super().__init__(proc, out, None, workdir, no_ask, tick, lambda: [], client_version, tick_interval=tick_interval,
                         gate_ready=gate_ready, expect_model=expect_model, sign_in=sign_in, load_id=load_id)
        self.prompt = prompt

    def say(self, text: str) -> None:
        """Nothing but the agent's message text reaches `out`: no tool line, no stop reason, no permission text."""

    def _finish(self):
        msg = self.responses.pop(self.turn)
        self.turn = None
        if "error" in msg:
            self.last_error = msg.get("error")
            if self.sign_in is not None and self._is_auth_error(msg):
                raise _Failed("the agent needs a sign in", [self.sign_in])
            if _is_limit_error(msg):
                raise _Failed(MODEL_USED_UP, ["The agent's model answered that its usage limit is reached. The run "
                                              "ended (exit 2)."])
            raise _Failed("the agent answered the prompt with an error",
                          [f"The agent answered the prompt with an error{error_tag(msg)}. The run ended (exit 2)."])
        result = msg.get("result") if isinstance(msg.get("result"), dict) else {}
        reason = result.get("stopReason") if isinstance(result.get("stopReason"), str) else "(none)"
        self.usage = _usage_of(result)  # G-0557: the token counts of the answer when the agent gives them (UNPROVEN for OpenCode 2.3.0: no real run was read)
        return ("done", safe_text(reason)[:40])

    def run(self):
        threading.Thread(target=self._read_agent, name="umwayi-acp-agent", daemon=True).start()
        try:
            self._start_session()
            self.turn = self._request("session/prompt", {
                "sessionId": self.sid, "prompt": [{"type": "text", "text": self.prompt}]})
            while True:
                if self.perms:
                    self._serve_permission(self.perms.popleft())
                    continue
                if self.turn in self.responses:
                    return self._finish()
                self._pump()
        except _Stop as s:
            self._cleanup()
            return ("stopped", s.token)
        except _Failed as f:
            self._cleanup()
            return ("failed", f.why, [line.replace("The chat ended", "The run ended") for line in f.lines])

