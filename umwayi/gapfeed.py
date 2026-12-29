"""Turns a task that parks as needs owner because of a gap into an open queue task.

G-0495 (owner, 2026-12-23): a task that parks as `needs owner` for a gap in umwayi or in the task becomes a queue task.

The owner's order: "any needs you task should be fed back into goal creation". A wait that is a gap (a leftover worktree, a check
that is not decisive, a task that hit its fix cap) is work for main goal creation to plan, not only a question. This module adds
one open `task` row for it, with the same function the `queue add --if-not-open` command uses (`taskqueue.add_row`), and says
`Gap queued: Q-NNNN for goal G task T (reason WORD)`. A never-panel cause (`needsyou.never_panel`: money, keys, guard files,
a closed pull request, the owner's own set up) is never fed back: it stays the owner's row. The table of those causes is
`needsyou.TABLE`; this module has no list of its own.

The title holds ids and fixed words only: no helper text. The call sits in `goalstate.change_state`, the one place a task moves to
`needs owner`, and it never raises into the loop. Standard library only."""
from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path

from umwayi import fsutil, needsyou, taskqueue
from umwayi.errors import UmwayiError

MAX_OPEN = 5  # open rows of this kind at once: one slice of main goal creation reads up to 10 task rows, the gaps may not fill it
MARK = " parked as "
# G-0556 (owner, 2026-12-24: "users building their projects will only interact with the chat"): a wait that no gap row can carry yet is
# never the owner's. The panel records that it took the wait (`take`), and the owner list, the gate and the notice read that record
# (`panel_wait`). Method copied from a job queue with retry and a dead letter queue (Sidekiq, SQS): a retry per pass, a bound, then the
# job is parked visibly and the queue goes on. The bound for a full cap is MAX_FULL_PASSES passes of the panel step (one per slice).
FILE = ".umwayi/gap-waits.json"
MAX_FULL_PASSES = 12  # 6 rounds of goal creation at up to 2 slices a round; then a row whose rounds are used is closed (`goal.expire_gap_row`)
FULL, CLOSED, NO_ROW = "gap_rows_full", "gap_row_closed", "no_gap_row"
WORDS = (FULL, CLOSED, NO_ROW)
MAX_FILE = 64 * 1024
LINE = "Gap queued: %s for goal %s task %s (reason %s)"
LINE_TRIES = "Gap queued: %s for goal %s task %s (reason %s). Fix tries: %d of %d failed."
LINE_FAILED = "Gap not queued for goal %s task %s (reason %s): the queue row could not be written."
_WORD = re.compile(r"^[a-z0-9_]{1,40}$")
_ID = re.compile(r"^G-[A-Z]?\d{4,}$"), re.compile(r"^T-\d{2}$")
# reason or cause word -> the exact fix wanted, in plain words (short, so the title stays under 200 characters)
FIX = {
    "worktree_leftover": "remove its clean leftover worktree itself before a task starts",
    "leftover": "remove its clean leftover worktree itself before a task starts",
    "already_done": "close the task: every file is there and the checks pass",
    "fix_cap": "make the task smaller or its checks exact so three fix tries are enough",
    "same_cause": "plan the task so it ends another way: two runs of tries ended on the same cause",
    "check_unclear": "make its checks decisive so a tester can say pass or fail",
    "guide_unclear": "make its packet and checks plain so the guide can judge the result",
    "unclear": "name the cause of the wait and make the step decisive",
    "file_ahead_of_logbook": "plan the step that settles why the task file was ahead of the logbook, so a crash cannot leave it unclear",
    "stale": "merge main into the task branch and settle the conflict, so the task can start again",
    "pr_closed": "plan the step that brings the work of the closed pull request to main, as a new pull request or a replacement",
    "config": "plan how the task runs with a helper that needs no allow flag, or with another helper, without the owner",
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
    "self_limit": "show which option was tried before the helper reports cannot, or grant the read it asked for",  # G-0716m
}
# the failed reasons that become a gap; `budget` and `readonly` are the owner's (money, the rules) and are not fed back
FAILED_REASONS = tuple(w[len("failed_"):] for w in FIX if w.startswith("failed_"))


# G-0677r (e2e32: shadow mode, no owner, yet `Needs you` notices for config, leftover and unclear waits): in shadow mode a wait whose cause is
# one of these is a gap in umwayi, not the owner's. The row is titled with the REASON word of the task (`config`, `leftover`), so the owner list
# (`goal.handled_gap`) finds it. It allows nothing: no allow flag is set, no worktree is removed by it. Money, keys, guard files, security
# controls are not in this table (N-40: a closed pull request is, in shadow mode, after the check against main): they stay the owner's (`needsyou.TABLE`).
# G-0687d (owner, chat 2026-12-26): `worktree_cap` is NOT here any more. A task held by the cap of eight trees is not a gap in umwayi: the loop's sweep
# gives trees back and `goalloop._requeue_capped` queues the task again. A row would hold a gap slot for a wait that clears itself (`cap_held`).
SHADOW_CAUSES = {"helper_denied": "config", "agent_exit_64": "config", "worktree_not_made": "config",
                 "agent_cannot_be_gated": "config",
                 "self_limit": "config", "pull_request_closed": "pr_closed"}  # N-40: a task whose pull request was closed is a gap row in shadow mode (no person is there to decide)  # G-0716m: a helper that reported cannot with an option left is a gap in umwayi, not the owner's  # G-0702g (E36-19): worktree_not_made added; Q-1439: a gate that said no is a gap row too


def cap_held(root, goal, task) -> bool:
    """G-0687d: True in shadow mode for a task whose wait is the worktree cap (`worktree_cap` is the cause of its last state entry). It files no
    gap row. Reads only; never raises."""
    try:
        if not shadow_on_root(root):
            return False
        from umwayi import goalstate as gs
        return gs.view(root)[goal].tasks[task].cause == "worktree_cap"
    except Exception:  # noqa: BLE001
        return False


def shadow_on_root(root) -> bool:
    """True when the root's current module is shadow mode and the panel is on. Never raises."""
    try:
        from umwayi import panelbackup
        return needsyou.enabled() and bool(panelbackup.shadow_on(root))
    except Exception:  # noqa: BLE001
        return False


def stale_stuck(root, goal, task) -> bool:
    """Q-1440 (e2e36: G-M0087 and G-M0126 stayed `needs owner (stale)` for 40 minutes while the panel said `the loop queues it again`): in shadow
    mode a stale wait whose merge tool failed for the branch as it is (`goalrun.merge_failed_cause`) is NOT queued again by the loop
    (`goalloop._requeue_stale` skips it until the branch changes, and nobody changes it). It is a gap row. Reads only; never raises."""
    try:
        if not shadow_on_root(root):
            return False
        from umwayi import goalrun
        return bool(goalrun.merge_failed_cause(root, goal, task))
    except Exception:  # noqa: BLE001
        return False


def shadow_cause(root, goal, task, reason) -> bool:
    """True in shadow mode for a wait whose reason is `config` or `leftover` and whose recorded cause is in SHADOW_CAUSES for that reason.
    Reads only; never raises."""
    try:
        if reason == "stale":
            return stale_stuck(root, goal, task)
        if reason == "pr_closed":
            return shadow_on_root(root)  # N-40: tasks parked before the cause fact was written (e2e50 G-M0171 T-01) name no cause, the reason is enough
        if reason not in SHADOW_CAUSES.values() or not shadow_on_root(root):
            return False
        from umwayi import goalstate as gs
        return SHADOW_CAUSES.get(gs.view(root)[goal].tasks[task].cause) == reason
    except Exception:  # noqa: BLE001
        return False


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


# G-0711b (E38-30, e2e38: five plans from gap rows reworded gapfeed and the loop, none made the stuck task pass): the row body names the stuck task,
# its last causes, its last report line and its branch, and says what a plan from it must do. `ALREADY_DONE_MARK` is how the plan check
# (`goalrun.plan_only_gap_text`) knows the row's task ended as already_done.
ALREADY_DONE_MARK = "Cause already_done."
STUCK_MARK = "Stuck task "  # G-0713c (E39-30): the first words of every row body `stuck_detail` makes, whatever the cause (check_unclear, fix_cap, already_done ...)
MUST = ("Plan one task that makes %s %s pass, or closes it when every file is there and its checks pass. "
        "Do not plan a change that only rewords gapfeed or goalloop text.")
GAP_TEXT_FILES = ("umwayi/gapfeed.py", "umwayi/goalloop.py")


