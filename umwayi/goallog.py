"""Goal orchestration (W9.3): the event log of a task, its total reader, its writer and the bounded line reader.

The log is `T-02.events.jsonl`: one JSON object per line, at most 4096 bytes, keys exactly `n`, `at`, `kind`, `data`,
`crc` (W9.R12). This module is the only code that touches an event log, and the supervisor is its only writer.

One bad line must never stall the log (pitfall 4): `read` is total, skips bad lines and says why; the writer records
each skip once, without the text of the line. The logbook is not one of these logs: a logbook that fails its tamper
check still stops every start (W9.R12.1).

The crc is CRC-32 of the canonical JSON of n, at, kind and data. It finds a torn or garbled line. It is not a defence
against someone who rewrites a line (KNOWN-LIMITS 224).
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import sys
import zlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from umwayi.errors import UmwayiError
from umwayi.goalpacket import CAUSES, CHECK_NUMBER_MAX, CHECK_VERDICTS, CHECK_WHYS, MAX_WHY_CHECKS

MAX_LINE = 4096
MAX_LOG = 8 * 1024 * 1024
SKIP_REASONS = ("utf8", "long", "json", "shape", "kind", "order", "crc", "torn")

_WORD = re.compile(r"^[a-z][a-z0-9 _-]{0,31}$")
_HEX8 = re.compile(r"^[0-9a-f]{8}$")
_HEX16 = re.compile(r"^[0-9a-f]{16}$")
_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_HEX40 = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")  # a commit name of either hash
_AT = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_BIG = 2 ** 31


def _int(v):
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v < _BIG


def _bool(v):
    return isinstance(v, bool)


def _word(v):
    return isinstance(v, str) and bool(_WORD.fullmatch(v))


def _hex(rx):
    return lambda v: isinstance(v, str) and bool(rx.fullmatch(v))


NO_WHY = "none"  # G-0014: the why of a guide_check event when the guide gave none
FIX_TRY_RESULTS = ("failed", "passed")  # G-0036: the result words of a fix_try event, as umwayi/goalfix.py reads them


def _fix_try_cause(v):
    """True for the own cause of a failed fix try: a fixed cause word, never `fix_cap` (the cap is not the try's own
    cause) and never any text."""
    return isinstance(v, str) and v in CAUSES and v != "fix_cap"


def _fix_try_path(v):
    """True for the recorded path of a `fix_scope` try: the out-of-scope path, a relative printable name only."""
    return isinstance(v, str) and 1 <= len(v) <= 256 and v.isprintable() and not v.startswith("/")


def _fix_try_blocked(v):
    """True for the recorded words of a blocked try: the same fixed words as `goalstate.block_words` keeps. The import
    stays here, not at the top: `goalstate` reads this module, so the top would be a cycle."""
    from umwayi import goalstate as gs
    if not isinstance(v, dict):
        return False
    if set(v) not in (gs.BLOCK_KEYS, gs.BLOCK_KEYS | {"command"}, gs.BLOCK_KEYS | {"tool"}):
        return False
    if not (isinstance(v.get("rule"), str) and re.fullmatch(gs.BLOCK_RULE_RX, v["rule"])):
        return False
    if v.get("answer") not in gs.BLOCK_ANSWERS or v.get("type") not in gs.BLOCK_TYPES:
        return False
    if "command" in v and not (v["type"] in gs.BLOCK_SHELL_TYPES and isinstance(v["command"], str)
                               and re.fullmatch(gs.BLOCK_COMMAND_RX, v["command"])):
        return False
    if "tool" in v and not (v["type"] == "tool_other" and isinstance(v["tool"], str)
                            and re.fullmatch(gs.BLOCK_TOOL_RX, v["tool"])):
        return False
    return True


_BUILDER_RX = re.compile(r"^[a-z][a-z0-9-]{0,31}$")  # an agent name, as in agents.py: never anything else


def _fix_try_builder(v):
    """True for the name of the builder that ran a rotated fix try (muse try 5, step 4): an agent name only. A try
    that ran with the goal's own builder holds no such key, as before."""
    return isinstance(v, str) and bool(_BUILDER_RX.fullmatch(v))


def _guide_why(v):
    return v == NO_WHY or v in CHECK_WHYS


def _guide_checks(v):
    return (isinstance(v, list) and len(v) <= MAX_WHY_CHECKS
            and all(_int(n) and 1 <= n <= CHECK_NUMBER_MAX for n in v) and len(set(v)) == len(v))


