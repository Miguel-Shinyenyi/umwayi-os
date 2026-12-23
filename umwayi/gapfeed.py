"""G-0495 (owner, 2026-12-23): a task that parks as `needs owner` for a gap in umwayi or in the task becomes a queue task.

The owner's order: "any needs you task should be fed back into goal creation". A wait that is a gap (a leftover worktree, a check
that is not decisive, a task that hit its fix cap) is work for main goal creation to plan, not only a question. This module adds
one open `task` row for it, with the same function the `queue add --if-not-open` command uses (`taskqueue.add_row`), and says
`Gap queued: Q-NNNN for goal G task T (reason WORD)`. A never-panel cause (`needsyou.never_panel`: money, keys, guard files,
a closed pull request, the owner's own set up) is never fed back: it stays the owner's row. The table of those causes is
`needsyou.TABLE`; this module has no list of its own.

The title holds ids and fixed words only: no helper text. The call sits in `goalstate.change_state`, the one place a task moves to
`needs owner`, and it never raises into the loop. Standard library only."""
from __future__ import annotations

import re
import sys

from umwayi import fsutil, needsyou, taskqueue
from umwayi.errors import UmwayiError

MAX_OPEN = 5  # open rows of this kind at once: one slice of main goal creation reads up to 10 task rows, the gaps may not fill it
MARK = " parked as "
LINE = "Gap queued: %s for goal %s task %s (reason %s)"
LINE_TRIES = "Gap queued: %s for goal %s task %s (reason %s). Fix tries: %d of %d failed."
LINE_FAILED = "Gap not queued for goal %s task %s (reason %s): the queue row could not be written."
_WORD = re.compile(r"^[a-z0-9_]{1,40}$")
_ID = re.compile(r"^G-[A-Z]?\d{4,}$"), re.compile(r"^T-\d{2}$")
# reason or cause word -> the exact fix wanted, in plain words (short, so the title stays under 200 characters)
FIX = {
    "worktree_leftover": "remove its clean leftover worktree itself before a task starts",
    "leftover": "remove its clean leftover worktree itself before a task starts",
    "fix_cap": "make the task smaller or its checks exact so three fix tries are enough",
    "check_unclear": "make its checks decisive so a tester can say pass or fail",
    "guide_unclear": "make its packet and checks plain so the guide can judge the result",
    "unclear": "name the cause of the wait and make the step decisive",
    "result_unparsed": "make the helper result parse, or the result format forgiving",
    "result_incomplete": "make the helper result complete, or ask for the missing part itself",
    "packet_changed": "keep the packet fixed during a run, or plan the change as a new task",
    "tip_moved": "keep the task branch fixed during a run, or check the new tip itself",
    "run_lock_busy": "wait for the run lock and retry itself",
    "rules_said_ask": "let a read only call pass the rules, or plan the step without that call",
    "tool_blocked_by_rule": "let a read only call pass the rules, or plan the step without that call",
    "ask": "plan the step so the helper needs no question, or answer it from the context",
    "failed_scope": "re-plan the task so its files cover the change",
    "failed_builder": "re-plan the task smaller, or run it with another builder",
    "failed_tests": "re-plan the task so its tests can pass, or split it",
    "failed_rejected": "re-plan the task so the checks and the guide accept it",
    "failed_tester": "make its checks exact so a tester can run them",
    "failed_check": "make its checks exact so the guide can judge it",
    "failed_empty": "re-plan the task so it names a change to make",
    "failed_stalled": "re-plan the task smaller so a helper can finish it",
    "failed_looping": "re-plan the task smaller so a helper does not repeat itself",
    "failed_timeout": "re-plan the task smaller so it ends in time",
    "failed_outcome": "re-plan the task so its result is clear",
}
# the failed reasons that become a gap; `budget` and `readonly` are the owner's (money, the rules) and are not fed back
FAILED_REASONS = tuple(w[len("failed_"):] for w in FIX if w.startswith("failed_"))


def feedable(cause) -> bool:
    """True for a word the panel may answer (`needsyou.never_panel` is False) and the loop does not already retry."""
    if not isinstance(cause, str) or not _WORD.match(cause):
        return False
    if needsyou.never_panel(cause):
        return False
    return needsyou.who(cause) != needsyou.MECHANICAL


