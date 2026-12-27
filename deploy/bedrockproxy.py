"""G-0560: a credential injecting proxy for the two Bedrock harnesses (OpenCode `bedrock-opencode`, Aider `bedrock-aider`).

The pattern is the one sandboxes use: the code that runs in the sandbox never holds the secret. A harness has shell tools, and a shell tool can read any
file its user can read, so the real AWS key must not be a file or a variable of the harness's user. This small server holds the key and the harness holds
only a local address, a local token and two dummy words.

What it does, and nothing else:
  * binds 127.0.0.1 on an ephemeral port and prints ONE fixed line (`LISTEN_LINE`) to its launcher;
  * accepts only `POST /p/TOKEN/model/ID/OP` with OP one of converse, converse-stream, invoke, invoke-with-response-stream, an ID of the eight
    `agents.BEDROCK_OPENCODE_MODELS`, and no query string. Every other method, path or model is refused with a fixed line (an Anthropic or claude id gets the
    route's own Anthropic line);
  * the region is fixed to us-east-1: the host it signs for and calls is `bedrock-runtime.us-east-1.amazonaws.com`;
  * drops every authorization header of the client and signs the request again with SigV4 (hmac, hashlib) using the real key;
  * streams the answer back untouched (chunked, event stream bytes are not parsed), counts calls and bytes, and appends one line per call to a private
    0600 usage file (no body, no key, no token);
  * G-0706a (E37-17, owner: open budget mode limits nothing): it has NO call cap by default (`OPEN_CALLS`, 0). A caller may still ask for one by number
    (`--max-calls` per slice, `--run-calls` per harness run word `/p/TOKEN~RUN/...`; `SLICE_CALLS` and `RUN_CALLS` are the G-0566 numbers for that).
    It refuses at once when the stop file holds a line (the 5 percent stop of umwayi/bedrockgate.py), and Bedrock's own 429 goes to the harness as it is;
  * bounds one call (G-0582): a body over `body_cap(model)` gets 413 unread, and `maxTokens` is clamped to `out_cap(model)` before the body is signed;
  * scrubs a key shape and the token from everything it logs.

What it does NOT do: it does not stop the harness from calling it within the caps. The local token is readable by the harness's shell. What the harness
can no longer do is read, copy or print the AWS key, or call any other AWS API. Run it as a user the harness's user cannot read (docs/bedrock-harnesses.md).

The key is read once at start from a folder given by argument (path only; a `credentials` file with `aws_access_key_id`, `aws_secret_access_key`, optional
`aws_session_token`). The path is never printed, the values never leave this process except inside a signature header to the AWS host."""
from __future__ import annotations

import argparse
import configparser
import datetime
import hashlib
import hmac
import http.client
import http.server
import json
import os
import re
import signal
import stat
import sys
import threading
import time
from urllib.parse import quote, unquote

REGION = "us-east-1"
SERVICE = "bedrock"
HOST = f"bedrock-runtime.{REGION}.amazonaws.com"
OPERATIONS = ("converse", "converse-stream", "invoke", "invoke-with-response-stream")
FOLD_S = 300  # G-0681f: the seconds one summary line of the calls answered 200 covers
LOG_TAG = "Bedrock proxy: "  # G-0680e: the prefix of every proxy line
LISTEN_LINE = "bedrockproxy listening 127.0.0.1:%d"
LISTEN_RE = re.compile(r"bedrockproxy listening 127\.0\.0\.1:([0-9]{1,5})\n?")
RUN_CALLS = 150  # G-0566: the call cap of one harness run (a run word after the token); the arithmetic is in docs/bedrock-harnesses.md
SLICE_CALLS = 600  # G-0566: the call cap of one slice, which is one proxy process (four runs at the full run cap, the 600 UU of the harness test)
MAX_CALLS = SLICE_CALLS  # the old name
OPEN_CALLS = 0  # G-0706a (E37-17): a cap of 0 or less is no cap. The default of the proxy, the launcher and the command line, so open budget mode never meets a 429 of this proxy's own
NO_RUN = "-"  # G-0570: the run word of a call with none ("-" is also a legal word; it then shares the one bucket)
MAX_REFUSED = 512  # G-0714c: distinct refused bodies one proxy remembers
MAX_RUNS = 256  # distinct run words one proxy counts; a harness that rotates words meets the slice cap and then this one
RUN_SEP = "~"  # the path word is `TOKEN` or `TOKEN~RUN`
TAIL_BYTES = 4096  # G-0687e (R1-27): the last bytes of an answer that are searched for its token counts (the usage sits at the end)
_IN_TOK = re.compile(rb'"inputTokens"\s*:\s*([0-9]{1,9})')
_OUT_TOK = re.compile(rb'"outputTokens"\s*:\s*([0-9]{1,9})')


def tokens_of(tail: bytes):
    """G-0687e (R1-27): `(input, output)` token counts named in the end of a Bedrock answer (a Converse body, or the metadata event of a stream), or
    None when it names none. Digits only: no other byte of the answer is kept."""
    a, b = _IN_TOK.findall(tail or b""), _OUT_TOK.findall(tail or b"")
    return (int(a[-1]), int(b[-1])) if a and b else None
