"""G-0304 part 3: the driver side of the helper seats. It binds `umwayi/seats.py` to a real helper run.

`umwayi/seats.py` is pure: it is given a runner and the data rule. This module gives it both. The runner starts one
helper through `shadow.agent_run_code` (the same command the judges use) and returns the exit code and the text
of both streams. The data rule is `accountwire.reads_user_text`, which refuses a free or training
route for a user's text.

G-0318: the one caller is `shadow._agent_run` in `deploy/shadow.py` (the owner said yes on 2026-12-18). Every helper run
of the deploy side goes through it: the main goal questions, the amendment vote, the panel reply and the panel step. No
owner file (`deploy/driver.py`, `deploy/panelstep.py`, `umwayi/panel.py`) names this module. Tests pin both.
"""
from __future__ import annotations

import time

from deploy import accountwire, shadow
from umwayi import seats

RUN_TIMEOUT_S = 1800
LINE_OUTCOME_LOST = "seats: how the run in seat %d ended could not be recorded, so the switch did not hear of it"


def may_see_for(root):
    """The data rule as a function of a helper name, for this root."""
    return lambda helper: accountwire.reads_user_text(root, helper)


def runner(root, prompt, timeout_s: int = RUN_TIMEOUT_S):
    """A `run(helper) -> (exit_code, text)` that starts the helper once with `prompt` on its standard input, through
    `shadow.agent_run_code` (the one file here that starts the helper)."""
    return lambda helper: shadow.agent_run_code(str(root), helper, prompt, timeout_s)


LINE_RAN_AS_NAMED = "Seat %d: the routes file cannot be read, so %s ran as named and no switch was recorded."


def pick(root, agent, user_text: bool = False, now=None) -> dict:
    """Which helper runs for the named `agent`, for `shadow._agent_run`: {"helper", "seat", "lines"}.

    Claude Code (seat 0) and a name that is no seat helper run as named with no seat (nothing is read or reported). A
    seat helper runs as whatever now holds its seat. A routes file that cannot be read runs the named helper as it
    was, with one fixed line, and records nothing; a task with a user's text then starts nothing (fail closed). A seat
    with no free helper, or a user text task no free route may see, gives `helper: None`."""
    stamp = int(time.time()) if now is None else now
    seat = seats.seat_for(root, agent)
    if seat is None or seat == 0:
        return {"helper": agent, "seat": None, "lines": []}
    if not seats.state_ok(root):
        if user_text:
            return {"helper": None, "seat": None, "lines": [seats.LINE_BAD_STATE % seat]}
        return {"helper": agent, "seat": None, "lines": [LINE_RAN_AS_NAMED % (seat, agent)]}
    got = seats.helper_for(root, seat, stamp, user_text, may_see_for(root))
    return {"helper": got["helper"], "seat": seat, "lines": [got["line"]] if got["line"] else []}


def finish(root, seat: int, code, text, now=None, out=print, user_text: bool = False):
    """Tell the switch how a run in `seat` ended and print its fixed lines. Never raises: a fault here must not stop a
    judge. Returns the result of `seats.after_run`, or None."""
    stamp = int(time.time()) if now is None else now
    try:
        ended = seats.after_run(root, seat, code, text, stamp, user_text=user_text, may_see=may_see_for(root))
    except Exception:
        out(LINE_OUTCOME_LOST % seat)  # G-0316 point 5: a lost outcome is never silent
        return None
    if ended.get("line"):
        out(ended["line"])
    return ended


def run_task(root, seat: int, prompt: str, task: str = "", files=(), user_text: bool = False, now=None,
             out=print, run=None) -> dict:
    """Seat a helper for the task, run it, and tell the switch how it ended. Each fixed line goes to `out`. `run`
    replaces the real runner (a test passes a fake one). Returns the result of `seats.run_in_seat`."""
    stamp = int(time.time()) if now is None else now
    got = seats.run_in_seat(root, seat, run or runner(root, prompt), stamp, task, files, user_text,
                            may_see_for(root))
    for line in got["lines"]:
        out(line)
    return got
