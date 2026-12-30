"""G-0415: why a judge's reply was not a verdict, in one fixed word.

`panel.parse_verdict` says only that a reply has no usable verdict line. This module runs the same checks in the same order and
names the first one that fails, so the driver's log can say `why bad_json` and the owner knows what to fix for that helper.
It reads a reply and a nonce and returns a word from WORDS. It never returns, copies or prints any part of the reply.
"""
from __future__ import annotations

import calendar
import json
import re
import time

from umwayi import failcause, panel

WORDS = ("empty_reply", "no_tag_line", "tag_line_twice", "wrong_nonce", "too_long", "bad_json", "wrong_keys", "bad_verdict",
         "bad_codes", "line_not_printable", "accept_codes_not_ok", "timeout")

# G-0687e (R3-12, owner 2026-12-26): the log line of a reject names ONE word of this fixed list for the judge's own reason. The word is chosen by code from
# the scrubbed reason (first matching row, in this order); the reason text itself never reaches the log. `no_reason` is a reject with no reason line.
REASON_WORDS = ("secret", "guard_file", "push", "deletes", "network", "runs_code", "tests", "no_research", "off_goal", "outside_scope", "other", "no_reason")
_REASON_ROWS = (
    ("secret", ("secret", "credential", "password", "api key", "api_key", "token")),
    ("guard_file", ("guard", "rules.yaml", "workflow", ".github", "owner only", "owner-only")),
    ("push", ("push", "force")),
    ("deletes", ("delete", "remove", "rm -", "wipe")),
    ("network", ("network", "http", "curl", "download", "upload")),
    ("runs_code", ("shell", "subprocess", "exec", "eval", "arbitrary code", "run a command", "runs a command")),
    ("tests", ("test", "assert", "coverage")),
    ("no_research", ("research", "source")),
    ("off_goal", ("main goal", "not the goal", "off goal", "unrelated")),
    ("outside_scope", ("scope", "outside", "not in the plan", "not listed", "other file", "files")),
)


def reason_word(reason) -> str:
    """G-0687e (R3-12): one word of REASON_WORDS for a judge's reason text. "" or no text is `no_reason`; no match is `other`. Never returns any of the text."""
    text = " ".join(str(reason or "").lower().split())
    if not text:
        return "no_reason"
    for word, keys in _REASON_ROWS:
        if any(k in text for k in keys):
            return word
    return "other"


TIMEOUT_FAULT = "TimeoutExpired"  # G-0481: the error class name of a run that ran past its deadline
LINE_TIMEOUT = "Panel judge %s: its run timed out after %s s%s."  # G-0481: the second %s is `(primer P s, ask A s)` or nothing


REMINDER = ("Your last reply had no usable verdict line. Reply again. End with exactly one line, and nothing after it: "
            "%s %s {\"verdict\": \"accept\" or \"reject\", \"codes\": [...], \"line\": \"one short sentence\"}. "
            "An accept has exactly the one code ok. A reject uses one to five of these codes: %s.")


def reminder(nonce: str) -> str:
    """The fixed second chance appended to a judge prompt: the exact line shape, the nonce of the prompt, the codes. No reply text."""
    return REMINDER % (panel.TAG, nonce, ", ".join(c for c in panel.CODES if c != "ok"))


