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

import hashlib
import json
import os
import re
from pathlib import Path

from umwayi import fsutil, kill, shadowresolve, taskqueue
from umwayi.errors import UmwayiError

FILE = ".umwayi/queue-rechecks.json"
TOLD = ".umwayi/queue-told.json"  # G-0544: row id -> fingerprint of the row text at the time the owner was told
MAX_RECHECKS = 5
LINE_BUILT = "Queue row %s closed: pull request %d merged and named it."
BUILT_REASON = "built_by_pr"
LEFT_OPEN = ".umwayi/queue-left-open.json"  # Q-1260: row id -> the word of NEVER that kept it open although a merged pull request named it; each is said once
LINE_LEFT_OPEN = "Row %s named by merged PR #%d is left open: it holds the owner's word %s"
_CLOSES = re.compile(r"^[ \t>*_\-+]*Closes queue rows:?[ \t*_]*([^\r\n]*)", re.MULTILINE)  # Q-1255: a list dash, bold marks or CRLF do not hide the line
_ROWID = re.compile(r"(?<![A-Za-z0-9-])Q-[A-Z]?[0-9]{4,}(?![A-Za-z0-9])")  # a trailing full stop or bracket does not hide the last id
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
    "owner-file-change": "a change to a file the owner keeps (G-0712b, `umwayi/openq.py`); not soft in shadow mode",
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
LINE_RECOMMENDS = ("Queue decision %s: panel recommends %s after %d %s (judges %s and %s); the answer stays with the owner "
                   "(never-panel: %s).")
LINE_CLOSED = "Queue decision %s: the panel closed it as stale (judges %s and %s, recheck %d)."
STALE = "stale"
LINE_RULE_CLOSED = "Queue decision %s: closed, a rule now allows agent_run of %s"
CLOSE_REASON = "a rule in rules.yaml now says Yes to agent_run of this agent"
_START_TITLE = re.compile(r"Start agent ([A-Za-z0-9][A-Za-z0-9_.-]{0,63}) \((run|chat)\)\?")
LINE_RECHECK = "Queue decision %s: the judges did not agree or did not answer, recheck %d of %d."
LINE_RECHECK_SPLIT = "Queue decision %s: the judges did not agree (one accept, one reject), recheck %d of %d."  # G-0654
LINE_RECHECK_SILENT = "Queue decision %s: a judge gave no verdict, recheck %d of %d."  # G-0654
ENV = "UMWAYI_NEEDS_YOU_PANEL"


def never_word(row):
    """The first word of `NEVER` found in the row's title or recommendation, or None. The check reads text only."""
    text = f"{getattr(row, 'title', '')} {getattr(row, 'recommendation', '')}"
    return next((w for w in NEVER if _WORDS[w].search(text)), None)


def kept_word(row, shadow=False):
    """G-0646: the word of `NEVER` that keeps the row with the owner, or None. In shadow mode a row whose only hits are the soft words
    (`shadowresolve.SOFT_QUEUE_WORDS`: rules about the project, not a named action) is decided by two judges, with a backup."""
    text = f"{getattr(row, 'title', '')} {getattr(row, 'recommendation', '')}"
    hits = [w for w in NEVER if _WORDS[w].search(text)]
    if not hits or (shadow is True and all(shadowresolve.queue_soft(w) for w in hits)):
        return None
    return hits[0]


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


def _fingerprint(row) -> str:
    return hashlib.sha256(f"{row.title}\n{row.recommendation}".encode("utf-8")).hexdigest()[:16]


def _told(root) -> dict:
    try:
        data = json.loads(fsutil.read_regular(Path(root) / TOLD, MAX_FILE + 1).decode("utf-8"))
    except (OSError, UmwayiError, ValueError):
        return {}
    ok = isinstance(data, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in data.items())
    return dict(data) if ok else {}


def _write(path, data) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, (json.dumps(data, sort_keys=True) + "\n").encode("utf-8"), mode=0o600)
        return True
    except (OSError, UmwayiError):
        return False


def candidates(root, limit=MAX_ROWS_PER_TICK) -> list:
    """The open decision rows the panel votes on now, oldest first, at most `limit`: every row, those of `NEVER` too, except one that
    used its rechecks, already got its recommendation, or was told to the owner and has not changed since (G-0544). Reads only. A queue
    that cannot be read gives none."""
    try:
        rows = taskqueue.list_rows(Path(root), status="open", kind="decision")
    except (UmwayiError, OSError):
        return []
    used, told = counts(root), _told(root)
    return [r for r in rows if used.get(r.id, 0) < MAX_RECHECKS and told.get(r.id) != _fingerprint(r)][:max(0, limit)]


