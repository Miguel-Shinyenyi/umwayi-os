"""G-0373 (F1 of the CLI audit, 2026-12-20): a sign in check for the CLIs that have a read only status command in their own
`--help`. Pure rules; it starts no program (`deploy/container.py` runs the command and hands the exit code and the text here).

This is NOT the container's `STATUS_COMMANDS`: that table is pinned (a CLI with no status command there is `sign_in_unchecked` and
nothing runs for it). This check only adds one line per CLI, `Sign-in check: NAME signed in|not signed in|not known`, and it
never decides which helper is used: the session probe's answer still does.

What each command is and what is NOT confirmed: the exit code a command gives when signed out was never seen for most of them
(every sign in on the build machine is live), so the TEXT decides, not the code. A positive word is needed to say signed in; a
negative word says not signed in; anything else is `not known`, never signed in."""
from __future__ import annotations

import json
import re

from umwayi import failcause

SIGNED, NOT_SIGNED, UNKNOWN = "signed in", "not signed in", "not known"
LINE = "Sign-in check: %s %s (by its status command)"
UNKNOWN_LINE = "Sign-in check: %s not known (its status command gave no clear answer)"
# CLI -> argv words after the program. Read only commands named in each CLI's help; none starts a model turn. droid's `all` check
# is NOT used (it runs an inference turn that costs money): only `auth`.
COMMANDS = {
    "cursor": ("status",),
    "droid": ("doctor", "--checks", "auth", "--json"),
    "opencode": ("auth", "list", "--format", "json"),
    "agy": ("usage", "--json"),
    "amp": ("usage",),
    "grok": ("models",),
}
NO_COMMAND = ("copilot", "kimi", "vibe", "bedrock")  # G-0548: `aws sts get-caller-identity` would be an AWS call whose output holds an account id: none is made, the route checks that the login files exist (`routeplatform.aws_login_found`)  # their help shows no read only status command: the session probe is their check
MAX_TEXT = 16 * 1024
_NEGATIVE = re.compile(r"(?i)not\s+(?:logged|signed)\s*in|not\s+authenticated|unauthenticated|authentication\s+required|"
                       r"please\s+(?:log|sign)\s*in|no\s+accounts?|logged\s+out|run\s+[`'\"]?\w*\s*login")
_POSITIVE = re.compile(r"(?i)(?:logged|signed)\s*in\s+(?:as|to|with)|authenticated\s+(?:as|with|via)|\bemail\b|\baccount\b|"
                       r"\bplan\b|\bcredits?\b|\bquota\b|\bremaining\b|\bbalance\b")
_BAD_WORDS = ("fail", "error", "failed", "invalid", "missing", "unauthorized", "unauthenticated")
_GOOD_WORDS = ("ok", "pass", "passed", "success", "healthy", "valid")


def _json_of(text):
    text = text.strip()
    if text[:1] not in ("{", "["):
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def _auth_results(node) -> bool | None:
    """G-0374 (Q-1051): the real shape of `droid doctor --checks auth --json` read on 2026-12-20: `{"ok": true, "results": [{"id":
    "auth.credentials", "category": "auth", "status": "pass", ...}, ...]}`. Signed in (True) when every `auth` entry passes,
    not signed in (False) when one fails, None when there is no auth entry or one that is neither (warn, skip)."""
    rows = node.get("results") if isinstance(node, dict) else None
    if not isinstance(rows, list):
        return None
    seen = []
    for row in rows[:100]:
        if not isinstance(row, dict):
            continue
        if str(row.get("category", "")).lower() == "auth" or str(row.get("id", "")).lower().startswith("auth"):
            seen.append(str(row.get("status", "")).lower())
    if not seen:
        return None
    if any(word in _BAD_WORDS for word in seen):
        return False
    return True if all(word in _GOOD_WORDS for word in seen) else None


