"""G-0459 (guide point 4): a HARD stop of automatic starts. The panel answers the needs you list, replans a refused plan and rechecks a
split vote with no person there. At most HARD_PER_DAY of these steps run in one UTC day, counted from a small file of the root's
`.umwayi/` folder (`auto-count-YYYY-MM-DD`, one whole number). The pause of `limits_paused` does not lift it and no word raises it.
At the stop the item waits for the owner; the count starts again at 00:00 UTC. A file that cannot be read counts as the stop."""
from __future__ import annotations

import datetime
from pathlib import Path

HARD_PER_DAY = 12
MARKER_DIR = ".umwayi"
COUNT_PREFIX = "auto-count-"
LINE_TODAY = "Automatic answers today: {t} of {n}"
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
        text = path.read_text(encoding="ascii").strip()
        return int(text) if text.isdigit() else None
    except (OSError, UnicodeError, ValueError):
        return None


def raise_count(root, day) -> bool:
    """One more automatic start. Written whole and renamed. False when it could not be read or written."""
    count = read_count(root, day)
    if count is None:
        return False
    path = _path(root, day)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(f"{count + 1}\n", encoding="ascii")
        tmp.replace(path)
        return True
    except OSError:
        return False


def allowed(root, out, day=None) -> bool:
    """True while fewer than HARD_PER_DAY starts were made today. Prints the held line otherwise. Reads only."""
    count = read_count(root, day or today())
    if count is None or count >= HARD_PER_DAY:
        out(LINE_HELD.format(n=HARD_PER_DAY, t="?" if count is None else count))
        return False
    return True


def count_one(root, day=None) -> bool:
    return raise_count(root, day or today())


def today_line(root, day=None) -> str:
    count = read_count(root, day or today())
    if count is None:
        return LINE_UNREADABLE.format(n=HARD_PER_DAY)
    return LINE_TODAY.format(t=count, n=HARD_PER_DAY)
