"""G-0459 (guide point 4): a HARD stop of automatic starts. The panel answers the needs you list, replans a refused plan and rechecks a
split vote with no person there. At most HARD_PER_DAY of these steps run in one UTC day, counted from a small file of the root's
`.umwayi/` folder (`auto-count-YYYY-MM-DD`, one whole number). The pause of `limits_paused` does not lift it and no word raises it,
except the test mode of a manual run (G-0534: `UMWAYI_TEST_MODE=1`, deploy/testmode.py), which reports a ceiling of a million and still counts.
At the stop the item waits for the owner; the count starts again at 00:00 UTC. A file that cannot be read counts as the stop.
G-0492: the file keeps the kind of each count on a second line (`answer=2 replan=1`), so the first line of a slice can say what the
day's count was made of. The first line stays the whole number and is the only one the stop reads. A count with no kind (an old
record, or a caller that gives none) reads as `other`."""
from __future__ import annotations

import datetime
from pathlib import Path

from deploy import testmode

HARD_PER_DAY = 12
MARKER_DIR = ".umwayi"
COUNT_PREFIX = "auto-count-"
LINE_TODAY = "Automatic answers today: {t} of {n}"
LINE_KINDS = "Automatic answers today: {t} of {n} (answers {answer}, rechecks {recheck}, replans {replan}, queue {queue}, other {other})"
KINDS = ("answer", "recheck", "replan", "queue", "other")  # a plan approval is not counted at all (G-0492)
LINE_COUNTED = "Automatic answer counted: {kind} {ref} (a rule answer, not a panel vote)"  # G-0508: one line per count, so the day's count can be audited from the log alone
LINE_UNREADABLE = "Automatic answers today: ? of {n} (the counter could not be read, so the stop holds)"
LINE_HELD = ("Needs you: the hard stop of {n} automatic starts a day is reached ({t} today), so this item waits for the owner; "
             "the count starts again at 00:00 UTC (the next UTC day).")
LINE_HELD_WHO = " Stopped step: {reason}. Waiting: {ids}."  # G-0537: ids only, never a title or any helper text
REASON_WORDS = ("answers", "rechecks", "plans", "queue", "reached")
_SAID = set()  # G-0537: (root, reason) pairs already said in this slice


def reset_said() -> None:
    """G-0537: a new slice says the held line again once per reason. The driver calls it where it prints the day's count."""
    _SAID.clear()


def say_held(root, out, reason, ids=(), count=None, environ=None) -> bool:
    """G-0537: the held line, ONCE per slice per `reason` (`answers`, `rechecks`, `plans`, `queue`, or `reached` for the count that
    made the stop), with the ids of the items that wait (ids only, at most 12). Every place the count stops the panel calls it, so the
    log shows each stop even where the step prints into a quiet list. True when the line was printed now. The ceiling is `ceiling()`
    (HARD_PER_DAY, or the lifted one in test mode, G-0534)."""
    key = (str(root), reason)
    if key in _SAID:
        return False
    _SAID.add(key)
    shown = [str(i) for i in ids if str(i).replace("-", "").replace("_", "").replace(" ", "").isalnum()][:12]
    out(LINE_HELD.format(n=ceiling(environ), t="?" if count is None else count)
        + LINE_HELD_WHO.format(reason=reason, ids=", ".join(shown) or "none named"))
    return True


def today(now=None) -> str:
    """The UTC day as YYYY-MM-DD. `now` is for tests."""
    return (now or datetime.datetime.now(datetime.timezone.utc)).date().isoformat()


def _path(root, day) -> Path:
    return Path(root) / MARKER_DIR / f"{COUNT_PREFIX}{day}"


def read_count(root, day):
    """Automatic starts of that day: 0 when there is no file, None when the file cannot be read or is not a whole number."""
    path = _path(root, day)
    if not path.exists():
        return 0
    try:
        text = (path.read_text(encoding="ascii").splitlines() or [""])[0].strip()  # G-0492: the first line is the count
        return int(text) if text.isdigit() else None
    except (OSError, UnicodeError, ValueError):
        return None


def read_kinds(root, day) -> dict:
    """The kinds of that day's count, as {kind: n} for every word of KINDS. What the second line does not name is `other`, so the
    numbers always add up to the whole number. A file that cannot be read gives all zero."""
    kinds = dict.fromkeys(KINDS, 0)
    total = read_count(root, day)
    if not total:
        return kinds
    try:
        lines = _path(root, day).read_text(encoding="ascii").splitlines()
    except (OSError, UnicodeError):
        return kinds
    for pair in (lines[1].split() if len(lines) > 1 else []):
        name, _, number = pair.partition("=")
        if name in KINDS and number.isdigit():
            kinds[name] += int(number)
    kinds["other"] += max(0, total - sum(kinds.values()))
    return kinds