def task_events(root, goal, task) -> list:
    """The events of a task, or [] when they cannot be read. Reads only."""
    try:
        from umwayi import goallog, goalstate as gs
        return goallog.read(fsutil.read_regular(gs.events_path(root, goal, task), goallog.MAX_LOG + goallog.MAX_LINE + 1))[0]
    except Exception:  # noqa: BLE001
        return []


# G-0714c (E40-04, e2e40: G-M0143 T-01 had 6 failed tries in a row over two runs, the last already_done again, and still started): after two runs of
# MAX_TRIES tries that all ended on one cause, the task is held (it stays `failed`, no loop pass and no panel retry starts it) and ONE gap row names the
# cause and the counts. Method of a job queue with a dead letter queue (Sidekiq, SQS): a job that fails the same way past its retries is parked visibly.
SAME_CAUSE = "same_cause"
REPEAT_RUNS = 2  # runs (of MAX_TRIES tries) that must end on the same cause


def repeat_hold(root, goal, task):
    """`(cause, ends, free restarts, counted tries)` for a task whose last REPEAT_RUNS * MAX_TRIES run ends (`fix_try` failed and `free_restart` events of its own
    log) all name one cause, else None. Reads only; never raises."""
    try:
        from umwayi import goalfix, goallog
        need = REPEAT_RUNS * goalfix.MAX_TRIES
        ends = []
        for e in task_events(root, goal, task):
            data = e.get("data") if isinstance(e, dict) else None
            if not isinstance(data, dict):
                continue
            if e.get("kind") == goalfix.FIX_TRY_KIND and data.get("result") == "failed" and isinstance(data.get("cause"), str):
                ends.append((data["cause"], "try"))
            elif e.get("kind") == goallog.FREE_RESTART_KIND and isinstance(data.get("cause"), str):
                ends.append((data["cause"], "free"))
        last = ends[-need:]
        if len(last) < need or len({c for c, _k in last}) != 1 or not _WORD.match(last[0][0]):
            return None
        return last[0][0], need, sum(1 for _c, k in last if k == "free"), sum(1 for _c, k in last if k == "try")
    except Exception:  # noqa: BLE001
        return None


LINE_SAME_CAUSE = ("Goal %s task %s is held: its last %d runs all ended on %s (%d free restarts, %d counted tries). No try and no retry starts it again; "
                   "its gap row is for goal creation.")


def feed_same_cause(root, goal, task, same, when):
    """The one gap row of a held task (`repeat_hold`), once (the same title is never added twice), said once. Returns the row id or None. Never raises."""
    try:
        text = title(goal, task, SAME_CAUSE)
        if closed_gap(root, text):
            return None
        row, added = taskqueue.add_row(root, "task", text, stuck_detail(root, goal, task, SAME_CAUSE), when, True)
        if added:
            say_row(root, row.id, goal, task, SAME_CAUSE)
            return row.id
        return None
    except Exception as e:  # noqa: BLE001
        try:
            say(LINE_FAILED % (goal, task, SAME_CAUSE) + " " + why_failed(e))
        except Exception:  # noqa: BLE001
            pass
        return None


def stuck_detail(root, goal, task, word=None) -> str:
    """The row body (under taskqueue.MAX_RECOMMENDATION): the stuck task and its branch, its last 3 cause words, the last report line and the
    one thing a plan must do. Fixed words and recorded names only, never helper text. A task that cannot be read gives `DETAIL`. Never raises."""
    try:
        from umwayi import goalfix, goalpacket as gp, goalstate as gs
        events = task_events(root, goal, task)
        causes = [c for _n, c, _i in goalfix.earlier_failures(events, 99) if c != goalfix.UNKNOWN_CAUSE]
        try:
            now = gs.view(root)[goal].tasks[task].cause
        except Exception:  # noqa: BLE001
            now = None
        if isinstance(now, str) and _WORD.match(now) and (not causes or causes[-1] != now):
            causes.append(now)
        causes = [c for c in causes[-3:] if isinstance(c, str) and _WORD.match(c)]
        last = goalfix.last_failure(events)
        t = gs.read_task(root, goal, task)
        parts = ["Stuck task %s %s, branch %s, state %s (%s)." % (goal, task, gp.branch_name(goal, task), t["state"], t["reason"])]
        if causes:
            parts.append("Last causes: %s." % ", ".join(causes))
        if causes and causes[-1] == "already_done":
            parts.append(ALREADY_DONE_MARK)
        if word == "fix_cap":  # M0144: the cause of the last failed fix try tells the next plan what to shrink or make exact
            tried = [c for _n, c, _i in goalfix.earlier_failures(events, 99) if c != goalfix.UNKNOWN_CAUSE and _WORD.match(c)]
            if tried:
                parts.append("Last failed fix try cause: %s." % tried[-1])
        if word == SAME_CAUSE:  # G-0714c: the counts of the repeated runs
            same = repeat_hold(root, goal, task)
            if same:
                parts.append("The last %d runs all ended on %s (%d free restarts, %d counted tries)." % (same[1], same[0], same[2], same[3]))
        if isinstance(last, str) and last.isprintable():
            parts.append("Last report line: %s" % last[:90])
        parts.append(MUST % (goal, task))
        out = " ".join(parts)
        return out if len(out) <= taskqueue.MAX_RECOMMENDATION else out[:taskqueue.MAX_RECOMMENDATION - 1].rstrip() + "."
    except Exception:  # noqa: BLE001  the plain text stands
        return DETAIL


def why_failed(error) -> str:
    """G-0714c (E40-03: `umwayi could not add the queue row ...` with no cause): `Cause: ClassName: text`, the error's own words on one line, 160 characters at most."""
    text = " ".join(str(error).split())[:160]
    return "Cause: %s%s." % (type(error).__name__, ": " + text.rstrip(".") if text else "")


def say_row(root, row_id, goal, task, word) -> None:
    """The line of a queued gap. A word about the cap or a failed task carries the real count of failed fix tries
    (G-0518: a row named `fix_cap` read as three used tries for a task that had used none)."""
    tries = failed_tries(root, goal, task) if word == "fix_cap" or word.startswith("failed_") else None
    if tries is None:
        say(LINE % (row_id, goal, task, word))
    else:
        from umwayi import goalfix
        say(LINE_TRIES % (row_id, goal, task, word, tries, goalfix.MAX_TRIES))


_STAMPED = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ(?: |\Z)")


def stamped(line, now=None) -> str:
    """G-0684d (N7-C5, RA-7, RC-19): `line` with the UTC time in front, the format of `deploy/shadow.py` `_stamped_print` and of the driver's
    lines (the driver keeps a time that is already there). `umwayi/` may not import `deploy`, so the stamp is written here."""
    text = str(line)
    if _STAMPED.match(text):
        return text
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)) + " " + text


def say(line) -> None:
    sys.stdout.write(stamped(line) + "\n")
    sys.stdout.flush()


SAID_FILE = ".umwayi/gap-said.json"
MAX_SAID = 400


def said_change(root, key, state) -> int:
    """G-0686b (e2e34 R2-04, R3-14: `Blocked, the panel cannot free it` and `Gap not queued ...` said again every pass for every goal): 0 when
    `state` is what was last said for `key` (the line is not said again), else how many times a line was said for this key, this one included.
    The record is a file of the root, so every program of every pass shares it (a set in memory is one process's). Method of a controller
    that logs a state change and not each reconcile. A record that cannot be written says the line (1). Never raises."""
    try:
        path = Path(root) / SAID_FILE
        try:
            data = json.loads(fsutil.read_regular(path, MAX_FILE + 1).decode("utf-8"))
        except (OSError, UmwayiError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        old = data.pop(str(key), None)
        if isinstance(old, list) and len(old) == 2 and old[0] == str(state):
            data[str(key)] = old
            return 0
        n = (old[1] if isinstance(old, list) and len(old) == 2 and _whole(old[1]) else 0) + 1
        data[str(key)] = [str(state)[:300], min(n, 100000)]
        while len(data) > MAX_SAID:
            data.pop(next(iter(data)))
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, (json.dumps(data) + "\n").encode("utf-8"), mode=0o600)  # no sort: the oldest key is the first
        return n
    except Exception:  # noqa: BLE001  a help: no record says the line
        return 1


