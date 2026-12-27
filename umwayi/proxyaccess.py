"""G-0560: how a Bedrock harness run reaches the credential proxy (deploy/bedrockproxy.py). Pure: reads a mapping, starts nothing, opens no socket.

The launcher (deploy/proxylaunch.py, run by the container as a user the project user cannot read) puts two words into the environment of the driver:
the local address of the proxy and a local token. This module checks their shape and builds what a harness gets: an endpoint, two dummy words, the
local token. A harness never gets a real key, a profile or a login folder. With no proxy the run is refused with `NO_PROXY_LINE`; there is no
other way to a credential."""
from __future__ import annotations

import re

URL_ENV = "UMWAYI_BEDROCK_PROXY_URL"  # http://127.0.0.1:PORT
TOKEN_ENV = "UMWAYI_BEDROCK_PROXY_TOKEN"
TOKENS_ENV = "UMWAYI_BEDROCK_TOKENS_FILE"  # G-0687e (R1-27): the path of the file the proxy writes the token total of each run word to (no secret in it)
MAX_TOKENS_BYTES = 64 * 1024
NO_PROXY_LINE = "Bedrock harness: no credential proxy, run refused"
DUMMY = {"AWS_ACCESS_KEY_ID": "proxy-key", "AWS_SECRET_ACCESS_KEY": "proxy-secret"}  # fixed words, not secrets: the proxy drops them and signs with the real key
_URL = re.compile(r"http://127\.0\.0\.1:([0-9]{2,5})")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{16,128}")
RUN_WORD = re.compile(r"[A-Za-z0-9_-]{1,40}")  # G-0565: the run id that follows `~` in the token of one run
ENDPOINT = re.compile(r"http://127\.0\.0\.1:[0-9]{2,5}/p/[A-Za-z0-9_-]{16,128}(?:~[A-Za-z0-9_-]{0,40}(?:~[A-Za-z0-9_-]{1,40})?)?")  # what `endpoint` returns


def found(environ, run=None, label=None):
    """`(base url, token)` when the two words are set and have the shape the launcher writes, else None. G-0565: with a `run` id (only letters, digits, `_` and
    `-`, 40 at most) the token is `TOKEN~RUN`, the word the proxy counts the calls of one run under (`proxylaunch.run_token`); a token that already holds a
    `~` word is kept as it is. A run id of another shape is no run word: the slice token is returned.
    G-0643: a `label` (the agent name, same shape as a run word) goes after a second `~`: `TOKEN~RUN~LABEL`, or `TOKEN~~LABEL` for a run with no run id.
    The proxy counts the calls under the run word only (the label never changes a cap); it prints the label on each call line."""
    if not isinstance(environ, (dict, type(None))) and not hasattr(environ, "get"):
        return None
    url, token = (environ or {}).get(URL_ENV), (environ or {}).get(TOKEN_ENV)
    if isinstance(url, str) and isinstance(token, str) and _URL.fullmatch(url) and _TOKEN.fullmatch(token) and 0 < int(url.rsplit(":", 1)[1]) < 65536:
        has_run = isinstance(run, str) and RUN_WORD.fullmatch(run) is not None
        has_label = isinstance(label, str) and RUN_WORD.fullmatch(label) is not None
        if has_run or has_label:
            token = token + "~" + (run if has_run else "")
        if has_label:
            token = token + "~" + label
        return url, token
    return None


def run_tokens(environ, run):
    """G-0687e (R1-27): `{"input": n, "output": n}` that the proxy counted for the run word `run`, read from the file named by `TOKENS_ENV`, or None (no
    file, a bad file, no such run, no tokens). Read only; a number that is not a whole count is no reading. Never raises."""
    try:
        path = (environ or {}).get(TOKENS_ENV)
        if not isinstance(path, str) or not path or not isinstance(run, str) or not RUN_WORD.fullmatch(run):
            return None
        import json
        with open(path, "rb") as f:
            data = json.loads(f.read(MAX_TOKENS_BYTES + 1)[:MAX_TOKENS_BYTES].decode("ascii"))
        row = data.get(run) if isinstance(data, dict) else None
        if not (isinstance(row, list) and len(row) == 2 and all(isinstance(n, int) and not isinstance(n, bool) and 0 <= n < 10**10 for n in row)):
            return None
        return {"input": row[0], "output": row[1]}
    except (OSError, ValueError, AttributeError):
        return None


def run_refused(environ, run):
    """G-0714c (E40-02, E40-08): `(bytes, times, limit)` of the newest request body the proxy refused (413) for the run word `run`, read from the key `refused-RUN` of the
    file named by `TOKENS_ENV`, or None (no file, no such key, a bad row). `times` counts how often the same body was refused. Read only; whole counts only. Never raises."""
    try:
        path = (environ or {}).get(TOKENS_ENV)
        if not isinstance(path, str) or not path or not isinstance(run, str) or not RUN_WORD.fullmatch(run):
            return None
        import json
        with open(path, "rb") as f:
            data = json.loads(f.read(MAX_TOKENS_BYTES + 1)[:MAX_TOKENS_BYTES].decode("ascii"))
        row = data.get("refused-" + run) if isinstance(data, dict) else None
        if not (isinstance(row, list) and len(row) == 3 and all(isinstance(n, int) and not isinstance(n, bool) and 0 <= n < 10**10 for n in row)):
            return None
        return row[0], row[1], row[2]
    except (OSError, ValueError, AttributeError):
        return None


def endpoint(info) -> str:
    """The base url the harness calls: `http://127.0.0.1:PORT/p/TOKEN`. The proxy reads the token from the path prefix."""
    url, token = info
    return f"{url}/p/{token}"


def harness_env(info) -> dict:
    """The words a harness gets besides its own list: the two dummy words and the local token. The endpoint word of each tool is added by the caller."""
    return {**DUMMY, "UMWAYI_PROXY_TOKEN": info[1]}