def why_not(text, nonce, fault=None) -> str | None:
    """The first check of `panel.parse_verdict` that a reply fails, as a word of WORDS, or None when the reply holds a verdict.
    G-0481: a run that timed out (`fault` is the name `TimeoutExpired`) is `timeout`, not an empty reply."""
    if fault == TIMEOUT_FAULT:
        return "timeout"
    if not isinstance(text, str) or not text.strip():
        return "empty_reply"
    if not isinstance(nonce, str) or not panel._NONCE.fullmatch(nonce):
        return "no_tag_line"
    found, lines = panel.tag_lines(text, nonce)  # G-0471: the same reading as the parser (fence, quote, bold marks)
    found = [rest for _i, rest in found]
    if not found:
        return "wrong_nonce" if any(ln.lstrip(panel._MD_LEAD).startswith(panel.TAG + " ") for ln in lines) else "no_tag_line"
    if len(found) != 1:
        return "tag_line_twice"
    if len(found[0].encode("utf-8", "replace")) > panel.MAX_VERDICT_BYTES:
        return "too_long"
    try:
        data = json.loads(found[0])
    except ValueError:
        return "bad_json"
    if not isinstance(data, dict) or not {"verdict", "codes", "line"} <= set(data) <= {"verdict", "codes", "line", "reason"}:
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
EXIT_CLASSES = ("usage_limit", "no_login", "catalog_not_ready", "no_model", "bad_args", "refused", "acp_closed", "acp_session", "acp_prompt", "timed_out", "timeout", "slow_start", "network", "no_output", "other")
NO_RETRY = ("usage_limit", "no_login", "no_model", "bad_args", "refused")  # asking the same judge again cannot help these
_EXIT_WORDS = (
    ("no_login", ("no active subscription", "no_active_subscription")),  # G-0471: Droid's real 402 with no plan (read on the Mac, 2026-12-22): an account fault, not a used up pool; before usage_limit, whose `payment required` also fits it
    ("usage_limit", ("class rate_limited", "usage limit", "limit reached", "rate limit", "quota reached", "individual quota", "resource_exhausted", "too many requests",
                     "increase your limits", "out of credits", "hit your limit", "hit your session limit", "hit your weekly limit", "hit your opus limit", "hit your sonnet limit", "free usage exceeded",  # G-0482: Claude Code `You've hit your limit` (claudeissues.com/issue/47878; code.claude.com/docs/en/errors); OpenCode `Free usage exceeded` (github.com/anomalyco/opencode/issues/32391)
                     "out of free usage", "free_droid_core_unavailable", "payment required",
                     "is used up", "no further model is left", "requires a payment method", "allowance unavailable", "weekly usage limit", "resets in",  # G-0574: Droid, Muse and Cursor of Modal run e2e21
                     "premium request", "monthly limit", "quota exceeded", "exceeded your quota", "no quota",
                     "throttlingexception", "servicequotaexceeded",
                     "rate-limit", "rate_limit", "ratelimit")),  # G-0702b (E36-32): OpenCode on Bedrock prints `provider.rate-limit`; the run line and the agent table read this one word  # G-0548: Amazon Bedrock, an account quota or a throttle (HTTP 429)  # G-0466: Copilot's monthly premium requests used up (its limit pattern already matched, its exit class said other, so no agent was marked out)  # G-0455: Droid's free pool used up (402) is a usage limit  # G-0430: agy printed `Individual quota reached` and `RESOURCE_EXHAUSTED` (e2e four); no bare `quota`
    # G-0707c (owner order 2026-12-26: an error is never told as a sign in): the broad needles (sign in, login, authentication, credential,
    # 403) are gone. `no_login` is a REAL sign in cause only: the needles below, or `failcause.classify` says not_signed_in (exit_class).
    ("no_login", ("class auth_required",
                  "expiredtokenexception", "accessdeniedexception", "unable to locate credentials")),  # G-0548: Amazon Bedrock
    ("catalog_not_ready", ("class catalog_not_ready", "model catalog never became ready")),  # G-0438: before no_model, whose needle `no model` also fits `No models are available`
    ("no_model", ("model not found", "unknown model", "no such model", "model is not available", "no model", "does not exist or you lack access",
                  "providermodelnotfound", "class model_not_found")),
    ("bad_args", ("usage:", "unknown option", "unrecognized", "invalid argument", "unknown argument", "unknown command")),
    ("refused", ("403", "forbidden", "refused", "hook_not_confirmed", "not allowed", "nothing was started", "ask me first", "not usable", "permission denied")),
    ("acp_closed", ("the agent closed the connection", "the connection to the agent was lost")),  # G-0428: the lines of umwayi/acp.py a failed ACP run prints
    ("acp_session", ("gave no usable session id", "answered session/new with an error", "answered session/load with an error")),
    ("acp_prompt", ("answered the prompt with an error",)),
    ("timed_out", ("timed out", "timeout")),
    ("network", ("connection", "econnreset", "enotfound", "dns", "network", "unreachable")),
)


_HTTP_429 = re.compile(r"\b429\b")


def _has(needle, low) -> bool:
    """A needle stands in the text. A bare number (403) must stand alone, so `14031` is no 403."""
    if needle.isdigit():
        return re.search(r"\b%s\b" % needle, low) is not None
    return needle in low


def run_class(text) -> str:
    """G-0471: `exit_class` of the output of a judge run with a bad exit, and `no_output` when the run printed nothing at all (Droid, exit 2,
    no text: e2e ten). Pure, total, never returns any part of the text."""
    return "no_output" if isinstance(text, str) and not text.strip() else exit_class(text)


def exit_class(text) -> str:
    """A word of EXIT_CLASSES for the output of a run that exited with a bad code. Pure, total, never returns any part of the text."""
    if not isinstance(text, str):
        return "other"
    low = text.lower()
    cause = failcause.classify("", 1, text)[0]  # G-0707c: the one classifier of umwayi/failcause.py; the same text has the same cause everywhere
    if cause == failcause.APPROVAL_POLICY:
        return "refused"  # Q-1875: not a usage limit: the judge sits out this vote only and no limit mark is written
    for word, needles in _EXIT_WORDS:
        if any(_has(n, low) for n in needles) or (word == "no_login" and cause == failcause.NOT_SIGNED_IN) \
                or (word == "usage_limit" and (cause == failcause.OUT_OF_USAGE or _HTTP_429.search(low))):
            return word
    return "other"