CI_KIND = "ci"  # G-0077: what the goal loop did about the CI of a published pull request (umwayi/goalci.py)
CI_STEPS = ("rerun", "flake", "fix", "unstarted", "no_names", "rerun_refused")
MAX_CI_NAMES = 10
_CI_NAME = re.compile(r"tests(?:\.[A-Za-z_][A-Za-z0-9_]{0,99}){2,10}")
_CI_LINE = "CI failed: "


def ci_name(v):
    """True for a well formed test id: `tests.` and dotted Python names, at most 200 characters."""
    return isinstance(v, str) and len(v) <= 200 and bool(_CI_NAME.fullmatch(v))


def _ci_names(v):
    return isinstance(v, list) and len(v) <= MAX_CI_NAMES and all(ci_name(n) for n in v)


def ci_line(names):
    """`CI failed: tests.a.B.test_c, ...` for a list of test ids, or None when the list is empty or not all ids."""
    return _CI_LINE + ", ".join(names) if _ci_names(names) and names else None


def _big(v):
    return isinstance(v, int) and not isinstance(v, bool) and 0 < v < 2 ** 53  # a GitHub run id passes 2**31


PANEL_KIND = "panel_reject"  # Q-0316: the panel sent the task's pull request back for a fix; fixed words and numbers only
# The reject words of umwayi/panel.py CODES (all but `ok`). Q-0529: each rejecting judge's own line is kept too, with
# its codes, so the fix try fixes what the judge named.
PANEL_CODES = ("tests_missing", "tests_fail", "scope", "wrong_behaviour", "unsafe", "docs_missing", "unclear", "style",
               "not_the_goal")
_PANEL_LINE = re.compile(r"[\x20-\x7e]{1,200}")


def panel_codes(v):
    """True for the codes of a `panel_reject` event: a list of one or more different words of PANEL_CODES."""
    return (isinstance(v, list) and 1 <= len(v) <= len(PANEL_CODES) and all(isinstance(c, str) and c in PANEL_CODES for c in v)
            and len(set(v)) == len(v))


def panel_lines(v):
    """True for the judges' own lines of a `panel_reject` event: one or two entries, each the codes and the one line of
    a judge who rejected. The line is the judge's own short printable sentence, as `panel.parse_verdict` reads it."""
    return (isinstance(v, list) and 1 <= len(v) <= 2 and all(
        isinstance(e, dict) and set(e) == {"codes", "line"} and panel_codes(e["codes"])
        and isinstance(e["line"], str) and bool(_PANEL_LINE.fullmatch(e["line"])) for e in v))


MAIN_MERGE_KIND = "main_merge"  # G-0081: how the goal loop ended the merge of main into a conflicting pull request
# (Q-0543: also into the branch of a task in review whose publish said the merge conflicts, before any pull request is open)
MAIN_MERGE_RESULTS = ("pushed", "asked", "try")  # `try` (G-0127): written before the one fix try of a conflict
PR_CLOSED_KIND = "pr_closed"  # Q-0646: the loop found the task's pull request CLOSED on GitHub without a merge
NO_CHANGE_FREE_KIND = "no_change_free"  # G-0688a: one fix try that ended with no change and was not counted (`goalrun.NO_CHANGE_FREE` bounds them)
NOT_CLEAN_FREE_KIND = "not_clean_free"  # G-0692a: one fix try refused at `worktree_not_clean` and not counted (`goalrun.NOT_CLEAN_FREE` bounds them in a row)
FREE_RESTART_KIND = "free_restart"  # G-0702a (E36-09): one fix try that ended for any uncounted cause and starts again by itself (`goalrun.FREE_RESTARTS` bounds them in a row)
PROXY_BODY_KIND = "proxy_body"  # G-0713c (E39-25, E39-26): one run that the Bedrock proxy refused for its body: the agent, the bytes sent and the limit; the first one is not counted
BLOCK_FREE_KIND = "block_free"  # G-0705a (E37-07): one fix try that a No rule block ended with no code check run; it is not counted and the next packet carries the allowed form
SOURCE_REFUSED_KIND = "source_refused"  # G-0689b (Q-1374): one refusal of a builder report that cites no stored research id; two make the line a note only
NEARBY_RUN_KIND = "nearby_run"  # G-0714a: one run of the tests nearest a change (`umwayi.nearby`): failed 1 when it failed the try, else 0; the slice end line counts them
SOURCE_NOTE_KIND = "source_note"  # G-0691b (guide ask 4): a builder report with no research id was accepted with a note after the refusals; the pull request and the slice end line name it
STORY_REFUSED_KIND = "story_refused"  # G-0688b: one refusal of the builder's story (no analogy, or under 100 words); two make umwayi use its fixed story
STORY_FALLBACK_KIND = "story_fallback"  # G-0688b: umwayi used its fixed story after the second refusal; the pull request names it
STATUS_BY_UMWAYI_KIND = "status_by_umwayi"  # G-0592: umwayi, not the helper, wrote the task's status part
FIX_PUBLISH_KIND = "fix_publish"  # G-0090: the goal loop ran `goal publish` for this tip of a passed fix try
AMEND_KIND = "amend"  # muse try 6, step 1: one step of an amendment (proposed, evidence, vote, accepted, refused,
# vetoed, applied, repealed, floor_harm, stopped): the amendment id and the step only, never rule text
_AMEND_ID = re.compile(r"^A-[0-9]{4}$")
_AMEND_WORD = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")
AMEND_STEPS = ("proposed", "evidence", "vote", "accepted", "refused", "vetoed", "applied", "repealed", "floor_harm",
               "stopped")