_RUN = re.compile(r"[A-Za-z0-9_-]{1,40}")
MAX_BODY = 4 * 1024 * 1024  # the outer limit of any body; the per model cap `body_cap` is lower or equal
BODY_CAP_MAX = 1024 * 1024  # G-0582: the most one call body may be, whatever the window
BYTES_PER_TOKEN = 4  # G-0582: the body cap of a model is its context tokens times this, never above BODY_CAP_MAX
CALL_OUT_MAX = 16000  # G-0582: the most output tokens one call may ask for, and never above the card's largest output (`aiderbedrock.LIMITS`)
OUT_FIELDS = ("max_tokens", "max_completion_tokens", "max_gen_len", "max_new_tokens")  # the invoke body fields that are clamped down when present
# G-0591: the invoke body field of the largest output, by model family (docs/bedrock-harnesses.md, "Fields by operation and family"). A family with None
# gets no injected field (its name is not settled in the AWS pages), only the clamp of a recognised name. Converse and ConverseStream use
# `inferenceConfig.maxTokens` for every model.
INVOKE_OUT_FIELD = {"openai": "max_completion_tokens", "qwen": "max_tokens", "minimax": "max_tokens", "nova": None}
OPENAI_MIN_OUT = 16  # G-0591: Converse refuses `maxTokens` under 16 for OpenAI models (LiteLLM PR 41870 and 59520), so a smaller value is raised to 16
ERR_MAX = 200  # G-0586: characters of a Bedrock error type and message kept in the log line of a call that failed (status 400 and up)
ERR_READ = 8192  # G-0586: the most bytes of an error answer that are read for that line (the rest still goes on to the client)
THROTTLE_BASE_S = 10  # G-0702e (E36-40): the first shared wait after Bedrock answers 429 (Kubernetes Job back-off: 10 s, 20 s, 40 s, capped)
THROTTLE_MAX_S = 600  # the cap of one shared wait (Kubernetes caps it at ten minutes)
THROTTLE_RETRIES = 3  # a throttled call is sent again this many times after the shared wait before the 429 goes to the harness
PREFIX = "/p/"
LINES = {
    "method": "Bedrock proxy: only POST is accepted",
    "path": "Bedrock proxy: this path is not served",
    "token": "Bedrock proxy: refused",
    "query": "Bedrock proxy: a query string is not accepted",
    "type": "Bedrock proxy: the body must be application/json",
    "body": "Bedrock proxy: the body is missing or too big",  # kept word for word: the length is absent or bad, or a chunked body is cut off
    "over_max": "Bedrock proxy: the body is over the outer limit of 4 MiB",  # G-0702e (E36-35): the size is added by `sized`
    "too_big": "Bedrock proxy: the body is over the size cap of this model",
    "json": "Bedrock proxy: the body must be one JSON object",
    "model": "Bedrock proxy: model ID is not one of the eight of the harness route",
    "cap": "Bedrock proxy: the call cap of this run is reached",
    "run_cap": "Bedrock proxy: the call cap of this harness run is reached",
    "upstream": "Bedrock proxy: the call to Bedrock failed",
    "credentials": "Bedrock proxy: no usable credential file, nothing started",
}
_PATH = re.compile(r"/model/([A-Za-z0-9._%:-]{1,160})/(" + "|".join(OPERATIONS) + r")")
_KEY_ID = re.compile(r"\b(?:AKIA|ASIA|AGPA|AIDA|AROA|ANPA|ANVA|ABIA|ACCA)[A-Z0-9]{16}\b")
_SECRET = re.compile(r"(?<![A-Za-z0-9/+=])[A-Za-z0-9/+=]{40}(?![A-Za-z0-9/+=])")
_AUTH = re.compile(r"(?i)(authorization|x-amz-security-token|x-amz-signature|signature=)\S*[: =]+[^\r\n]*")
_PASS = ("content-type", "accept", "x-amzn-bedrock-accept")  # the client headers that go on; everything else is dropped


def _stderr_line(text) -> None:
    """G-0686e: one line of the proxy to the run log as `TIME [tag] Bedrock proxy: ...` (`umwayi.logline.tagged`; the tag is `UMWAYI_LOG_TAG`, set by the container). A fault in the form never loses the line."""
    try:
        from umwayi import logline
        text = logline.tagged(text, os.environ.get("UMWAYI_LOG_TAG") or "")
    except Exception:  # noqa: BLE001
        pass
    sys.stderr.write(str(text) + "\n")


class ProxyError(Exception):
    """A fixed line, never a path or a value."""


def scrub(text, secrets=()) -> str:
    """The text with every key id, 40 character secret, authorization header and each word of `secrets` replaced. For logs only."""
    text = text if isinstance(text, str) else str(text)
    for word in secrets:
        if word:
            text = text.replace(word, "[token]")
    text = _AUTH.sub(lambda m: m.group(1) + " [removed]", text)
    text = _KEY_ID.sub("[key id]", text)
    return _SECRET.sub("[secret]", text)


NOT_RETRIED_400 = "upstream status 400: not retried by the proxy, the answer went to the harness as it is"  # G-0676x (guide G-0393 ask 8)


def error_line(status, body: bytes, header_type=None) -> str:
    """G-0586: one fixed log line for an upstream answer with status 400 or more: the status, the Bedrock error type and its message. Only the JSON
    fields `__type` and `message` of the ANSWER are read (never the request body or the prompt); the text is one line, scrubbed of key shapes, and at
    most ERR_MAX characters. An answer that is not such JSON gives the status and the header type only."""
    kind = message = ""
    try:
        obj = json.loads(body.decode("utf-8"))
        if isinstance(obj, dict):
            kind = obj.get("__type") if isinstance(obj.get("__type"), str) else ""
            raw = obj.get("message", obj.get("Message"))
            message = raw if isinstance(raw, str) else ""
    except (ValueError, UnicodeError):
        pass
    if not kind and isinstance(header_type, str):
        kind = header_type
    kind = kind.rsplit("#", 1)[-1]
    text = " ".join(f"{kind}: {message}".strip(": ").split())
    return scrub(f"upstream error {status} {text}" if text else f"upstream error {status}")[:ERR_MAX + 20]


