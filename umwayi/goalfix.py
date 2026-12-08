"""The self-build fix loop, part 1: the failure reader (docs/goal-fix-loop-design.md).

A goal task that failed or needs the owner becomes a fix packet: the task's own packet with one change, its goal
sentence is the fixed fix sentence, and a fix part of fixed words and numbers. Nothing here starts a helper, writes a
file or touches git. `fix_packet` is pure. `read_fix` only reads the task file and the task's event log.

The fix part holds the try number, the state and the reason word of the task, its branch and tip, and the numbers of
the checks the tester called fail or unclear in its last run. Never log text, a diff, evidence or helper output.
"""

from __future__ import annotations

import os
import re

from umwayi import fsutil, goallog, goalpacket as gp, goalstate as gs

MAX_TRIES = 3
FIX_STATES = ("failed", "needs owner")
FIX_VERDICTS = ("fail", "unclear")
_BRANCH = re.compile(r"^umwayi/g-\d{4,}-t-\d{2}$")
_TIP = re.compile(r"^[0-9a-f]{8,64}$")


def fix_sentence(goal, task):
    """`Fix the failing checks of task T-01 of goal G-0012.`: the one goal sentence of every fix packet."""
    if not (isinstance(goal, str) and re.fullmatch(r"G-\d{4,}", goal) and isinstance(task, str)
            and re.fullmatch(r"T-\d{2}", task)):
        raise ValueError("bad goal or task id")
    return f"Fix the failing checks of task {task} of goal {goal}."


def _whole(v):
    return isinstance(v, int) and not isinstance(v, bool)


def bad_checks(events, count):
    """The numbers of the checks the tester called fail or unclear in its last run, sorted, each once. Only events of
    the fixed shapes count; a number outside 1..count is left out. Never the evidence."""
    last = []
    for e in events or ():
        if not isinstance(e, dict) or not isinstance(e.get("data"), dict):
            continue
        kind, data = e.get("kind"), e["data"]
        if kind == "started" and data.get("role") == "tester":
            last = []
        elif kind == "check_result":
            n = data.get("n")
            if _whole(n) and 1 <= n <= count and data.get("verdict") in FIX_VERDICTS and n not in last:
                last.append(n)
    return sorted(last)


def fix_packet(goal, record, events=(), try_n=1):
    """The fix packet of a failed or needs-owner task: {"packet": ..., "fix": ...}. Pure.

    `record` is a task file as `goalstate.read_task` gives it, `events` the task's events as `goallog.read` gives them.
    `packet` has the ten fields of the task packet; only `goal` differs, and it is the fix sentence. A task in another
    state, a bad record or a try outside 1..MAX_TRIES is a ValueError."""
    if not _whole(try_n) or not 1 <= try_n <= MAX_TRIES:
        raise ValueError("try")
    if not isinstance(record, dict):
        raise ValueError("record")
    state, reason = record.get("state"), record.get("reason")
    if state not in FIX_STATES:
        raise ValueError("state")
    if reason not in gp.REASONS[state]:
        raise ValueError("reason")
    original = gp.packet_from_dict(record.get("packet"))
    if record.get("id") != original.id:
        raise ValueError("record")
    d = original.to_dict()
    d["goal"] = fix_sentence(goal, original.id)
    packet = gp.packet_from_dict(d).to_dict()
    branch, tip = record.get("branch"), record.get("tip")
    fix = {"try_n": try_n, "state": state, "reason": reason,
           "branch": branch if isinstance(branch, str) and _BRANCH.fullmatch(branch) else "",
           "tip": tip if isinstance(tip, str) and _TIP.fullmatch(tip) else "",
           "checks": bad_checks(events, len(original.checks))}
    return {"packet": packet, "fix": fix}


def read_fix(root, goal, task, try_n=1):
    """The fix packet of one task, read from its task file and event log. Read only: it writes nothing, makes no
    folder and starts nothing. A task that cannot be read is a GoalError; one that is not failed or needs owner, or a
    bad try, is a ValueError."""
    record = gs.read_task(root, goal, task)
    path = gs.events_path(root, goal, task)
    data = b""
    if os.path.islink(path):
        raise gs.GoalError("the event log is a link, so nothing was read")
    if os.path.lexists(path):
        try:
            data = fsutil.read_regular(path, goallog.MAX_LOG + goallog.MAX_LINE + 1)
        except OSError:
            raise gs.GoalError("the event log cannot be read (not a regular file or too big)") from None
    events, _skipped = goallog.read(data)
    return fix_packet(goal, record, events, try_n)