def said_blocked(root, goal, task) -> bool:
    """G-0706d (E37-20): True when the panel already said `Blocked, the panel cannot free it: goal G task T ...` for this task (the record of `said_change`
    under the key `blocked G T`), so the loop's numbered list of the same name does not say the task a second time. Reads only. Never raises: False."""
    try:
        data = json.loads(fsutil.read_regular(Path(root) / SAID_FILE, MAX_FILE + 1).decode("utf-8"))
        return isinstance(data, dict) and f"blocked {goal} {task}" in data
    except Exception:  # noqa: BLE001
        return False


def closed_gap(root, text) -> bool:
    """True when a closed task row has this title. No queue file means none."""
    try:
        return any(r.title == text for r in taskqueue.list_rows(root, "closed", "task"))
    except (OSError, UmwayiError):
        return False


# G-0567 (Q-1271): a gap of a gap. A goal planned from a gap row whose own task parks for one of these words adds no gap row: e2e20 filled
# the cap of 5 with rows whose goals were themselves parked. The origin row is closed once a second goal of it parked too.
GAP_OF_GAP_WORDS = ("fix_cap", "failed_scope")
_ROW_OF = re.compile(r"Plan the queue task (Q-[A-Z]?\d{4,}):")
LINE_ROW_CLOSED = "Gap row %s closed: its goal %s parked too (cause %s)"
LINE_ROW_KEPT = "Gap row %s kept for one replan: its goal %s parked (cause %s)"


def origin_gap_row(root, goal):
    """The open gap row (a row with MARK in its title) the goal was planned from, or None. Reads only; never raises."""
    try:
        from umwayi import goalstate as gs
        text = gs.read_goal(root, goal).get("text")
        m = _ROW_OF.match(text) if isinstance(text, str) else None
        if m is None:
            return None
        for r in taskqueue.open_tasks(root):
            if r.id == m.group(1):
                return r if MARK in r.title else None
    except Exception:  # noqa: BLE001
        pass
    return None


def _goals_of_row(root, row_id) -> int:
    from umwayi import goalstate as gs
    n = 0
    for name in gs.list_goals(root):
        try:
            text = gs.read_goal(root, name).get("text")
        except UmwayiError:
            continue
        m = _ROW_OF.match(text) if isinstance(text, str) else None
        n += bool(m and m.group(1) == row_id)
    return n


def settle_gap_of_gap(root, goal, word, when) -> bool:
    """True when `goal` was planned from an open gap row and `word` is a parked cause of GAP_OF_GAP_WORDS: no new gap row is added. The goal gets
    one replan (its row stays open while it is the first goal of the row); a second goal of the row that parked closes the row, freeing its
    slot. Never raises."""
    try:
        if word not in GAP_OF_GAP_WORDS:
            return False
        row = origin_gap_row(root, goal)
        if row is None:
            return False
        if _goals_of_row(root, row.id) >= 2:
            taskqueue.close(root, row.id, when, reason=LINE_ROW_CLOSED % (row.id, goal, word))
            say(LINE_ROW_CLOSED % (row.id, goal, word))
        else:
            say(LINE_ROW_KEPT % (row.id, goal, word))
        return True
    except Exception:  # noqa: BLE001
        return False


def sweep_clears(root, goal, task) -> bool:
    """G-0686b (e2e34 R1-16: rows Q-M0263 and Q-M0264 were made for `leftover`, and 40 s later the loop's sweep said `Its worktree held no work, so it
    was removed` and queued the task again): True when `goalloop._clear_leftover_task` would clear this wait itself: the panel is on, rechecks
    are left, and what is left over is the task's own clean worktree, a registration of a folder that is gone, or its branch. The same tests, with
    no write. Reads only; never raises."""
    try:
        from umwayi import goalgit
        if not (needsyou.enabled() and needsyou.recheck_left(root, goal, task, "leftover")):
            return False
        kinds = {kind for kind, _what in goalgit.leftover(root, goal, task)}
        if not kinds or not kinds <= {"folder", "registration", "task-branch"}:
            return False
        return needsyou.clean_leftover(root, goal, task) if "folder" in kinds else True
    except Exception:  # noqa: BLE001  no answer: the row is fed as before
        return False


DETAIL = "Plan this gap as a task. Answering this queue item starts nothing."
GATE_STEP = ("Run `umwayi agent check %s` and plan its first failed check as a task (the adapter, the scope file or the run lock path). "
             "Do not edit agents.yaml, units.yaml or any owner file, and set no allow flag.")


def gate_detail(root, goal, task) -> str:
    """Q-1439: the row text of a task whose gate said no (`agent_cannot_be_gated`): it names the helper and the one set up step. The helper is the
    agent of the newest gate refusal of this goal (`failurectx`), else the builder of the task. Fixed words and agent names only.
    Never raises."""
    try:
        from umwayi import failurectx, goalstate as gs
        names = [r["agent"] for r in failurectx.read_rows(root) if r.get("source") == "gate" and r.get("goal") == goal and r.get("agent") != "none"]
        if not names:
            g = gs.read_goal(root, goal)
            names = [n for n in (gs.task_roles(g, gs.read_task(root, goal, task)).get("builder"),) if n]  # the builder is gated first
        agent = names[-1] if names else "NAME"
        return (f"The gate refused helper {agent} for task {task}. " + GATE_STEP % agent)[:400]
    except Exception:  # noqa: BLE001  the plain text stands
        return DETAIL


def feed(root, goal, task, reason, facts, when):
    """Queue one gap row for a task that has just parked as needs you. Returns the row id when a row was added, else None.
    Never raises: a failure is one line and the loop goes on."""
    try:
        word = cause_word(reason, facts)
        if word == "worktree_cap" and shadow_on_root(root) or cap_held(root, goal, task):
            return None  # G-0687d: the loop retries a task held by the cap; no gap row
        shadowed, cause = False, word
        if (SHADOW_CAUSES.get(word) == reason or word == reason == "pr_closed") and shadow_on_root(root):
            word, shadowed = reason, True  # G-0677r: a config or leftover cause in shadow mode is fed under its reason word
        elif word == "main_behind_origin" and reason == "stale" and stale_stuck(root, goal, task):
            word, shadowed = reason, True  # Q-1440: the loop will not queue it again, so it is a gap row
        elif word is None and reason == "unclear" and shadow_on_root(root):
            word = reason  # G-0677r: an unclear wait with no named cause is a gap in shadow mode
        if word is None or not (shadowed or feedable(word)):
            return None
        if word == "leftover" and sweep_clears(root, goal, task):
            return None  # G-0686b (R1-16): the loop's sweep gives this worktree back by itself; a row would hold a slot for a cause that clears in seconds
        if settle_gap_of_gap(root, goal, word, when):
            return None
        text = title(goal, task, word)
        if closed_gap(root, text):
            return None  # G-0503: this gap went round goal creation and the row is closed (done or discarded): it is not fed again
        if word in RULE_BLOCK_WORDS and rule_block_row_exists(root, goal, task, word):
            return None  # G-0717y (E44-15): the other producer of the row of a refused call has fed it already
        if (is_full(root) or older_waiter(root, goal, task, word)) and taskqueue.find_open(root, "task", text) is None:
            return None
        row, added = taskqueue.add_row(root, "task", text, gate_detail(root, goal, task) if cause == "agent_cannot_be_gated" else stuck_detail(root, goal, task, word), when, True)
        if added:
            say_row(root, row.id, goal, task, word)
            return row.id
        return None
    except Exception as e:  # noqa: BLE001  the loop never stops for a feed back
        try:
            say(LINE_FAILED % (goal, task, reason) + " " + why_failed(e))  # G-0714c (E40-03): one line with the real cause
        except Exception:  # noqa: BLE001
            pass
        return None


LINE_FULL_ONCE = ("Gap not queued for goal %s task %s (reason %s): %d of %d gap rows are open (held by %s). "
                  "It is queued when a slot frees; a row with no progress for %d passes is parked.")
LINE_BEHIND = ("Gap not queued for goal %s task %s (reason %s): waits behind older %s, which is fed first; "
               "it is skipped when it is not taken again for %d s.")
LINE_NEXT = "Gap not queued for goal %s task %s (reason %s): %s."
_FULL_SAID: set = set()  # (root, goal, task, word) said in this process: one line, as a controller logs a state change