def cause_of_400_body(body: bytes) -> str:
    """G-0715k: `cause_400` of the whole message of an upstream 400 answer (read before the one line cap of `error_line` cuts it). The cause word goes on the
    `NOT_RETRIED_400` line, so the error line keeps its pinned form and its cap."""
    try:
        obj = json.loads(body.decode("utf-8"))
        raw = obj.get("message", obj.get("Message")) if isinstance(obj, dict) else None
        return cause_400(raw if isinstance(raw, str) else "")
    except (ValueError, UnicodeError):
        return cause_400("")


def cause_400(line: str) -> str:
    """G-0715k: the cause word of an upstream 400 line: `input_too_long` when the message names a length or size limit, else `rejected`."""
    return "input_too_long" if re.search(r"too long|too large|too many tokens|exceed|context (?:length|window)|input (?:is|length)", str(line), re.I) else "rejected"


# ---- the money bound of one call (G-0582) -------------------------------------------------------------------------------------------------------

def sized(line, got, cap) -> str:
    """G-0702e (E36-35): the fixed line of a body refusal with the two sizes in bytes (numbers only), so the log names which limit was met and by how much."""
    return f"{line} ({got} bytes, limit {cap})"


def body_cap(model) -> int:
    """The most bytes of one request body for `model`: its context tokens times 4, never above 1 MiB (`aiderbedrock.limits`)."""
    from umwayi import aiderbedrock
    return min(aiderbedrock.limits(model)[0] * BYTES_PER_TOKEN, BODY_CAP_MAX)


def out_cap(model) -> int:
    """The most output tokens of one call for `model`: the card's largest output, never above CALL_OUT_MAX."""
    from umwayi import aiderbedrock
    return min(aiderbedrock.limits(model)[1], CALL_OUT_MAX)


def call_bound_micros(model, price) -> int:
    """The worst cost of one call in micros (1e-6 US$): input tokens at the body cap (at most one token a byte, and never above the window) at the
    input rate plus the output cap at the output rate. `price` is `(input, output)` in US$ per 1M tokens, so a token costs `rate` micros."""
    from umwayi import aiderbedrock
    tokens_in = min(body_cap(model), aiderbedrock.limits(model)[0])
    return round(tokens_in * price[0] + out_cap(model) * price[1])


def family(model) -> str:
    """The model family word: `openai` (gpt-oss), `qwen`, `minimax`, `nova` (`amazon.` and `global.amazon.` ids), else `other`."""
    name = model.split(".", 1)[1] if isinstance(model, str) and model.startswith(("global.", "us.", "eu.", "apac.")) else model
    head = name.split(".", 1)[0] if isinstance(name, str) else ""
    return {"openai": "openai", "qwen": "qwen", "minimax": "minimax", "amazon": "nova"}.get(head, "other")


def shape_body(model, op, raw: bytes) -> bytes:
    """The body to sign and send: `raw` itself when nothing changes, else the compact re-serialised JSON. A Converse call gets
    `inferenceConfig.maxTokens` set to the cap when it is absent or larger; an invoke body has any of OUT_FIELDS (top level, and in an
    `inferenceConfig` object) and `maxTokens` clamped down when larger. An invoke body with none of them is sent as it is. Raises
    ProxyError(LINES["json"]) for a body that is not one JSON object. The body is never logged."""
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeError):
        raise ProxyError(LINES["json"]) from None
    if not isinstance(obj, dict):
        raise ProxyError(LINES["json"])
    cap, changed = out_cap(model), False

    def clamp(box, name, inject=False):
        nonlocal changed
        value = box.get(name)
        if name not in box:
            if inject:
                box[name], changed = cap, True
        elif isinstance(value, int) and not isinstance(value, bool):
            if value > cap:
                box[name], changed = cap, True
        elif inject:
            box[name], changed = cap, True

    config = obj.get("inferenceConfig")
    if op.startswith("converse"):
        if config is None:
            obj["inferenceConfig"], changed = {"maxTokens": max(cap, OPENAI_MIN_OUT) if family(model) == "openai" else cap}, True
        elif isinstance(config, dict):
            clamp(config, "maxTokens", inject=True)
            if family(model) == "openai":
                if isinstance(config.get("maxTokens"), int) and 0 < config["maxTokens"] < OPENAI_MIN_OUT:
                    config["maxTokens"], changed = OPENAI_MIN_OUT, True
                if "stopSequences" in config:  # G-0591: Converse answers 400 "doesn't support the stopSequences field" for gpt-oss (inspect_ai PR 7163)
                    del config["stopSequences"]
                    changed = True
        else:
            raise ProxyError(LINES["json"])
    else:
        for name in OUT_FIELDS:
            clamp(obj, name)
        if isinstance(config, dict):
            for name in OUT_FIELDS + ("maxTokens",):
                clamp(config, name)
        field = INVOKE_OUT_FIELD.get(family(model))
        if field and not any(isinstance(obj.get(n), int) for n in ("max_tokens", "max_completion_tokens")):
            obj[field], changed = cap, True
    return json.dumps(obj, separators=(",", ":"), ensure_ascii=False).encode("utf-8") if changed else raw


# ---- SigV4 ------------------------------------------------------------------------------------------------------------------------------------------