def owner_lines(root, limit=50) -> list:
    """Fixed lines for the open decision rows whose rechecks are used (they wait for the owner). G-0544: each row is told ONCE; the
    fingerprint of its title and recommendation is kept, and the row is not told again and not voted on again until that text changes.
    A told row whose text changed gets its rechecks back and is voted on in the next slice."""
    out = []
    try:
        rows = taskqueue.list_rows(Path(root), status="open", kind="decision")
    except (UmwayiError, OSError):
        return out
    used, told = counts(root), _told(root)
    changed = False
    for r in rows[:limit]:
        fp = _fingerprint(r)
        if r.id in told and told[r.id] != fp:  # the row changed: it returns
            del told[r.id]
            used.pop(r.id, None)
            changed = True
            _write(_path(root), used)
        elif used.get(r.id, 0) >= MAX_RECHECKS and told.get(r.id) != fp:
            told[r.id] = fp
            changed = True
            word = never_word(r)  # the recommendation path fills the count itself: say the real cause, not a count that was never voted
            out.append(LINE_OWNER % (r.id, f"never-panel: {word}, {NEVER[word]}; the panel only recommends" if word else f"{MAX_RECHECKS} rechecks used"))
    if changed:
        _write(Path(root) / TOLD, told)
    return out


def named_rows(body) -> list:
    """The row ids of every `Closes queue rows: Q-NNNN, Q-NNNN` line of a pull request body, in order, once each. Pure; ids only."""
    found = []
    for m in _CLOSES.finditer(body if isinstance(body, str) else ""):
        for x in _ROWID.findall(m.group(1)):
            if x not in found:
                found.append(x)
    return found


def _say_left_open(root, rid, number, word, out) -> None:
    """Q-1260: one log line per row id, once only (the id is kept in a small private file, so the next slice stays quiet). A file that cannot be
    written says the line again rather than hiding it."""
    path = Path(root) / LEFT_OPEN
    try:
        data = json.loads(fsutil.read_regular(path, MAX_FILE + 1).decode("utf-8"))
        if not (isinstance(data, dict) and all(isinstance(k, str) and isinstance(v, str) for k, v in data.items())):
            data = {}
    except (OSError, UmwayiError, ValueError):
        data = {}
    if rid in data:
        return
    out(LINE_LEFT_OPEN % (rid, number, word))
    data[rid] = word
    _write(path, data)


def close_built(root, number, body, when, out) -> list:
    """G-0544: close each OPEN row a merged pull request named. Rows that are not open, not found, or that `NEVER` keeps with the owner
    are left. One fixed line per closed row (ids and the number only). Returns the closed ids. Never raises."""
    closed = []
    if not isinstance(number, int) or isinstance(number, bool):
        return closed
    try:
        rows = {r.id: r for r in taskqueue.list_rows(Path(root), status="open")}
        for rid in named_rows(body):
            row = rows.get(rid)
            if row is None or row.kind not in taskqueue.KINDS:
                continue
            word = never_word(row)
            if word is not None:
                _say_left_open(root, rid, number, word, out)
                continue
            taskqueue.close(Path(root), rid, when, reason=BUILT_REASON)
            out(LINE_BUILT % (rid, number))
            closed.append(rid)
    except (UmwayiError, OSError):
        pass
    return closed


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


def settle(root, row, first, second, judges, when, out, allowed=lambda row_id: False, shadow=False, backup=None) -> str:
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
        out((LINE_RECHECK_SILENT if first is None or second is None else LINE_RECHECK_SPLIT) % (row.id, used, MAX_RECHECKS))  # G-0654: the cause
        return "recheck"
    word = kept_word(row, shadow)  # G-0646
    if word is not None:  # the loop ran; the result is a recommendation only
        for _i in range(MAX_RECHECKS):
            if bump(root, row.id) is None or count(root, row.id) >= MAX_RECHECKS:
                break
        out(LINE_RECOMMENDS % (row.id, ANSWER_ACCEPT if what == "accept" else ANSWER_REJECT, n, "recheck" if n == 1 else "rechecks", judges[0], judges[1],
                               f"{word}, {NEVER[word]}"))
        return "recommended"
    if kill.stopped(kill.state(Path(root))) or not allowed(row.id):
        out(LINE_OWNER % (row.id, "no Yes rule for queue_answer, or the kill switch is on"))
        return "owner"
    bid = None
    if shadow is True and never_word(row) is not None:  # G-0646: a soft word row: the queue file is saved first, and nothing is answered without it
        try:
            bid = backup(row) if backup is not None else None
        except Exception:  # noqa: BLE001  fail closed
            bid = None
        if bid is None:
            out(LINE_OWNER % (row.id, "the backup of the queue could not be written"))
            return "owner"
    try:
        if stale(first, second):
            taskqueue.close(Path(root), row.id, when, reason="the panel judged the row stale")
            bump(root, row.id)
            out(LINE_CLOSED % (row.id, judges[0], judges[1], n))
            return "closed"
        taskqueue.answer(Path(root), row.id, answer_text(row, what), when, revisit_if="the owner disagrees with the panel")
    except (UmwayiError, OSError) as e:
        return _write_failed(root, row, e, shadow, out)
    bump(root, row.id)
    out(LINE_ANSWERED % (row.id, ANSWER_ACCEPT if what == "accept" else ANSWER_REJECT, judges[0], judges[1], n))
    if bid is not None:
        out(shadowresolve.LINE_QUEUE_BY % (row.id, bid))
    return "answered"