def _say_full_once(root, goal, task, word) -> None:
    key = (str(root), goal, task, word)
    if key in _FULL_SAID:
        return
    _FULL_SAID.add(key)
    full = is_full(root)
    held = None if full else behind(root, goal, task, word)  # G-0705h (E37-02): a refusal with no full table names the older wait
    if held is None:
        held = holders(root)
    if not said_change(root, "full %s %s %s" % (goal, task, word), held):  # G-0686b (R2-04): the file says it across passes: again only when the holders change
        return
    if not full and held != "none" and "(" in held:
        say(LINE_BEHIND % (goal, task, word, held, WAIT_STALE_S))
        return
    if not full:  # G-0706c (E37-02): no full table and no older wait ahead: the line never prints `0 of 5 ... held by none` beside a refusal
        say(LINE_NEXT % (goal, task, word, WAIT_NEXT))
        return
    say(LINE_FULL_ONCE % (goal, task, word, open_count(root), MAX_OPEN, held, PASSES_BEFORE_PARK))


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
        if settle_gap_of_gap(root, goal, word, when):
            return None
        text = title(goal, task, word)
        if closed_gap(root, text):
            return None  # G-0506: this failed task went round goal creation and its row is closed (done or discarded): not fed again
        if (is_full(root) or older_waiter(root, goal, task, word)) and taskqueue.find_open(root, "task", text) is None:
            _say_full_once(root, goal, task, word)  # G-0666d (B20): a halted goal that gets no row says why, once
            if word != "fix_cap":  # a capped goal is taken by the hand over (panelstep) that calls this, which counts the pass once
                take(root, goal, task, word, FULL)  # G-0670i (B20): and it is a recorded wait for a free row (a Pending pod of a full quota), not a task for the owner
            return None
        row, added = taskqueue.add_row(root, "task", text, stuck_detail(root, goal, task, word), when, True)
        if added:
            drop(root, goal, task, word)
            say_row(root, row.id, goal, task, word)
            return row.id
        return None
    except Exception as e:  # noqa: BLE001  the loop never stops for a feed back
        try:
            say(LINE_FAILED % (goal, task, reason) + " " + why_failed(e))  # G-0714c (E40-03): one line with the real cause
        except Exception:  # noqa: BLE001
            pass
        return None


PLAN_FIX = {"plan_value": "make the plan value fit its record pattern, or fix the pattern, so a plan can be written"}


def feed_plan(root, goal, word, when):
    """G-0638 (R6): a plan that could not be made because a record value is outside its pattern becomes one queue row, the same
    way as a wait (`feed`). The title holds the goal id and a fixed word only: the field and value are in the loop's line.
    Returns the row id or None (a bad id, a row already open or closed, the cap of open rows). Never raises."""
    try:
        if not (isinstance(goal, str) and _ID[0].match(goal) and word in PLAN_FIX):
            return None
        text = "%s plan%s%s: %s" % (goal, MARK, word, PLAN_FIX[word])
        if len(text) > taskqueue.MAX_TITLE or "|" in text or closed_gap(root, text):
            return None
        if is_full(root) and taskqueue.find_open(root, "task", text) is None:
            return None
        row, added = taskqueue.add_row(root, "task", text, "Plan this gap as a task. Answering this queue item starts nothing.", when, True)
        if added:
            say("Gap queued: %s for goal %s plan (reason %s)" % (row.id, goal, word))
            return row.id
        return None
    except Exception:  # noqa: BLE001  the loop never stops for a feed back
        return None


def plan_waiting_rows(root) -> set:
    """G-0641 (R9, e2e29): the ids of the open gap rows whose goal of goal creation has a plan that waits (not approved, not refused, not
    stopped) and that no approved goal of the row works on. Such a row holds no slot: its plan waits for the owner, the plan lane or the
    panel, so its rounds cannot advance, and a slot held by it would hold the waiting tasks for ever (a parked job holds no worker slot).
    The goals that wait are bounded by the plan lane (`goalloop.MAX_OWNER_PLANS`). Reads only; never raises."""
    try:
        from umwayi import goalstate as gs
        rows = {r.id for r in taskqueue.open_tasks(root) if MARK in r.title}
        waiting, working = set(), set()
        if not rows:
            return set()
        for name in gs.list_goals(root):
            try:
                g = gs.read_goal(root, name)
            except UmwayiError:
                continue
            m = _ROW_OF.match(g["text"] if isinstance(g.get("text"), str) else "")
            if m is None or m.group(1) not in rows or g.get("stopped"):
                continue
            if g.get("approved"):
                working.add(m.group(1))
            elif not g.get("refused") and g.get("plan") is not None:  # G-0681c: a start that made no plan is no plan that waits
                waiting.add(m.group(1))
        return waiting - working
    except Exception:  # noqa: BLE001  no answer holds every row, as before
        return set()


def _held_all(root) -> list:
    free = plan_waiting_rows(root)
    return [r for r in taskqueue.open_tasks(root) if MARK in r.title and r.id not in free]


def held_rows(root) -> list:
    """The open gap rows that hold a slot of MAX_OPEN: a row whose plan waits holds none (`plan_waiting_rows`). G-0681c (e2e33: `7 of 5 gap rows
    are open`): rows whose waiting plan was approved or refused later come back to holding, so more than MAX_OPEN can be open; the OLDEST
    MAX_OPEN hold the slots and the others wait in line (bounded concurrency with a pending queue), so the count, the holders and the cap
    always agree. Raises what the queue raises."""
    return _held_all(root)[:MAX_OPEN]


MAX_WAITING = 5  # G-0677r: rows whose plan waits hold no slot, but they return to it when the plan is approved; at most this many exist besides the MAX_OPEN held ones


def is_full(root) -> bool:
    """G-0677r (e2e32: `8 of 5 gap rows are open`). True when MAX_OPEN rows hold a slot, or when the rows whose plan waits (they hold none, so
    a new gap still fits) have filled their own bound: five waiting rows that are approved later would otherwise hold ten slots. Raises what
    the queue raises."""
    held = _held_all(root)
    if len(held) >= MAX_OPEN:
        return True
    if not held:  # G-0702g (E36-16): no row holds a slot, so nothing is full: rows whose plan waits are bounded by the plan lane, and a refusal here read `0 of 5, held by none`
        return False
    return _total(root) >= MAX_OPEN + MAX_WAITING


def _total(root) -> int:
    return sum(1 for r in taskqueue.open_tasks(root) if MARK in r.title)


def blocked_by(root, row_title) -> int:
    """G-0652 (C1): how many tasks wait behind the gap row of this title: the unfinished tasks of the goal it names (nothing more of a
    halted goal starts until the row is built). At least 1 for a row of a goal, 0 for a title with no goal. Reads only; never raises."""
    try:
        from umwayi import goalstate as gs
        goal = str(row_title).split(" ", 1)[0]
        if not _ID[0].match(goal):
            return 0
        n = 0
        for task in gs.list_tasks(root, goal):
            t = gs.read_task(root, goal, task)
            if not t["dropped"] and t["state"] != "merged":
                n += 1
        return max(1, n)
    except Exception:  # noqa: BLE001  no answer keeps the old order
        return 0


BLOCKED_WORD = "gap_rows_blocked"
LINE_BLOCKED_MERGED = "Gap not queued for goal %s task %s (reason gap_rows_blocked): row %s already asks for the held rows to be freed."


def feed_blocked(root, goal, task, when):
    """G-0641 (R9): `Blocked, the panel cannot free it` is a gap in umwayi, so it is one queue task row (every gap becomes a queue task):
    the held rows could not be freed and the task still waits. The title holds ids and a fixed word, and has no `MARK`, so it holds no gap
    slot. One row per task, never fed again once it was closed. Returns the row id or None. Never raises."""
    try:
        if not (isinstance(goal, str) and _ID[0].match(goal) and isinstance(task, str) and _ID[1].match(task)):
            return None
        text = "%s %s %s: free a held gap row, or plan the wait as a task, so this task no longer waits" % (goal, task, BLOCKED_WORD)
        if len(text) > taskqueue.MAX_TITLE or "|" in text or MARK in text or closed_gap(root, text):
            return None
        if taskqueue.find_open(root, "task", text) is None:
            same = next((r for r in taskqueue.open_tasks(root) if BLOCKED_WORD in r.title), None)
            if same is not None:  # G-0681c (e2e33: Q-M0258 to Q-M0261 for four tasks of one jam): one open row per jam, not one per task
                if said_change(root, "merged %s %s" % (goal, task), same.id):  # G-0694b: said once per task and row, not each pass (`Q-M0204 row` x11)
                    say(LINE_BLOCKED_MERGED % (goal, task, same.id))
                return same.id
        row, added = taskqueue.add_row(root, "task", text, "Plan this gap as a task. Answering this queue item starts nothing.", when, True)
        if added:
            say("Gap queued: %s for goal %s task %s (reason %s)" % (row.id, goal, task, BLOCKED_WORD))
            return row.id
        return None
    except Exception:  # noqa: BLE001  the loop never stops for a feed back
        return None


