"""G-0372: the session words of every signed in CLI, read from each CLI's own `--help` on 2026-12-20. Pure rules; it starts no
program and reads no network (`deploy/container.py` runs the turns).

One kind, on the owner's order of 2026-12-20 ("do not create the session id externally: you start a session, the CLI creates
its own id, you grab it and use it when resuming"): READ. The first turn is started WITHOUT an id of ours, the id is read from the
output of that turn, kept in the project's session record (`cli_id`) and passed back next time with the CLI's own resume words:
codex `exec resume ID`, copilot `--resume ID`, vibe `--resume ID`, grok `-r ID`, opencode `run -s ID`, droid `exec -s ID`, amp
`threads continue ID`, kimi `-S ID`, agy `--conversation ID`, cursor `--resume ID`. Whether a CLI prints its id in the shape searched
for here is NOT confirmed for most of them (no help text shows the output): an id that is not found is reported, never guessed, and
the helper stays in the probe in a fresh turn. (GIVEN, an id of ours, is kept only for the two helpers whose sessions the goal runs
already hold: Claude Code and Muse, `helpersession.flags`; they are not in this table.)

An id is accepted only when the whole value is a UUID (amp: `T-` and a UUID). Nothing else in an output is kept."""
from __future__ import annotations

import json
import re

from umwayi import failcause