# kind -> ({key: check}, real). A `fingerprint` is real only when it changed; the others by kind (W9.R11.2).
KINDS = {
    "state": ({"from": _word, "to": _word, "reason": _word, "recovered": _bool}, True),
    "started": ({"role": _word, "agent": _word, "cap_uu": _int, "pid": _int}, True),
    "output": ({"lines": _int, "bytes": _int, "skipped": _int}, True),
    "error": ({"sig": _hex(_HEX16)}, True),
    "fingerprint": ({"changed": _bool, "files": _int}, True),
    "approval_requested": ({"kind": _word}, True),
    "approval_answered": ({"kind": _word, "answer": _word}, True),
    # Q-1437: the one renewal of an ask nobody answered in shadow mode (the logbook has the deadline; this is the task's own trace)
    "approval_renewed": ({"kind": _word}, True),
    "check_result": ({"n": _int, "verdict": _word}, True),
    "skipped": ({"line": _int, "offset": _int, "length": _int, "reason": lambda v: v in SKIP_REASONS,
                 "sha256": _hex(_HEX64)}, True),
    "stopped": ({"reason": _word}, True),
    "worktree": ({"action": lambda v: v in ("made", "removed"), "base": _hex(_HEX8)}, True),
    "poll": ({}, False),
    "waiting": ({"left_s": _int}, False),
}
# Kinds added after the table above, in the same (spec, real) form. The reader and the writer accept KINDS and these.
ADDED_KINDS = {
    # G-0014: the guide's check answer in fixed words only: the verdict, the why word and the check numbers, never its reason
    "guide_check": ({"verdict": lambda v: v in CHECK_VERDICTS, "why": _guide_why, "checks": _guide_checks}, True),
    # G-0036: one fix try of a task and how it ended (docs/goal-fix-loop-design.md); goalfix counts the failed ones
    "fix_try": ({"try_n": lambda v: _int(v) and v >= 1, "result": lambda v: v in FIX_TRY_RESULTS}, True),
    # G-0077: one step about one head commit of the pull request; names are test ids only, never other log text
    CI_KIND: ({"step": lambda v: v in CI_STEPS, "pr": _big,
               "head": lambda v: isinstance(v, str) and bool(_HEX40.fullmatch(v)), "run": _big, "attempt": _big,
               "names": _ci_names}, True),
    # G-0081: one result about one head commit of a conflicting pull request, so a later pass does not do it again
    MAIN_MERGE_KIND: ({"result": lambda v: v in MAIN_MERGE_RESULTS,
                       "pr": lambda v: (v == 0 and not isinstance(v, bool)) or _big(v),  # 0: no pull request is open yet (Q-0543)
                       "head": lambda v: isinstance(v, str) and bool(_HEX40.fullmatch(v))}, True),
    # Q-0316, Q-0305: the head the judges read, their reject words, and how many of the two rejected (1 is a split vote)
    PANEL_KIND: ({"pr": _big, "head": lambda v: isinstance(v, str) and bool(_HEX40.fullmatch(v)), "codes": panel_codes,
                  "rejects": lambda v: _int(v) and v in (1, 2)}, True),
    # G-0090: written before the publish, so a later pass or a restarted loop never publishes the same tip again
    FIX_PUBLISH_KIND: ({"pr": _big, "tip": lambda v: isinstance(v, str) and bool(_HEX40.fullmatch(v))}, True),
    # G-0592: the flag of a status part that umwayi wrote at the scope check: the fixed word `umwayi` only
    STATUS_BY_UMWAYI_KIND: ({"by": lambda v: v == "umwayi"}, True),
    NO_CHANGE_FREE_KIND: ({"n": lambda v: _int(v) and v >= 1}, True),
    NOT_CLEAN_FREE_KIND: ({"n": lambda v: _int(v) and v >= 1}, True),
    FREE_RESTART_KIND: ({"n": lambda v: _int(v) and v >= 1, "cause": lambda v: isinstance(v, str) and 0 < len(v) <= 60}, True),
    PROXY_BODY_KIND: ({"agent": lambda v: isinstance(v, str) and bool(re.fullmatch(r"[A-Za-z0-9._-]{1,64}", v)), "bytes": _int, "limit": _int}, True),
    BLOCK_FREE_KIND: ({"try_n": lambda v: _int(v) and v >= 1,
                       "blocked": lambda v: isinstance(v, dict) and 3 <= len(v) <= 4 and all(isinstance(k, str) and isinstance(x, str) and 0 < len(x) <= 80 for k, x in v.items())}, True),
    STORY_REFUSED_KIND: ({"n": lambda v: _int(v) and v >= 1}, True),
    SOURCE_REFUSED_KIND: ({"n": lambda v: _int(v) and v >= 1}, True),
    STORY_FALLBACK_KIND: ({"by": lambda v: v == "umwayi"}, True),
    SOURCE_NOTE_KIND: ({"by": lambda v: v == "umwayi"}, True),
    NEARBY_RUN_KIND: ({"failed": lambda v: v in (0, 1)}, True),
    # Q-0646: the task's pull request was closed on GitHub without a merge: its number only, never other text
    PR_CLOSED_KIND: ({"pr": _big}, True),
    # muse try 6, step 1: one step of an amendment: its id and the fixed step word only, never rule text
    AMEND_KIND: ({"id": _hex(_AMEND_ID), "step": lambda v: v in AMEND_STEPS}, True),
}