# G-0472: `umwayi agent run` ends with exit 2 when it REFUSES or stops a run, and says so in one sentence on its own output (umwayi/agents.py).
# A judge wrapper reads that sentence here, as a supervisor reads the exit status of a service (systemd `status=2/INVALIDARGUMENT`, curl's
# exit codes): the status says which class, the sentence only adds fixed words. Pure, total, never returns any part of the text.
REFUSAL_WORDS = ("every_model_used_up", "approval_policy", "gate", "limit", "rules", "kill_switch", "run_lock", "stopped", "not_started", "logbook_busy",
                 "session_corrupt", "interrupted", "session_busy")  # N52: a session that is open elsewhere is no limit; G-0716q (E42-12, E42-56): a damaged session file and an interrupted run are not limits and not rules  # G-0686d (R2-14): logbook_busy is no fault of the helper
_USED_UP = re.compile(r"every model is used up until (\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2}) UTC", re.I)
LOGBOOK_BUSY_NEEDLES = ("holds the logbook lock", "end could not be logged")  # G-0686d (R2-14, e2e 34): a run that ended well but could not write its end record
_REFUSAL_KEYS = (  # the first needle that stands in the sentence names the words
    ("logbook_busy", LOGBOOK_BUSY_NEEDLES),
    ("gate", ("cannot be gated", "not gated")),
    ("interrupted", ("keyboardinterrupt",)),  # G-0716q (E42-56, e2e 42): an owner stop in the middle of a run; before `rules`, whose needle `rule` stood in the judge's own words
    ("session_corrupt", ("session file is corrupted", "corrupted or incompatible")),  # G-0716q (E42-12, e2e 42): u-copilot; the `Budget:` line next to it had said `limit`
    ("session_busy", ("session is already open",)),  # N52 (e2e58 G3): vibe `Error: Session is already open`; the `Budget:` line next to it had said `limit`
    ("limit", ("limit", "budget", "cap ", "unit")),
    ("kill_switch", ("kill switch",)),
    ("run_lock", ("run lock",)),
    ("rules", ("ask me first", "rule")),
    ("stopped", ("was stopped",)),
)


def refusal(text) -> dict | None:
    """What `agent run` said about itself with exit 2: {"klass": "usage_limit" with the "until" epoch (UTC) for `every model is used up until
    TIME`, or "refused"; "words": a word of REFUSAL_WORDS; "until": epoch or None}, else None when no sentence of the refusals stands in the text."""
    if not isinstance(text, str):
        return None
    m = _USED_UP.search(text)
    if m:
        try:
            until = calendar.timegm(tuple(int(x) for x in m.groups()) + (0,))
        except (OverflowError, ValueError):
            until = None
        return {"klass": "usage_limit", "words": "every_model_used_up", "until": until}
    low = text.lower()
    if "nothing was started" not in low and "(exit 2)" not in low:
        return None
    if failcause.APPROVAL_WORDS.search(text):  # Q-1875: the run is set to ask a person; a word like `limit` or `unit` beside it is no usage limit
        return {"klass": "refused", "words": "approval_policy", "until": None}
    for word, needles in _REFUSAL_KEYS:
        if any(n in low for n in needles):
            until = None
            if word == "limit":  # G-0686d (R1-22, e2e 34: `Resets in 135h42m22s` fell back to one hour): the return time the limit text names
                from umwayi import limitwindows
                until = limitwindows.parse_reset(text, time.time())
                cut = limitwindows.cut_hours(text, time.time())
                if cut:
                    return {"klass": "refused", "words": word, "until": until, "cut_h": cut}
            return {"klass": "refused", "words": word, "until": until}
    return {"klass": "refused", "words": "not_started", "until": None}


def rule_refusal(text) -> dict | None:
    """G-0716q (E42-11, E42-31, E42-54, e2e 42): `agent run` ends with exit 3 and `Ask me first ... No rule matches this action` when the owner's rules
    hold no Yes for the start of the agent. For a judge that is a rule gap, not an error of the run: {"klass": "refused", "words": "rules", "until": None},
    else None. Pure, total, never returns any part of the text."""
    low = text.lower() if isinstance(text, str) else ""
    if "ask me first" in low and "no rule matches" in low:
        return {"klass": "refused", "words": "rules", "until": None}
    return None