GIVEN, READ = "given", "read"
# Owner 2026-12-20: "do not create the session id externally: you start a session, the CLI creates its own id, you grab it and use it
# when resuming." So every CLI of this table is READ. (Claude Code and Muse keep the ids they already hold: `helpersession.flags`.)
KIND = {"opencode": READ, "copilot": READ, "vibe": READ, "grok": READ, "gemini": READ, "codex": READ, "droid": READ,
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
ANSWER_MAX = 1024 * 1024  # G-0477: the reply of a JSON turn is read from this much of the output (what a run keeps: `agents.MUSE_OUTPUT_MAX`); a copilot turn prints about 40 KB of events before its `assistant.message` for an 11 KB prompt, so the 64 KB cap left no margin
ANSWER_CLIS = ("copilot", "vibe", "agy", "amp")  # G-0381: their turn prints JSON that echoes the prompt, so the answer is read from the reply field
WORKSPACE_REFUSED = re.compile(r"(?i)created in workspace")  # G-0381 (Q-1090): Muse refused to resume a session outside the folder it was made in
MUSE_DROP_AUDIT = "Session probe: %s muse session dropped on %s: it was made in a folder this run cannot use (one try, not a second one against the cap)"  # G-0382 (Q-1100)
MUSE_DROPPED_LINE = "Session probe: %s muse session dropped (made in another folder), created again"

RESUME_FAILED_LINE = "Session probe: %s resume failed, created again (%s)"
REASON_LINE = "Session probe: %s first turn failed (%s)"  # G-0374 (Q-1048): exit code and one scrubbed line, never an id
FRESH_TURN_LINE = "Session probe: %s session turn failed, probed in a fresh turn (%s)"
FLAG_REFUSED_LINE = "Session probe: %s created, its session flag was refused, probed in a fresh turn (%s)"
NOT_READABLE_LINE = "Session probe: %s created, session id not readable from its output, probed in a fresh turn (%s)"
KEPT_LINE = "Session probe: %s created (works), session id kept"

# What the help texts confirm and what they do not. The limits part and docs/modal-deploy.md say the second list.
CONFIRMED = ("copilot --resume (it refused --session-id for a new session)", "vibe --resume", "opencode run -s", "grok -r", "codex exec resume ID",
             "droid exec -s", "kimi -S", "agy --conversation", "agent create-chat and --resume", "hermes --resume ID")
UNVERIFIED = ("opencode prints its id as sessionID in `run --format json` (its own ids are ses_ words, a UUID of ours was refused)",
              "that copilot, vibe, grok and gemini print their session id in the first turn (a JSON key or a `session id:` line is searched, nothing more)", "muse resumes only in the workspace it was "
              "created in (the probe runs in the agent's workdir)", "where codex, droid and amp print their id", "amp threads continue with -x",
              "kimi and agy print no id that is searched for", "kiro-cli is not a helper of the container",
              "gemini resumes by id (its help names only latest or an index)", "hermes prints its session id",
              "cursor --mode ask and --trust, grok --permission-mode plan, copilot --no-auto-update --no-color --silent, "
              "vibe --trust in a session turn (each is in the CLI's help, none was run)")


HERMES_ID_RE = re.compile(r"local-[0-9a-f]{64}")  # G-0398 (Q-1161): the id hermes made on the Mac test: `local-` and 64 hex digits, not a UUID
_HERMES_LINE_RE = re.compile(r"(?m)(?:--resume\s+|^\s*Session:\s*)(local-[0-9a-f]{64}|" + _UUID + r")\s*$")


def valid_id(value, cli=None) -> bool:
    if not isinstance(value, str) or len(value) > 80:
        return False
    if cli == "opencode":
        return OPENCODE_ID_RE.fullmatch(value) is not None
    if cli == "hermes":
        return HERMES_ID_RE.fullmatch(value) is not None or ID_RE.fullmatch(value) is not None
    return len(value) <= 64 and ID_RE.fullmatch(value) is not None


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
    if cli == "hermes":  # G-0398: `Resume this session with: hermes --resume ID` and the `Session:` line
        match = _HERMES_LINE_RE.search(text)
        if match and valid_id(match.group(1), cli):
            return match.group(1)
    for value in _json_values(text):  # G-0398 (Q-1161): a pretty printed array after a non JSON line (vibe) counts too
        found = _walk(value, 0, cli)
        if found:
            return found
    match = _BANNER_RE.search(text)
    return match.group(1) if match else None


# G-0378 (Q-1073): output words that mean the CLI wants a sign in again, beyond `routeprobe.SIGNIN`: amp prints a login redirect it
# says will fail in headless mode, vibe says its Mistral sign in expired (`vibe --setup`).
SIGNIN_EXTRA = re.compile(r"(?i)redirect will fail|vibe --setup|sign.?in (?:has )?expired|session expired|callback url")  # G-0380: amp asks for a callback URL when it is not signed in for a headless turn
# G-0383 (Q-1111, Q-1112): after a resume of these CLIs failed, one line of the folder NAMES (never a file, never its text) under the places
# their history may sit, so the next run shows what the container holds. (label, path under the project home).
NAMES_DIAG = {
    "codex": (("Codex folder names", ".codex"), ("Codex sessions folder names", ".codex/sessions")),
    "agy": (("Agy folder names", ".gemini/antigravity-cli"), ("Agy conversations folder names", ".gemini/antigravity-cli/conversations")),
}
SIGNIN_CONFLICT_LINE = "Session probe: %s signed in by its status command, but its headless turn asked for a login"  # G-0380
_LOGIN_WORDS = re.compile(r"(?i)(sign.?in|log.?in|authenticat|unauthori[sz]ed|credential|\b401\b|\b403\b)")  # G-0410: words that really mean a login
KIMI_FAILED = re.compile(r"(?i)prompt turn ended with reason:\s*failed")


# G-0410: vibe prints `Reading API keys from the system keyring ...` on every turn. That is a notice, not a sign in problem, and its
# words `API keys` made `Error: Session not found: <id>` count as `not_signed_in`, so a lost session was never created again.
KEYRING_NOTICE = re.compile(r"(?im)^[^\n]*reading api keys from the system keyring[^\n]*$")
# G-0410: the words of a session that is gone (a resume with an id the store no longer holds). It is a plain failure of the
# resume, so the flow creates the session again. Codex says `no rollout found`, vibe `Session not found`, hermes and others
# `no such session` or `unknown session`.
SESSION_LOST = re.compile(r"(?i)(no rollout found|(session|thread|conversation|chat)\b[^\n]{0,40}\b(not found|no such|unknown|does not exist|not exist)"
                          r"|no such (session|thread|conversation|chat)|unknown (session|thread|conversation|chat)"
                          r"|(not found|unknown)[^\n]{0,20}\b(session|thread|conversation))")


# G-0411: a failed resume is always followed by one create turn, unless the text says the helper hit a usage or credit limit.
# The create turn then decides, so a real sign in fault still shows in its own reason.
LIMIT_WORDS = re.compile(r"(?i)\b(usage limit|rate limit|quota|out of credits|insufficient credits|credits? (?:exhausted|required))\b")


def resume_gives_up(word, text) -> bool:
    """True when a failed resume must end the flow with no create: a timeout, a CLI's own `failed` word, or a limit. A
    `not_signed_in` word is not enough to stop it (a notice with login words can ride on a lost session).
    G-0707c: a limit text is a cause of its own (`out_of_usage`, `rate_limited`), so it stops the flow by its word."""
    if word in ("timed_out", "failed") or word in FAULT_WORDS:
        return True
    return bool(word == "not_signed_in" and isinstance(text, str) and LIMIT_WORDS.search(text))


# G-0707c (owner order 2026-12-26: a fault is never told as a sign in): the words of `umwayi/failcause.py` a failed turn may carry besides
# `not_signed_in`. The flow stops on them (asking again cannot help) and the failed line names the exact fault.
FAULT_WORDS = (failcause.OUT_OF_USAGE, failcause.RATE_LIMITED, failcause.MODEL_UNAVAILABLE)


def fail_word(text) -> str:
    """The fixed word of a turn that gave no answer, from what it printed: `not_signed_in`, one of FAULT_WORDS (`out_of_usage`,
    `rate_limited`, `model_unavailable`), `failed` (kimi's own words) or `no_answer`. Never a piece of the output. A session that is gone is
    `no_answer`, which the flow answers with a new session. G-0707c: the cause comes from `failcause.classify`, the one classifier, so a
    usage limit or a 403 that mentions a login is never `not_signed_in`."""
    if not isinstance(text, str):
        return "no_answer"
    text = KEYRING_NOTICE.sub("", text)
    cause = failcause.classify("", 1, text)[0]
    if cause in FAULT_WORDS:
        return cause
    if cause == failcause.NOT_SIGNED_IN or (cause == failcause.UNKNOWN and SIGNIN_EXTRA.search(text)):
        if not (SESSION_LOST.search(text) and not _LOGIN_WORDS.search(text)):
            return "not_signed_in"
        return "no_answer"
    if SESSION_LOST.search(text):
        return "no_answer"
    return "failed" if KIMI_FAILED.search(text) else "no_answer"


def _json_values(text):
    """The JSON values of an output: the whole text, or each JSON object or array that starts a line. A value may be pretty printed
    over many lines (G-0398, Q-1161: vibe prints a Keychain line and then an indented array), so each start is decoded in place."""
    try:
        yield json.loads(text.strip())
        return
    except ValueError:
        pass
    decoder = json.JSONDecoder()
    pos = 0
    while pos < len(text):
        end = text.find("\n", pos)
        end = len(text) if end < 0 else end
        start = pos + (len(text[pos:end]) - len(text[pos:end].lstrip()))
        if text[start:start + 1] in ("{", "["):
            try:
                value, stop = decoder.raw_decode(text, start)
            except ValueError:
                pos = end + 1
                continue
            yield value
            nl = text.find("\n", stop)
            pos = len(text) if nl < 0 else nl + 1
            continue
        pos = end + 1


def _cut_array(text) -> bool:
    """E37-08: True when the output holds a pretty printed array that starts a line (`[`) and does not end: no value of it can be read
    whole, and the indented objects inside it are earlier messages of the session. A run that printed one JSON object per line
    (`--output streaming`) has none."""
    decoder = json.JSONDecoder()
    pos = 0
    while pos < len(text):
        end = text.find("\n", pos)
        end = len(text) if end < 0 else end
        if text[pos:end].strip() == "[":
            try:
                _value, stop = decoder.raw_decode(text, pos + (len(text[pos:end]) - len(text[pos:end].lstrip())))
            except ValueError:
                return True
            nl = text.find("\n", stop)
            pos = len(text) if nl < 0 else nl + 1
            continue
        pos = end + 1
    return False


def _parts_text(content):
    """The text of a message `content`: a string, or a list of `{"type": "text", "text": ...}` parts."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(part.get("text", "") for part in content if isinstance(part, dict) and isinstance(part.get("text"), str))
    return ""


def answer_text(cli, text):
    """G-0381: the reply a JSON turn printed, or None. copilot: `data.content` of the last `assistant.message` line. vibe: the last
    message with the role `assistant` of its array. agy: `response` of its one object. amp: `result` of the `result` line. codex (G-0388):
    the `text` of the last `agent_message` item. droid (G-0388): `result` of its `result` object.
    The echo of the prompt (copilot `user.message`, vibe role `user`, amp `user`) never counts."""
    if not isinstance(text, str):
        return None
    found = None
    if cli == "vibe" and _cut_array(text[:ANSWER_MAX]):
        return None  # E37-08: the array was cut (more than ANSWER_MAX bytes of history): its whole objects are earlier turns, never this reply
    for value in _json_values(text[:ANSWER_MAX]):
        items = value if isinstance(value, list) else [value]
        if cli == "vibe" and isinstance(value, list):
            # G-0702d (E36-05, e2e 36: u-vibe `wrong_nonce` three times): a resumed vibe session prints the whole history, so a turn that ended
            # with no assistant text (a tool or reasoning turn) read the assistant text of an EARLIER vote, with that vote's nonce. Only the
            # messages after the last user message (the echo of this prompt) are this turn's.
            last_user = max((i for i, it in enumerate(items) if isinstance(it, dict) and it.get("role") == "user"), default=-1)
            items = items[last_user + 1:]
        for item in items:
            if not isinstance(item, dict):
                continue
            if cli == "copilot" and item.get("type") == "assistant.message" and isinstance(item.get("data"), dict):
                said = _parts_text(item["data"].get("content"))
                if said or found is None:  # G-0477: a later message with no words (a tool turn) never wipes the words of an earlier one
                    found = said
            elif cli == "vibe" and item.get("role") == "assistant":
                found = _parts_text(item.get("content"))
            elif cli == "agy" and isinstance(item.get("response"), str):
                found = item["response"]
            elif cli == "amp" and item.get("type") == "result" and isinstance(item.get("result"), str):
                found = item["result"]
            elif cli == "codex" and item.get("type") == "item.completed" and isinstance(item.get("item"), dict) \
                    and item["item"].get("type") == "agent_message" and isinstance(item["item"].get("text"), str):
                found = item["item"]["text"]  # G-0388: a `codex exec --json` line; the last agent message is the reply
            elif cli == "droid" and item.get("type") == "result" and isinstance(item.get("result"), str):
                found = item["result"]  # G-0388: `droid exec -o json` prints one object with `result` and `session_id`
            elif cli == "bedrock" and isinstance(item.get("output"), dict) and isinstance(item["output"].get("message"), dict):
                found = _parts_text(item["output"]["message"].get("content"))  # G-0548: `aws bedrock-runtime converse` prints `output.message.content[]`; only blocks with a `text` count (toolUse and reasoningContent have none)
    return found


def converse_usage(text):
    """G-0548: the token counts of a Bedrock Converse reply (`usage` of the one JSON object), as {"input": n, "output": n} plus
    `cache_read` and `cache_creation` when the reply names them (AWS TokenUsage: `cacheReadInputTokens`, `cacheWriteInputTokens`, both optional,
    and `inputTokens` may leave them out); when the reply names neither and `totalTokens` is more than input plus output, the difference is
    `unsplit` (input tokens the reply did not split out). None when there is no usable `usage`. Only whole numbers from 0 to
    10**9 count. Never raises, returns no text."""
    if not isinstance(text, str):
        return None
    keys = (("inputTokens", "input"), ("outputTokens", "output"), ("cacheReadInputTokens", "cache_read"), ("cacheWriteInputTokens", "cache_creation"))
    for value in _json_values(text[:ANSWER_MAX]):
        usage = value.get("usage") if isinstance(value, dict) else None
        if not isinstance(usage, dict):
            continue
        out = {}
        for key, word in keys:
            n = usage.get(key)
            if isinstance(n, int) and not isinstance(n, bool) and 0 <= n <= 10 ** 9:
                out[word] = n
        total = usage.get("totalTokens")
        if "input" in out and "output" in out:
            if "cache_read" not in out and "cache_creation" not in out and isinstance(total, int) and not isinstance(total, bool) \
                    and out["input"] + out["output"] < total <= 10 ** 9:
                out["unsplit"] = total - out["input"] - out["output"]
            return out
    return None


def earlier_tagged_lines(cli, text):
    """G-0519: the lines that start with `UMWAYI-` in the agent messages of a `codex exec --json` stream, in order, each once. A guide may
    print its plan line in one message and a closing word in the last one; `answer_text` reads only the last message. [] for every
    other CLI and for anything that is not a stream."""
    if cli != "codex" or not isinstance(text, str):
        return []
    found = []
    for value in _json_values(text[:ANSWER_MAX]):
        item = value.get("item") if isinstance(value, dict) else None
        if isinstance(value, dict) and value.get("type") == "item.completed" and isinstance(item, dict) \
                and item.get("type") == "agent_message" and isinstance(item.get("text"), str):
            for line in item["text"].split("\n"):
                if line.startswith("UMWAYI-") and line not in found:
                    found.append(line)
    return found


def answer_ok(cli, code, timed_out, text) -> bool:
    """G-0381: exit code 0, no time out and the reply of `answer_text` is `ready` (case aside, a trailing `.` or `!` allowed)."""
    if code != 0 or timed_out:
        return False
    answer = answer_text(cli, text)
    if answer is None:  # no reply field: a plain text answer (the line `ready` alone), never the word inside a JSON echo
        from umwayi import routeprobe
        return routeprobe.answered(code, timed_out, text)
    return answer.strip().lower().rstrip(".! ") == "ready"


def workspace_refused(text) -> bool:
    """G-0381 (Q-1090): the output says the session was created in another workspace (Muse refuses to resume it here)."""
    return isinstance(text, str) and WORKSPACE_REFUSED.search(text) is not None


def muse_ok(code, timed_out, text) -> bool:
    """G-0378 (Q-1074): a Muse turn prints a JSON event stream (`muse exec --json`), so no line is the word `ready` alone: the
    answer is the `text` of the completed run (`muse.final_text`). Exit code 0, no time out and that text is `ready`
    (case aside, a trailing `.` or `!` allowed). The prompt is echoed in other events and never counts."""
    from umwayi import muse
    if code != 0 or timed_out or not isinstance(text, str):
        return False
    answer = muse.final_text(text)
    if answer is None:  # not an event stream: read it as the plain answer
        from umwayi import routeprobe
        return routeprobe.answered(code, timed_out, text)
    return answer.strip().lower().rstrip(".! ") == "ready"


def loose_ok(code, timed_out, text) -> bool:
    """A turn whose output is JSON cannot hold the `ready` line alone: exit code 0, no time out and the word somewhere in it."""
    return code == 0 and not timed_out and isinstance(text, str) and re.search(r"(?i)\bready\b", text) is not None


def pre_argv(cli, found):
    """The command that creates the session before the turn, for the CLI that has one (cursor: `agent create-chat` prints the chat id), else None."""
    return {"cursor": [found, "create-chat"]}.get(cli)  # G-0381: amp makes its thread in its first `-x` turn, no `threads new`


MINIMAL = ("copilot", "vibe", "gemini")  # G-0374: CLIs whose session turn also carries optional flags; the retry drops them


# Q-1875 (guide G-0421 note 8): a codex thread made by a non interactive run is saved with the policy "ask a person for approval", and
# `codex exec resume` then ends with exit 2 ("This thread is configured to ask a human for approval"). The two words below are the fix
# the helper prints itself (`--config 'approval_policy="never"'`); `codex exec -c` and `codex exec resume -c` accept them (codex 0.178.0,
# `--help` of both). `-a` is a top level word of `codex` and is refused after `exec`. The sandbox word stays: never ask is no bypass.
CODEX_APPROVAL = ("-c", 'approval_policy="never"')


def turn_argv(cli, found, prompt, sid=None, resume=False, minimal=False):
    """One turn of `cli` in its session. `sid` is the id given (GIVEN) or the id read (READ); `resume` says to continue it.
    A READ CLI with no id yet gets a plain turn. The route words are the ones `umwayi/routetable.py` holds for the CLI."""
    if cli == "opencode":
        # G-0374: opencode makes its own `ses_` id (read from the JSON of the first turn) and continues it with `-s`
        return [found, "run", "--standalone", "-m", OPENCODE_MODEL, "--format", "json"] + (["-s", sid] if resume and sid else []) + [prompt]
    if cli == "copilot":
        # G-0378 (Q-1070): this copilot refused our `--session-id UUID` for a NEW session on Modal ("No session or task matched"), so a
        # session is created with no id, its id is read from the output if it prints one, and `--resume ID` continues it
        # G-0381 (Q-1094): `--output-format json` prints the `session.start` line whose `data.sessionId` is the id to resume with
        return [found] + ([] if minimal else ["--no-auto-update", "--no-color"]) + ["-p", prompt, "--output-format", "json"] + (
            ["--resume", sid] if resume and sid else [])
    if cli == "vibe":  # G-0378: no id of ours: the first turn starts a session, `--resume ID` continues the id read from its output
        # G-0381 (Q-1095): `--output json` prints an array of messages, each with its `sessionId`
        return [found] + ([] if minimal else ["--trust"]) + ["-p", prompt, "--output", "json"] + (["--resume", sid] if resume and sid else [])
    if cli == "gemini":  # G-0378: the help names no resume by id, `-r latest` is the nearest and is used only when an id was read
        return [found] + ([] if minimal else ["--skip-trust"]) + ["-p", prompt] + (["-r", "latest"] if resume and sid else [])
    if cli == "hermes":  # G-0373: `chat --oneshot -q PROMPT`, `--resume SESSION_ID`; no flag sets an id
        return [found, "chat", "--oneshot"] + (["--resume", sid] if resume and sid else []) + ["-q", prompt]
    if cli == "codex":
        if resume and sid:
            return [found, "exec", "resume", *CODEX_APPROVAL, "--skip-git-repo-check", "--json", sid, prompt]
        return [found, "exec", *CODEX_APPROVAL, "--skip-git-repo-check", "--json", prompt]
    if cli == "droid":
        return [found, "exec", "-o", "json"] + (["-s", sid] if resume and sid else []) + [prompt]
    if cli == "amp":
        # G-0381 (Q-1096): `-x PROMPT --stream-json` prints JSON lines that carry `session_id` (`T-` and a UUID) and ends with a `result` line
        if resume and sid:
            return [found, "threads", "continue", sid, "-x", prompt, "--stream-json"]
        return [found, "-x", prompt, "--stream-json"]
    if cli == "grok":
        return [found, "--output-format", "json", "--permission-mode", "plan"] + (["-r", sid] if resume and sid else []) + ["-p", prompt]
    if cli == "cursor":
        return [found, "--trust", "--mode", "ask", "-p", prompt, "--output-format", "json"] + (["--resume", sid] if sid else [])
    if cli == "kimi":
        return [found] + (["-S", sid] if resume and sid else []) + ["-p", prompt]
    if cli == "agy":
        return [found, "--mode", "plan"] + (["--conversation", sid] if resume and sid else []) + ["-p", prompt, "--output-format", "json"]  # G-0375, G-0381 (Q-1095): the JSON object has `conversation_id`;: plan mode, that it is read only is unverified (G-0376)
    raise ValueError("no session shape for this CLI")
