"""G-0706g (owner, 2026-12-26): ONE pure classifier of why a helper CLI call or probe failed, so no failure is told as "not signed in".

`classify(cli, code, text, timed_out) -> (cause, detail)`. No network, no program, no file. The cause is one of CAUSES; the detail is a short
redacted piece of the text (the reset time of a usage limit, the first words of an unknown failure), never a token, an email or a code.

Order (first match wins):
  1. a timeout                                   -> timeout
  2. the program could not be started / exit 127  -> not_installed
  3. a REAL sign in word (not logged in, 401, unauthorized, login required, not authenticated) -> not_signed_in. This wins over the rest
     only when it is present: a bare non-zero exit never says not signed in.
  4. usage words (usage limit, quota, resource_exhausted, 402, payment required, out of credits, spending limit, free usage) -> out_of_usage
  5. model unavailable on a plan                 -> model_unavailable
  6. rate limit words (rate limit, too many requests, 429, overloaded) -> rate_limited
  7. network words (ECONNREFUSED, getaddrinfo, TLS, 502, 503, 504)        -> network
  8. a signal exit (negative, 128 + n) or a crash trace                    -> crashed
  9. exit 0: the word ok -> signed_in_ok, else unknown
 10. any other non-zero exit                      -> unknown, detail `failed, exit N: <first 120 characters>`
Source of the exit rules: droid's CLI reference says exit 1 is a "General runtime error" and 2 "Invalid CLI arguments/options"; codex says
`codex login status` exits 0 only "when credentials are present". A bare exit code therefore never proves a missing sign in.
docs/research-g0706g.md."""
from __future__ import annotations

import re

SIGNED_IN_OK, NOT_SIGNED_IN, OUT_OF_USAGE, RATE_LIMITED, TIMEOUT = "signed_in_ok", "not_signed_in", "out_of_usage", "rate_limited", "timeout"
MODEL_UNAVAILABLE, NETWORK, CRASHED, NOT_INSTALLED, UNKNOWN = "model_unavailable", "network", "crashed", "not_installed", "unknown"
APPROVAL_POLICY = "approval_policy"  # Q-1875: the run is set to ask a person for approval and nobody can answer: a setting, not a usage limit
CAUSES = (SIGNED_IN_OK, NOT_SIGNED_IN, OUT_OF_USAGE, RATE_LIMITED, TIMEOUT, MODEL_UNAVAILABLE, NETWORK, CRASHED, NOT_INSTALLED, UNKNOWN, APPROVAL_POLICY)
DETAIL_MAX = 120
TEXT_MAX = 16 * 1024

SIGNIN_WORDS = re.compile(r"(?i)not\s+(?:logged|signed)\s*in|log ?in (?:again|required)|login required|please\s+(?:log|sign)\s*in|unauthori[sz]ed|"
                          r"\b401\b|authentication failed|sign-?in has expired|sign in again|(?:session|token) (?:has )?expired|not\s+authenticated|unauthenticated|authentication\s+required|logged\s+out|invalid\s+(?:api\s+)?(?:key|token|credentials)|"
                          r"please\s+authenticate|authenticate\s+first|not connected to any ai provider|no authentication information")  # G-0707c: `Please authenticate first`, hermes with no provider
USAGE_WORDS = re.compile(r"(?i)\b402\b|free usage|payment required|add a payment method|usage limit|hit your (?:\w+ )?limit|out of credits|run out of credits|"
                         r"spending[- ]limit|quota\s+(?:reached|exceeded|exhausted|limit|used)|(?:exceeded|exhausted|out of|reached)\s+(?:your\s+|the\s+)?quota|quota\w*exceeded|resource_exhausted|insufficient[_ ](?:credits|quota)|credit balance")
APPROVAL_WORDS = re.compile(r"(?i)(?:ask|asks|asking|asked) (?:a human|a person|the user|you) for approval|human for approval|approval[_ ]policy|requires? (?:human |manual |your )?approval")  # Q-1875: codex exec `configured to ask a human for approval`
MODEL_WORDS = re.compile(r"(?i)model unavailable|model[^.\n]{0,40}(?:not available|not found|does not exist|is not supported)|unknown model|invalid model")
RATE_WORDS = re.compile(r"(?i)rate[-_ ]?limit|too many requests|\b429\b|overloaded|\b529\b")
NETWORK_WORDS = re.compile(r"(?i)network error|econnrefused|econnreset|enotfound|etimedout|getaddrinfo|network is unreachable|connection (?:refused|reset|closed)|"
                           r"could not resolve|tls handshake|certificate|fetch failed|\b50[234]\b|bad gateway|service unavailable|gateway time-?out|\bdns\b")
CRASH_WORDS = re.compile(r"(?i)segmentation fault|panicked at|traceback \(most recent|fatal error|unhandled (?:exception|rejection)|core dumped|out of memory")
NOT_FOUND_WORDS = re.compile(r"(?i)command not found|no such file or directory: ?['\"]?\S*(?:agent|agy|codex|droid|vibe|grok|kimi|amp|muse|hermes|opencode|copilot)")
OK_WORD = re.compile(r"(?i)\bok\b")
RESETS_IN = re.compile(r"(?i)resets? in\s+(?:(\d+)\s*d(?:ays?)?\s*)?(?:(\d+)\s*h(?:ours?)?)?\s*(?:(\d+)\s*m(?:in\w*)?)?")  # "Resets in 123h33m30s"
RESETS_AT = re.compile(r"(?i)\bresets?\s+(?:in\s+|at\s+|on\s+)?([0-9a-z][^.\n·]{0,30})")  # "resets 3pm", "It resets in 2 days"