COST_WORD = "cost"


def feed_cost(root, goal, task, when):
    """G-0677r (RC19): in shadow mode a task whose spend passed its budget is a gap in umwayi, so it is one queue task row (reason `cost`), as
    `feed_blocked` is. The row asks goal creation to plan the task smaller or its budget exact; it changes no budget and not the budget mode.
    Ids and a fixed word; no `MARK`, so it holds no gap slot. One row per task, never fed again once it was closed. Returns the row id or
    None (not shadow mode, a bad id). Never raises."""
    try:
        if not (isinstance(goal, str) and _ID[0].match(goal) and isinstance(task, str) and _ID[1].match(task) and shadow_on_root(root)):
            return None
        text = "%s %s %s: plan the task smaller, or its budget exact, so its spend stays inside it" % (goal, task, COST_WORD)
        if len(text) > taskqueue.MAX_TITLE or "|" in text or MARK in text or closed_gap(root, text):
            return None
        row, added = taskqueue.add_row(root, "task", text, "Plan this gap as a task. Answering this queue item starts nothing.", when, True)
        if added:
            say("Gap queued: %s for goal %s task %s (reason %s)" % (row.id, goal, task, COST_WORD))
            return row.id
        return None
    except Exception:  # noqa: BLE001  the loop never stops for a feed back
        return None


SELF_LIMIT_WORD = "self_limit"


def feed_self_limit(root, goal, task, when, tried, need, existed):
    """G-0716m (owner order 2026-12-27): a helper reported cannot (or asked with `NEED:`) while an option existed. One queue task row (reason
    `self_limit`) asks goal creation to put the option or the narrow read in the prompt or the brief. The row carries the helper's `Tried:` and
    `Need:` lines, cut and scrubbed, so the panel judge can say whether an option existed. It grants nothing. One row per task. Returns the
    row id or None (not shadow mode, a bad id). Never raises."""
    try:
        if not (isinstance(goal, str) and _ID[0].match(goal) and isinstance(task, str) and _ID[1].match(task) and shadow_on_root(root)):
            return None
        text = "%s %s %s: %s" % (goal, task, SELF_LIMIT_WORD, FIX[SELF_LIMIT_WORD])
        if len(text) > taskqueue.MAX_TITLE or "|" in text or MARK in text or closed_gap(root, text):
            return None
        from umwayi import scribe
        shown = [scribe.clean_line(x, root) or "(dropped)" for x in (("Tried: " + str(tried)[:150]) if tried else "Tried: (none shown)", "Need: " + str(need)[:150])]
        detail = ("Option existed: %s (proxy; the panel judge confirms from Tried and Need). %s. %s. Plan this gap as a task. Answering this "
                  "queue item starts nothing." % ("yes" if existed else "no", shown[0], shown[1]))
        row, added = taskqueue.add_row(root, "task", text, detail[:taskqueue.MAX_RECOMMENDATION], when, True)
        if added:
            say("Gap queued: %s for goal %s task %s (reason %s)" % (row.id, goal, task, SELF_LIMIT_WORD))
            return row.id
        return None
    except Exception:  # noqa: BLE001  the loop never stops for a feed back
        return None


RULE_BLOCK_WORD = "rule_blocks_tool"
RULE_BLOCK_WORDS = ("tool_blocked_by_rule", RULE_BLOCK_WORD)  # G-0717y (E44-15): the two producers of the gap row of one refused call; one of them is enough


def rule_block_row_exists(root, goal, task, own_word) -> bool:
    """G-0717y (E44-15, e2e44: one refusal of G-M0119 T-01 filed Q-M0454 (`tool_blocked_by_rule`, the free restart path) and 2.5 minutes later Q-M0455
    (`rule_blocks_tool`, the wait path)): True when the other producer already has a row (open or closed) for this goal and task. One row per refused call.
    Reads only; an unreadable queue says False (the old behaviour: the row is fed). Never raises."""
    try:
        for word in RULE_BLOCK_WORDS:
            if word == own_word:
                continue
            text = ("%s %s %s: plan how this task gets the tool a rule blocks, without changing the rule" % (goal, task, RULE_BLOCK_WORD)
                    if word == RULE_BLOCK_WORD else title(goal, task, word))
            if taskqueue.find_open(root, "task", text) is not None or closed_gap(root, text):
                return True
    except Exception:  # noqa: BLE001
        return False
    return False


def feed_rule_block(root, goal, task, when):
    """G-0671 (B26): a wait that stays with the user because a rule says No to a tool that is not a read is a gap in umwayi too, so it
    is one queue task row, as `feed_blocked` is (every gap becomes a queue task). It allows nothing: the rule and the wait stay as they
    were, and the row only asks goal creation to plan how this task gets its tool. Ids and a fixed word; no `MARK`, so it holds no gap
    slot. One row per task, never fed again once it was closed. Returns the row id or None. Never raises."""
    try:
        if not (isinstance(goal, str) and _ID[0].match(goal) and isinstance(task, str) and _ID[1].match(task)):
            return None
        text = "%s %s %s: plan how this task gets the tool a rule blocks, without changing the rule" % (goal, task, RULE_BLOCK_WORD)
        if len(text) > taskqueue.MAX_TITLE or "|" in text or MARK in text or closed_gap(root, text) or rule_block_row_exists(root, goal, task, RULE_BLOCK_WORD):
            return None
        row, added = taskqueue.add_row(root, "task", text, "Plan this gap as a task. Answering this queue item starts nothing.", when, True)
        if added:
            say("Gap queued: %s for goal %s task %s (reason %s)" % (row.id, goal, task, RULE_BLOCK_WORD))
            return row.id
        return None
    except Exception:  # noqa: BLE001  the loop never stops for a feed back
        return None


def open_count(root) -> int:
    """How many open gap rows hold a slot. An unreadable queue counts as full (nothing is fed into it)."""
    try:
        return len(held_rows(root))
    except (OSError, UmwayiError):
        return MAX_OPEN


def holders(root) -> str:
    """G-0616: the ids of the open gap rows that hold the slots, as `Q-0603, Q-0615`, so a wait for a free row names who holds it
    (method of a merge queue that shows which entry blocks the train). Reads only; never raises."""
    try:
        held = held_rows(root)
        words = ", ".join(r.id for r in held) or "none"
        if len(held) < MAX_OPEN and is_full(root):  # G-0702g (E36-16, E36-31): the refusal reads the total, so the line names the rows that make it
            free = plan_waiting_rows(root)
            waiting = [r.id for r in taskqueue.open_tasks(root) if MARK in r.title and r.id in free]
            words += " and %d rows whose plan waits (%s), %d of %d rows in all" % (len(waiting), ", ".join(waiting), _total(root), MAX_OPEN + MAX_WAITING)
        return words
    except Exception:  # noqa: BLE001
        return "unknown"


def diagnose(root, goal, task, reason) -> str | None:
    """Why a feedable wait has no open gap row: CLOSED (the same title went round goal creation and its row is closed, never fed again),
    FULL (MAX_OPEN rows are open), else NO_ROW (the row could not be written). None when the row is open. Reads only."""
    text = title(goal, task, reason)
    if taskqueue.find_open(root, "task", text) is not None:
        return None
    if closed_gap(root, text):
        return CLOSED
    try:
        return FULL if is_full(root) or older_waiter(root, goal, task, reason) else NO_ROW
    except (OSError, UmwayiError):
        return FULL


GAP_VOTE_REASONS = ("fix_cap", "leftover")  # the waits whose answer is a gap row (the same two words as `panelstep.GAP_REASONS`)
WORD_CANNOT_MOVE = "gap_slots_full"


def say_cannot_move_once(root, goal, task, out) -> bool:
    """G-0694b (e2e35 S3-03: `Vote skipped` x12 for one goal): say `cannot_move_line` once for this wait and state, across passes and programs
    (the record is a file, `said_change`); again only when the line or the holders change. G-0706c: the line names the true cause, not
    `held by none`. True when said. Never raises."""
    try:
        line = cannot_move_line(root, goal, task)
        if not said_change(root, "skip %s %s" % (goal, task), line + "|" + holders(root)):
            return False
        out(line)
        return True
    except Exception:  # noqa: BLE001
        return False