def _hmac(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def signing_key(secret: str, day: str, region: str, service: str) -> bytes:
    k = _hmac(("AWS4" + secret).encode("utf-8"), day)
    return _hmac(_hmac(_hmac(k, region), service), "aws4_request")


def canonical_request(method, wire_path, query, headers, payload: bytes):
    """`(canonical request text, signed headers text)`. `wire_path` is the path as it goes on the wire (already percent encoded once); a service other
    than S3 encodes it a second time here. `headers` is a dict of the headers to sign; names are lowercased, values trimmed."""
    items = sorted((k.lower().strip(), " ".join(str(v).split())) for k, v in headers.items())
    signed = ";".join(k for k, _ in items)
    canon_headers = "".join(f"{k}:{v}\n" for k, v in items)
    uri = quote(wire_path or "/", safe="/-_.~")
    text = "\n".join([method, uri, query or "", canon_headers, signed, hashlib.sha256(payload).hexdigest()])
    return text, signed


def sign(method, wire_path, query, headers, payload, access, secret, region, service, amzdate, token=None):
    """The `Authorization` header value. `headers` must hold host and x-amz-date (and x-amz-security-token when `token` is given, which this
    function adds to the signed set). `amzdate` is `YYYYMMDDTHHMMSSZ`."""
    headers = dict(headers)
    if token:
        headers["x-amz-security-token"] = token
    day = amzdate[:8]
    request, signed = canonical_request(method, wire_path, query, headers, payload)
    scope = f"{day}/{region}/{service}/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amzdate, scope, hashlib.sha256(request.encode("utf-8")).hexdigest()])
    signature = hmac.new(signing_key(secret, day, region, service), to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"AWS4-HMAC-SHA256 Credential={access}/{scope}, SignedHeaders={signed}, Signature={signature}"


# ---- the credential ----------------------------------------------------------------------------------------------------------------------------------

def load_credentials(folder, profile="default"):
    """`(access key id, secret, session token or None)` from `FOLDER/credentials`. Raises ProxyError(LINES["credentials"]) for any fault; the message
    never holds a path or a value. The file must be a regular file (not a link) and the folder must not be a link."""
    try:
        base = os.fspath(folder)
        if os.path.islink(base):
            raise ProxyError(LINES["credentials"])
        path = os.path.join(base, "credentials")
        st = os.lstat(path)
        if not stat.S_ISREG(st.st_mode) or st.st_size > 64 * 1024:
            raise ProxyError(LINES["credentials"])
        parser = configparser.RawConfigParser()
        with open(path, "r", encoding="utf-8") as f:
            parser.read_file(f)
        section = profile if isinstance(profile, str) and parser.has_section(profile) else "default"
        access = parser.get(section, "aws_access_key_id").strip()
        secret = parser.get(section, "aws_secret_access_key").strip()
        token = parser.get(section, "aws_session_token", fallback="").strip() or None
    except ProxyError:
        raise
    except (OSError, ValueError, configparser.Error, UnicodeError, TypeError):
        raise ProxyError(LINES["credentials"]) from None
    if not access or not secret:
        raise ProxyError(LINES["credentials"])
    return access, secret, token


# ---- the proxy ---------------------------------------------------------------------------------------------------------------------------------------

class Proxy:
    """The state and the rules. `upstream` is `(host, port, use_tls)`; the default is the real Bedrock host. The tests pass a local server."""

    def __init__(self, access, secret, local_token, usage_file=None, stop_file=None, max_calls=OPEN_CALLS, models=None, upstream=None,
                 session_token=None, clock=time.time, log=None, run_calls=OPEN_CALLS, fold_s=None, tokens_file=None, sleep=time.sleep, throttle_retries=None):
        self.access, self.secret, self.session_token = access, secret, session_token
        self.local_token = local_token
        self.usage_file, self.stop_file = usage_file, stop_file
        self.max_calls, self.run_calls = max_calls, run_calls
        self.calls = 0
        self.fold_s = FOLD_S if fold_s is None else fold_s  # G-0681f: seconds one summary line covers; 0 prints one line for each call, as before
        self._fold = {"since": None, "calls": {}, "other": {}}
        self.local = threading.local()  # G-0613: the call number this request thread was given, read again when its line is logged
        self.runs = {}
        self.bytes_in = self.bytes_out = 0
        self.lock = threading.Lock()
        self.upstream = upstream or (HOST, 443, True)
        self.clock = clock
        self._log = log or _stderr_line  # G-0686e (R1-07, R2-30, R3-15): a line to the run log has the time first and the project tag, as every other line of the slice
        self.models = tuple(models) if models is not None else _models()
        self.sleep = sleep
        self.throttle_until, self.throttle_level = 0.0, 0  # G-0702e (E36-40): ONE state for the whole Bedrock route
        self.throttle_retries = THROTTLE_RETRIES if throttle_retries is None else throttle_retries
        self.tokens_file = tokens_file  # G-0687e (R1-27): the token total of each run word, in a folder the project user can read (the usage file is root only)
        self.tokens = {}
        self.refused = {}  # G-0714c: (run, model, status, bytes) -> times refused, so a repeat of the same body prints no second line
        self.fd = None
        if usage_file:
            self.fd = os.open(os.fspath(usage_file), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            self._seed(usage_file)

    def _seed(self, usage_file):
        """G-0570: a proxy started again on a usage file of the same slice counts the calls already in it, so the caps do not start from zero. A row with a
        `run` word counts for that word; a row without one counts for the slice and for the no word bucket. A bad line adds nothing."""
        try:
            with open(os.fspath(usage_file), "r", encoding="utf-8") as f:
                for text in f:
                    try:
                        row = json.loads(text)
                        run = row.get("run", NO_RUN) if isinstance(row, dict) else None
                    except ValueError:
                        continue
                    if not isinstance(run, str) or not isinstance(row.get("model"), str):
                        continue
                    self.calls += 1
                    if run in self.runs or len(self.runs) < MAX_RUNS:
                        self.runs[run] = self.runs.get(run, 0) + 1
        except OSError:
            pass

    def log(self, text):
        self._log(scrub(text, (self.local_token, self.access, self.secret, self.session_token or "")))

    def refused_body(self, status, got, cap, model, run=None):
        """Q-1449 (E36-35): ONE line per refused request body, so the Modal log shows the cause without Aider's own output: `Bedrock proxy refused body: status 413, N bytes, limit M bytes, model X`. Numbers and the model id only: no body text and no key.
        G-0714c (E40-02, E40-08: one run sent the same 7931254 byte body 11 times in 90 s): a body of the same size, model and run that was refused before gets no second line (the 413 is still answered and counted) and
        the run's refusal count goes up in the tokens file (`write_refused`), so the run's watcher ends the call as `proxy_body`. Returns how many times this body was refused, this one included."""
        key = (run or NO_RUN, model, status, got)
        with self.lock:
            times = self.refused.get(key, 0) + 1
            if times > 1 or len(self.refused) < MAX_REFUSED:
                self.refused[key] = times
        if times == 1:
            size = f"{got} bytes" if isinstance(got, int) and got >= 0 else "size unknown"
            self.log(f"Bedrock proxy refused body: status {status}, {size}, limit {cap} bytes, model {model}")
        if status == 413:  # G-0713d (E39-45): the summary line counts the refusals too, with the largest body
            with self.lock:
                self._largest_413 = max(getattr(self, "_largest_413", 0), got if isinstance(got, int) and got > 0 else 0)
                self.write_refused(run, got, cap, times)
            self.count_other(413, "body over cap")
        with self.lock:  # G-0714e (E39-35): the run word gets a row of 0 tokens, so a run whose every call was refused is measured at 0 and not settled `unknown 100 UU`
            self.write_tokens(run, (0, 0))
        return times

    def write_refused(self, run, got, cap, times):
        """G-0714c: the key `refused-RUN` of the tokens file holds `[bytes, times, limit]` of the newest refused body of the run word (numbers only), so the run's own watcher
        can read it (`proxyaccess.run_refused`). Called with the lock held. A fault is ignored."""
        if not self.tokens_file or not isinstance(run, str) or run == NO_RUN or not _RUN.fullmatch(run) or not isinstance(got, int) or got < 0:
            return
        key = "refused-" + run
        if key not in self.tokens and sum(1 for k in self.tokens if k.startswith("refused-")) >= MAX_RUNS:  # its own cap: the refused rows never push out the 0 token row of a run
            return
        self.tokens[key] = [got, times, int(cap)]
        tmp = os.fspath(self.tokens_file) + ".tmp"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
            with os.fdopen(fd, "w", encoding="ascii") as f:
                f.write(json.dumps(self.tokens, sort_keys=True))
            os.chmod(tmp, 0o644)
            os.replace(tmp, os.fspath(self.tokens_file))
        except OSError:
            pass

    def call_label(self, number, run=None, label=None):
        """G-0613: `Bedrock proxy: YYYY-MM-DD HH:MM:SS call N` (G-0680e: the tag of the other lines and the date; N unique in this process, taken when the call was reserved) and the run word when the caller sent one."""
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(self.clock()))
        word = f" run {run[:12]}" if run and run != NO_RUN else ""
        if label:
            word += f" agent {label[:24]}"  # G-0643: the agent name of the caller, so a call line says who made it
        return f"{LOG_TAG}{stamp} call {number}{word}"

    def call_done(self, tag, model, op, status):
        """G-0681f (e2e33: 35 lines `call N ... 200` in five minutes drowned the log): a call that is not 200 gets its own line at once, as before. A call
        that is 200 is counted, and one line says how many calls of each model came in the last `fold_s` seconds (journald's rate limit and a CI log
        fold: the repeats become one line with a count). The usage file still holds every call."""
        if status != 200 or self.fold_s <= 0:
            self.log(f"{tag} {model} {op} {status}")
            if status != 200:
                self.count_other(status, "upstream")  # G-0702e (E36-40): a non-200 answer is counted by status and source in the summary line
            return
        with self.lock:
            now = self.clock()
            if self._fold["since"] is None:
                self._fold["since"] = now
            self._fold["calls"][model] = self._fold["calls"].get(model, 0) + 1
            due = now - self._fold["since"] >= self.fold_s
        if due:
            self.flush_summary()

    def count_other(self, status, source):
        """G-0702e (E36-40, e2e36: 429 answers were invisible, the line counted 200 only): count one answer that is not 200 under its status and its source
        (`upstream` is Bedrock itself, `own cap` is a cap of this proxy). It is printed in the next summary line."""
        with self.lock:
            now = self.clock()
            if self._fold["since"] is None:
                self._fold["since"] = now
            key = (int(status), source)
            self._fold["other"][key] = self._fold["other"].get(key, 0) + 1
            due = self.fold_s > 0 and now - self._fold["since"] >= self.fold_s
        if due:
            self.flush_summary()

    def throttle_wait(self):
        """G-0702e (E36-40): wait until the shared throttle ends (one deadline for every model and every run: Resilience4j keeps one breaker for one shared
        dependency). Returns the seconds waited."""
        with self.lock:
            wait = max(0.0, self.throttle_until - self.clock())
        if wait > 0:
            self.sleep(wait)
        return wait

    def throttled(self, model):
        """G-0702e (E36-40): Bedrock answered 429. Raise the shared level and set the deadline (10 s, 20 s, 40 s, ... capped at ten minutes); print ONE pause
        line. A 429 that arrives while the pause already runs adds nothing. Returns the wait."""
        with self.lock:
            now = self.clock()
            if now < self.throttle_until:
                return self.throttle_until - now
            wait = min(THROTTLE_MAX_S, THROTTLE_BASE_S * (2 ** self.throttle_level))
            self.throttle_level += 1
            self.throttle_until = now + wait
        self.log(f"{LOG_TAG}Bedrock route paused {int(wait)} s (the account throttle answered 429 to {model}; every model waits, none is benched)")
        return wait

    def throttle_ok(self):
        """An answer below 400 ends the throttle level."""
        with self.lock:
            self.throttle_level = 0

    def flush_summary(self):
        """Print the counted 200 calls as one line and start a new count. Nothing counted: nothing printed."""
        with self.lock:
            calls, since, other = self._fold["calls"], self._fold["since"], self._fold["other"]
            self._fold = {"since": None, "calls": {}, "other": {}}
        with self.lock:
            largest, self._largest_413 = getattr(self, "_largest_413", 0), 0
        extra = "".join(f"; {n} answered {st} ({src}{f', largest body {largest} bytes' if st == 413 and largest else ''})" for (st, src), n in sorted(other.items()))
        if not calls:
            if other:
                now = self.clock()
                self.log(f"{LOG_TAG}{time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(now))} 0 call(s) answered 200 in the last {int(max(0, now - (since or now)))} s{extra}")
            return
        now = self.clock()
        stamp = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(now))
        words = ", ".join(f"{m} {n}" for m, n in sorted(calls.items())[:5])
        if len(calls) > 5:  # G-0697b (Q-1407): a sixth model is named by its count, never dropped without a word
            words += f", and {len(calls) - 5} more model(s) with {sum(n for _, n in sorted(calls.items())[5:])} call(s)"
        self.log(f"{LOG_TAG}{stamp} {sum(calls.values())} call(s) answered 200 in the last {int(max(0, now - (since or now)))} s: {words}{extra}")

    def late_label(self, number, run=None, label=None):
        """G-0681f (e2e33: `call 27 (19:45:54)` printed after a 19:46:20 line): the label of a call whose time is the time it is formatted, so a line
        written when the call ends carries the end time and the log stays in time order."""
        proxy = self

        class Late:
            def __str__(self):
                return proxy.call_label(number, run, label)
        return Late()

    def stop_line(self):
        if not self.stop_file:
            return None
        try:
            with open(self.stop_file, "r", encoding="utf-8") as f:
                text = f.read(300).strip()
        except FileNotFoundError:
            return None
        except OSError:
            return "Bedrock proxy: the stop file cannot be read, so the proxy stops"
        return text or "Bedrock proxy: stop"

    def write_tokens(self, run, counts):
        """G-0687e (R1-27): add one answer's `(input, output)` tokens to the total of its run word and write the whole table (`{"RUN": [in, out]}`: run
        words and counts only, no key, no token, no path) with a rename, mode 0644. A fault is ignored: the run is then settled at the unknown worst case, as before."""
        if not self.tokens_file or not counts or not isinstance(run, str) or run == NO_RUN or not _RUN.fullmatch(run):
            return
        if run not in self.tokens and sum(1 for k in self.tokens if not k.startswith("refused-")) >= MAX_RUNS:
            return
        old = self.tokens.get(run, [0, 0])
        self.tokens[run] = [old[0] + counts[0], old[1] + counts[1]]
        tmp = os.fspath(self.tokens_file) + ".tmp"
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
            with os.fdopen(fd, "w", encoding="ascii") as f:
                f.write(json.dumps(self.tokens, sort_keys=True))
            os.chmod(tmp, 0o644)
            os.replace(tmp, os.fspath(self.tokens_file))
        except OSError:
            pass

    def record(self, model, op, status, n_in, n_out, run=None, counts=None):
        with self.lock:
            # G-0714e (E39-35): an answer that was refused (413, 4xx, 5xx) counted no token: the run word still gets its row, so a run whose every call was
            # refused reads `0 in, 0 out` (measured, no cost) and not `unknown 100 UU`
            self.write_tokens(run, counts if status < 400 else (0, 0))
            self.bytes_in += n_in
            self.bytes_out += n_out
            if self.fd is not None:
                line = json.dumps({"t": int(self.clock()), "model": model, "op": op, "status": status, "bytes_in": n_in, "bytes_out": n_out, "run": run or NO_RUN}, sort_keys=True)
                os.write(self.fd, (line + "\n").encode("ascii"))

    def route(self, method, rawpath):
        """`(model, op)` for an accepted request line, else `(status, fixed line)`. Order: method, token, query, path shape, model."""
        if method != "POST":
            return 405, LINES["method"]
        if "?" in rawpath or "#" in rawpath:
            return 400, LINES["query"]
        if not self.local_token or not rawpath.startswith(PREFIX):
            return 403, LINES["token"]
        word, slash, _ = rawpath[len(PREFIX):].partition("/")
        token, sep, rest = word.partition(RUN_SEP)
        run, sep2, label = rest.partition(RUN_SEP)  # G-0643: `TOKEN~RUN~LABEL`, the run word may be empty when a label follows
        # G-0566: the constant time compare (hmac.compare_digest); the run word is a label, not a secret
        if (not slash or not hmac.compare_digest(token.encode(), self.local_token.encode()) or (sep and run and not _RUN.fullmatch(run))
                or (sep2 and not _RUN.fullmatch(label)) or (sep and not rest)):
            return 403, LINES["token"]
        m = _PATH.fullmatch(rawpath[len(PREFIX) + len(word):])
        if not m:
            return 404, LINES["path"]
        model = unquote(m.group(1))
        from umwayi import routeplatform
        refused = routeplatform.bedrock_refused(model)
        if refused:
            return 403, refused
        if model not in self.models:
            return 403, LINES["model"]
        return model, m.group(2)

    def run_of(self, rawpath):
        """The run word of an accepted path; a path with none is the word `NO_RUN` (G-0570: a harness that leaves the word out is a run with the run cap too)."""
        return rawpath[len(PREFIX):].partition("/")[0].partition(RUN_SEP)[2].partition(RUN_SEP)[0] or NO_RUN

    def label_of(self, rawpath):
        """G-0643: the label (the agent name) after the second `~` of an accepted path, or None."""
        return rawpath[len(PREFIX):].partition("/")[0].partition(RUN_SEP)[2].partition(RUN_SEP)[2] or None

    def reserve_call(self, run=None):
        """None when a call may go on (and counts it), else `(status, line)`. The slice cap counts every call; the run cap (G-0566) counts the calls
        of one run word. A refused call counts nowhere."""
        stop = self.stop_line()
        if stop:
            return 403, stop
        with self.lock:
            if self.max_calls > 0 and self.calls >= self.max_calls:
                return 429, LINES["cap"]
            if run is not None:
                if self.run_calls > 0 and (self.runs.get(run, 0) >= self.run_calls or (run not in self.runs and len(self.runs) >= MAX_RUNS)):
                    return 429, LINES["run_cap"]
                if run in self.runs or len(self.runs) < MAX_RUNS:  # G-0706a: with no run cap a word past the limit is not counted, never refused
                    self.runs[run] = self.runs.get(run, 0) + 1
            self.calls += 1
            self.local.number = self.calls
        return None

    def upstream_headers(self, wire_path, body, client_headers, now=None):
        stamp = (now or datetime.datetime.now(datetime.timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
        host = self.upstream[0] if self.upstream[2] else f"{self.upstream[0]}:{self.upstream[1]}"
        signed = {"host": host, "x-amz-date": stamp, "content-type": "application/json"}
        auth = sign("POST", wire_path, "", signed, body, self.access, self.secret, REGION, SERVICE, stamp, self.session_token)
        out = {"Host": host, "X-Amz-Date": stamp, "Content-Type": "application/json", "Authorization": auth, "Content-Length": str(len(body))}
        if self.session_token:
            out["X-Amz-Security-Token"] = self.session_token
        for name in _PASS[1:]:
            if client_headers.get(name):
                out[name] = client_headers[name]
        return out


def _models():
    from umwayi import agents
    return tuple(agents.BEDROCK_OPENCODE_MODELS)


def make_handler(proxy: Proxy):
    class Handler(http.server.BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "bedrockproxy"
        sys_version = ""

        def log_message(self, fmt, *args):  # no request line is logged: it holds the token
            return

        def _fail(self, status, line):
            data = json.dumps({"message": line}).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(data)
            self.close_connection = True

        def _other(self):
            self._fail(405, LINES["method"])

        do_GET = do_PUT = do_DELETE = do_HEAD = do_PATCH = do_OPTIONS = _other

        def _read_chunked(self, cap, model="", run=None):
            """G-0702e (E36-35): the body of a chunked request, read chunk by chunk and never past `cap` bytes. Returns `(body, None)` or `(None, (status, line))`."""
            out, total = [], 0
            while True:
                try:
                    size = int(self.rfile.readline(70).split(b";", 1)[0].strip() or b"x", 16)
                except ValueError:
                    proxy.refused_body(400, -1, cap, model, run=self._run0)
                    return None, (400, LINES["body"])
                if size < 0:
                    proxy.refused_body(400, -1, cap, model, run=self._run0)
                    return None, (400, LINES["body"])
                if size == 0:
                    while self.rfile.readline(65537).strip():  # the trailer lines, until the empty one
                        pass
                    return b"".join(out), None
                total += size
                if total > cap:
                    proxy.refused_body(413, total, cap, model, run=self._run0)
                    return None, (413, sized(LINES["too_big"] if cap < MAX_BODY else LINES["over_max"], total, cap) + " (chunked)")
                data = self.rfile.read(size)
                if len(data) != size:
                    proxy.refused_body(400, -1, cap, model, run=self._run0)
                    return None, (400, LINES["body"])
                out.append(data)
                self.rfile.readline(3)  # the CRLF after the chunk

        def do_POST(self):
            routed = proxy.route("POST", self.path)
            self._run0 = proxy.run_of(self.path)  # G-0714e: for the refusals before the body is read
            if isinstance(routed[0], int):
                return self._fail(*routed)
            model, op = routed
            if not self.headers.get("Content-Type", "").lower().startswith("application/json"):
                return self._fail(415, LINES["type"])
            cap = body_cap(model)
            if "chunked" in self.headers.get("Transfer-Encoding", "").lower():  # G-0702e (E36-35): a client that streams its body has no Content-Length
                body, refused = self._read_chunked(cap, model, proxy.run_of(self.path))
                if refused:
                    return self._fail(*refused)
            else:
                try:
                    length = int(self.headers.get("Content-Length", ""))
                except ValueError:
                    length = -1
                if length < 0:
                    proxy.refused_body(411, -1, cap, model, run=self._run0)
                    return self._fail(411, LINES["body"])
                if length > MAX_BODY:
                    proxy.refused_body(413, length, MAX_BODY, model, run=self._run0)
                    return self._fail(413, sized(LINES["over_max"], length, MAX_BODY))
                if length > cap:  # G-0582: refused before it is read, so it is never held, forwarded or logged
                    proxy.refused_body(413, length, cap, model, run=self._run0)
                    return self._fail(413, sized(LINES["too_big"], length, cap))
                body = self.rfile.read(length)
            try:
                body = shape_body(model, op, body)  # G-0582: the signature below is computed on this final body
            except ProxyError as e:
                return self._fail(400, str(e))
            run = proxy.run_of(self.path)
            refused = proxy.reserve_call(run)
            if refused:
                if refused[0] == 429:
                    proxy.count_other(429, "own cap")  # G-0702e (E36-40): a cap of this proxy is counted apart from the Bedrock throttle
                return self._fail(*refused)
            tag = proxy.late_label(getattr(proxy.local, "number", proxy.calls), run, proxy.label_of(self.path))  # G-0681f: the time is read when a line is written, not when the call began
            wire = "/" + self.path[len(PREFIX):].partition("/")[2]
            sent = {k.lower(): v for k, v in self.headers.items()}
            status, n_out, err, tail = 502, 0, b"", b""
            written = False  # G-0609: the usage line goes down BEFORE the reply is complete, so a crash after the reply never loses a count
            try:
                host, port, tls = proxy.upstream
                for attempt in range(proxy.throttle_retries + 1):
                    proxy.throttle_wait()  # G-0702e (E36-40): one shared wait for the whole route, so one throttle does not bench four models
                    conn = (http.client.HTTPSConnection if tls else http.client.HTTPConnection)(host, port, timeout=300)
                    conn.request("POST", wire, body=body, headers=proxy.upstream_headers(wire, body, sent))  # signed again with the new time
                    resp = conn.getresponse()
                    status = resp.status
                    if status != 429 or attempt >= proxy.throttle_retries:
                        break
                    resp.read(ERR_READ)
                    conn.close()
                    proxy.count_other(429, "upstream")
                    proxy.throttled(model)
                if status < 400:
                    proxy.throttle_ok()
                self.send_response(status)
                for name in ("Content-Type", "x-amzn-RequestId", "x-amzn-ErrorType"):
                    if resp.getheader(name):
                        self.send_header(name, resp.getheader(name))
                self.send_header("Transfer-Encoding", "chunked")
                self.send_header("Connection", "close")
                self.end_headers()
                while True:
                    chunk = resp.read1(65536)
                    if not chunk:
                        break
                    n_out += len(chunk)
                    tail = (tail + chunk)[-TAIL_BYTES:]
                    if status >= 400 and len(err) < ERR_READ:
                        err += chunk[:ERR_READ - len(err)]
                    self.wfile.write(b"%x\r\n" % len(chunk) + chunk + b"\r\n")
                    self.wfile.flush()
                proxy.record(model, op, status, len(body), n_out, run, tokens_of(tail))
                written = True
                self.wfile.write(b"0\r\n\r\n")
                conn.close()
                if status >= 400:
                    proxy.log(f"{tag} {error_line(status, err, resp.getheader('x-amzn-ErrorType'))}")
                if status == 400:
                    proxy.log(f"{tag} {NOT_RETRIED_400} (cause {cause_of_400_body(err)})")  # G-0676x: a 400 is the harness's own request; the proxy passes it on and never sends it again
            except (OSError, http.client.HTTPException):
                if n_out == 0 and status == 502:
                    proxy.record(model, op, status, len(body), n_out, run)
                    written = True
                    self._fail(502, LINES["upstream"])
                proxy.log(f"{tag} upstream error")
            finally:
                self.close_connection = True
                if not written:
                    proxy.record(model, op, status, len(body), n_out, run)
            proxy.call_done(tag, model, op, status)

    return Handler


def serve(proxy: Proxy, port=0, ready=None):
    """Make the server, call `ready(port)` and return the server (the caller runs `serve_forever`)."""
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), make_handler(proxy))
    server.daemon_threads = True
    if ready is not None:
        ready(server.server_address[1])
    return server


def main(argv=None, stdin=None, stdout=None) -> int:
    ap = argparse.ArgumentParser(prog="bedrockproxy")
    ap.add_argument("--credentials-dir", required=True)
    ap.add_argument("--profile", default="default")
    ap.add_argument("--usage-file", required=True)
    ap.add_argument("--stop-file", default=None)
    ap.add_argument("--tokens-file", default=None)  # G-0687e (R1-27)
    ap.add_argument("--max-calls", type=int, default=OPEN_CALLS)
    ap.add_argument("--run-calls", type=int, default=OPEN_CALLS)
    args = ap.parse_args(argv)
    stdin, stdout = stdin or sys.stdin, stdout or sys.stdout
    local_token = stdin.readline().strip()  # the local token comes by the pipe, never by argument
    if not re.fullmatch(r"[A-Za-z0-9_-]{16,128}", local_token):
        sys.stderr.write("Bedrock proxy: no valid local token on the input, nothing started\n")
        return 2
    try:
        access, secret, session = load_credentials(args.credentials_dir, args.profile)
    except ProxyError as e:
        sys.stderr.write(str(e) + "\n")
        return 2
    proxy = Proxy(access, secret, local_token, usage_file=args.usage_file, stop_file=args.stop_file, max_calls=max(0, args.max_calls), run_calls=max(0, args.run_calls),
                  session_token=session, tokens_file=args.tokens_file)
    server = serve(proxy, 0, ready=lambda port: (stdout.write(LISTEN_LINE % port + "\n"), stdout.flush()))
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown, daemon=True).start())
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    server.server_close()
    proxy.flush_summary()  # G-0681f: the calls counted since the last summary line
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