LINE_ALREADY = "Queue decision %s: nothing to answer, the row is already %s."
LINE_WRITE_FAILED = "Queue decision %s: the answer could not be written (%s); in shadow mode the row is asked again, write try %d of %d."


def _write_failed(root, row, err, shadow, out) -> str:
    """E49-14 (Q-1820): the panel had two matching verdicts, but `taskqueue.answer` or `close` raised. The log said only `the row could not be
    answered`, and the row went to the owner. Now the line carries the real cause. A row that is no longer open (answered or closed by an
    earlier pass, or a queue restored from a snapshot) is settled with no owner step. In shadow mode (no user) a write that failed is a counted
    try, like a split vote, and only the last try goes to the owner, with the cause."""
    try:
        now = next((r for r in taskqueue.list_rows(Path(root)) if r.id == row.id), None)
    except (UmwayiError, OSError):
        now = None
    if now is not None and now.status != "open":
        bump(root, row.id)
        out(LINE_ALREADY % (row.id, now.status))
        return "waits"
    cause = " ".join(str(err).split())[:160] or type(err).__name__
    if shadow is True:
        used = bump(root, row.id)
        if used is not None and used < MAX_RECHECKS:
            out(LINE_WRITE_FAILED % (row.id, cause, used, MAX_RECHECKS))
            return "recheck"
    out(LINE_OWNER % (row.id, f"the row could not be answered: {cause}"))
    return "owner"


def close_allowed_starts(root, when, out) -> list:
    """G-0516 (Q-1230): close the open decision rows `Start agent NAME (MODE)?` that the owner's rules now allow. `umwayi agent run` makes such a
    row when the rules said Ask; the row says that answering it does not start the agent and that a Yes rule for `agent_run` does. A Yes rule
    added later never closed it, so it sat open in every slice and the judges voted on it (its text names `rules.yaml`, a `NEVER` word, so it was
    never answered). Each such row is asked of the rules again, with the same action `agent run` builds (type, agent, platform, mode, transport).
    Only an exact Yes closes it: an Ask, a No, an owner stop, a kill switch that is not off, an unreadable rules file or a logbook that did not
    take the check leave the row as it was. The close is the rules' decision, not a panel vote, so the `NEVER` words do not apply. Rows of any other
    title (guard rows, `Log in agent`, gaps) are never read as this kind. Returns the closed row ids. Never raises."""
    import json

    from umwayi import agents, rules

    root = Path(root)
    closed = []
    try:
        rows = taskqueue.list_rows(root, status="open", kind="decision")
        if kill.state(root) != kill.OFF:
            return closed
        known = {}
        try:
            known = {a.name: a for a in agents.load(root)}
        except (UmwayiError, OSError):
            pass
        for row in rows:
            m = _START_TITLE.fullmatch(row.title)
            if not m:
                continue
            name, mode = m.groups()
            action = {"type": "agent_run", "agent": name, "mode": mode}
            a = known.get(name)
            if a is not None:
                action.update(platform=a.platform, transport=a.transport)
            if rules.check(json.dumps(action), root / "rules.yaml").answer != rules.YES:  # a read first: an Ask or No adds no logbook entry
                continue
            decision, logged = rules.check_and_log(json.dumps(action), root / "rules.yaml", root, when, kill_state=kill.state(root))
            if decision.answer != rules.YES or decision.autonomy is not None or logged is not True:
                continue
            taskqueue.close(root, row.id, when, reason=CLOSE_REASON)
            out(LINE_RULE_CLOSED % (row.id, name))
            closed.append(row.id)
    except (UmwayiError, OSError):
        pass
    return closed