def cannot_move(root, goal, task) -> str | None:
    """G-0681c (RC-15, e2e33: G-M0065 was voted accept by two judges, then `waits for a free gap row`; `gap_slots_full` x4 in one slice): the word
    `gap_slots_full` when a vote on this wait could change nothing yet: the task waits for a gap row (`fix_cap`, `leftover`), the panel may
    answer it, its row is not open and every slot is held. Checked BEFORE the vote, so no judge run is spent. None for anything else. Reads only;
    never raises."""
    try:
        from umwayi import goalstate as gs
        reason = gs.read_task(Path(root), goal, task).get("reason")
        if reason not in GAP_VOTE_REASONS or not (feedable(reason) or shadow_cause(root, goal, task, reason)):
            return None
        if needsyou.owner_cause(root, goal, task, reason, shadow=shadow_on_root(root)) is not None and not shadow_cause(root, goal, task, reason):
            return None
        return WORD_CANNOT_MOVE if diagnose(root, goal, task, reason) == FULL else None
    except Exception:  # noqa: BLE001  a help: with a fault the vote is taken as before
        return None


def panel_holds(root, goal, task, reason) -> bool:
    """G-0681c (RB-06, e2e33: ten tasks `waited 24 h ... 24 h more, then it is denied` while the cap of gap rows was full, so no panel answer
    could be written): True when the panel works on the wait, so the timer must not deny it: its gap row is open (goal creation has it, and a
    row ends in at most 6 rounds or by the lease), or the panel recorded the wait for a free row and has used no more than MAX_FULL_PASSES
    passes. Both are bounded, so a wait is never held for ever. Reads only; never raises."""
    try:
        if feedable(reason) or reason in SHADOW_CAUSES.values():
            if taskqueue.find_open(Path(root), "task", title(goal, task, reason)) is not None:
                return True
            got = waits(root).get(_key(goal, task, reason))
            return bool(got and got["word"] == FULL and got["passes"] <= MAX_FULL_PASSES)
    except Exception:  # noqa: BLE001
        pass
    return False


def _key(goal, task, reason) -> str:
    return "%s %s %s" % (goal, task, reason)


def _blocker(root, goal, task, reason):
    """The key (`G T reason`) of the older live wait that goes first, or None. See `older_waiter`. Never raises."""
    try:
        from umwayi import goalstate as gs
        data = waits(root)
        mine = data.get(_key(goal, task, reason), {})
        mine_since = mine.get("since") if isinstance(mine.get("since"), int) else None
        for key, got in sorted(data.items(), key=lambda kv: (kv[1].get("since") if isinstance(kv[1].get("since"), int) else 0, kv[0])):
            parts = key.split(" ", 2)
            if key == _key(goal, task, reason) or len(parts) != 3 or got.get("word") != FULL or not isinstance(got.get("since"), int):
                continue
            if mine_since is not None and (got["since"], key) >= (mine_since, _key(goal, task, reason)):
                continue
            if gs.read_task(Path(root), parts[0], parts[1])["state"] not in ("needs owner", "failed"):
                continue
            if _unfed(root, parts, got):
                drop(root, *parts)  # G-0694b (S3-02, S2-02): a wait that can never be fed holds no line
                continue
            return key
    except Exception:  # noqa: BLE001  no answer: the old order
        pass
    return None


def older_waiter(root, goal, task, reason) -> bool:
    """G-0681c (RB-26): True when another task has waited longer for a free gap row (`take` stamps `since`, the first pass of its wait) and still
    waits (its task needs the owner or failed). A freed slot goes to the OLDEST waiting task first, as a ticket queue serves its oldest ticket
    and as a work queue ages its items so none starves. A task that has no record yet is the newest. Reads only; never raises."""
    return _blocker(root, goal, task, reason) is not None


def behind(root, goal, task, reason) -> str | None:
    """G-0705h (E37-02): `G T (word)` of the older wait that a refusal waits behind, or None. Names the true cause of a refusal when no row holds a slot."""
    key = _blocker(root, goal, task, reason)
    if key is None:
        return None
    return "%s %s (%s)" % tuple(key.split(" ", 2))


WAIT_BEHIND = "waits behind older %s, which is fed first"
WAIT_NEXT = "waits for the next pass to take it (no gap row is held and no older wait is ahead)"
WAIT_FULL = "waits for a free gap row (%d of %d open, held by %s)"


def wait_clause(root, goal, task, word) -> str:
    """G-0706c (E37-02): the one sentence that says WHY a task waits for a gap row, so no line prints `0 of 5 open, held by none` beside a refusal.
    A full table names its holders; no full table and an older wait ahead names that wait (head of line, `behind`); neither is the next pass
    (the refusal was a moment ago). Fixed words, ids and numbers. Reads only; never raises."""
    try:
        if not is_full(root):
            older = behind(root, goal, task, word)
            return WAIT_BEHIND % older if older else WAIT_NEXT
        return WAIT_FULL % (open_count(root), MAX_OPEN, holders(root))
    except Exception:  # noqa: BLE001  a notice never fails for this
        return WAIT_FULL % (MAX_OPEN, MAX_OPEN, "unknown")


def cannot_move_line(root, goal, task, word=None) -> str:
    """G-0706c (E37-02): the `Vote skipped` line of a wait whose vote can change nothing yet, with the true cause (`wait_clause`). The word is the
    task's own reason unless given. Never raises."""
    try:
        if word is None:
            from umwayi import goalstate as gs
            try:
                word = gs.read_task(Path(root), goal, task).get("reason") or ""
            except Exception:  # noqa: BLE001  no record of the task: the table alone says it
                word = ""
        clause = wait_clause(root, goal, task, word)
        tail = "that wait is fed or skipped" if clause.startswith("waits behind") else "the next pass takes it" if clause == WAIT_NEXT else "a slot frees"
        return "Vote skipped: goal %s task %s %s. It is voted when %s." % (goal, task, clause, tail)
    except Exception:  # noqa: BLE001
        return "Vote skipped: goal %s task %s waits for a gap row. It is voted when a slot frees." % (goal, task)


def _unfed(root, parts, got) -> bool:
    """G-0694b (e2e35 S3-02, S2-02: `0 of 5 open, held by none` to the end of the run, the oldest record never got a row and held the line for
    every newer wait): True when this older wait cannot go first, so it must not hold the line: its own row title was closed (it is never fed
    again, `closed_gap`), or no row holds a slot and it has been taken PASSES_BEFORE_PARK times and still has none (aging: a ticket that is called
    with a free window and does not come forward loses its place; the wait is not deleted, it is fed when its own pass runs). Never raises."""
    try:
        if closed_gap(root, title(parts[0], parts[1], parts[2])):
            return True
        if held_rows(root):
            return False
        last = got.get("last") if isinstance(got.get("last"), int) else got.get("since")
        # G-0705h (E37-02): a head that is not taken again within WAIT_STALE_S loses its place at once (head of line blocking: a consumer that
        # does not come forward within its timeout is skipped, as a visibility timeout returns a message); it stays recorded
        return got.get("passes", 0) >= PASSES_BEFORE_PARK or int(time.time()) - last > WAIT_STALE_S
    except Exception:  # noqa: BLE001  no answer: the old order
        return False


def waits(root) -> dict:
    """The record of the waits the panel took: key `G T reason` -> {word, passes, tip}. Unreadable or wrongly shaped: no record."""
    try:
        data = json.loads(fsutil.read_regular(Path(root) / FILE, MAX_FILE + 1).decode("utf-8"))
    except (OSError, UmwayiError, ValueError):
        return {}
    ok = isinstance(data, dict) and all(
        isinstance(k, str) and isinstance(v, dict) and v.get("word") in WORDS and isinstance(v.get("passes"), int)
        and not isinstance(v.get("passes"), bool) and isinstance(v.get("tip", ""), str) for k, v in data.items())
    return dict(data) if ok else {}


def _save(root, data) -> bool:
    try:
        (Path(root) / FILE).parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(Path(root) / FILE, (json.dumps(data, sort_keys=True) + "\n").encode("utf-8"), mode=0o600)
        return True
    except (OSError, UmwayiError):
        return False


def take(root, goal, task, reason, word, tip=None) -> int | None:
    """Record that the panel took this wait for `word`, and count one more pass. Returns the passes, or None when it could not be written
    (then the wait is not hidden from the owner). A tip, when given, is the main tip of the last retry."""
    if word not in WORDS:
        return None
    data = waits(root)
    old = data.get(_key(goal, task, reason), {})
    passes = old.get("passes", 0) + 1 if old.get("word") == word else 1
    since = old.get("since") if old.get("word") == word and isinstance(old.get("since"), int) and not isinstance(old.get("since"), bool) else int(time.time())
    data[_key(goal, task, reason)] = {"word": word, "passes": min(passes, 10000), "tip": tip if tip is not None else old.get("tip", ""), "since": since, "last": int(time.time())}
    return passes if _save(root, data) else None