def title(goal, task, word) -> str:
    """The row title: `G-M0030 T-01 parked as check_unclear: make its checks decisive ...`. Raises ValueError for a bad id or word."""
    if not (isinstance(goal, str) and _ID[0].match(goal) and isinstance(task, str) and _ID[1].match(task)
            and isinstance(word, str) and _WORD.match(word)):
        raise ValueError("a gap names a goal id, a task id and a reason word")
    out = "%s %s parked as %s: %s" % (goal, task, word, FIX.get(word, "plan the missing step so the task no longer waits"))
    if len(out) > taskqueue.MAX_TITLE or "|" in out:
        raise ValueError("the title is too long")
    return out


def cause_word(reason, facts) -> str | None:
    """The word to feed: the cause fact of the move when it has one, else the reason word. `unclear` with no cause names nothing."""
    for name, data in facts or ():
        if name == "cause" and isinstance(data, dict) and isinstance(data.get("word"), str):
            return data["word"]
    return None if reason == "unclear" else reason


def failed_tries(root, goal, task) -> int | None:
    """The failed fix tries the events of a task count, or None when they cannot be read. Reads only."""
    try:
        from umwayi import goalfix, goallog, goalstate as gs
        events = goallog.read(fsutil.read_regular(gs.events_path(root, goal, task), goallog.MAX_LOG + goallog.MAX_LINE + 1))[0]
        return goalfix.failed_tries(events)
    except Exception:  # noqa: BLE001  no count is no line about tries
        return None


def say_row(root, row_id, goal, task, word) -> None:
    """The line of a queued gap. A word about the cap or a failed task carries the real count of failed fix tries
    (G-0518: a row named `fix_cap` read as three used tries for a task that had used none)."""
    tries = failed_tries(root, goal, task) if word == "fix_cap" or word.startswith("failed_") else None
    if tries is None:
        say(LINE % (row_id, goal, task, word))
    else:
        from umwayi import goalfix
        say(LINE_TRIES % (row_id, goal, task, word, tries, goalfix.MAX_TRIES))


def say(line) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def closed_gap(root, text) -> bool:
    """True when a closed task row has this title. No queue file means none."""
    try:
        return any(r.title == text for r in taskqueue.list_rows(root, "closed", "task"))
    except (OSError, UmwayiError):
        return False


def feed(root, goal, task, reason, facts, when):
    """Queue one gap row for a task that has just parked as needs you. Returns the row id when a row was added, else None.
    Never raises: a failure is one line and the loop goes on."""
    try:
        word = cause_word(reason, facts)
        if word is None or not feedable(word):
            return None
        text = title(goal, task, word)
        if closed_gap(root, text):
            return None  # G-0503: this gap went round goal creation and the row is closed (done or discarded): it is not fed again
        if sum(MARK in r.title for r in taskqueue.open_tasks(root)) >= MAX_OPEN and taskqueue.find_open(root, "task", text) is None:
            return None
        row, added = taskqueue.add_row(root, "task", text, "Plan this gap as a task. Answering this queue item starts nothing.", when, True)
        if added:
            say_row(root, row.id, goal, task, word)
            return row.id
        return None
    except Exception:  # noqa: BLE001  the loop never stops for a feed back
        try:
            say(LINE_FAILED % (goal, task, reason))
        except Exception:  # noqa: BLE001
            pass
        return None


def feed_failed(root, goal, task, reason, capped, when):
    """G-0502: a task that stays `failed` and that no fix try works on any more (the cap of failed tries is reached, or the
    loop reached it with no try to ask for) becomes one queue row, the same way as a wait. `capped` gives the word `fix_cap`;
    else the word is `failed_` and the reason. A reason that is not in `FAILED_REASONS` (money, the rules) adds nothing.
    Returns the row id or None. Never raises."""
    try:
        if capped:
            word = "fix_cap"
        elif reason in FAILED_REASONS:
            word = "failed_" + reason
        else:
            return None
        text = title(goal, task, word)
        if closed_gap(root, text):
            return None  # G-0506: this failed task went round goal creation and its row is closed (done or discarded): not fed again
        if sum(MARK in r.title for r in taskqueue.open_tasks(root)) >= MAX_OPEN and taskqueue.find_open(root, "task", text) is None:
            return None
        row, added = taskqueue.add_row(root, "task", text, "Plan this gap as a task. Answering this queue item starts nothing.", when, True)
        if added:
            say_row(root, row.id, goal, task, word)
            return row.id
        return None
    except Exception:  # noqa: BLE001  the loop never stops for a feed back
        try:
            say(LINE_FAILED % (goal, task, reason))
        except Exception:  # noqa: BLE001
            pass
        return None