_ERROR_LINE = re.compile(r"docs-parts/(?:status-log|known-limits)/G-[A-Z]?\d{4,}-T-\d{2}\.md: [ -~]{1,200}")


def error_line(v):
    """G-0073: True for the checker's error line of an invalid part file: the part's path, then the fixed message of
    `goaldocs.PartError`, one line of printable ASCII. Never the text of the part."""
    return isinstance(v, str) and bool(_ERROR_LINE.fullmatch(v))


_PUBLISH_LINE = "Publish tests failed: "  # G-0087: the tests of the task after publish merged main
# a test id, or the id of a whole test module (`tests.test_x`) when its output named no single test
_TEST_ID = re.compile(r"tests(?:\.[A-Za-z_][A-Za-z0-9_]{0,99}){1,10}")


def publish_names(v):
    """The test ids of a `Publish tests failed: ...` line, or [] for anything else."""
    if not (isinstance(v, str) and v.startswith(_PUBLISH_LINE)):
        return []
    names = v[len(_PUBLISH_LINE):].split(", ")
    return names if publish_line(names) == v else []


def publish_line(names):
    """`Publish tests failed: tests.a.B.test_c, ...` for 1 to MAX_CI_NAMES test ids, else None."""
    if not (isinstance(names, list) and 0 < len(names) <= MAX_CI_NAMES
            and all(isinstance(n, str) and len(n) <= 200 and _TEST_ID.fullmatch(n) for n in names)):
        return None
    return _PUBLISH_LINE + ", ".join(names)


def state_error(v):
    """True for what a state event may keep as `error`: the checker's error line or the publish test line."""
    return error_line(v) or bool(publish_names(v))


CHAT_BY = ("owner", "panel")  # M0030: who gave the merge authority in the chat (a fixed short word)
CHAT_WORDS_MAX = 200


def chat_by(v):
    """True for a fixed word of CHAT_BY."""
    return isinstance(v, str) and v in CHAT_BY


