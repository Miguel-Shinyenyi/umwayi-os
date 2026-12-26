"""G-0446 point 5, G-0456 (the owner, 2026-12-22: "you don't mark it out for the day, free usage limits are restored after a specific time
period for each agent"): a judge whose run ended with the usage limit class is out until a return time.

`.umwayi/judges-at-limit.json` (0600) holds, per agent name, the epoch at which it is tried again (`umwayi/limitwindows.py`: the time the limit
message names, else the helper's own window, else one hour). Until then its seat is silent at once, so the reserve sits in with no ask, and the draw
of the next votes leaves it out. After that time the agent is back in the rotation and its next ask is the probe; a probe that hits the limit again
marks it for one hour. The old form of the file (a day and names) reads as out until the end of that day. Names and times only, never text.
Nothing here starts a program."""
from __future__ import annotations

import re
import time

FILE = ".umwayi/judges-at-limit.json"
LINE = "Panel: judge %s is at its usage limit, back in the rotation at %s, the reserve sits in."
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
MAX_NAMES = 32


def today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def out_today(root, day=None, now=None) -> set:
    """The names at their limit now. Unreadable: none. (G-0447: the reading lives in `umwayi/roleseats.py`, which the builder, tester and guide
    draws also use.) The name is kept for its callers; the answer is as of `now`, not a day."""
    from umwayi import roleseats
    return roleseats.out_today(root, day, now)


def mark(root, name, day=None, until=None, now=None, window=None, share=False, text="") -> bool:
    """Mark `name` out until `until` (epoch). With none: a probe that failed again waits one hour, else `window` seconds (default one hour).
    G-0686d (R1-23): `share=True` (a usage limit) marks every agent of the same platform, provider and model too.
    False when it cannot be written."""
    from umwayi import roleseats
    if share:  # G-0710c: the limit text says whether the quota is of one model or of the whole login
        return roleseats.mark_out_shared(root, name, day, until, now, window, text=text)
    return roleseats.mark_out(root, name, day, until, now, window)


def line(root, name) -> str:
    """The fixed line of a judge that is out, with the time it is back."""
    from umwayi import limitwindows, roleseats
    return LINE % (name, limitwindows.back_text(roleseats.back_at(root, name) or time.time() + limitwindows.DEFAULT_S))
