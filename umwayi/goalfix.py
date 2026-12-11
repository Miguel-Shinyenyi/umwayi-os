"""The self-build fix loop, part 1: the failure reader (docs/goal-fix-loop-design.md).

A goal task that failed, needs the owner or is in review becomes a fix packet: the task's own packet with one change,
its goal sentence is the fixed fix sentence, and a fix part of fixed words and numbers. A task with no failed check
(the builder or a run ended before the tester named one) keeps its own goal, checks and files, and its fix part has a
`finish` line that tells the builder to finish the work on the task branch. Nothing here starts a helper,
writes a file or touches git. `fix_packet` is pure. `read_fix` only reads the task file and the task's event log.

A task in review can be fixed only when its record holds a valid branch and tip: the fix works on that branch. A task
that needs the owner with the reason `fix_cap` gets no fix packet: the owner decides.

The try number is read from the task's fix try events: `fix_try` events with the data {"try_n": N, "result": WORD},
where WORD is `failed` or `passed`. The try of a task is its failed tries plus 1, so a task with no such events is on
try 1. A task with MAX_TRIES failed tries is refused with the cause `fix_cap`.

The fix part holds the try number, the state and the reason word of the task, its branch and tip, and the numbers of
the checks the tester called fail or unclear in its last run. When the last state event holds the checker's error line
of an invalid part file, it holds that line as `failure`. When the goal loop recorded failing tests of the pull request's
CI (G-0077), it holds their ids as `names` and in the `failure` line. The same holds for the task's tests that failed
after publish merged main (G-0087). Never log text, a diff, evidence or helper output.
"""

from __future__ import annotations

import os
import re

from umwayi import fsutil, goallog, goalpacket as gp, goalstate as gs

MAX_TRIES = 3
FIX_STATES = ("failed", "needs owner", "in review")
FIX_VERDICTS = ("fail", "unclear")
FIX_TRY_KIND = "fix_try"
FIX_TRY_RESULTS = ("failed", "passed")
CAP_CAUSE = "fix_cap"
FINISH_TEXT = "No check failed, so the work of the task is not finished: finish it on the task branch."
COUNTED = object()  # the default try: read from the task's fix try events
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


def try_results(events):
    """The results of the fix tries of a task, in order: `failed` or `passed` for each `fix_try` event of the fixed
    shape. Any other event or a bad one is left out. `goal status` shows the count; `goal fix --run` compares the list
    before and after its one try."""
    out = []
    for e in events or ():
        if not isinstance(e, dict) or e.get("kind") != FIX_TRY_KIND or not isinstance(e.get("data"), dict):
            continue
        data = e["data"]
        if set(data) == {"try_n", "result"} and _whole(data["try_n"]) and data["try_n"] >= 1 \
                and data["result"] in FIX_TRY_RESULTS:
            out.append(data["result"])
    return out


def failed_tries(events):
    """The number of failed fix tries of a task: its `fix_try` events whose result is `failed`. Only events of the
    fixed shape count; any other event or a bad one is left out."""
    return try_results(events).count("failed")


def try_count(events):
    """The try a task is on: its failed fix tries plus 1. A task with no fix try events is on try 1."""
    return failed_tries(events) + 1


def last_failure(events):
    """G-0073: the checker's error line, or the publish test line (G-0087), of the last state event, or None. An earlier
    error is not shown once the task has moved again."""
    line = None
    for e in events or ():
        if isinstance(e, dict) and e.get("kind") == "state" and isinstance(e.get("data"), dict):
            line = e["data"].get("error")
    return line if goallog.state_error(line) else None


def ci_failure(events):
    """G-0077: the failing test ids of the pull request's CI that still wait for a fix, or []. They come from the last
    `ci` fix event; a try that passed, or one that was refused before it began, takes them away."""
    names = []
    for e in events or ():
        if not isinstance(e, dict) or not isinstance(e.get("data"), dict):
            continue
        kind, data = e.get("kind"), e["data"]
        if kind == goallog.CI_KIND and data.get("step") == "fix" and goallog.ci_line(data.get("names")):
            names = list(data["names"])
        elif kind == goallog.CI_KIND and data.get("step") == "unstarted":
            names = []
        elif kind == FIX_TRY_KIND and data.get("result") == "passed":
            names = []
    return names