def raise_count(root, day, kind="other") -> bool:
    """One more automatic start of a kind. Written whole and renamed. False when it could not be read or written."""
    count = read_count(root, day)
    if count is None:
        return False
    kind = kind if kind in KINDS else "other"
    kinds = read_kinds(root, day)
    kinds[kind] += 1
    path = _path(root, day)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(f"{count + 1}\n" + " ".join(f"{k}={v}" for k, v in kinds.items() if v) + "\n", encoding="ascii")
        tmp.replace(path)
        return True
    except OSError:
        return False


def ceiling(environ=None) -> int:
    """HARD_PER_DAY, or the lifted ceiling in test mode (G-0534)."""
    return testmode.ceiling(HARD_PER_DAY, environ)


def allowed(root, out, day=None, environ=None, reason=None, ids=(), held_out=None) -> bool:
    """True while fewer than the ceiling of starts were made today. Prints the held line otherwise. Reads only. G-0537: with a `reason`
    word the line is `say_held` (once per slice per reason, with the ids), printed to `held_out` when the caller's `out` is a quiet
    list; with none it is the old line, printed each time."""
    count, top = read_count(root, day or today()), ceiling(environ)
    if count is None or count >= top:
        if reason is None:
            out(LINE_HELD.format(n=top, t="?" if count is None else count))
        else:
            say_held(root, held_out or out, reason, ids, count, environ)
        return False
    return True


RULE_OF = {"answer": "panel_answer", "recheck": "panel_recheck", "replan": "panel_replan", "queue": "panel_queue", "other": "panel_other"}  # G-0689b (R1-24): the rule id a rule answer names when it needs no research
CITE_MAX = 3
LINE_CITE = " Research: {ids}."
LINE_NO_NEED = " Rule: no research needed (rule {rule})."
LINE_NO_FIT = " Research: no stored research fits this row, so this count is not research backed (rule {rule})."  # G-0716q (E42-53): a queue count says so when no stored id fits the row


def cite(root, ref, kind, day=None) -> str:
    """G-0689b (R1-24): the words a rule answer adds so that it cites stored research. A ref that names a goal gets the ids (best first, at
    most CITE_MAX) of the stored research that matches the goal's topic (`research.matching`, items older than 30 days left out); with
    none, or for a ref that names no goal, the line says plainly `Rule: no research needed (rule ID)`. Never raises."""
    rule = RULE_OF.get(kind, RULE_OF["other"])
    try:
        import re
        row = re.search(r"\brow (Q-[A-Za-z0-9]+)", ref or "") if kind == "queue" else None
        if row:  # G-0716q (E42-53, e2e 42: `Rule: no research needed (rule panel_queue)` after judges re-asked for Sources): cite only a stored id that fits the row's own text
            from umwayi import research, taskqueue
            found = [r for r in taskqueue.list_rows(Path(root)) if r.id == row.group(1)]
            if found:
                text = " ".join(f"{found[0].title} {found[0].recommendation}".split())[:300]
                ids = [i["id"] for i in research.matching(root, text, day or today())[-CITE_MAX:]][::-1]
                return LINE_CITE.format(ids=", ".join(ids)) if ids else LINE_NO_FIT.format(rule=rule)
        m = re.search(r"\bG-M?\d+\b", ref or "")
        if m:
            from umwayi import goalstate as gs, research
            text = " ".join(str(gs.read_goal(Path(root), m.group(0)).get("text", "")).split())[:300]
            ids = [i["id"] for i in research.matching(root, text, day or today())[-CITE_MAX:]][::-1]
            if ids:
                return LINE_CITE.format(ids=", ".join(ids))
    except Exception:  # noqa: BLE001  a citation never stops a count
        pass
    return LINE_NO_NEED.format(rule=rule)


def count_one(root, day=None, kind="other", ref=None, out=None) -> bool:
    """One count of a kind. G-0508: with `out` the count also prints `Automatic answer counted: KIND goal G-0001 task T-01` (`ref` is
    what was counted: `goal ID`, `goal ID task ID` or `row ID`; a count with none prints `unnamed`), so every count of the day
    is in the log. The line prints only when the file was written."""
    done = raise_count(root, day or today(), kind)
    if done and out is not None:
        out(LINE_COUNTED.format(kind=kind if kind in KINDS else "other", ref=ref or "unnamed") + cite(root, ref, kind, day))  # G-0689b (R1-24)
        if read_count(root, day or today()) == ceiling():  # G-0537: the count that makes the stop says so, once
            say_held(root, out, "reached", [x for x in (ref or "").split() if x[:2] in ("G-", "T-", "Q-")], ceiling())
    return done


def today_line(root, day=None, environ=None) -> str:
    count, top = read_count(root, day or today()), ceiling(environ)
    if count is None:
        return LINE_UNREADABLE.format(n=top)
    if not count:
        return LINE_TODAY.format(t=count, n=top)
    return LINE_KINDS.format(t=count, n=top, **read_kinds(root, day or today()))