# G-0666d (e2e31): five gap rows held every slot, 20 goals waited for a free row, each row waited for goal creation and goal creation waited
# for a vote that had one judge. A row with no progress held its slot for ever. Method copied from a work queue with a dead letter queue
# (Amazon SQS `maxReceiveCount`, Sidekiq retries): an item that is taken again and again with no change is parked after a fixed number of
# tries, visibly, and it holds no worker slot. Nothing is deleted: the row is closed with a fixed word, stays in the closed list and is
# never fed again (`closed_gap`). A round is ROUND_S seconds; a row that shows the same state for ROUNDS_BEFORE_PARK rounds (3: half of the
# 6 rounds a live row gets, so at least 30 minutes) is parked. The number is an owner choice and may be replaced.
STALE_FILE = ".umwayi/gap-stale.json"
ROUNDS_BEFORE_PARK = 3
ROUND_S = 600  # the same number as `roundloop.ROUND_WAIT_S` (a test pins it); this module imports no roundloop
OLD_ROW_S = 86400  # G-0677r (e2e32): a row first seen a day ago that still shows no work is parked at once, not after three rounds of this slice
PARK_WORDS = ("gap_goal_missing", "gap_goal_halted", "gap_no_progress", "gap_wait_cycle")  # G-M0137: gap_wait_cycle closes a row whose own goal waits for a free row
LINE_PARKED = "Gap row %s parked (%s): no progress for %d min over %d passes, so its slot is free. The row stays listed as closed and is not fed again."
# G-0686b (e2e34 R1-15, R1-17, R3-03: five rows held every slot for 19 passes, because `LEASE_S` of 3600 s is longer than a slice of about 2500 s and a
# plan made anywhere reset the rounds): a pass is counted too. A pass is at least PASS_S s after the last counted one (the sweep runs once for each
# waiting task, so many calls in one pass count once). A row whose own state (not the plans made for other rows) shows no change for
# PASSES_BEFORE_PARK passes is parked. Method of a queue with a max receive count (SQS `maxReceiveCount`): the count is of deliveries, not of clock time.
PASS_S = 60
PASSES_BEFORE_PARK = 8
WAIT_STALE_S = 300  # G-0705h: an older wait that no pass took for this long, while no row holds a slot, does not hold the line
# G-0694b (e2e35 S3-03: 11 rows parked after 8 passes before goal creation, which takes 3 rows a pass, reached them): a row ages only while it is
# among the first DELIVER_WINDOW rows goal creation picks next (`goal._next_row` order). SQS counts `maxReceiveCount` in deliveries: a message
# that was never delivered has count 0. Linux CFS and Kubernetes priority with aging give every item its turn; a row behind the window waits
# unaged, then moves to the front, so none starves and none is held for ever.
DELIVER_WINDOW = 3