def chat_claim(v):
    """G-0489: the event's claim line, `claimed by owner: "..."` or `claimed by panel: "..."`: a claim of the caller, not a proof."""
    return (isinstance(v, str) and v.isprintable() and len(v) <= CHAT_WORDS_MAX + 40
            and any(v.startswith(f'claimed by {b}: "') and v.endswith('"') for b in CHAT_BY))


def chat_words(v):
    """True for the owner's words of a chat yes: one printable line of 1 to 200 characters, no line break."""
    return isinstance(v, str) and 1 <= len(v) <= CHAT_WORDS_MAX and v.isprintable()


def failure_line(v):
    """True for a line a fix try may show as its Failure: the checker's error line, the publish test line or the CI line
    of test ids."""
    return state_error(v) or (isinstance(v, str) and v.startswith(_CI_LINE)
                              and ci_line(v[len(_CI_LINE):].split(", ")) == v)


def _merge_main(v):
    """True for the tip of origin/main a main merge tried against (muse try 6, step 8): a commit name only."""
    return isinstance(v, str) and bool(_HEX40.fullmatch(v))


# kind -> {key: check} of the keys an event may have and need not: an event written before the key still reads.
# muse try 6, step 18: the verdicts of the combined-tip recheck read as the tester's (and the guide's) verdicts do,
# marked with `"combined": True`, so a reader can tell the combined run from the task's own runs.
_COMBINED_MARK = {"combined": lambda v: v is True}
OPTIONAL_KEYS = {"state": {"error": state_error, "by": chat_by, "words": chat_words, "claimed": chat_claim}, PANEL_KIND: {"lines": panel_lines},
                 "check_result": _COMBINED_MARK, "guide_check": _COMBINED_MARK,
                 # muse try 6, step 8: a main merge names the tip of origin/main it tried against
                 MAIN_MERGE_KIND: {"main": _merge_main},
                 # a failed fix try carries its own cause, and for `fix_scope` the out-of-scope path, for a block the
                 # fixed words of the block (never the text of the call), and for a rotated try the builder's name
                 "fix_try": {"cause": _fix_try_cause, "path": _fix_try_path, "blocked": _fix_try_blocked,
                             "builder": _fix_try_builder},
                 # muse try 6, step 1: an amendment event may name the target or the vote word it is about
                 AMEND_KIND: {"note": lambda v: isinstance(v, str) and bool(_AMEND_WORD.fullmatch(v))}}


def kind_spec(kind):
    """The (spec, real) of a kind of KINDS or ADDED_KINDS, read from the tables at each call, or None for any other value."""
    if not isinstance(kind, str):
        return None
    return KINDS.get(kind) or ADDED_KINDS.get(kind)


FSYNC_KINDS = ("state", "stopped")


class LogWriteFailed(UmwayiError):
    """An event could not be written. The supervisor must stop (W9.R13.2). Never quotes a path or an OS message."""

    cause = ""  # G-0694e: the words of what failed (an error class and an errno name), set by `_failed`


# --------------------------------------------------------------------------------------------- the shape


def _crc(n, at, kind, data):
    text = json.dumps({"n": n, "at": at, "kind": kind, "data": data}, sort_keys=True, separators=(",", ":"))
    return f"{zlib.crc32(text.encode('utf-8')) & 0xFFFFFFFF:08x}"


