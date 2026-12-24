"""G-0256: a helper that stopped at its usage limit is a pause, not a failed try.

When the AI helper's account has no usage left, the helper prints a fixed kind of line and exits with a code that is not
0. That says nothing about the work, so the goal supervisor does not end the task: it writes one logbook entry with the
times, waits, and starts the same helper again in the same place. Nothing is counted as a try. This is what a sender does
when a receiver says "slow down" (flow control): wait, then send again, a bounded number of times.

Pure: a clock is passed in, nothing is read or started here. Only the patterns below are looked for, and the helper's
text is never kept.
"""
from __future__ import annotations

import re
import time

from umwayi import logbook

SOURCE = "umwayi goal pause"  # not "umwayi goal": those entries have the strict shapes of goalstate
PAUSE_S = 1800  # the wait when the helper names no reset time
MAX_PAUSE_S = 6 * 3600  # a named reset time further away than this is not believed
MAX_PAUSES = 8  # for one helper start of a task; the next exit at the limit is an ordinary failed run
SLACK_S = 60  # started this long after a named reset time

# What a helper prints at its limit. Fixed words only; a helper that prints one of these and exits 0 is not paused.
_LIMIT = re.compile(r"(?i)(?:usage limit reached|you(?:'|’)?ve hit your (?:usage |session |weekly )?limit"
                    r"|\b(?:5-hour|five-hour|session|weekly) limit reached|you(?:'|’)?re out of (?:extra )?usage"
                    r"|every model is used up|is used up for today|no further model is left|requires a payment method|allowance unavailable)")  # G-0574: umwayi's own Droid refusal and Muse's own words
_RESET = re.compile(r"(?i)usage limit reached\|([0-9]{10})\b")


def seen(text: str) -> int | None:
    """None when the line names no usage limit. Else the reset time it gives (seconds since 1970), or 0 when it gives none."""
    if not isinstance(text, str) or not _LIMIT.search(text):
        return None
    m = _RESET.search(text)
    return int(m.group(1)) if m else 0


def wait_s(reset: int | None, now: int) -> int:
    """How long to wait: until the named reset time plus a little, when it is in the future and not too far; else PAUSE_S."""
    if reset and now < reset <= now + MAX_PAUSE_S:
        return reset - now + SLACK_S
    return PAUSE_S


def paused(code, why, usage) -> bool:
    """True for a helper that ended by itself with a code that is not 0 after it printed a usage limit line."""
    return why is None and code not in (0, None) and usage is not None


def _hm(t: int) -> str:
    return time.strftime("%Y-%m-%d %H:%MZ", time.gmtime(t))


def entry(when: str, now: int, goal: str, task: str | None, role: str, n: int, wait: int) -> logbook.Entry:
    """The one entry of a pause: ids, a role word, a count and two times. Nothing of the helper's output."""
    what = f"goal {goal} task {task}" if task else f"goal {goal} planning"
    return logbook.Entry(
        when, SOURCE,
        f"Usage limit pause {n} of {MAX_PAUSES}: {what}, role {role}; paused at {_hm(now)}, the helper starts again at {_hm(now + wait)}",
        "the helper ended by itself with a code that is not 0 and its output had a usage limit line (fixed patterns; the text is not kept)",
        "No try was counted and the task did not change state. The supervisor waits and starts the same helper again.")