def fix_packet(goal, record, events=(), try_n=COUNTED):
    """The fix packet of a failed, needs-owner or in-review task: {"packet": ..., "fix": ...}. Pure.

    `record` is a task file as `goalstate.read_task` gives it, `events` the task's events as `goallog.read` gives them.
    `packet` has the ten fields of the task packet; only `goal` differs, and it is the fix sentence, unless no check
    failed: then the packet is the original and `fix` holds a `finish` line. With `try_n` left
    out the try is read from the events (`try_count`). A ValueError for: a task in another state, a needs-owner task
    whose reason is `fix_cap`, a task in review without a valid branch and tip, a bad record, a try outside
    1..MAX_TRIES, and a task with MAX_TRIES failed tries (the word `fix_cap`)."""
    if try_n is not COUNTED and (not _whole(try_n) or not 1 <= try_n <= MAX_TRIES):
        raise ValueError("try")
    if not isinstance(record, dict):
        raise ValueError("record")
    state, reason = record.get("state"), record.get("reason")
    if state not in FIX_STATES:
        raise ValueError("state")
    if reason not in gp.REASONS[state]:
        raise ValueError("reason")
    if reason == CAP_CAUSE:
        raise ValueError(CAP_CAUSE)
    if failed_tries(events) >= MAX_TRIES:
        raise ValueError(CAP_CAUSE)
    if try_n is COUNTED:
        try_n = try_count(events)
    original = gp.packet_from_dict(record.get("packet"))
    if record.get("id") != original.id:
        raise ValueError("record")
    branch, tip = record.get("branch"), record.get("tip")
    branch = branch if isinstance(branch, str) and _BRANCH.fullmatch(branch) else ""
    tip = tip if isinstance(tip, str) and _TIP.fullmatch(tip) else ""
    if state == "in review" and not (branch and tip):
        raise ValueError("branch")
    checks = bad_checks(events, len(original.checks))
    d = original.to_dict()
    if checks:
        d["goal"] = fix_sentence(goal, original.id)
    packet = gp.packet_from_dict(d).to_dict()
    fix = {"try_n": try_n, "state": state, "reason": reason, "branch": branch, "tip": tip, "checks": checks}
    last = last_failure(events)
    published = goallog.publish_names(last)  # G-0087: they win over older CI names
    names = published or ci_failure(events)
    if names:
        fix["names"] = names
    if not checks:
        if published:
            fix["publish"] = True  # the checks passed; what failed is the tests after publish merged main
        elif names:
            fix["ci"] = True  # the checks passed; what failed is the CI of the pull request
        else:
            fix["finish"] = FINISH_TEXT
            why = why_sentence(reason, events)
            if why:
                fix["why"] = why
    failure = last or goallog.ci_line(names)
    if failure:
        fix["failure"] = failure
    return {"packet": packet, "fix": fix}


def why_sentence(reason, events):
    """What a fix try is told when no check failed: why the task ended, from fixed words and numbers only, or None when
    nothing more than "not finished" is known. Never a helper's text."""
    guide = None
    for e in events or ():
        if e["kind"] == "started" and e["data"].get("role") == "check":
            guide = None
        elif e["kind"] == "guide_check":
            guide = e["data"]
    if guide and guide.get("verdict") in ("reject", "unclear"):
        word = guide.get("why") if guide.get("why") in gp.CHECK_WHYS else "other"
        numbers = sorted(n for n in guide.get("checks") or () if isinstance(n, int) and not isinstance(n, bool))
        named = f" about check {', '.join(str(n) for n in numbers)}" if numbers else ""
        said = "rejected the work" if guide["verdict"] == "reject" else "could not accept the work"
        return (f"No acceptance check failed, but the guide {said}{named} (why word: {word}). Judge your diff again "
                "for that and fix it on the task branch.")
    if reason in gp.REASONS["failed"] and reason != "tests":
        return (f"The task ended failed with the reason word {reason} and no check failed. Remove that cause and finish "
                "the work on the task branch.")
    return None


def read_fix(root, goal, task, try_n=COUNTED):
    """The fix packet of one task, read from its task file and event log. Read only: it writes nothing, makes no
    folder and starts nothing. A task that cannot be read is a GoalError; one that `fix_packet` refuses is a
    ValueError. With `try_n` left out the try is read from the event log."""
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