def _real_time(at):
    if not (isinstance(at, str) and _AT.fullmatch(at)):
        return False
    try:
        datetime.strptime(at, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False
    return True


def _shape_ok(obj):
    if not isinstance(obj, dict) or set(obj) != {"n", "at", "kind", "data", "crc"}:
        return False
    if not (_int(obj["n"]) and obj["n"] >= 1 and _real_time(obj["at"]) and isinstance(obj["kind"], str)
            and isinstance(obj["data"], dict) and isinstance(obj["crc"], str)):
        return False
    return bool(_HEX8.fullmatch(obj["crc"]))


def _data_ok(kind, data):
    spec = kind_spec(kind)[0]
    allowed = {**OPTIONAL_KEYS.get(kind, {}), **spec}
    return set(spec) <= set(data) <= set(allowed) and all(allowed[k](v) for k, v in data.items())


def valid_event(obj):
    """True if `obj` is a whole, well formed event with a correct crc. Total: any value gives True or False."""
    try:
        if not _shape_ok(obj) or kind_spec(obj["kind"]) is None or not _data_ok(obj["kind"], obj["data"]):
            return False
        return obj["crc"] == _crc(obj["n"], obj["at"], obj["kind"], obj["data"])
    except Exception:
        return False


def is_real(event):
    """A real event moves 'the last real event' of the status; a poll, a wait and an unchanged fingerprint do not."""
    if not valid_event(event):
        return False
    if event["kind"] == "fingerprint":
        return bool(event["data"]["changed"])
    return kind_spec(event["kind"])[1]


def make_line(n, at, kind, data):
    """One event as bytes with its newline. A value that would not read back as valid is a ValueError."""
    obj = {"n": n, "at": at, "kind": kind, "data": data, "crc": ""}
    if not (_int(n) and n >= 1 and _real_time(at) and kind_spec(kind) is not None and isinstance(data, dict) and _data_ok(kind, data)):
        raise ValueError("not a valid event")
    obj["crc"] = _crc(n, at, kind, data)
    line = json.dumps(obj, separators=(",", ":"), ensure_ascii=True).encode("ascii") + b"\n"
    if len(line) - 1 > MAX_LINE:
        raise ValueError("event too long")
    return line


# --------------------------------------------------------------------------------------------- the reader


@dataclass(frozen=True)
class Skip:
    line: int  # 1 based line number
    offset: int  # byte offset of the start of the line
    length: int  # bytes, without the newline
    reason: str
    sha256: str  # of the bad line, never its text


@dataclass
class LogRead:
    events: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    torn: bool = False
    torn_offset: int = 0
    last_n: int = 0


def _classify(line, last_n):
    """(event, None) for a good line, or (None, reason word)."""
    if len(line) > MAX_LINE:
        return None, "long"
    try:
        text = line.decode("utf-8")
    except UnicodeDecodeError:
        return None, "utf8"
    try:
        obj = json.loads(text)
    except (ValueError, RecursionError):
        return None, "json"
    if not _shape_ok(obj):
        return None, "shape"
    if kind_spec(obj["kind"]) is None:
        return None, "kind"
    if not _data_ok(obj["kind"], obj["data"]):
        return None, "shape"
    if obj["crc"] != _crc(obj["n"], obj["at"], obj["kind"], obj["data"]):
        return None, "crc"
    if obj["n"] <= last_n:
        return None, "order"
    return obj, None


def read_full(data):
    """Read a whole log. Never raises, never loops without taking a byte, and takes linear time (W9.R12.2)."""
    out = LogRead()
    if not isinstance(data, (bytes, bytearray)):
        return out
    data = bytes(data)
    pos, line_no, size = 0, 0, len(data)
    while pos < size:
        end = data.find(b"\n", pos)
        if end == -1:  # no newline: a torn tail is waiting, not bad (W9.R12.4)
            out.torn, out.torn_offset = True, pos
            break
        line_no += 1
        line = data[pos:end]
        ev, reason = _classify(line, out.last_n)
        if ev is not None:
            out.events.append(ev)
            out.last_n = ev["n"]
        else:
            out.skipped.append(Skip(line_no, pos, len(line), reason, hashlib.sha256(line).hexdigest()))
        pos = end + 1
    return out


def read(data):
    """(events, skipped): the good events in order and one Skip for each bad line."""
    r = read_full(data)
    return r.events, r.skipped


# --------------------------------------------------------------------------------------------- the stream reader


class LineReader:
    """Lines from a child's output with a bound (W9.R12.5): at most 4096 bytes of a line are kept, the rest of an
    over-long line is thrown away to the next newline, and bytes that are not UTF-8 are replaced. `feed` gives
    (text, flagged) pairs; flagged means the line was over-long or not UTF-8 (it adds to a skipped count)."""

    def __init__(self):
        self._buf = bytearray()
        self._over = False

    def buffered(self):
        return len(self._buf)

    def _emit(self):
        raw = bytes(self._buf)
        flagged = self._over
        text = raw.decode("utf-8", "replace")
        if "\ufffd" in text and b"\xef\xbf\xbd" not in raw:
            flagged = True
        self._buf.clear()
        self._over = False
        return text, flagged

    def feed(self, chunk):
        out = []
        data = bytes(chunk) if chunk else b""
        while data:
            nl = data.find(b"\n")
            piece, data = (data, b"") if nl == -1 else (data[:nl], data[nl + 1:])
            room = MAX_LINE - len(self._buf)
            if len(piece) > room:
                self._over = True
                piece = piece[:room]
            self._buf += piece
            if nl != -1:
                out.append(self._emit())
        return out

    def flush(self):
        if not self._buf and not self._over:
            return []
        return [self._emit()]


# --------------------------------------------------------------------------------------------- the writer


def _write(fd, data):
    return os.write(fd, data)


def _fsync(fd):
    os.fsync(fd)


def _stamp(now):
    return datetime.fromtimestamp(int(now), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # W30: a timezone aware datetime


def _failed():
    err = LogWriteFailed("umwayi could not write its record, so it stopped (exit 2)")
    # G-0694e (S3-08): the cause is kept as words, never a path or an OS message: the error class, and for an OSError its errno name
    cur = sys.exc_info()[1]
    if isinstance(cur, OSError):
        err.cause = f"{type(cur).__name__} {errno.errorcode.get(cur.errno, 'unknown')}"
    elif cur is not None:
        err.cause = type(cur).__name__
    else:
        err.cause = "a short write or a log over its size limit"
    return err


class Writer:
    """The one writer of an event log. Every failure raises LogWriteFailed; nothing is truncated or rotated."""

    def __init__(self, path, clock):
        self.path = Path(path)
        self._clock = clock
        self.n = 0
        self._recorded = set()

    def open(self):
        """Read what is there, add the missing newline of a torn tail with one `torn` record, and return self."""
        try:
            data = self._read_all()
        except OSError:
            raise _failed() from None
        res = read_full(data)
        self.n = res.last_n
        self._recorded = {e["data"]["offset"] for e in res.events if e["kind"] == "skipped"}
        if res.torn:
            line = data[res.torn_offset:]
            self._raw_append(b"\n")
            self._record(Skip(0, res.torn_offset, len(line), "torn", hashlib.sha256(line).hexdigest()),
                         line_no=data.count(b"\n") + 1)
        return self

    def _read_all(self):
        from umwayi import fsutil
        if not os.path.lexists(self.path):
            return b""
        return fsutil.read_regular(self.path, MAX_LOG + MAX_LINE + 1)

    def _size(self):
        try:
            return os.lstat(self.path).st_size
        except FileNotFoundError:
            return 0

    def _raw_append(self, data):
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
        try:
            fd = os.open(self.path, flags, 0o600)
        except OSError:
            raise _failed() from None
        try:
            if self._size() + len(data) > MAX_LOG:
                raise _failed()
            try:
                done = _write(fd, data)
            except OSError:
                raise _failed() from None
            if done != len(data):
                raise _failed()
            return fd
        finally:
            os.close(fd)

    def append(self, kind, data):
        """Append one event; `kind` and `data` must be valid (ValueError otherwise, and nothing is written)."""
        n = self.n + 1
        line = make_line(n, _stamp(self._clock()), kind, data)
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
        try:
            fd = os.open(self.path, flags, 0o600)
        except OSError:
            raise _failed() from None
        try:
            if self._size() + len(line) > MAX_LOG:
                raise _failed()
            try:
                done = _write(fd, line)
                if done != len(line):
                    raise _failed()
                if kind in FSYNC_KINDS:
                    _fsync(fd)
            except OSError:
                raise _failed() from None
        finally:
            os.close(fd)
        self.n = n

    def probe(self):
        """A real write in the goal folder, so a read-only folder or a full disk is found now (W9.R13.1)."""
        p = self.path.parent / ".probe"
        flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
        try:
            fd = os.open(p, flags, 0o600)
        except OSError:
            raise _failed() from None
        try:
            try:
                if _write(fd, b"0") != 1:
                    raise _failed()
            except OSError:
                raise _failed() from None
        finally:
            os.close(fd)
            try:
                os.unlink(p)
            except OSError:
                pass

    def _record(self, skip, line_no=None):
        self.append("skipped", {"line": line_no if line_no is not None else skip.line, "offset": skip.offset,
                                "length": skip.length, "reason": skip.reason, "sha256": skip.sha256})
        self._recorded.add(skip.offset)

    def record_skips(self):
        """Append one `skipped` event for each bad line not recorded yet. The same line is never recorded twice."""
        try:
            data = self._read_all()
        except OSError:
            raise _failed() from None
        count = 0
        for s in read_full(data).skipped:
            if s.offset in self._recorded:
                continue
            self._record(s)
            count += 1
        return count
