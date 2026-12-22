"""G-0441 (owner, 2026-12-22): the panel answers the open DECISION rows of the queue, with the context of the project.

The owner: "the agents should use context from docs and main goal and the code map to make decisions". A decision row waits in
`queue.md` for the owner's yes or no. This module is the pure part of the step that lets the panel answer it: which rows it may
touch (`NEVER` is the visible table of words that keep a row with the owner), the count of rechecks per row (`.umwayi/queue-rechecks.json`,
0600, atomic), what two verdicts mean, and the one `queue answer` call. It starts no program and imports nothing of `deploy/`: the
vote itself is asked by `deploy/panelstep.py` (`queue_decisions`), which gives the main goal, the project context and the code map as
data in the prompt and takes two judges (a silent judge never counts, a reply with text and no verdict line is a reject `unclear`).

Two matching accepts answer the row `accept the recommendation`; two matching rejects answer it `reject`. A split, or a vote that failed,
is one recheck; after MAX_RECHECKS the row stays with the owner. Owner, 2026-12-22: "I want them all to go through the replan": a row whose words are in `NEVER` goes through the same loop, but its
result is only a PANEL RECOMMENDATION in a log line; the row is never answered and no guard or rule changes. When both judges
reject and both name `stale` (an old goal that is no longer open), a row not on `NEVER` is closed with `taskqueue.close`. The
answer is the library function `taskqueue.answer`, the same one `queue answer` calls, and only when the owner's rules say Yes to the
action `queue_answer` (the caller passes that check). The switch word `0` in `UMWAYI_NEEDS_YOU_PANEL` turns this off."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from umwayi import fsutil, kill, taskqueue
from umwayi.errors import UmwayiError

FILE = ".umwayi/queue-rechecks.json"
MAX_RECHECKS = 5
MAX_ROWS_PER_TICK = 3  # with no clock given
MIN_ROWS_PER_SLICE, MAX_ROWS_PER_SLICE = 3, 12  # G-0455: with a clock the step takes rows until its share of the slice is used, at least 3 and at most 12
MAX_FILE = 16 * 1024
# The words (whole words, a trailing s allowed, case ignored) of a row's title or recommendation that keep it with the owner at
# once. Row: word -> why. Never delegated: security, secrets, money, public posting, destroying, the rules and the guards.
NEVER = {
    "security": "a security control", "secret": "a secret", "key": "a key", "token": "a token", "password": "a password",
    "payment": "money", "money": "money", "spend": "money", "billing": "money",
    "delete": "a destructive act", "destroy": "a destructive act",
    "public": "a public act", "post": "public posting", "publish": "public posting",
    "rules.yaml": "the owner's rules", "guard": "a guard file", "never-panel": "marked for the owner",
}
# G-0463: a word also matches its other forms. `delete` is `delete`, `deletes`, `deleted`, `deleting`, `deletion`; `destroy`, `publish` and `post`
# the same way. Whole words only: `postgres`, `postpone`, `poster` and `republishing` are not hits (the first letter before and the rest after must not
# be a letter, a digit or one of `_ . -`). `payment` also takes `pay`, `pays`, `paid`, `paying`; `spend` also `spent`, `spending` (G-0469). Every other word of the table takes an optional `s`.
_FORMS = {"delete": r"delet(?:e|es|ed|ing|ion|ions)", "destroy": r"destroy(?:s|ed|ing)?", "publish": r"publish(?:es|ed|ing)?", "post": r"post(?:s|ed|ing)?",
          "payment": r"(?:pay(?:s|ed|ing|ment|ments)?|paid)", "spend": r"(?:spend(?:s|ing)?|spent)"}
_WORDS = {w: re.compile(r"(?<![A-Za-z0-9_.-])" + _FORMS.get(w, re.escape(w) + "s?") + r"(?![A-Za-z0-9_-])", re.IGNORECASE) for w in NEVER}
ANSWER_ACCEPT = "accept the recommendation"
ANSWER_REJECT = "reject"
LINE_ANSWERED = "Queue decision %s: the panel answered %s (judges %s and %s, recheck %d)."
LINE_OWNER = "Queue decision %s: goes to the owner (%s)."
LINE_RECOMMENDS = ("Queue decision %s: panel recommends %s after %d rechecks (judges %s and %s); the answer stays with the owner "
                   "(never-panel: %s).")
LINE_CLOSED = "Queue decision %s: the panel closed it as stale (judges %s and %s, recheck %d)."
STALE = "stale"
LINE_RECHECK = "Queue decision %s: the judges did not agree or did not answer, recheck %d of %d."
ENV = "UMWAYI_NEEDS_YOU_PANEL"


def never_word(row):
    """The first word of `NEVER` found in the row's title or recommendation, or None. The check reads text only."""
    text = f"{getattr(row, 'title', '')} {getattr(row, 'recommendation', '')}"
    return next((w for w in NEVER if _WORDS[w].search(text)), None)


def _path(root) -> Path:
    return Path(root) / FILE