def _whole(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


# G-0711b (E38-53): the deadline of a whole row. `ROW_SLICES` slices of `row_slice_seconds()` from the first time the row was seen, or at once
# when the task it names is merged. The driver sets UMWAYI_SLICE_SECONDS; with no value the e2e slice (2600 s) stands.
ROW_SLICES = 2
DEFAULT_SLICE_S = 2600
AGED_WORD, MERGED_WORD = "gap_row_aged", "gap_task_merged"
AGE_FILE = ".umwayi/gap-row-age.json"
LINE_AGED = "Gap row %s parked (%s): it waited %d min, the limit is %d min (2 slices), so its slot is free. The row stays listed as closed and is not fed again."


def row_slice_seconds() -> int:
    """The slice length in seconds from UMWAYI_SLICE_SECONDS, else DEFAULT_SLICE_S. Never raises."""
    try:
        import os
        n = int(os.environ.get("UMWAYI_SLICE_SECONDS", ""))
        return n if 60 <= n <= 23 * 3600 else DEFAULT_SLICE_S
    except ValueError:
        return DEFAULT_SLICE_S


def row_age(root, row_id, now) -> int:
    """Seconds since the row was first seen open; the first sight is recorded now. 0 when the record cannot be written. Never raises."""
    try:
        path = Path(root) / AGE_FILE
        try:
            data = json.loads(fsutil.read_regular(path, MAX_FILE + 1).decode("utf-8"))
        except (OSError, UmwayiError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        born = data.get(row_id)
        if not _whole(born):
            data[row_id] = born = int(now)
            path.parent.mkdir(parents=True, exist_ok=True)
            fsutil.atomic_write(path, (json.dumps(data, sort_keys=True) + "\n").encode("utf-8"), mode=0o600)
        return max(0, int(now) - born)
    except Exception:  # noqa: BLE001
        return 0


def row_age_forget(root, keep) -> None:
    """Drop the age records of rows that are not in `keep`. Never raises."""
    try:
        path = Path(root) / AGE_FILE
        data = json.loads(fsutil.read_regular(path, MAX_FILE + 1).decode("utf-8"))
        if isinstance(data, dict) and any(k not in keep for k in data):
            fsutil.atomic_write(path, (json.dumps({k: v for k, v in data.items() if k in keep}, sort_keys=True) + "\n").encode("utf-8"), mode=0o600)
    except Exception:  # noqa: BLE001
        pass


def stale_age(root, row_id, now) -> tuple:
    """G-0686b: (minutes since the row was first seen with no work, passes counted) for the parking line, so it says time and passes, not
    rounds. (0, 0) when the record cannot be read. Never raises."""
    try:
        got = json.loads(fsutil.read_regular(Path(root) / STALE_FILE, MAX_FILE + 1).decode("utf-8"))[row_id]
        return max(0, (int(now) - int(got["born"])) // 60), int(got.get("passes", 0))
    except Exception:  # noqa: BLE001
        return 0, 0


def stale_rounds(root, row_id, sig, now, psig=None) -> int:
    """Count one more round of no change for an open gap row and return the rounds so far (0 when the state changed or the
    first time it is seen). `sig` is the fixed text of the state of the row. G-0686b: `psig` is the part of it that is the row's own (not the
    plans made for other rows); each PASS_S s of it unchanged is one pass, and PASSES_BEFORE_PARK passes count as ROUNDS_BEFORE_PARK rounds.
    Never raises; an unwritable record counts 0."""
    try:
        psig = sig if psig is None else psig
        path = Path(root) / STALE_FILE
        try:
            data = json.loads(fsutil.read_regular(path, MAX_FILE + 1).decode("utf-8"))
        except (OSError, UmwayiError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        old = data.get(row_id) if isinstance(data.get(row_id), dict) else {}
        born = old.get("born") if isinstance(old.get("born"), int) and not isinstance(old.get("born"), bool) else int(now)
        if old.get("psig") != psig or not _whole(old.get("passes")) or not _whole(old.get("plast")):
            passes, plast = 0, int(now)
        elif int(now) - old["plast"] >= PASS_S:
            passes, plast = min(old["passes"] + 1, 1000), int(now)
        else:
            passes, plast = old["passes"], old["plast"]
        if old.get("sig") != sig or not isinstance(old.get("rounds"), int) or not isinstance(old.get("last"), int):
            data[row_id] = {"sig": sig, "rounds": 0, "last": int(now), "born": born}
        elif int(now) - old["last"] >= ROUND_S:
            data[row_id] = {"sig": sig, "rounds": min(old["rounds"] + 1, 1000), "last": int(now), "born": born}
        else:
            data[row_id] = dict(old, born=born)
        data[row_id].update(psig=psig, passes=passes, plast=plast)
        if int(now) - born >= min(OLD_ROW_S, LEASE_S) or passes >= PASSES_BEFORE_PARK:  # G-0681c: the lease; G-0686b: the passes
            data[row_id]["rounds"] = max(data[row_id]["rounds"], ROUNDS_BEFORE_PARK)
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, (json.dumps(data, sort_keys=True) + "\n").encode("utf-8"), mode=0o600)
        return data[row_id]["rounds"]
    except Exception:  # noqa: BLE001  no record is no round
        return 0


LEASE_S = 2 * ROUNDS_BEFORE_PARK * ROUND_S  # G-0681c: a row that shows no work for this long is parked whatever else changed (a lease: the holder must renew it)


LINE_NO_PR = "In review with no open pull request: goal %s task %s is not waited for."  # N38
LINE_WAITS = "Gap rows wait with no count: %s of %s is in review, so the loop waits for its checks or for the one pull request slot, not for a gap row. No pass is counted against the rows meanwhile."


def stale_wait(root, row_id, now) -> None:
    """N25 (Q-1910 task A, e2e55: Q-M0627, Q-M0628, Q-M0592 parked `gap_goal_halted` after about 10 minutes over 8 passes while the run only waited for CI
    of its own pull request): a pass in which the loop waits on a pull request's checks is no pass of no progress. The record of the row is moved
    to now: the time since its last count is not counted, as a work queue does not count a delivery that the consumer holds for an external reply
    (SQS visibility timeout). A row with no record keeps none. Never raises."""
    try:
        path = Path(root) / STALE_FILE
        data = json.loads(fsutil.read_regular(path, MAX_FILE + 1).decode("utf-8"))
        old = data.get(row_id) if isinstance(data, dict) else None
        if not isinstance(old, dict) or not all(_whole(old.get(k)) for k in ("born", "last", "plast")):
            return
        gap = max(0, int(now) - max(old["last"], old["plast"]))
        old.update(born=old["born"] + gap, last=int(now), plast=int(now))
        fsutil.atomic_write(path, (json.dumps(data, sort_keys=True) + "\n").encode("utf-8"), mode=0o600)
    except Exception:  # noqa: BLE001
        pass


WAIT_FILE = ".umwayi/gap-wait.json"
WAIT_CAP_S = LEASE_S  # N-27: a wait for the checks or the slot of one pull request counts for no row for at most this long (the lease of a row)
LINE_WAIT_CAP = ("Gap rows wait no longer: %s of %s has been in review for %d minutes, over the cap of %d minutes, so the passes count again "
                 "(a pull request stuck in review must not hold every gap row and the lease of the loop).")


def wait_over(root, key, now) -> tuple:
    """N-27 (Q-1905, the G-0666d deadlock shape: a pull request stuck in review for hours kept every gap row unparked and the lease never ended).
    (over, minutes): over is True when the same wait (`key`, the in-review tasks) has lasted WAIT_CAP_S or more. The first call of a wait writes its
    start; a different key is a new wait and starts again. As a Kubernetes lease holds a lock for its duration only (`leaseDurationSeconds`), the
    exemption of `stale_wait` is bounded. Never raises; an unreadable record is a new wait."""
    try:
        path = Path(root) / WAIT_FILE
        try:
            data = json.loads(fsutil.read_regular(path, MAX_FILE + 1).decode("utf-8"))
        except (OSError, UmwayiError, ValueError):
            data = {}
        k = json.dumps(key, sort_keys=True)
        if not isinstance(data, dict) or data.get("key") != k or not _whole(data.get("since")) or int(now) < data["since"]:
            data = {"key": k, "since": int(now)}
            path.parent.mkdir(parents=True, exist_ok=True)
            fsutil.atomic_write(path, (json.dumps(data, sort_keys=True) + "\n").encode("utf-8"), mode=0o600)
        age = int(now) - data["since"]
        return age >= WAIT_CAP_S, age // 60
    except Exception:  # noqa: BLE001
        return False, 0


def wait_clear(root) -> None:
    """N-27: no pull request waits, so the next wait starts its cap again. Never raises."""
    try:
        path = Path(root) / WAIT_FILE
        if path.exists():
            path.unlink()
    except Exception:  # noqa: BLE001
        pass


def stale_clear(root, row_id) -> None:
    """G-0681c: forget the record of a row that works (a goal of it waits, runs or is merged), so its lease starts again when it stalls. Never raises."""
    try:
        path = Path(root) / STALE_FILE
        data = json.loads(fsutil.read_regular(path, MAX_FILE + 1).decode("utf-8"))
        if isinstance(data, dict) and row_id in data:
            data.pop(row_id)
            fsutil.atomic_write(path, (json.dumps(data, sort_keys=True) + "\n").encode("utf-8"), mode=0o600)
    except Exception:  # noqa: BLE001
        pass


def stale_forget(root, keep) -> None:
    """Drop the records of rows that are not in `keep` (closed or gone). Never raises."""
    try:
        path = Path(root) / STALE_FILE
        data = json.loads(fsutil.read_regular(path, MAX_FILE + 1).decode("utf-8"))
        if isinstance(data, dict) and any(k not in keep for k in data):
            fsutil.atomic_write(path, (json.dumps({k: v for k, v in data.items() if k in keep}, sort_keys=True) + "\n").encode("utf-8"), mode=0o600)
    except Exception:  # noqa: BLE001
        pass


# Q-1877 (e2e51 lines 299, 304, 435, 450): a row parked `gap_goal_halted` stayed closed after its goal had a task running again, while the
# failed task of it waited for a gap row that was never fed. Method of a dead letter queue (SQS redrive, Kubernetes job requeue): a parked item
# goes back to the queue once its cause is gone, and only once, so a row cannot flap. The park word is kept here, because queue.md keeps no reason.
PARKED_FILE = ".umwayi/gap-parked.json"
RELEASE_WORD = "gap_goal_halted"
LINE_RELEASED = "Gap row %s released: its goal %s is no longer failed but task %s still is, so the row is open again (one release for each row)."


def _parked_read(root) -> dict:
    try:
        data = json.loads(fsutil.read_regular(Path(root) / PARKED_FILE, MAX_FILE + 1).decode("utf-8"))
    except (OSError, UmwayiError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def parked_note(root, row_id, word) -> None:
    """Q-1877: remember the word a gap row was parked with (kept once released rows too, so each row is released once). Never raises."""
    try:
        data = _parked_read(root)
        data[row_id] = {"word": word, "released": False}
        path = Path(root) / PARKED_FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, (json.dumps(data, sort_keys=True) + "\n").encode("utf-8"), mode=0o600)
    except Exception:  # noqa: BLE001
        pass


def parked_releasable(root) -> list:
    """Q-1877: ids of rows parked with RELEASE_WORD that were not released yet. Never raises."""
    try:
        return sorted(k for k, v in _parked_read(root).items() if isinstance(v, dict) and v.get("word") == RELEASE_WORD and not v.get("released"))
    except Exception:  # noqa: BLE001
        return []


def parked_released(root, row_id) -> None:
    """Q-1877: mark a row as released: it is never released again. Never raises."""
    try:
        data = _parked_read(root)
        if isinstance(data.get(row_id), dict):
            data[row_id]["released"] = True
            fsutil.atomic_write(Path(root) / PARKED_FILE, (json.dumps(data, sort_keys=True) + "\n").encode("utf-8"), mode=0o600)
    except Exception:  # noqa: BLE001
        pass


def tip_of(root, goal, task, reason) -> str:
    """The main tip of the last retry the panel made for this wait, or an empty text."""
    return waits(root).get(_key(goal, task, reason), {}).get("tip", "")


def drop(root, goal, task, reason) -> None:
    """Forget the record of a wait (its row is open, or the task left `needs owner`)."""
    data = waits(root)
    if data.pop(_key(goal, task, reason), None) is not None:
        _save(root, data)


def failed_wait(root, goal, task, word):
    """G-0674b (e2e31 B20): (word, passes) of the wait that `feed_failed` recorded for a failed task (`word` is `failed_REASON`) while no gap row was
    free, or None. `panel_wait` does not serve it: a `failed_` word is not one the panel answers, so its `feedable` gate refuses it, and
    this wait is the loop's own record, not a panel answer. The diagnosis must still be the recorded word. Reads only; never raises."""
    try:
        got = waits(root).get(_key(goal, task, word))
        if not got or diagnose(root, goal, task, word) != got["word"]:
            return None
        return got["word"], got["passes"]
    except Exception:  # noqa: BLE001  a notice never fails for this
        return None


def panel_wait(root, goal, task, reason, environ=None):
    """(word, passes) when the panel took this wait and it still holds (the diagnosis is the recorded word). The panel drops the record when
    it could not go on (a closed gate), so then the owner is told, as before. Reads only; never raises."""
    try:
        if not (feedable(reason) and needsyou.enabled(environ) and needsyou.owner_cause(root, goal, task, reason) is None):
            return None
        got = waits(root).get(_key(goal, task, reason))
        if not got or diagnose(root, goal, task, reason) != got["word"]:
            return None
        return got["word"], got["passes"]
    except Exception:  # noqa: BLE001  a notice never fails for this
        return None
