"""G-0304 part 3: the driver side of the helper seats. It binds `umwayi/seats.py` to a real helper run.

`umwayi/seats.py` is pure: it is given a runner and the data rule. This module gives it both. The runner starts one
helper through `python -m umwayi agent run NAME -` (the same command the judges use) and returns the exit code and
the text of both streams, capped. The data rule is `accountwire.reads_user_text`, which refuses a free or training
route for a user's text.

Nothing in `deploy/driver.py`, `deploy/panelstep.py` or `umwayi/panel.py` calls this module yet. Those are owner
files. The one line that wires it is named in `docs/modal-deploy.md` and in the pull request, and the owner decides.
Tests pin that no other module names it.
"""
from __future__ import annotations

import subprocess
import time

from deploy import accountwire, shadow
from umwayi import seats

RUN_TIMEOUT_S = 1800


def may_see_for(root):
    """The data rule as a function of a helper name, for this root."""
    return lambda helper: accountwire.reads_user_text(root, helper)


def runner(root, prompt, timeout_s: int = RUN_TIMEOUT_S):
    """A `run(helper) -> (exit_code, text)` that starts the helper once with `prompt` on its standard input. A helper
    that cannot start or runs past the timeout is exit code -1 with no text."""
    def _run(helper):
        try:
            p = subprocess.run(shadow.judge_argv(str(root), helper), input=prompt, text=True, capture_output=True,
                               timeout=timeout_s, check=False, errors="replace")
        except (OSError, subprocess.SubprocessError):
            return -1, ""
        return p.returncode, (p.stdout or "") + "\n" + (p.stderr or "")
    return _run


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
