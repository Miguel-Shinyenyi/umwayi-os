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
