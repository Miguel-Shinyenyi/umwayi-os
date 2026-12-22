"""G-0423 (owner, 2026-12-21): the ACP PROBE. An OpenCode agent runs as `opencode acp`, which umwayi only ever started with `session/new`
(`umwayi/acp.py`), so those agents hold no session between runs. `session/load` is the ACP way to take a session back. Whether the
installed OpenCode does it is a fact to measure, not to assume: this probe starts `opencode acp` twice in the probe folder as the
project user. Run one sends `initialize` and `session/new`; run two sends `initialize` and `session/load` of the id run one gave.

Lines: `ACP probe: opencode created (works)`, then `loaded (works)` | `load failed (WORD)` | `not advertised` | `skipped (WORD)`.
Only fixed words and one yes or no are printed: never an id, a path or a reply text. Two requests in all, 90 s a run. A probe fact
`acp_load: works` is what a later change needs before an OpenCode agent is given the helper session path (default off).
This file starts no program: the caller's `run(argv, stdin_text)` does, and gives the text the program printed."""
from __future__ import annotations

import json
import re

TURN_S = 90  # seconds for one run of `opencode acp`
HOLD_S = 12  # seconds stdin stays open after the two lines: `opencode acp` ends at once when its stdin ends, before it answers `session/new` (read on the Mac, G-0428)
REQUESTS = 2  # `opencode acp` is started twice
PROTOCOL = 1
_ID = re.compile(r"^[A-Za-z0-9_.:@/+=-]{1,200}$")
_WORD = re.compile(r"[a-z][a-z_]{0,23}")

LINE_CREATED = "ACP probe: opencode created (works)"
LINE_CREATE_FAILED = "ACP probe: opencode create failed (%s)"
LINE_LOADED = "ACP probe: opencode loaded (works)"
LINE_LOAD_FAILED = "ACP probe: opencode load failed (%s)"
LINE_NOT_ADVERTISED = "ACP probe: opencode load not advertised"
LINE_SKIPPED = "ACP probe: opencode skipped (%s)"
SPENT_LINE = "Spent: acp_probe %d requests (measured this slice)"


def hold_argv(found) -> list:
    """The command of one run: `sh` feeds the two lines (its stdin), then keeps the pipe open for HOLD_S seconds, so `opencode acp` has
    the time to answer `session/new` or `session/load`; it ends when the pipe closes. No new program is started by this file."""
    return ["sh", "-c", '{ cat; sleep %d; } | "$0" acp' % HOLD_S, str(found)]


def requests_text(method: str, cwd: str, session_id=None) -> str:
    """The lines to send to `opencode acp`: initialize, then `session/new` or `session/load`, one JSON object a line."""
    init = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": PROTOCOL, "clientCapabilities": {}, "clientInfo": {"name": "umwayi", "version": "probe"}}}
    params = {"cwd": cwd, "mcpServers": []}
    if method == "session/load":
        params["sessionId"] = session_id
    second = {"jsonrpc": "2.0", "id": 2, "method": method, "params": params}
    return json.dumps(init) + "\n" + json.dumps(second) + "\n"


def answers(text) -> dict:
    """{id: message} of the JSON lines of the program's output that answer a request (an `id` and a `result` or `error`)."""
    found = {}
    for line in (text if isinstance(text, str) else "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            continue
        if isinstance(msg, dict) and msg.get("id") in (1, 2) and ("result" in msg or "error" in msg):
            found[msg["id"]] = msg
    return found


def created(text):
    """`(session_id or None, load_advertised, word)` of run one's output. word is a fixed word when there is no usable id."""
    got = answers(text)
    init, new = got.get(1), got.get(2)
    caps = ((init or {}).get("result") or {}).get("agentCapabilities") if isinstance((init or {}).get("result"), dict) else None
    advertised = isinstance(caps, dict) and caps.get("loadSession") is True
    if init is None:
        return None, False, "no_answer"
    if "error" in init:
        return None, False, "initialize_refused"
    if new is None:
        return None, advertised, "closed_early"  # G-0428: the program answered `initialize` and ended before it answered `session/new`
    if "error" in new:
        return None, advertised, "refused"
    sid = (new.get("result") or {}).get("sessionId") if isinstance(new.get("result"), dict) else None
    if not (isinstance(sid, str) and _ID.match(sid)):
        return None, advertised, "no_id"
    return sid, advertised, ""


def loaded(text) -> str:
    """The fixed word of run two's output: `` (empty) when the load was answered with a result, else why not."""
    got = answers(text)
    answer = got.get(2)
    if answer is None:
        return "no_answer" if 1 not in got else "closed_early"
    if "error" in answer:
        return "refused"
    return "" if isinstance(answer.get("result"), (dict, type(None))) and "result" in answer else "bad_answer"


def step(out, found, run, cwd, ask_ok=True) -> dict:
    """The two runs. `run(argv, stdin_text)` gives `(ok, text)` (`ok` False when the program failed to run or timed out; the word of
    a failure is `timed_out` or `fault`, passed as the text). Returns the counts: `requests` and `result` (`works`, `failed`,
    `not_advertised` or `skipped`)."""
    counts = {"requests": 0, "result": "skipped"}
    if not found:
        out(LINE_SKIPPED % "not_installed")
        return counts
    if not ask_ok:
        out(LINE_SKIPPED % "not_signed_in")
        return counts
    argv = hold_argv(found)
    counts["requests"] += 1
    ok, text = run(argv, requests_text("session/new", cwd))
    sid, advertised, word = created(text if ok else "")
    if sid is None:
        fixed = text if (not ok and isinstance(text, str) and _WORD.fullmatch(text)) else (word or "failed")
        out(LINE_CREATE_FAILED % fixed)
        counts["result"] = "failed"
        return counts
    out(LINE_CREATED)
    if not advertised:
        out(LINE_NOT_ADVERTISED)
        counts["result"] = "not_advertised"
        return counts
    counts["requests"] += 1
    ok, text = run(argv, requests_text("session/load", cwd, sid))
    word = loaded(text) if ok else (text if isinstance(text, str) and _WORD.fullmatch(text) else "failed")
    if word:
        out(LINE_LOAD_FAILED % word)
        counts["result"] = "failed"
        return counts
    out(LINE_LOADED)
    counts["result"] = "works"
    return counts