def counts(root) -> dict:
    """Row id -> rechecks used. Unreadable or wrongly shaped: an empty table."""
    try:
        data = json.loads(fsutil.read_regular(_path(root), MAX_FILE + 1).decode("utf-8"))
    except (OSError, UmwayiError, ValueError):
        return {}
    ok = isinstance(data, dict) and all(isinstance(k, str) and re.fullmatch(r"Q-[A-Z]?\d{4,}", k) and isinstance(v, int)
                                        and not isinstance(v, bool) and 0 <= v <= MAX_RECHECKS for k, v in data.items())
    return dict(data) if ok else {}


def count(root, row_id) -> int:
    return counts(root).get(row_id, 0)


def bump(root, row_id) -> int | None:
    """One more recheck for the row. The new count, or None when the file cannot be written."""
    try:
        data = counts(root)
        data[row_id] = min(MAX_RECHECKS, data.get(row_id, 0) + 1)
        _path(root).parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(_path(root), (json.dumps(data, sort_keys=True) + "\n").encode("utf-8"), mode=0o600)
        return data[row_id]
    except (OSError, UmwayiError):
        return None


def enabled(environ=None) -> bool:
    return str((os.environ if environ is None else environ).get(ENV, "")).strip() != "0"


def candidates(root, limit=MAX_ROWS_PER_TICK) -> list:
    """The open decision rows the panel votes on now, oldest first, at most `limit`: every row, those of `NEVER` too, except one that
    used its rechecks or already got its recommendation. Reads only. A queue that cannot be read gives none."""
    try:
        rows = taskqueue.list_rows(Path(root), status="open", kind="decision")
    except (UmwayiError, OSError):
        return []
    used = counts(root)
    return [r for r in rows if used.get(r.id, 0) < MAX_RECHECKS][:max(0, limit)]


def owner_lines(root, limit=50) -> list:
    """Fixed lines for the open decision rows whose rechecks are used (they wait for the owner)."""
    out = []
    try:
        rows = taskqueue.list_rows(Path(root), status="open", kind="decision")
    except (UmwayiError, OSError):
        return out
    used = counts(root)
    for r in rows[:limit]:
        if used.get(r.id, 0) >= MAX_RECHECKS:
            out.append(LINE_OWNER % (r.id, f"{MAX_RECHECKS} rechecks used"))
    return out


def meaning(first, second):
    """`accept`, `reject` or None from two verdicts (objects with `.verdict`; None is a judge that did not answer)."""
    a, b = getattr(first, "verdict", None), getattr(second, "verdict", None)
    if a == b and a in ("accept", "reject"):
        return a
    return None


def answer_text(row, what) -> str:
    if what == "accept":
        return ("The panel accepted the recommendation: " + " ".join(str(row.recommendation).split()))[:taskqueue.MAX_ANSWER]
    return "The panel rejected the recommendation. The row is not acted on."


def stale(first, second) -> bool:
    """True when both judges rejected and both sentences name `stale`."""
    return meaning(first, second) == "reject" and all(STALE in str(getattr(v, "line", "")).lower() for v in (first, second))


def settle(root, row, first, second, judges, when, out, allowed=lambda row_id: False) -> str:
    """Act on one vote: `answered` or `closed` (through `taskqueue.answer` or `taskqueue.close`), `recommended` (a row of `NEVER`: only a
    log line, the row stays open and is not voted on again), `recheck` (a split or a failed vote: counted) or `owner` (fixed line says why).
    `allowed(row_id)` is the owner's Yes to `queue_answer`."""
    n = count(root, row.id) + 1
    what = meaning(first, second)
    if what is None:
        used = bump(root, row.id)
        if used is None or used >= MAX_RECHECKS:
            out(LINE_OWNER % (row.id, f"the judges did not agree in {MAX_RECHECKS} rechecks"))
            return "owner"
        out(LINE_RECHECK % (row.id, used, MAX_RECHECKS))
        return "recheck"
    word = never_word(row)
    if word is not None:  # the loop ran; the result is a recommendation only
        for _i in range(MAX_RECHECKS):
            if bump(root, row.id) is None or count(root, row.id) >= MAX_RECHECKS:
                break
        out(LINE_RECOMMENDS % (row.id, ANSWER_ACCEPT if what == "accept" else ANSWER_REJECT, n, judges[0], judges[1],
                               f"{word}, {NEVER[word]}"))
        return "recommended"
    if kill.stopped(kill.state(Path(root))) or not allowed(row.id):
        out(LINE_OWNER % (row.id, "no Yes rule for queue_answer, or the kill switch is on"))
        return "owner"
    try:
        if stale(first, second):
            taskqueue.close(Path(root), row.id, when, reason="the panel judged the row stale")
            bump(root, row.id)
            out(LINE_CLOSED % (row.id, judges[0], judges[1], n))
            return "closed"
        taskqueue.answer(Path(root), row.id, answer_text(row, what), when, revisit_if="the owner disagrees with the panel")
    except (UmwayiError, OSError):
        out(LINE_OWNER % (row.id, "the row could not be answered"))
        return "owner"
    bump(root, row.id)
    out(LINE_ANSWERED % (row.id, ANSWER_ACCEPT if what == "accept" else ANSWER_REJECT, judges[0], judges[1], n))
    return "answered"