def _auth_state(node, depth=0):
    """droid's `doctor --json`: the status word of the entry named `auth`, True (good), False (bad) or None."""
    if depth > 6:
        return None
    if isinstance(node, dict):
        named = str(node.get("name", node.get("id", node.get("check", "")))).lower() == "auth"
        for key, value in node.items():
            if (named and str(key).lower() in ("status", "result", "ok", "passed", "state")) or str(key).lower() == "auth":
                word = value if not isinstance(value, dict) else value.get("status", value.get("result", value.get("ok")))
                if isinstance(word, bool):
                    return word
                if isinstance(word, str):
                    low = word.lower()
                    if low in _GOOD_WORDS:
                        return True
                    if low in _BAD_WORDS:
                        return False
        for value in node.values():
            found = _auth_state(value, depth + 1)
            if found is not None:
                return found
    elif isinstance(node, list):
        for value in node[:50]:
            found = _auth_state(value, depth + 1)
            if found is not None:
                return found
    return None


# G-0707c: a status text that says a limit, a rate limit, a model or a network fault is not a sign in answer, even if it also holds a word of
# `_NEGATIVE` (`no accounts left in this quota`). These causes of `umwayi/failcause.py` make the state `not known`, never `not signed in`.
_FAULTS = (failcause.OUT_OF_USAGE, failcause.RATE_LIMITED, failcause.MODEL_UNAVAILABLE, failcause.NETWORK, failcause.CRASHED, failcause.NOT_INSTALLED)


def _negative(cli, code, text) -> bool:
    """True when the text says not signed in. `failcause.classify` is the one classifier (the code is forced to a failure, a status command may exit 0
    with the words); the status words of `_NEGATIVE` count only when the classifier names no other fault."""
    cause = failcause.classify(cli, 1 if code in (None, 0) else code, text)[0]
    if cause == failcause.NOT_SIGNED_IN:
        return True
    return cause not in _FAULTS and _NEGATIVE.search(text) is not None


def fault_of(cli, code, text, timed_out=False):
    """The cause word of `failcause` of a status command that was not clear, or None for the cause `unknown`: the line can name the exact issue."""
    cause = failcause.classify(cli, 1 if code in (None, 0) else code, text if isinstance(text, str) else "", timed_out)[0]
    return None if cause in (failcause.UNKNOWN, failcause.SIGNED_IN_OK) else cause


def judge(cli, code, text, timed_out=False) -> str:
    """SIGNED, NOT_SIGNED or UNKNOWN for one status command's result. Never raises."""
    if cli not in COMMANDS or timed_out or not isinstance(text, str):
        return UNKNOWN
    text = text[:MAX_TEXT]
    if cli == "droid":
        data = _json_of(text)
        state = _auth_results(data)
        state = _auth_state(data) if state is None else state
        if state is None and data is None and _negative(cli, code, text):  # G-0707c: a plain text error ("Authentication failed. Please log in") is the same cause here as anywhere
            return NOT_SIGNED
        return UNKNOWN if state is None else (SIGNED if state else NOT_SIGNED)
    if cli == "opencode":  # `auth list` exits 0 with no account: the JSON decides, an empty list is not signed in
        data = _json_of(text)
        if isinstance(data, (list, dict)):
            return SIGNED if data else NOT_SIGNED
        return NOT_SIGNED if _negative(cli, code, text) else UNKNOWN
    if _negative(cli, code, text):
        return NOT_SIGNED
    if code != 0:
        return UNKNOWN
    if cli == "grok":  # `grok models` lists the models signed out too, with the line `You are not authenticated.` (checked above)
        return SIGNED if re.search(r"(?i)available models", text) or _POSITIVE.search(text) else UNKNOWN
    if cli == "agy":
        data = _json_of(text)
        return SIGNED if isinstance(data, (dict, list)) and data else (SIGNED if _POSITIVE.search(text) else UNKNOWN)
    return SIGNED if _POSITIVE.search(text) else UNKNOWN


def line(cli, state, why="") -> str:
    """The advisory line. G-0374 (Q-1048): a `not known` line may carry `why` (the exit code and one scrubbed line the status
    command printed), so the next run shows what the command said; no state line is ever blocked on it."""
    if state != UNKNOWN:
        return LINE % (cli, state)
    base = UNKNOWN_LINE % cli
    return base[:-1] + "; " + why + ")" if why else base
