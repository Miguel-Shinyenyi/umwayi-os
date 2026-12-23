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
LINE_COUNTED = "Automatic answer counted: {kind} {ref}"  # G-0508: one line per count, so the day's count can be audited from the log alone
LINE_UNREADABLE = "Automatic answers today: ? of {n} (the counter could not be read, so the stop holds)"
LINE_HELD = ("Needs you: the hard stop of {n} automatic starts a day is reached ({t} today), so this item waits for the owner; "
             "the count starts again at 00:00 UTC (the next UTC day).")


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


def allowed(root, out, day=None, environ=None) -> bool:
    """True while fewer than the ceiling of starts were made today. Prints the held line otherwise. Reads only."""
    count, top = read_count(root, day or today()), ceiling(environ)
    if count is None or count >= top:
        out(LINE_HELD.format(n=top, t="?" if count is None else count))
        return False
    return True


def count_one(root, day=None, kind="other", ref=None, out=None) -> bool:
    """One count of a kind. G-0508: with `out` the count also prints `Automatic answer counted: KIND goal G-0001 task T-01` (`ref` is
    what was counted: `goal ID`, `goal ID task ID` or `row ID`; a count with none prints `unnamed`), so every count of the day
    is in the log. The line prints only when the file was written."""
    done = raise_count(root, day or today(), kind)
    if done and out is not None:
        out(LINE_COUNTED.format(kind=kind if kind in KINDS else "other", ref=ref or "unnamed"))
    return done


def today_line(root, day=None, environ=None) -> str:
    count, top = read_count(root, day or today()), ceiling(environ)
    if count is None:
        return LINE_UNREADABLE.format(n=top)
    if not count:
        return LINE_TODAY.format(t=count, n=top)
    return LINE_KINDS.format(t=count, n=top, **read_kinds(root, day or today()))
