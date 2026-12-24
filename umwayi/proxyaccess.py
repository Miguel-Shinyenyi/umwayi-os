"""G-0560: how a Bedrock harness run reaches the credential proxy (deploy/bedrockproxy.py). Pure: reads a mapping, starts nothing, opens no socket.

The launcher (deploy/proxylaunch.py, run by the container as a user the project user cannot read) puts two words into the environment of the driver:
the local address of the proxy and a local token. This module checks their shape and builds what a harness gets: an endpoint, two dummy words, the
local token. A harness never gets a real key, a profile or a login folder. With no proxy the run is refused with `NO_PROXY_LINE`; there is no
other way to a credential."""
from __future__ import annotations

import re

URL_ENV = "UMWAYI_BEDROCK_PROXY_URL"  # http://127.0.0.1:PORT
TOKEN_ENV = "UMWAYI_BEDROCK_PROXY_TOKEN"
NO_PROXY_LINE = "Bedrock harness: no credential proxy, run refused"
DUMMY = {"AWS_ACCESS_KEY_ID": "proxy-key", "AWS_SECRET_ACCESS_KEY": "proxy-secret"}  # fixed words, not secrets: the proxy drops them and signs with the real key
_URL = re.compile(r"http://127\.0\.0\.1:([0-9]{2,5})")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{16,128}")
ENDPOINT = re.compile(r"http://127\.0\.0\.1:[0-9]{2,5}/p/[A-Za-z0-9_-]{16,128}")  # what `endpoint` returns


def found(environ):
    """`(base url, token)` when the two words are set and have the shape the launcher writes, else None."""
    if not isinstance(environ, (dict, type(None))) and not hasattr(environ, "get"):
        return None
    url, token = (environ or {}).get(URL_ENV), (environ or {}).get(TOKEN_ENV)
    if isinstance(url, str) and isinstance(token, str) and _URL.fullmatch(url) and _TOKEN.fullmatch(token) and 0 < int(url.rsplit(":", 1)[1]) < 65536:
        return url, token
    return None


def endpoint(info) -> str:
    """The base url the harness calls: `http://127.0.0.1:PORT/p/TOKEN`. The proxy reads the token from the path prefix."""
    url, token = info
    return f"{url}/p/{token}"


def harness_env(info) -> dict:
    """The words a harness gets besides its own list: the two dummy words and the local token. The endpoint word of each tool is added by the caller."""
    return {**DUMMY, "UMWAYI_PROXY_TOKEN": info[1]}
