"""G-0415: why a judge's reply was not a verdict, in one fixed word.

`panel.parse_verdict` says only that a reply has no usable verdict line. This module runs the same checks in the same order and
names the first one that fails, so the driver's log can say `why bad_json` and the owner knows what to fix for that helper.
It reads a reply and a nonce and returns a word from WORDS. It never returns, copies or prints any part of the reply.
"""
from __future__ import annotations

import json

from umwayi import panel

WORDS = ("empty_reply", "no_tag_line", "tag_line_twice", "wrong_nonce", "too_long", "bad_json", "wrong_keys", "bad_verdict",
         "bad_codes", "line_not_printable", "accept_codes_not_ok")

REMINDER = ("Your last reply had no usable verdict line. Reply again. End with exactly one line, and nothing after it: "
            "%s %s {\"verdict\": \"accept\" or \"reject\", \"codes\": [...], \"line\": \"one short sentence\"}. "
            "An accept has exactly the one code ok. A reject uses one to five of these codes: %s.")


def reminder(nonce: str) -> str:
    """The fixed second chance appended to a judge prompt: the exact line shape, the nonce of the prompt, the codes. No reply text."""
    return REMINDER % (panel.TAG, nonce, ", ".join(c for c in panel.CODES if c != "ok"))


def why_not(text, nonce) -> str | None:
    """The first check of `panel.parse_verdict` that a reply fails, as a word of WORDS, or None when the reply holds a verdict."""
    if not isinstance(text, str) or not text.strip():
        return "empty_reply"
    if not isinstance(nonce, str) or not panel._NONCE.fullmatch(nonce):
        return "no_tag_line"
    prefix = f"{panel.TAG} {nonce} "
    lines = text.split("\n")
    found = [ln[len(prefix):] for ln in lines if ln.startswith(prefix)]
    if not found:
        return "wrong_nonce" if any(ln.startswith(panel.TAG + " ") for ln in lines) else "no_tag_line"
    if len(found) != 1:
        return "tag_line_twice"
    if len(found[0].encode("utf-8", "replace")) > panel.MAX_VERDICT_BYTES:
        return "too_long"
    try:
        data = json.loads(found[0])
    except ValueError:
        return "bad_json"
    if not isinstance(data, dict) or set(data) != {"verdict", "codes", "line"}:
        return "wrong_keys"
    if data["verdict"] not in (panel.ACCEPT, panel.REJECT):
        return "bad_verdict"
    codes, line = data["codes"], data["line"]
    if not isinstance(codes, list) or not 1 <= len(codes) <= 5 or not all(c in panel.CODES for c in codes) \
            or len(set(codes)) != len(codes):
        return "bad_codes"
    if not isinstance(line, str) or not panel._PRINTABLE.fullmatch(line):
        return "line_not_printable"
    if (data["verdict"] == panel.ACCEPT) != (codes == ["ok"]):
        return "accept_codes_not_ok"
    return None


# G-0425 (Q-1188): why a judge run ended with a bad exit, in one fixed word. The text is the run's own output (never kept, never copied).
EXIT_CLASSES = ("usage_limit", "no_login", "catalog_not_ready", "no_model", "bad_args", "refused", "acp_closed", "acp_session", "acp_prompt", "timed_out", "network", "other")
NO_RETRY = ("usage_limit", "no_login", "no_model", "bad_args", "refused")  # asking the same judge again cannot help these
_EXIT_WORDS = (
    ("usage_limit", ("class rate_limited", "usage limit", "limit reached", "rate limit", "quota reached", "individual quota", "resource_exhausted", "too many requests",
                     "increase your limits", "out of credits",
                     "out of free usage", "free_droid_core_unavailable", "payment required",
                     "premium request", "monthly limit", "quota exceeded", "exceeded your quota", "no quota")),  # G-0466: Copilot's monthly premium requests used up (its limit pattern already matched, its exit class said other, so no agent was marked out)  # G-0455: Droid's free pool used up (402) is a usage limit  # G-0430: agy printed `Individual quota reached` and `RESOURCE_EXHAUSTED` (e2e four); no bare `quota`
    ("no_login", ("not logged in", "not signed in", "sign in", "sign-in", "log in", "login", "unauthorized", "authentication", "credential",
                  "401", "403", "class auth_required")),
    ("catalog_not_ready", ("class catalog_not_ready", "model catalog never became ready")),  # G-0438: before no_model, whose needle `no model` also fits `No models are available`
    ("no_model", ("model not found", "unknown model", "no such model", "model is not available", "no model", "does not exist or you lack access",
                  "providermodelnotfound", "class model_not_found")),
    ("bad_args", ("usage:", "unknown option", "unrecognized", "invalid argument", "unknown argument", "unknown command")),
    ("refused", ("refused", "not allowed", "nothing was started", "ask me first", "not usable", "permission denied")),
    ("acp_closed", ("the agent closed the connection", "the connection to the agent was lost")),  # G-0428: the lines of umwayi/acp.py a failed ACP run prints
    ("acp_session", ("gave no usable session id", "answered session/new with an error", "answered session/load with an error")),
    ("acp_prompt", ("answered the prompt with an error",)),
    ("timed_out", ("timed out", "timeout")),
    ("network", ("connection", "econnreset", "enotfound", "dns", "network", "unreachable")),
)


def exit_class(text) -> str:
    """A word of EXIT_CLASSES for the output of a run that exited with a bad code. Pure, total, never returns any part of the text."""
    if not isinstance(text, str):
        return "other"
    low = text.lower()
    for word, needles in _EXIT_WORDS:
        if any(n in low for n in needles):
            return word
    return "other"