def reset_hours(text):
    """Whole hours from a `Resets in 123h33m30s` phrase, or None. Pure."""
    m = RESETS_IN.search(text or "")
    if not m or not any(m.groups()):
        return None
    d, h, mi = (int(g) if g else 0 for g in m.groups())
    return d * 24 + h + (1 if mi >= 30 else 0)


def reset_words(text) -> str:
    """The reset time of a usage limit text for a printed line: `in about N h`, else the short phrase after `resets`, else ''."""
    hours = reset_hours(text)
    if hours is not None:
        return f"in about {hours} h"
    m = RESETS_AT.search(text or "")
    return redact(m.group(1).strip(), 30) if m else ""


def redact(text, limit=DETAIL_MAX) -> str:
    """One line, secrets masked (umwayi/scribe.py scrub_message), plus long digit or hex runs (codes), cut to `limit`."""
    from umwayi import scribe
    one = scribe.scrub_message(text if isinstance(text, str) else "", limit=limit * 3)
    one = re.sub(r"\b[A-Za-z0-9]{4}-[A-Za-z0-9]{4}\b", "<code>", one)  # a device code
    one = re.sub(r"\b[0-9a-fA-F]{12,}\b|\b\d{6,}\b", "<code>", one)
    return " ".join(one.split())[:limit]


def classify(cli, code, text, timed_out=False):
    """(cause, detail) of one finished call. Pure: see the module text for the order."""
    text = (text if isinstance(text, str) else "")[:TEXT_MAX]
    if timed_out:
        return TIMEOUT, "timed out"
    if code is None:
        return NOT_INSTALLED, "could not be started"
    if code == 127 or (code != 0 and NOT_FOUND_WORDS.search(text)):
        return NOT_INSTALLED, "program not found"
    if code != 0 and APPROVAL_WORDS.search(text):
        return APPROVAL_POLICY, "set to ask for approval, and nobody can answer"  # Q-1875: before the usage words, so a limit word beside it never benches the helper
    if code != 0 and SIGNIN_WORDS.search(text):
        return NOT_SIGNED_IN, redact(text)
    if code != 0 and USAGE_WORDS.search(text):
        return OUT_OF_USAGE, reset_words(text)
    if code != 0 and MODEL_WORDS.search(text):
        return MODEL_UNAVAILABLE, redact(text)
    if code != 0 and RATE_WORDS.search(text):
        return RATE_LIMITED, redact(text)
    if code != 0 and NETWORK_WORDS.search(text):
        return NETWORK, redact(text)
    if code < 0 or code in (134, 137, 139, 143) or (code != 0 and CRASH_WORDS.search(text)):
        sig = -code if code < 0 else code - 128 if code > 128 else None
        return CRASHED, (f"signal {sig}" if sig else "crash") + (": " + redact(text, 80) if redact(text, 80) else "")
    if code == 0:
        return (SIGNED_IN_OK, "") if OK_WORD.search(text) else (UNKNOWN, "exit 0 without the word ok")
    head = redact(text)
    return UNKNOWN, f"failed, exit {code}" + (f": {head}" if head else "")


def line(cli, cause, detail="", seconds=None) -> str:
    """The exact issue line for one CLI: `cli: <what happened>`. Only not_signed_in says to sign in."""
    if cause == NOT_SIGNED_IN:
        return f"{cli}: not signed in. Fix: sign in again."
    if cause == OUT_OF_USAGE:
        return f"{cli}: out of usage" + (f", resets {detail}" if detail else ", no reset time given") + ". Signed in: no sign in is needed; it comes back by itself."
    if cause == TIMEOUT:
        return f"{cli}: timed out" + (f" after {int(seconds)} s" if seconds else "") + ". Nothing is needed from the owner if it is transient."
    if cause == MODEL_UNAVAILABLE:
        return f"{cli}: model unavailable on the free plan" + (f" ({detail})" if detail else "") + ". Signed in: no sign in is needed."
    if cause == RATE_LIMITED:
        return f"{cli}: rate limited" + (f" ({detail})" if detail else "") + ". Transient: nothing is needed from the owner."
    if cause == NETWORK:
        return f"{cli}: network error" + (f" ({detail})" if detail else "") + ". Transient: nothing is needed from the owner."
    if cause == CRASHED:
        return f"{cli}: crashed, {detail}" if detail else f"{cli}: crashed"
    if cause == NOT_INSTALLED:
        return f"{cli}: not installed here ({detail or 'program not found'})"
    if cause == APPROVAL_POLICY:
        return f"{cli}: its approval setting asks a person, and no one can answer in a run. Signed in: no sign in is needed, and it is not out of usage."
    if cause == SIGNED_IN_OK:
        return f"{cli}: signed in"
    return f"{cli}: {detail or 'failed, cause not known'}"
