"""The goal loop: repeats passes that watch merges, publish a ready task and start the next task until it is stopped.

G-0052 T-03: `umwayi goal loop G-0007`, the goal loop.

The loop repeats passes until it is stopped. Each pass does these steps, in this order, and nothing else:

  1. the halt check: the kill switch and the goal's own stop (a stop ends the loop at once, before any other step);
  2. the guard of W19.1, as `goal run` calls it;
  3. observe merges: the read-only question `git merge-base --is-ancestor` for each task in review (`goalrun.observe_merges`),
     and the housekeeping of every goal command that writes (repair, expired approvals, a lost supervisor);
     Then (G-0136), an open pull request on the branch of a task in review with no publish record is recorded for that
     task and said in one line, so the steps below treat it as one that umwayi opened. Nothing is written to GitHub;
  4. publish a ready task when the slot is free: when `origin` is one GitHub repo, a task is in review with no draft pull
     request, and no pull request is open, `goal.auto_publish` pushes it and opens a DRAFT pull request, still asking the
     `goal_publish` rule; while a pull request is open (or the list cannot be read) nothing is pushed and one line says so;
     (Q-0543) when the push says the merge of main conflicts, one fix try (`goalrun.run_merge_try`) has a builder merge
     main by hand on the task's own branch, once for a task and tip, before the owner is asked; a head already asked
     about is skipped with one line;
     Then (G-0081), when GitHub says the one open published pull request is CONFLICTING, `goalpush.merge_open` merges
     main into its branch, runs the task's checks and publishes it, or one queue row asks the owner. It runs under
     `goal.repair.lock`, never two at once. (G-0102, G-0568) It also takes the shared run lock and the lock of
     the repaired task (`_repair_locks`), so it works beside builds of other tasks;
     (G-0127) when `merge_open` ends with `conflict`, one fix try (`goalrun.run_merge_try`) has a builder merge main by
     hand. The owner is asked only when that try fails. It needs the lock of its task, so it waits while a run of that task holds it;
     (G-0114) that merge, and the CI fix try of step 7, is one repair try of at most `REPAIR_S` seconds for a head of
     the pull request, or `REPAIR_BUILDER_S` seconds when the try starts a builder (muse try 5, step 8). Whether a new
     task then starts is asked in step 8;
     Then (G-0131), when that one open published pull request is still a draft and no check of it is queued or running,
     `goalpr.mark_ready` marks it ready once (the command is named there, not here), so that CI starts. It needs a Yes of the `goal_publish` rule and
     the kill switch off;
  5. the end check: a task that failed or was stopped, or a goal whose every task is merged, ends the loop;
  6. the owner gate: a task that needs the owner starts no work; the loop prints which goal and task wait and waits;
  7. (G-0077, `umwayi/goalci.py`) read the CI of the one open published pull request: rerun a failed shard once, then
     note a flake, or start a fix try on that task's branch. (G-0090) When a fix try passed and the pull request does
     not have its tip yet, `goal.publish` pushes it there first, once for that tip. After either, steps 1, 5 and 6 are
     looked at again and the pass goes on;
  8. (G-0149) start no new task while the one open published pull request conflicts with main or has a failed CI run
     on its head (`goalci.start_block`, asked after the repair tries of the pass). One line for each head says so.
     Else run the next runnable task: the same pick, budget check and run as the refill of `goal run`, when at most one
     finished task (in review, with no draft pull request) waits to be published, counted over every goal that is not
     stopped. So two waiting tasks stop new starts, and one line says so. A logbook view that cannot be read stops new
     starts too. Before the task starts (G-0084, `umwayi/goalsync.py`) the root's clean `main` is fast-forwarded to a
     freshly fetched `origin/main`, or one line says why not; after a move the guard runs again.
  9. (G-0134) keep work waiting: when fewer than two approved tasks are queued and no plan waits for approval, call
     `goal.next_goal` once in this run of the loop, with the guide and plan budget recorded for the goal. It also runs in
     the pass that finds every task merged, before the loop ends. The loop never approves the plan (`_keep_ready`).
   (Muse try 6, step 3, Q-0554) when a pass ends with no task started and no pull request open, the plan lane starts
   goals from the next open queue task rows until three plans or runnable goals exist (`_fill_ready`), only rows of
   the module the root's `main-goal.md` names when it names one, within the plan budget that exists. The repair
   (2026-12-15): a plan the panel sent to the owner no longer counts as kept and no longer stops the planning; the
   lane still holds while a plan waits for the panel, and plans nothing new once five plans wait for the owner.

(G-0135) A pass that is about to wait first updates `main` again (`goalsync.take_main_idle`: nothing while a helper, a
publish or a repair is going). When `main` moved, here or before an earlier start of this loop, the loop says one line and
ends with `RESTART`; `goal.loop` then names the command that starts it again, on the new code. A `main` that cannot be
fast-forwarded is only said in a line.

(G-0256, queue rows Q-0187 and Q-0202) Before step 5, a failed task that has fix tries left gets one by itself
(`_retry_failed`: the same `goal fix G T --run` the owner would type), one in a pass. After the third failed try the
task needs the owner (`fix_cap`), as before. A try that could not start is not asked for again in the same run of the
loop, and the failed task then ends the loop as before. (Q-0201) Before a wait the loop says one list of what waits for
the owner, each with its command, again only when the list changed (`waiting_for_owner`).

(G-0256) SIGUSR1 asks the loop to end after the work in hand: the pass that is going ends as it would (a running task
reaches its own end), the halt check of the next pass or of the next second of a wait then ends the loop with 0 and one
line. A starter outside the goal system uses it so that its time limit cuts no task in the middle.

Waiting happens only for the owner: for an answer at a gate, or for a merge while no task may start.
A wait is `wait_s` seconds, in slices of one second that look for a stop, so a stop or the kill switch ends the loop within
one second of the wait and within the next pass otherwise. Nothing is slept between two passes that did work.

What it never does: merge a pull request, or push by itself (a push stays with `goal.auto_publish`,
`goal.publish` and `goalpush.merge_open`, all under the `goal_publish` rule). The only pull request it marks ready is its
own open draft, as in step 4. It starts no process of its own; `goalrun` starts the helpers
and repo tools, `goalgit`, `goalsync` and `goalpush` start git and `goalpr` starts `gh`.

Exit codes, never 1: 0 the loop was stopped (the goal stopped, Ctrl-C) or the goal is done (every task merged); 2 a task
failed or was stopped, a record could not be read or written, or the goal has no approved plan; 3 Ask me first (the kill
switch, the guard, a rule or the budget refused a start); 64 usage (a bad goal id, a bad `--wait-seconds`). `run_loop`
also returns `RESTART` (75); the command never exits with it: `goal.loop` names the command to start again and exits 3.

`goal loop all` (G-0076) runs the same passes over every approved goal that is not stopped, with these differences. A goal's
stop does not end the loop: the goal is left out from the next pass. Step 4 publishes at most one task. A failed or stopped
task halts only its own goal: nothing more of that goal starts and the others go on. A task that needs the owner halts
only its own goal too (the owner, 2026-12-13: one task that waited for an answer kept three approved tasks of another
goal idle for hours); the line says which goal waits and that the others go on. Records that cannot be read still hold
every start. The loop ends with 2 when only halted goals remain and with 0 when every task is merged (also when
there is no approved goal that is not stopped). In the build lane, only halted goals is exit 0: the plan lane plans the next
work (Q-0322).
"""

from __future__ import annotations

import contextlib
import dataclasses
import os
import re
import shutil
import signal
import sys
import threading
import time

from umwayi import budget, fsutil, goal as gl, goalci, goalclaim, goalcombine, goalconflict, goaldraw, goalfiles, goallog, goalpacket as gp, goalpr, goalpush, goalrun as gr, goalstate as gs, goaltree, logbook, logwrite, loopspend, rowpass, treedraw, treesync
from umwayi import finish, goalnever, needsyou, refusalnote, saidmemo
from umwayi import goalbranch, goalfix, goalsync, guidance, kill, rolerotation, roleseats, rules, taskqueue, trouble, units, goalwindow
from umwayi.errors import ConfigError, UmwayiError, UsageError

OK, NO, ASK = gl.OK, gl.NO, gl.ASK
ALL = "all"  # the one word that stands for every approved goal that is not stopped
DEFAULT_WAIT_S = 60
MAX_WAIT_S = 3600
REPAIR_S = 120  # G-0114: the longest one repair try of a pull request may take, with no builder
REPAIR_BUILDER_S = gr.REPAIR_BUILDER_S  # step 8 (muse try 5): a repair try that starts a builder may take this long
NOTE_MEMORY_PASSES = 4  # G-0612: a loop line is said again only when it was in none of this many passes before
OWNER_LIST_AGAIN_S = 3600  # the owner list is said again after this long, also when it did not change
# G-0256: SIGUSR1 asks the loop to end after the work in hand: a running task goes to its own end, then nothing more starts.
# A starter outside the goal system sends it before its time is up, so no task is cut in the middle.
_DRAIN = threading.Event()
DRAIN_LINE = "Loop: asked to end after the work in hand (SIGUSR1). The goal loop ends. Nothing more starts."


@contextlib.contextmanager
def _drain_signal():
    sig = getattr(signal, "SIGUSR1", None)
    if sig is None or threading.current_thread() is not threading.main_thread():
        yield
        return
    old = signal.signal(sig, lambda *_a: (_DRAIN.set(), gr.END_ASK.set(), roleseats.release_standby()))  # G-0706a (NEW-C-02): the end ask also releases a paused build (`goalrun.END_ASK`)
    try:
        yield
    finally:
        signal.signal(sig, old)
MIN_QUEUED = 2  # G-0134: with fewer approved tasks waiting to be built, the loop asks for one plan
MAX_READY_PLANS = 3  # muse try 6, step 3 (Q-0554): the plan lane keeps this many plans, or goals with a runnable task
READY_PLANS_ENV = "UMWAYI_MAX_READY_PLANS"  # a whole number of 1 or more changes the count above; anything else keeps it
MAX_OWNER_PLANS = 5  # the step 3 repair (2026-12-15): at most this many plans that wait for the owner may exist; at that number the lane plans nothing new
MAX_COVERED = 3  # planning runs in one loop run when the guide keeps finding its queue task already done
_NO_ROW = "queue.md has no open task row"  # how `goal next` starts its refusal when there is nothing to plan
MAX_WAITING = 1  # G-0132: the most finished, unpublished tasks of one goal beside which a new task of it still starts
# The owner, 2026-12-13 (pull request 393 held G-0179 and G-0180): the limit above is for one goal, whose tasks are
# stacked on each other. Another goal starts from main and is not held by it. This is the most finished, unpublished
# tasks of all goals together beside which any task still starts: pull requests are opened one at a time, so more
# branches than this would only grow old against main.
MAX_WAITING_ALL = 4
SOON_S, SOON_SPREAD = 2, 7  # scan 9: the short wait after a busy lock is 2 to 8 seconds, by the process id
PUBLISH_WAIT_MAX = 32   # scan 8: the longest wait, in passes, before a task that could not be published is tried again
MAIN_MERGE_MAX = 3  # muse try 6, step 8: the most merges of main tried for one pull request in one day
LINE_OWN_LANE = "Loop: the fix try of goal {g} task {t} waits: another lane of this loop works on it, so it is not touched. It is asked for again after a wait."  # G-0689b (R1-21)
RETRY_BUSY_MAX = 6      # scan 7: how often a fix retry that met a busy lock is asked for again (2, 4 ... 64 passes apart)
PLAN_AGAIN_PASSES = 10  # scan 11: passes after a call of `goal next` before the need for a plan is looked at again
PLAN_AGAIN_MAX = 120    # the longest such wait, in passes
NO_NEW_LINE = "Loop: no new task starts in this pass; the loop starts again after the panel step"  # G-0491: a drain that came in the middle of a pass
# G-0501 (e2e thirteen: a loop started with 732 s left began a task build at once; the driver ended it 60 s later and the build,
# 11 minutes of builder time, was lost). As a scheduler does not dispatch a job whose time slice is nearly over, no task build starts
# when fewer seconds than this are left before the loop's deadline. A build needs at least 15 minutes to finish, or to be cut at a clean
# point by the drain. The driver names the seconds left at the start of the loop (LEFT_ENV); a loop started by hand names none.
# G-0694a (e2e35 S3-12, S1-09: 864 and 846 s left stopped every new build and fix try while the real runs of the slice took 51 to 403 s,
# so 9 answered tasks waited and the lanes sat idle): the flat floor is 420 s, above the longest run measured in that log (403 s). Once
# the loop has seen ADAPT_MIN_RUNS runs end in this slice, the floor is the median of their times, never below ADAPT_FLOOR_S. As Slurm
# backfill uses the run times it measured, not a fixed guess. The median of the e2e35 runs (51, 61, 65, 124, 125, 153, 230, 403 s) is 124 s.
MIN_BUILD_START_S = 420
ADAPT_MIN_RUNS = 3
ADAPT_FLOOR_S = 120
# Q-1324 (e2e30: 569 s were left, the floor was a flat 900 s for every task): a task whose files are all docs or tests is built and tested
# in much less time and merges on green, so it fits a shorter floor. As Slurm backfill starts a short job in a gap a long job cannot use.
SHORT_BUILD_START_S = 240  # G-0694a: 540 before, in step with the flat floor
SHORT_PREFIXES = ("docs/", "docs-parts/", "tests/")
LEFT_ENV = "UMWAYI_LOOP_LEFT_S"
LINE_NO_BUILD = "Loop: no new build starts, {n} s left, a build needs at least {m} s"
_BEGUN = [None, 0.0]  # (seconds left at the start of this loop or None, time.monotonic() then)
_BUSY = [0]  # G-0705f (Q-1442 item 3): the seconds this loop's lane spent in builds and fix tries (reset when a loop starts)
_RUNS = []  # G-0694a: the seconds each task run that began took in this slice (reset when a loop starts)
_mono = time.monotonic
RESTART = 75  # G-0135: main moved, so the loop must be run again to use the new code
RESTART_LINE = "Loop: main was fast-forwarded to origin/main. Start the loop again to run the new code."


def _left_from_env(environ=None):
    """G-0501: the seconds the driver says were left before the loop's deadline when it started, or None (no word, or not a number)."""
    try:
        n = int((os.environ if environ is None else environ).get(LEFT_ENV) or "")
    except ValueError:
        return None
    return n if n >= 0 else None


def _build_left():
    """G-0501: the seconds left before the loop's deadline now, or None when the driver named none."""
    if _BEGUN[0] is None:
        return None
    return int(_BEGUN[0] - (_mono() - _BEGUN[1]))


def median_run_s():
    """G-0694a: the median seconds of the runs that ended in this slice, or None when fewer than ADAPT_MIN_RUNS ended. Pure read."""
    runs = sorted(_RUNS)
    if len(runs) < ADAPT_MIN_RUNS:
        return None
    mid = len(runs) // 2
    return runs[mid] if len(runs) % 2 else (runs[mid - 1] + runs[mid]) // 2


_HIST_ROOT = [None]  # Q-1887: the root whose run history (`goalfix.HISTORY_FILE`) raises the floors; set when a loop starts


def history_floor_s(kind):
    """Q-1887 (e2e51: a fix try began with 566 s left, ran 544 s and was cut): with at least HISTORY_MIN_RUNS past runs of this kind in the history
    file, the p90 of them (420 to 1500 s, never above the loop's time at its start less a margin) when that is above MIN_BUILD_START_S, else 0.
    It only raises a floor; fewer samples keep the old floor. Pure read."""
    root = _HIST_ROOT[0]
    if root is None or len(goalfix.read_history(root, kind)) < goalfix.HISTORY_MIN_RUNS:
        return 0
    cap = None if _BEGUN[0] is None else _BEGUN[0] - goalfix.END_MARGIN_S
    got = goalfix.history_floor(root, kind, MIN_BUILD_START_S, cap)
    return got if got > MIN_BUILD_START_S else 0


def start_floor():
    """G-0694a: the seconds a build needs to start now: the median run of this slice (never below ADAPT_FLOOR_S) once enough runs ended, else MIN_BUILD_START_S.
    Q-1887: raised to the p90 of the past build runs in the history file when there are at least 3 of them."""
    med = median_run_s()
    base = MIN_BUILD_START_S if med is None else max(ADAPT_FLOOR_S, med, upper_run_s() or 0)  # Q-1887: the longest of few runs, not only the middle one
    return max(base, history_floor_s("build"))


IDLE_WORDS = ("waiting", "all_merged", "worktree_cap_wait")  # G-0703c: a run that began nothing waits; `worktree_cap_wait` (G-0703b) parked its task queued, so the pick must not take it again at once


def fix_floor():
    """G-0703c (Q-1442): the seconds a fix try needs to start. A fix try goes on from the task's own branch, so it never needs more than the flat
    MIN_BUILD_START_S, which is the number the driver's drain hold uses (`deploy.driver.BUILD_MIN_S`). With the measured median of a slow slice
    (`start_floor`) above it, the driver held the slice end for a ready fix try and the loop refused to start it: the lane stood idle."""
    return end_floor_s()


def end_floor_s():
    """G-0721b (e2e 48: the nearby tests of one task took 448 s, above the flat 420 s the driver's end ask used): the one floor of the driver's
    end ask and this loop's fix floor (`goalfix.end_floor`): the flat MIN_BUILD_START_S raised to the upper quartile of this slice's runs, never
    above the loop's time at its start less a margin. The driver reads the same runs from `goalfix.MEASURE_FILE`."""
    cap = None if _BEGUN[0] is None else _BEGUN[0] - goalfix.END_MARGIN_S
    return goalfix.end_floor(max(MIN_BUILD_START_S, history_floor_s("fix")), _RUNS, cap, ADAPT_MIN_RUNS)  # Q-1887: the flat part follows the past fix tries


def upper_run_s():
    """G-0716p (E42-10, Q-1703, e2e42: build-3 began G-M0142 with about 570 s left and ran 599 s, 190 s past the end ask): the
    upper quartile of the seconds of the runs that ended in this slice, or None when fewer than ADAPT_MIN_RUNS ended. A build needs the time that
    a long run of this slice took, not the middle one; Slurm backfill starts a job only when its time limit fits the gap, not its average. Pure read."""
    return goalfix.upper_run(_RUNS, ADAPT_MIN_RUNS)  # Q-1887: the longest run with fewer than 8, else the p90 (the same number as the driver's)


def build_start_floor(files):
    """G-0716p (E42-10): `build_floor` of the task, raised to the time of a long run of this slice (`upper_run_s`) for a task that is not a short docs
    or tests task. The first loop of a slice, with no run ended, keeps the flat floor. Pure."""
    floor = build_floor(files)
    long_run = upper_run_s()
    names = [f for f in (files or ()) if isinstance(f, str)]
    short = bool(names) and all(f.startswith(SHORT_PREFIXES) or f.endswith(".md") for f in names)
    if long_run is not None and not short:
        return max(floor, long_run)
    return floor


def build_floor(files):
    """Q-1324: the start floor of a task. A task that lists files and every one is a docs or tests file fits SHORT_BUILD_START_S (or the
    measured floor when that is lower); any other task needs `start_floor()`. Pure."""
    files = [f for f in (files or ()) if isinstance(f, str)]
    if files and all(f.startswith(SHORT_PREFIXES) or f.endswith(".md") for f in files):
        return min(SHORT_BUILD_START_S, start_floor())
    return start_floor()


LINE_SHORT_AFTER_DRAIN = ("Short build after drain: goal {g} task {t} starts, floor {floor} s, left {left} s, margin {margin} s "
                          "(a docs or tests task fits the time the drain left)")  # Q-1930
DRAIN_SHORT_PASSES = 3  # Q-1930: passes in a row after the drain that may go on without a run beginning


def short_after_drain(files, left=None):
    """Q-1930 (e2e56: the drain came with 1240 s of loop time left and a docs task could have run in 240 s). (True, floor, left, margin) when
    `files` is a short docs or tests task and the loop's own deadline has at least its floor plus `goalfix.END_MARGIN_S` left; the slice reserve
    is never counted. Else (False, ...). Slurm backfill starts a short job in a gap that does not delay a bigger one. Pure."""
    left = _build_left() if left is None else left
    names = [f for f in (files or ()) if isinstance(f, str)]
    floor = build_floor(names)
    short = bool(names) and all(f.startswith(SHORT_PREFIXES) or f.endswith(".md") for f in names)
    margin = goalfix.END_MARGIN_S
    return bool(short and left is not None and left >= floor + margin), floor, left, margin


def build_may_start(emit, what="build", floor=None, files=None):
    """G-0514 (e2e fourteen: a fix try started in the second the drain came, with the slice used up, and was cut). One gate
    for every builder the loop starts: the picked task build, a fix try (`_retry_failed`) and a CI repair builder
    (`goalci`). False, after `emit` said why, when the loop was asked to end or fewer than MIN_BUILD_START_S seconds are
    left. `what` is `build` or `fix try`. The caller records nothing and counts no try when this says False."""
    left = _build_left()
    floor = start_floor() if floor is None else floor
    # Q-1442 (G-0705f): a fix try is work in hand, not a new build. After the signal it still starts while the slice has time above the fix floor
    # (Kubernetes lets a pod finish inside its grace period; a CI runner finishes the jobs it holds on shutdown). A build never starts after it.
    held_fix = what == "fix try" and left is not None and left >= floor
    # Q-1930: the same exception for a short docs or tests build: the caller names the task's files, and the loop's own time (not the slice
    # reserve) must hold its floor plus the end margin. A caller that names no files keeps the old refusal.
    held_short = what == "build" and files is not None and short_after_drain(files, left)[0] and left >= floor + goalfix.END_MARGIN_S
    if _DRAIN.is_set() and not held_fix and not held_short:
        emit(NO_NEW_LINE if what == "build" else f"Loop: no {what} starts, the loop was asked to end after the work in hand")
        return False
    if left is not None and left < floor:
        line = LINE_NO_BUILD.format(n=max(left, 0), m=floor)
        emit(line if what == "build" else line.replace("no new build starts", f"no {what} starts"))
        return False
    return True


def check_wait(wait_s):
    """The seconds of one wait: a whole number from 1 to 3600. A bad one is a usage error (64) and nothing starts."""
    if isinstance(wait_s, bool) or not isinstance(wait_s, int) or not 1 <= wait_s <= MAX_WAIT_S:
        raise UsageError(f"goal loop: --wait-seconds is a whole number from 1 to {MAX_WAIT_S}")
    return wait_s


_SAID_LOCK = threading.Lock()
_SAID_BY = {}  # G-0634: (root, line) -> (id of the loop state that said it, time); one memory for every loop of the process
_SHARED_SAID = {}  # G-0634: root -> the set of `goalci.once` keys already said by any loop of this process


def shared_said(root):
    """The one set of said CI lines for `root` in this process (see `_State`)."""
    with _SAID_LOCK:
        return _SHARED_SAID.setdefault(str(root), set())


class _State:
    """What the loop remembers between passes: the budget lines already said, and the lines of the last pass (a line is
    printed again only when it was not in the pass before, so a wait does not repeat itself)."""

    def __init__(self, shared=None):
        self.skipped = set()
        self.never = {}  # N-16 (Q-1901): (goal, task) of a granted retry -> [reason word, passes in a row it was passed over] (`goalnever`)
        self.started = 0  # G-0615: task runs that really began in this loop (the slice end line)
        self.began = time.time()  # G-0691b: the wall clock the loop began at; the slice end line counts fallback events at or after it
        self.released = {}  # G-0715i (E41-31): retry key -> how often it was given back after a try that was not counted
        self.faults = {}  # G-0715i: (goal, task) -> how often a run of it ended with an odd exit (`task_fault`) in this loop run
        self.stops = []  # G-0666a: (goal, task) of runs that stopped on their own task budget, for the slice end line
        self.parallel = {}  # G-0686c (R2-25): (goal, task) -> the "builds beside" line, said once the start began
        self.opened = []  # G-0686c (R3-02): (goal, task) whose pull request this loop opened, so the slice end line does not say "no PR"
        self.published0 = None  # G-0694e (S2-06): the tasks with a draft pull request on record when the loop began (None: not read)
        self.nostart = set()  # CI fix: (goal, task) pairs whose fix try was refused or waits in this pass: the halt line must not say it starts
        self.running_fix = set()  # G-0713d (E39-20): (goal, task) whose fix try another lane holds right now (its claim is taken)
        self.held = set()  # G-0077, G-0081: reruns and CI fix tries refused and main merges tried, not again in this loop
        # G-0634: loops of one slice pass the same `shared` set, so the second loop does not say what the first said
        self.said = set() if shared is None else shared  # G-0133: (cause, pull request, head) of the CI and main merge lines already said (`goalci.once`)
        self.shared = shared is not None
        self.prev = []
        self.now = []
        self.recent = []  # G-0612: the lines of the last passes, so a line that skipped one pass is not said again
        self.idle = False
        self.no_build = False  # G-0636: fewer seconds are left than a build needs (the loop said so once)
        self.planned = False  # G-0134: `goal next` was called in this run of the loop
        self.unpushed = {}  # scan 8: a ready task that could not be published -> (the pass it is tried again, how often)
        self.busy = {}  # scan 7: a fix retry that met a busy lock -> (the pass it is asked for again, how often so far)
        self.passes = 0
        self.plan_passes = 0  # passes since that call
        self.ready_at_plan = None  # G-0721c: `_ready_total` when the last plan attempt began; a lower count later ends the wait at once
        self.plan_misses = 0  # calls in a row that left no plan
        self.plan_fail_hist = []  # (guide, way) of consecutive planning failures since the last plan that was made
        self.plan_fail_seeded = False  # the refused goals on record were read into the history once
        self.plan_held = []  # G-0303: what held the last `_keep_ready` that planned nothing, when it has a name
        self.moved = False  # G-0135: main moved since this loop began
        self.fail_open = False  # G-0149: this pass found no hold because GitHub could not be read or an error was met
        self.window_seen = None  # G-0564: (goal, task) -> state at the last look, to see merges and failures after the loop began
        self.fast_fix = False  # Q-1942: a fix try ended in the pass before, so the next pass asks for the next try first
        self.fix_end = {}  # Q-1942: (goal, task) -> `_mono()` when its last fix try ended, to say the gap before the next one

    def begin(self):
        self.recent = (self.recent + [self.now])[-NOTE_MEMORY_PASSES:]
        self.prev, self.now, self.idle = [line for lines in self.recent for line in lines], [], False
        self.soon = False  # scan 9: this pass met a busy lock, so the wait after it is short
        self.fail_open = False  # G-0149: the start gate of this pass sets it again before any task starts
        self.passes += 1

    def note(self, ctx, line):
        self.now.append(line)
        if line not in self.prev and not self._said_by_other_loop(ctx, line):
            ctx.say(line)

    def note_once(self, ctx, key, line):
        """G-0636 (R4): a line whose numbers change each pass ("843 s left", then "782 s left") never matched the pass before,
        so it was said every pass. As a scheduler logs a job it will not start once, the line is said once per loop."""
        if key[0] == "no_build":
            self.no_build = True
        if key in self.said:
            return
        self.said.add(key)
        if self.shared and _said_by_run(ctx, "once:" + saidmemo.digest([repr(key)]), self):
            self.now.append(line)  # G-0655: another loop process of this run said it
            return
        self.now.append(line)  # the first print is also a line of this pass, as with `note`
        ctx.say(line)

    def _said_by_other_loop(self, ctx, line):
        """G-0634 (emulates journald rate limiting and CI log folding: one memory per process, a repeat is dropped): True
        when another loop of this process said the same line, for this root, less than OWNER_LIST_AGAIN_S ago. A loop
        that said it before keeps its own rule (`prev`); a loop with no shared memory (a test) says every line."""
        if not self.shared:
            return False
        key = (str(ctx.root), line)
        with _SAID_LOCK:
            memo = _SAID_BY.get(key)
            if memo is not None and memo[0] != id(self) and ctx.now - memo[1] < OWNER_LIST_AGAIN_S:
                return True
            _SAID_BY[key] = (id(self), ctx.now)
        return _said_by_run(ctx, "line:" + saidmemo.digest([line]), self)  # G-0655: the loops of a run are processes


def _said_by_run(ctx, key, st):
    """G-0655: True when ANOTHER loop process of this run said `key` less than OWNER_LIST_AGAIN_S ago (the file of
    `saidmemo`); else this loop is recorded as the one that said it. A file that cannot be used says False."""
    who = f"{os.getpid()}:{id(st)}"
    memo = saidmemo.get(ctx.root, key)
    if isinstance(memo, list) and len(memo) == 3 and memo[2] != who and ctx.now - memo[1] < OWNER_LIST_AGAIN_S:
        return True
    saidmemo.put(ctx.root, key, [None, ctx.now, who], ctx.now)
    return False


def _flush():
    try:
        sys.stdout.flush()
    except (AttributeError, ValueError, OSError):
        pass


# ----------------------------------------------------------------------------------------------- the steps


def _name(goal):
    return "all goals" if goal == ALL else goal


def _halt(ctx, goal):
    """None, or (exit code, line): the loop ends now because the kill switch is on or unreadable, or the goal is stopped
    (with `all`, only the kill switch ends it)."""
    ks = kill.state(ctx.root)
    if kill.stopped(ks):
        return ASK, f"{rules.ASK}: {kill.reason(ks)} The goal loop of {_name(goal)} ends. Nothing more starts."
    if _DRAIN.is_set():
        return OK, DRAIN_LINE
    if goal == ALL:
        return None
    try:
        g = gs.read_goal(ctx.root, goal)
    except UmwayiError:
        return NO, f"No: the goal file of {goal} cannot be read. The goal loop ends."
    if g["stopped"]:
        return OK, f"Goal {goal} is stopped. The goal loop ends."
    return None


def _observe(ctx):
    """Step 3: housekeeping, then `observe_merges` for every approved goal that is not stopped, under the goal lock. The
    lock is waited for a moment (`waited_goal_lock`, scan 9): another loop holds it for one record write at a time."""
    with gr.waited_goal_lock(ctx.root, ctx.env().sleep):
        gl._tamper_check(ctx)
        gl._housekeeping(ctx, holding=True)
        env = ctx.env()
        for goal in gs.list_goals(ctx.root):
            g = gs.read_goal(ctx.root, goal)
            if g["approved"] and not g["stopped"]:
                gr.observe_merges(env, goal)


def _window_events(ctx, st):
    """G-0564: the window of a goal (umwayi/goalwindow.py) halves on a task that failed and grows on a task that merged,
    or, for a goal that combines, reached review. Only changes seen after this loop began count, and an event is keyed,
    so loops that see one event count it once. A said line when the window changes."""
    try:
        views = gs.view(ctx.root)
    except UmwayiError:
        return
    seen, now = st.window_seen, {}
    for goal, view in views.items():
        for task, tv in view.tasks.items():
            now[(goal, task)] = tv.state
    st.window_seen = now
    if seen is None:
        return
    for (goal, task), state in sorted(now.items()):
        old = seen.get((goal, task))
        if old is None or old == state:
            continue
        word, key = None, None
        if state == "failed":
            word, key = goalwindow.FAIL, f"{goalwindow.FAIL}:{task}:{views[goal].tasks[task].seq}"
        elif state == "merged":
            word, key = goalwindow.MERGE, f"{goalwindow.MERGE}:{task}"
        elif state == "in review":
            try:
                if goalcombine.is_combined(gs.read_goal(ctx.root, goal)):
                    word, key = goalwindow.PUBLISH, f"{goalwindow.PUBLISH}:{task}"
            except UmwayiError:
                pass
        if word:
            _window_note(ctx, goal, word, key)


def _window_note(ctx, goal, word, key=None):
    changed = goalwindow.note(ctx.root, goal, word, key)
    if changed:
        ctx.say(goalwindow.line(goal, changed[1], word))


def _running_count(ctx, goal):
    """The tasks of `goal` that are running now (the logbook view)."""
    try:
        view = gs.view(ctx.root).get(goal)
    except UmwayiError:
        return 0
    return sum(1 for tv in view.tasks.values() if tv.state == "running") if view else 0


def _start_block(ctx, st, goal, task, busy):
    """G-0564: None when the task may start, else a reason word. `window`: the goal already has as many tasks running as its
    window allows. `files`: the plan files overlap a running or finished, not yet merged task of another goal (one line,
    said once). `busy` is the list of goalfiles.busy_files, or None when it could not be read (then no file wait)."""
    if _running_count(ctx, goal) >= goalwindow.limit(ctx.root, goal):
        if ("window", goal) not in st.skipped:  # G-0615: why the goal's next task waits, once per loop run
            st.skipped.add(("window", goal))
            st.note(ctx, f"Loop: goal {goal} task {task} waits: the goal already runs as many tasks as its window allows.")
        return "window"
    if busy:
        hit = goalfiles.conflict(ctx.root, goal, task, busy)
        if hit:
            st.note_once(ctx, ("files-busy", goal, task, hit[0], hit[1]), goalfiles.skip_line(goal, task, *hit))  # G-0702c (E36-39): once for each blocker, not each pass (e2e36: the same four lines for 11 minutes)
            return "files"
    try:  # Q-1325: a goal also waits for an EARLIER goal (lower id) that still has queued tasks on the same files; said once per run
        hit = goalfiles.earlier_conflict(ctx.root, goal, task)
    except UmwayiError:
        hit = None
    if hit:
        st.note_once(ctx, ("files-earlier", goal, task), goalfiles.skip_line(goal, task, *hit))
        return "files"
    if not gs.task_free(ctx.root, goal, task):  # G-0668 (Q-1355): a sibling loop runs this task, so pick another instead of losing the lock
        if ("lock", goal, task) not in st.skipped:
            st.skipped.add(("lock", goal, task))
            st.note(ctx, f"Loop: goal {goal} task {task} is held by another run, so it is passed over.")
        return "lock"
    return None


def blocked_by(ctx, goal, task, taken=None) -> str:
    """G-0621: the filters that hold a queued task now, in one text, each with its count or holder, like the scheduler event
    `0/3 nodes are available: 2 Insufficient memory, 1 untolerated taint`. Empty when no filter holds it. Reads only.
    A start that lost the race to a sibling loop shows as `lock`: the sibling holds the task lock and runs it."""
    found = []
    try:
        if not gs.task_free(ctx.root, goal, task):
            found.append(f"lock (held by another run of goal {goal} task {task})")
        n, m = _running_count(ctx, goal), goalwindow.limit(ctx.root, goal)
        if n >= m:
            found.append(f"window ({n} of {m})")
        hit = goalfiles.conflict(ctx.root, goal, task, [b for b in goalfiles.busy_files(ctx.root, None) if b[1] != goal])
        if hit:
            found.append(f"files (overlap with goal {hit[0]} task {hit[1]}: {', '.join(hit[2])})")
        if not hit:
            hit = goalfiles.earlier_conflict(ctx.root, goal, task)  # Q-1325
            if hit:
                found.append(f"files (overlap with earlier goal {hit[0]} task {hit[1]}: {', '.join(hit[2])})")
        which = gr.budget_block(ctx.root, goal, task)
        if which is not None:
            found.append(f"budget ({which})")
        ok, info = gr.start_past(ctx.root, goal, task)
        if not ok:
            found.append(f"order (earlier task {info[1]} is {info[2] or info[0]})")
    except (UmwayiError, OSError):
        pass
    if taken is not None and not taken.moved and not taken.current and taken.line.startswith("main was not updated"):
        found.append(f"main not updated ({taken.line[len('main was not updated: '):].rstrip('.')})")
    return ", ".join(found)


NOT_BEGUN_REASONS = ("leftover", "stale", "config", "dirty", "worktree_cap")  # G-0686c: a run that ends needs owner for one of these began no builder


def _note_parallel(ctx, st, goal, task):
    """G-0656: one line when this task starts while a task of ANOTHER goal runs. The file guard just passed, so the two share no file.
    Proof for the log that unrelated goals build side by side. Reads only; any read fault says nothing."""
    try:
        views = gs.view(ctx.root)
    except UmwayiError:
        return
    for other in sorted(views):
        if other == goal or views[other].stopped:
            continue
        for otask, tv in sorted(views[other].tasks.items()):
            if tv.state == "running":
                # G-0686c (R2-25, e2e34 lines 346-537): the pick said "builds beside" and the start then ended as leftover. The line is kept
                # here and said after the start began (`_pass_steps`).
                st.parallel[(goal, task)] = f"Parallel: goal {goal} task {task} builds beside goal {other} task {otask}, no shared file"
                return


def goalfix_max() -> int:
    from umwayi import goalfix
    return goalfix.MAX_TRIES


def _note_released(ctx, st):
    """G-0702c (E36-50): one line, once for each task and count, for a task that failed `goalfiles.FAIL_RELEASE` times in a row and so no
    longer holds the overlap line (`goalfiles.lets_go`). Reads only; never raises."""
    try:
        for goal, view in sorted(gs.view(ctx.root).items()):
            if view.stopped:
                continue
            for task, tv in sorted(view.tasks.items()):
                if goalfiles.lets_go(ctx.root, goal, task, tv.state):
                    n, tries = goalfiles.failed_counts(ctx.root, goal, task)
                    if n >= goalfiles.FAIL_RELEASE:  # the failed streak released it (`lets_go` reads it first)
                        # G-0716p (E42-18, e2e42 lines 291 and 349 said 3 and 5 failed tries beside "Fix tries: 2 (2 failed)"): the streak counts failed RUNS
                        # (a free restart ends a run too); the fix cap counts failed TRIES. Both come from this task's log and the line names each.
                        why, key = f"{n} failed runs in a row, {tries} of them counted fix tries", ("released", goal, task, n)
                    elif tries >= goalfix_max():  # G-0716p (E42-17): a queued task at the fix cap
                        why, key = f"its {tries} fix tries are used and it starts no fix try", ("released", goal, task, "tries")
                    else:  # Q-1447 (e2e36): the idle rule released it and no failed try was counted: say the true trigger, as a Kubernetes event names its cause
                        idle = goalfiles.idle_s(ctx.root, goal, task)
                        minutes = max(1, int((idle if idle is not None else goalfiles.IDLE_RELEASE_S) // 60))
                        why, key = f"no helper and no event for {minutes} minutes", ("released", goal, task, "idle")
                    st.note_once(ctx, key,
                                 f"Loop: goal {goal} task {task} no longer holds the file line ({why}): goals that share its files go ahead, "
                                 "and it is merged behind them." + _loop_name())
    except Exception:  # noqa: BLE001  a help: a fault says nothing
        pass


def _guarded_pick(ctx, st, first, avoid):
    """The pick of `gl._next_runnable`, with a goal whose next task may not start now passed over (G-0564): the goal waits
    and the next goal is tried. Reads only."""
    _note_released(ctx, st)
    try:
        busy = goalfiles.busy_files(ctx.root, None)
    except UmwayiError:
        busy = None
    skip = set(avoid)
    if finish.asked():  # G-0723a: a goal that started no task is new work: it is passed over, the started goals go on
        skip |= _finish_unstarted(ctx, st)
    why = {}  # N-16: the queued tasks this pick passed over, with the reason word (`goalnever.track`)
    try:
        while True:
            pick = gl._next_runnable(ctx, first, st.skipped, tuple(sorted(skip)), why)
            if pick is None:
                return None
            goal, task = pick
            mine = [b for b in busy if b[1] != goal] if busy else busy
            block = _start_block(ctx, st, goal, task, mine)
            if block is None:
                _note_parallel(ctx, st, goal, task)
                return pick
            why[pick] = block
            skip.add(goal)
    finally:
        goalnever.track(ctx, st, why, goalfix_max())  # a granted retry passed over for the same reason on that many passes in a row is said, then started or sent to the owner


def _finish_unstarted(ctx, st) -> set:
    """G-0723a: the goals with tasks, none of which started (every task queued). Said once per goal. Closed: unreadable is the empty set."""
    try:
        tasks = {(g, t): gs.read_task(ctx.root, g, t)["state"] for g in gs.list_goals(ctx.root) for t in gs.list_tasks(ctx.root, g)}
    except (UmwayiError, OSError, KeyError, TypeError):
        return set()
    out = {g for g, _t in tasks} - finish.started_goals(tasks)
    for g in sorted(out):
        st.note_once(ctx, ("finish", "goal", g), finish.LINE_LOOP.format(what=f"goal {g} started no task"))
    return out


def _unpublished(ctx):
    """(goal, task), in order, of each task in review with no draft pull request in the logbook (a goal that is stopped is left
    out), or None when the logbook view cannot be read."""
    try:
        views = gs.view(ctx.root)
    except UmwayiError:
        return None
    known = gl._published_set(ctx)  # scan 10: one checked read of the logbook for all of them, not one for each task
    if known is None:
        known = set()  # as `_published`, which is False when the logbook cannot be read
    found = []
    for goal in sorted(views):
        view = views[goal]
        if view.stopped:
            continue
        found += [(goal, task) for task, tv in sorted(view.tasks.items())
                  if tv.state == "in review" and (goal, task) not in known]
    return found


def _adopt(ctx, st):
    """G-0136: record the open pull request of a task in review that has no publish record."""
    try:
        _record_open(ctx, st)
    except gs.GoalLockBusy:
        st.note(ctx, "Pull request record waits: another umwayi goal command holds the goal lock.")
    except (UmwayiError, OSError):
        st.note(ctx, "Pull request record waits: a record could not be written or read.")


def _record_open(ctx, st):
    if kill.stopped(kill.state(ctx.root)):
        return
    repo = goalpush.origin_repo(ctx.root)
    if repo is None or not goalpr._origin_on_github(ctx.root, repo):
        return
    pending = _unpublished(ctx)
    if not pending or not goalpr.open_numbers(repo):  # nothing open, or the list cannot be read
        return
    for goal, task in pending:
        branch = gp.branch_name(goal, task)
        if gs.view(ctx.root)[goal].tasks[task].branch != branch:
            continue
        number = goalpr.adoptable_number(repo, branch)
        if number is None:
            continue
        with gs.lock(ctx.root):
            if kill.stopped(kill.state(ctx.root)):
                return
            if (goal, task) not in _unpublished(ctx):
                continue  # recorded, merged or stopped while GitHub was asked
            if not goalpr.record_found(ctx.root, goal, task, number, when=ctx.when):
                st.note(ctx, f"Pull request record waits: the logbook could not be written for pull request #{number}.")
                return
        ctx.say(f"Loop: pull request #{number} was open on {branch} with no publish record. It is now recorded for goal "
                f"{goal} task {task}.")


def _task_pending(ctx, pending):
    """The pending tasks that go out one by one: a combined goal's tasks wait for the goal (step 18), so only the
    tasks of task-mode goals stay. Reads only; an unreadable goal record keeps its tasks in the old lane."""
    kept = []
    for goal, task in pending:
        try:
            if goalcombine.is_combined(gs.read_goal(ctx.root, goal)):
                continue  # step 18: a combined goal's tasks wait for the goal; no task is published alone
        except UmwayiError:
            pass
        kept.append((goal, task))
    return kept


LINE_NEXT = "Publish next: pull request #{merged} was merged. Goal {goal} task {task}, the oldest ready task, is published now."


def publish_next(ctx, merged=None):
    """G-0721a (owner order 2026-12-28, e2e 48: pull request 590 merged and task T-01 of G-M0170 waited in review for the 13 minutes left):
    right after a merge, the oldest ready task that waited on the one-open-PR rule is published at once, with no loop pass and no build (a
    merge queue starts the next queued change when the one before it lands: GitHub merge queue, Zuul). The kill switch holds it. The
    same `_publish` runs, so the open list is read fresh and only one pull request opens. Says one line naming the merged number and the
    task. Returns (goal, task) of the task that is now published, or None. Never raises."""
    try:
        if kill.stopped(kill.state(ctx.root)):
            return None
        pending = _unpublished(ctx)
        pending = _task_pending(ctx, pending) if pending else []
        if not pending:
            return None
        goalpr.memo_end()  # a merge just happened: the open list is read again
        st = _State()
        st.passes = 1
        _publish(ctx, st, True)
        after = set(_unpublished(ctx) or pending)
        done = [p for p in pending if p not in after]
        if not done:
            return None
        ctx.say(LINE_NEXT.format(merged=merged if merged is not None else "?", goal=done[0][0], task=done[0][1]))
        return done[0]
    except Exception:  # noqa: BLE001  a publish after a merge never ends a slice
        return None


def _publish(ctx, st, every=False):
    """Step 4: publish one ready task when the slot is free. One pull request at a time: the open list is asked first.
    With `every` (loop all) only the first ready task is tried."""
    try:
        repo = goalpush.origin_repo(ctx.root)
    except UmwayiError:
        return
    if repo is None:
        return  # no GitHub origin: a local root has nothing to publish to
    pending = _unpublished(ctx)
    if not pending:
        return
    pending = _task_pending(ctx, pending)
    if not pending:
        return  # only combined goals wait: `_combine` publishes them, with its own lines
    try:
        busy = goalpr.open_numbers(repo)
    except (UmwayiError, OSError):
        busy = None
    if busy is None:
        st.note(ctx, f"Publish waits: the open pull requests of {repo} could not be read, so nothing was pushed.")
        return
    if goalbranch.mode(ctx.root) == goalbranch.GOAL:  # G-0256 (T-00): one pull request for the whole goal
        _publish_goal(ctx, st, repo, pending[0][0], busy)
        return
    limit = goalpr.open_limit(ctx.root)
    if len(busy) >= limit:
        st.note(ctx, f"Publish waits: pull request #{busy[0]} is open on {repo}. A ready task is published after it is merged or closed.")
        return
    if busy:  # Q-0355: below the limit a goal with no open pull request of its own may publish; one for a goal
        taken = {goalpr.goal_of_head(h) for _n, h in goalpr.open_heads(repo) or ()}
        pending = [p for p in pending if p[0] not in taken] if None not in taken else []
        if not pending:
            st.note(ctx, f"Publish waits: pull request #{busy[0]} is open on {repo}, and each ready task is of a goal "
                         "that already has an open pull request.")
            return
    # the push still asks the goal_publish rule; it never merges or marks ready
    if not every:
        for _goal, task in [p for p in pending if p[0] == pending[0][0]]:
            _publish_task(ctx, st, repo, pending[0][0], task)
        return
    pick = _publish_pick(ctx, st, pending)
    if pick is None:
        return  # each ready task was tried a short while ago and is waited for
    goal, task = pick
    _publish_task(ctx, st, repo, goal, task)
    if gl._published(ctx, goal, task):
        st.unpushed.pop((goal, task), None)
    else:
        n = st.unpushed.get((goal, task), (0, 0))[1] + 1
        st.unpushed[(goal, task)] = (st.passes + min(2 ** n, PUBLISH_WAIT_MAX), n)


def _publish_pick(ctx, st, pending):
    """Scan 8 (Q-0374): which ready task `loop all` publishes next. It was the first by goal and task id, tried again in
    every pass, so a push that kept failing was run and logged each minute and every other ready task waited behind
    it. As a merge queue: the goals are taken in the order their first ready task entered review (the oldest first),
    a task that could not be published waits a number of passes that doubles before it is tried again, and meanwhile
    the next goal has its turn. Within a goal the order stays: its tasks are stacked, so the first goes first."""
    first = {}
    for goal, task in pending:
        first.setdefault(goal, task)
    try:
        age = gl._review_order(ctx)
    except UmwayiError:
        age = {}
    for goal in sorted(first, key=lambda g: (age.get((g, first[g]), 1 << 60), g)):
        wait = st.unpushed.get((goal, first[goal]))
        if wait is None or st.passes >= wait[0]:
            return goal, first[goal]
    return None


def _publish_head(ctx, goal, task):
    """The current tip of the task's branch, or None when it cannot be read."""
    from umwayi import goalgit as gg  # late: only a conflicting publish needs it
    try:
        r = gg.run_git("branch_exists", ctx.root, BRANCH=gp.branch_name(goal, task))
        head = r.text() if r.ok else None
    except (gg.GitError, UmwayiError, OSError, ValueError):
        return None
    return head if isinstance(head, str) and re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", head) else None


def _fix_publish_conflict(ctx, goal, task, repo, head, sleep):
    """Q-0543: the one fix try after the auto publish of a task in review said its merge of main conflicts. Returns the
    word for the loop: `pushed`, `unrecorded`, `kill`, `owner` (the run itself asked the owner) or `conflict` (the try
    failed or could not start, so the loop asks the owner)."""
    if kill.stopped(kill.state(ctx.root)):
        return "kill"
    with gr.waited_goal_lock(ctx.root, sleep):
        _merge_record(ctx, goal, task, "try", 0, head)  # first: never a second try of this head; 0: no pull request yet
    env = dataclasses.replace(ctx.env(), out=lambda text: None)

    def publish(new):
        return goalpush.push_resolved(ctx.root, goal, task, repo, head, new, when=ctx.when)

    o = gr.run_merge_try(env, goal, task, head, goalconflict.task_checks(ctx.root, goal, task), publish)
    if o.word in (goalpush.PUSHED, "unrecorded"):
        return o.word
    if o.word == "kill_switch" or o.reason == "kill":
        return "kill"
    if o.state == "needs owner":
        return "owner"
    return "stopped" if o.state == "stopped" else "conflict"


def _publish_task(ctx, st, repo, goal, task):
    """Publish one ready task; when its push says the merge of main conflicts, start one fix try on its own branch
    before the owner is asked (Q-0543, G-0187 T-02). Once for a task and tip: a head the loop already asked about is
    skipped with one line, and a head that had its try gets none. Returns True when a fix try ran."""
    head = _publish_head(ctx, goal, task)
    done = _merge_open(ctx, goal, task, head) if head else []
    if done:
        if "asked" in done:
            goalci.once(ctx.say, st.said, "publish_conflict", f"{goal} {task}", head,
                        f"Publish waits: goal {goal} task {task} still conflicts with main at {head[:12]}. It waits for you.")
        else:
            goalci.once(ctx.say, st.said, "publish_conflict", f"{goal} {task}", head,
                        f"Publish: goal {goal} task {task} already had its one fix try for this head, so it is not tried again.")
        return False
    before = gl._published(ctx, goal, task)
    words = gl.auto_publish(ctx, goal, only=task)
    word = words.get(task) if isinstance(words, dict) else None
    if not before and (goal, task) not in st.opened and gl._published(ctx, goal, task):
        st.opened.append((goal, task))  # G-0686c (R3-02)
    if word in gl.PUBLISH_CONFLICT_WORDS and head:
        _window_note(ctx, goal, goalwindow.CONFLICT, f"{goalwindow.CONFLICT}:{task}:{head[:12]}")  # G-0564: a conflict halves the window
    if word not in gl.PUBLISH_CONFLICT_WORDS or not head or _merge_open(ctx, goal, task, head) != []:
        return False
    sleep = ctx.env().sleep
    try:
        with _repair_locks(ctx, goal, task) as alone:
            if _merge_open(ctx, goal, task, head) != []:  # another loop was there before the lock was ours
                return False
            if not alone:
                goalci.once(ctx.say, st.said, "publish_busy", f"{goal} {task}", head,
                            f"Publish merge: the fix try of goal {goal} task {task} waits until no goal run holds the run lock.")
                return False
            with gr.time_limit(REPAIR_S):
                result = _fix_publish_conflict(ctx, goal, task, repo, head, sleep)
                if result not in (goalpush.PUSHED, "unrecorded", "kill") and gr.time_left() == 0:
                    result = "timeout"
                limit = gr.time_limit_seconds()
    except gs.GoalLockBusy:
        goalci.once(ctx.say, st.said, "publish_lock", f"{goal} {task}", head,
                    "Publish merge waits: a goal run or another goal command holds a goal lock.")
        return False
    except (UmwayiError, OSError):
        goalci.once(ctx.say, st.said, "publish_record", f"{goal} {task}", head,
                    "Publish merge waits: a record could not be written or read, so nothing more was done.")
        return False
    if result == "kill":
        return False
    if result in (goalpush.PUSHED, "unrecorded"):
        with gr.waited_goal_lock(ctx.root, sleep):
            _merge_record(ctx, goal, task, "pushed", 0, head)
        ctx.say(f"Publish merge: main is merged into {gp.branch_name(goal, task)}, its checks passed and the branch was "
                "pushed. The next pass opens the pull request.")
        return True
    if result == "timeout":
        ctx.warn(f"Publish merge: the repair try of goal {goal} task {task} was cut off after {limit} seconds. Nothing "
                 "was published and this loop does not try it again.")
        return False
    with gr.waited_goal_lock(ctx.root, sleep):
        _merge_record(ctx, goal, task, "asked", 0, head)
    if result == "owner":
        ctx.warn(f"{rules.ASK}: the fix try of goal {goal} task {task} stopped and needs you. Nothing was published.")
    else:
        ctx.warn(f"{rules.ASK}: goal {goal} task {task} still conflicts with main ({word}) after its one fix try: "
                 f"{taskqueue.CONFLICT_WHY[word]}. Nothing was published. It waits for you.")
    return True


def _goal_mode_waits(ctx, st):
    """In goal pull request mode the conflict step, the CI step and the ready step of a task's own pull request do not
    apply: the goal's pull request is on another branch. One line says so, with the numbers, and nothing else is done.
    True in that mode."""
    if goalbranch.mode(ctx.root) != goalbranch.GOAL:
        return False
    mine = goalci._published(ctx)
    if mine:
        st.note(ctx, f"Goal pull request {goalci.numbers(mine)}: in goal mode a conflict with main or a red check is not "
                     "repaired by the loop. It waits for you.")
    return True


def _publish_goal(ctx, st, repo, goal, busy):
    """Goal pull request mode: the reviewed tasks of `goal` go to the goal's one pull request as one more commit each. A
    pull request of another goal that is open still holds it back: one pull request at a time."""
    try:
        own = {goalpr.own_number(ctx.root, goal, task) for task in gs.list_tasks(ctx.root, goal)} - {None}
    except UmwayiError:
        own = set()
    other = [n for n in busy if n not in own]
    if len(other) >= goalpr.open_limit(ctx.root):  # Q-0355: a goal's one pull request, and up to the limit of them
        st.note(ctx, f"Publish waits: pull request #{other[0]} is open on {repo}. Goal {goal} is published after it is merged "
                     "or closed.")
        return
    word, number, tasks = goalbranch.publish(ctx.root, goal, repo, when=ctx.when)
    if word == goalbranch.PUSHED and number:
        ctx.say(f"Goal publish: goal {goal} is on pull request #{number} with {len(tasks)} task(s), each one commit. Only you "
                "merge it.")
    elif word == goalbranch.PUSHED:
        ctx.say(f"Goal publish: goal {goal} was pushed to {goalbranch.branch(goal)}. No pull request was opened.")
    else:
        st.note(ctx, f"Goal publish: goal {goal} was not published ({word}).")


def _parallel_ok(ctx, st, repo, goal, own, busy, views) -> bool:
    """G-0682d (owner flow step 4): True when every other open pull request is the goal pull request of a goal that shares no file
    with this goal and neither waits for the other, and fewer than `goalfiles.MAX_PARALLEL_PRS` are open. A pull request that is not
    a goal branch of ours, or a read that fails, is False: the goal waits as before."""
    others = [n for n in busy if n not in own]
    if len(others) >= goalfiles.MAX_PARALLEL_PRS:
        return False
    try:
        heads = dict(goalpr.open_heads(repo) or ())
    except (UmwayiError, OSError, TypeError, ValueError):
        return False
    goals = {}
    for n in others:
        og = goalpr.goal_of_head(heads.get(n))
        if og is None or goalpr.task_of_head(heads.get(n)) is not None:
            return False
        goals[n] = og
    hit = goalfiles.parallel_blocker(ctx.root, goal, set(goals.values()), views)
    if hit is not None:
        return False
    n0 = sorted(goals)[0]
    goalci.once(ctx.say, st.said, "combine_parallel", goal, "", goalfiles.parallel_line(goal, n0, goals[n0]))
    return True


def _combine(ctx, st):
    """Step 18 (Q-0604): publish each ready combined goal as its one pull request. A goal that is not ready waits
    quietly; a conflict says one line that names the two tasks and the file. Nothing is force pushed and no task
    branch is pushed, as `goalcombine.publish` guarantees. In `goal` root mode the root's own path publishes."""
    if goalbranch.mode(ctx.root) == goalbranch.GOAL:
        return
    try:
        repo = goalpush.origin_repo(ctx.root)
    except UmwayiError:
        return
    if repo is None:
        return
    try:
        views = gs.view(ctx.root)
    except UmwayiError:
        return
    try:
        busy = goalpr.open_numbers(repo)
    except (UmwayiError, OSError):
        busy = None
    if busy is None:
        st.note(ctx, f"Combine waits: the open pull requests of {repo} could not be read, so nothing was pushed.")
        return
    limit = goalpr.open_limit(ctx.root)
    for goal in sorted(views):
        view = views[goal]
        if view.stopped:
            continue
        try:
            g = gs.read_goal(ctx.root, goal)
        except UmwayiError:
            continue
        if not g["approved"] or not goalcombine.is_combined(g):
            continue
        ok, info = goalcombine.ready_to_combine(ctx.root, goal)
        if not ok:
            continue  # not every task is in review yet: it waits for its goal, no line until it can combine
        tasks = info
        try:
            own = {goalpr.own_number(ctx.root, goal, task) for task in tasks} - {None}
        except UmwayiError:
            own = set()
        if own and all(n in busy for n in own):
            continue  # its one pull request is already open
        if len([n for n in busy if n not in own]) >= limit and not _parallel_ok(ctx, st, repo, goal, own, busy, views):
            goalci.once(ctx.say, st.said, "combine_slot", goal, "",
                        f"Combine waits: pull request #{busy[0]} is open on {repo}. Goal {goal} is published after it is "
                        "merged or closed.")
            continue
        main = _fresh_main_tip(ctx)
        if main is None:
            goalci.once(ctx.say, st.said, "combine_main", goal, "",
                        f"Combine waits: the tip of origin/main of {repo} could not be read, so goal {goal} was not "
                        "published.")
            continue
        sleep = ctx.env().sleep
        try:
            with gr.waited_goal_lock(ctx.root, sleep):
                word, second, third = goalcombine.publish(ctx.root, goal, repo, when=ctx.when, main_tip=main,
                                                          env=ctx.env(), say=ctx.say)
        except gs.GoalLockBusy:
            goalci.once(ctx.say, st.said, "combine_lock", goal, "",
                        "Combine waits: another goal run or command holds a goal lock.")
            continue
        except (UmwayiError, OSError):
            goalci.once(ctx.say, st.said, "combine_record", goal, "",
                        "Combine waits: a record could not be written or read, so nothing more was done.")
            continue
        if word == "pushed" and second:
            ctx.say(f"Goal combine: goal {goal} is on pull request #{second} with {len(third)} task(s) combined. Only "
                    "you merge it.")
        elif word == "conflict":
            goalci.once(ctx.say, st.said, "combine_conflict", goal, second,
                        goalcombine.describe_conflict(goal, tasks, second, third))
            st.idle = False
        elif word == "gate":
            st.idle = False  # G-0569: the gate said its one line and requeued the tasks from the stop on
        elif word == "ask":
            # point 4: the fix cap asked the owner with the one line already; the goal waits for the owner now
            goalci.once(ctx.say, st.said, "combine_ask", goal, "",
                        f"Goal combine: goal {goal} waits for the owner (the fix cap on the combined tip).")
        elif word in ("gh", "open_failed", "failed", "unrecorded", "worktree", "unfixed", "unlogged", "tester_failed",
                      "guide_failed", "fix_failed"):
            st.note(ctx, f"Goal combine: goal {goal} was not published ({word}).")


def _merge_entries(ctx, goal, task, head):
    """(result, main, at) of every recorded main merge of this head, or None when the event log cannot be read. `main`
    is the tip of origin/main the try ran against, or None for a record written before step 8 named it."""
    path = gs.events_path(ctx.root, goal, task)
    try:
        data = fsutil.read_regular(path, goallog.MAX_LOG + goallog.MAX_LINE + 1) if path.exists() else b""
    except OSError:
        return None
    return [(e["data"]["result"], e["data"].get("main"), e["at"]) for e in goallog.read(data)[0]
            if e["kind"] == goallog.MAIN_MERGE_KIND and e["data"]["head"] == head]


def _merge_done(ctx, goal, task, head):
    """The result words already recorded for this head of the pull request, or None when the event log cannot be read."""
    entries = _merge_entries(ctx, goal, task, head)
    return None if entries is None else [result for result, _main, _at in entries]


def _merge_record(ctx, goal, task, result, number, head, main=None):
    data = {"result": result, "pr": number, "head": head}
    if isinstance(main, str) and re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", main):
        data["main"] = main
    goallog.Writer(gs.events_path(ctx.root, goal, task), lambda: ctx.now).open().append(
        goallog.MAIN_MERGE_KIND, data)


def _merge_tries_today(ctx, goal, task, number):
    """How many main merge tries this pull request already has today (the UTC day of the loop's clock). 0 when the
    event log cannot be read or holds none."""
    from datetime import datetime, timezone
    try:
        today = datetime.fromtimestamp(int(ctx.now), timezone.utc).strftime("%Y-%m-%d")
    except (OverflowError, OSError, TypeError, ValueError):
        return 0
    path = gs.events_path(ctx.root, goal, task)
    try:
        data = fsutil.read_regular(path, goallog.MAX_LOG + goallog.MAX_LINE + 1) if path.exists() else b""
    except OSError:
        return 0
    return sum(1 for e in goallog.read(data)[0]
               if e["kind"] == goallog.MAIN_MERGE_KIND and e["data"].get("result") == "try"
               and e["data"].get("pr") == number and isinstance(e.get("at"), str)
               and e["at"][:10] == today)


def _fresh_main_tip(ctx):
    """Fetch origin/main and return its tip, or None when it cannot be read. The one extra fetch of step 8: the merge
    itself fetches too, so this only learns whether main moved since the recorded try."""
    from umwayi import goalgit as gg
    try:
        if goalpush._git(goalpush.fetch_argv(gg.real_root(ctx.root), gh=goalpush._gh_path()), home=True)[0] != 0:
            return None
    except (UmwayiError, OSError, ValueError):
        return None
    return gg.origin_main_tip(ctx.root)


def _retry_pair(ctx, goal, task, number, head):
    """The tip of origin/main when main moved since the newest recorded merge of this head and today's cap allows
    one more try (step 8: the one try is per pair of head and tip of main), else None. A record without a tip stops
    every pair, as before; an unreadable tip and a reached cap stop too."""
    entries = _merge_entries(ctx, goal, task, head) or []
    if not entries or any(pair is None for _result, pair, _at in entries):
        return None
    if _merge_tries_today(ctx, goal, task, number) >= MAIN_MERGE_MAX:
        return None
    main = _fresh_main_tip(ctx)
    if main is None or main == entries[-1][1]:
        return None
    return main


def _merge_try_ran(ctx, goal, task, head):
    """True when the last recorded try of this head counts. A try after which the task went to `running` and came
    back to `in review` with no builder `started` event in between does not count, so the loop may try that head
    once more (muse try 4, G-0187 T-02: the run itself ended in order with no builder). A try in which a builder
    did run still counts, and so does a second try however it ended: only one builder-less run is forgiven. A `try`
    with no run back to `in review` after it (a loop that ended during its try) counts as before. Step 8 (muse try 5):
    a try cut off by the old 120 second limit while its builder ran (a `stopped` event with reason `repair_time`
    after the builder `started` event) does not count either, once, so the head gets a real try with the longer
    limit. True when the log cannot be read or holds no try of this head: the loop refuses as before."""
    path = gs.events_path(ctx.root, goal, task)
    try:
        data = fsutil.read_regular(path, goallog.MAX_LOG + goallog.MAX_LINE + 1) if path.exists() else b""
    except OSError:
        return True
    events = goallog.read(data)[0]
    tries = [i for i, e in enumerate(events)
             if isinstance(e, dict) and e.get("kind") == goallog.MAIN_MERGE_KIND
             and isinstance(e.get("data"), dict) and e["data"].get("result") == "try" and e["data"].get("head") == head]
    if len(tries) != 1:
        return True
    asks = [i for i in range(tries[-1] + 1, len(events))
            if isinstance(events[i], dict) and events[i].get("kind") == goallog.MAIN_MERGE_KIND
            and isinstance(events[i].get("data"), dict) and events[i]["data"].get("result") == "asked"
            and events[i]["data"].get("head") == head]
    end = asks[0] if asks else len(events)
    window = events[tries[-1] + 1:end]
    started = [i for i, e in enumerate(window)
               if isinstance(e, dict) and e.get("kind") == "started" and isinstance(e.get("data"), dict)
               and e["data"].get("role") == "builder"]
    if started:
        cut = [i for i, e in enumerate(window)
               if isinstance(e, dict) and e.get("kind") == "stopped" and isinstance(e.get("data"), dict)
               and e["data"].get("reason") == "repair_time"]
        if any(c > s for s in started for c in cut):
            return False
        return True
    out = None
    for e in window:
        if not (isinstance(e, dict) and e.get("kind") == "state" and isinstance(e.get("data"), dict)):
            continue
        data_ = e["data"]
        if out is None and data_.get("from") == "in review" and data_.get("to") == "running" \
                and data_.get("reason") == "start":
            out = True
        elif out and data_.get("from") == "running" and data_.get("to") == "in review":
            return False
    return True


def _merge_open(ctx, goal, task, head, main=None):
    """The recorded results that still stop a new try of this head: `_merge_done`, unless its only try ran back to
    `in review` with no builder start (muse try 4), when nothing stops it. None when the log cannot be read. With
    `main` (step 8), only the pair of this head and that tip of origin/main stops a try: a record without a tip
    still stops every pair, but a record of another tip does not. A moved main is a new pair, not a second try."""
    entries = _merge_entries(ctx, goal, task, head)
    if entries is None:
        return None
    if main is not None and not any(pair is None for _result, pair, _at in entries):
        entries = [(result, pair, at) for result, pair, at in entries if pair == main]
        if not entries:
            return []
    done = [result for result, _pair, _at in entries]
    if done and "asked" in done and not _merge_try_ran(ctx, goal, task, head):
        return []
    return done


@contextlib.contextmanager
def _repair_locks(ctx, goal, task):
    """G-0102: the locks of one repair. Always the repair lock. G-0568 (owner order 2026-12-24): then the shared run lock and the
    task's own lock (`gr.task_try_locks`), no longer the run lock alone, so the repair works in the task's worktree beside
    the builds of other tasks and goals. A task that has a supervisor or another try holds its task lock: this raises
    `GoalLockBusy`. Gives True (the root's runs need not end first), as before for a repair that had the root."""
    with gr.repair_lock(ctx.root), gr.task_try_locks(ctx.root, goal, task):
        yield True


def _conflict(ctx, st):
    """Step 4, second part (G-0081): bring the one open published pull request up to date when GitHub says it conflicts.
    (G-0133) Every early return that stops work on a pull request says its cause once for each cause and head.
    True when a fix try of the conflict was asked for (G-0127), so what may stop a start is looked at again."""
    at = [None, None]  # the pull request and head being looked at, once known
    ran = []  # G-0127: a fix try of a conflict ran in this pass
    if _goal_mode_waits(ctx, st):
        return False
    try:
        _bring_up(ctx, st, at, ran)
    except gs.GoalLockBusy:
        goalci.once(ctx.say, st.said, "main_lock", *at,
                    "Main merge waits: a goal run or another goal command holds a goal lock.")
    except (UmwayiError, OSError):
        goalci.once(ctx.say, st.said, "main_record", *at,
                    "Main merge waits: a record could not be written or read, so nothing more was done.")
    return bool(ran)


def _fix_conflict(ctx, goal, task, repo, number, head, sleep):
    """G-0127: the one fix try after `merge_open` said `conflict`. Returns the word for the loop: `pushed`,
    `unrecorded`, `kill`, `stopped`, `owner` (the run itself asked the owner) or `conflict` (the try failed or could not
    start, so the loop asks the owner). The `try` names the tip of origin/main it runs against (step 8), read after
    the fetch the merge just did; when it cannot be read the record names no tip, as before."""
    if kill.stopped(kill.state(ctx.root)):
        return "kill"
    with gr.waited_goal_lock(ctx.root, sleep):
        _merge_record(ctx, goal, task, "try", number, head, gr.gg.origin_main_tip(ctx.root))
    env = dataclasses.replace(ctx.env(), out=lambda text: None)

    def publish(new):
        return goalpush.push_resolved(ctx.root, goal, task, repo, head, new, when=ctx.when)

    o = gr.run_merge_try(env, goal, task, head, goalconflict.task_checks(ctx.root, goal, task), publish)
    if o.word in (goalpush.PUSHED, "unrecorded"):
        return o.word
    if o.word == "kill_switch" or o.reason == "kill":
        return "kill"
    if o.state == "needs owner":
        return "owner"
    return "stopped" if o.state == "stopped" else "conflict"


def _ask_conflict(ctx, goal, task, number, head, word, sleep):
    """The `asked` names the tip of origin/main read now (step 8), so a later pass tells a new tip from this one.
    When it cannot be read the record names no tip, as before."""
    with gr.waited_goal_lock(ctx.root, sleep):
        row, _added = taskqueue.add_conflict(ctx.root, goal, task, number, word, ctx.when)
        _merge_record(ctx, goal, task, "asked", number, head, gr.gg.origin_main_tip(ctx.root))
    ctx.warn(f"{rules.ASK}: pull request #{number} conflicts with main ({word}). Nothing was published. "
             f"See {row.id} in the queue.")


def _bring_up_goal(ctx, st, repo, open_now, mine, at, ran) -> bool:
    """Step 8 for a combined goal's pull request: bring the goal branch up to date when GitHub says it conflicts.
    A clean merge runs through plumbing only, then the point-4 checks run again on the new tip and the goal branch is
    pushed; a real conflict asks the owner, as the combine itself does. The tries are counted on the last combined
    task, one try per pair of head and tip of main. True when a goal pull request was looked at."""
    def why(cause, line, number=None, head=None):
        goalci.once(ctx.say, st.said, cause, number, head, line)

    goals = sorted({goal for goal, _task, _number, _branch in mine})
    for goal in goals:
        try:
            tasks = goalcombine.goal_pull_tasks(ctx.root, goal)
        except (UmwayiError, OSError):
            continue
        if len(tasks) < 2:
            continue
        number = goalcombine.goal_pull_number(ctx.root, goal)
        if number not in (open_now or ()):
            continue
        task, branch = tasks[-1], goalcombine.branch(goal)
        at[0] = number
        answer, head = goalpr.merge_answer(repo, number, branch)
        at[1] = head
        if answer == "mergeable":
            if head is None or not goalpush.limit_number_clash(ctx.root, head, goalpush.limits_parts_of(ctx.root,
                                                                                                          head)):
                return True
            why("main_number", f"Main merge: a known limit of pull request #{number} has a number that main also has. "
                               "Main is merged into it, which gives it the next free number.", number, head)
            answer = "conflicting"
        if answer != "conflicting":
            cause = {"unknown": "GitHub does not yet say whether it can be merged",
                     "elsewhere": f"GitHub does not show it open on {branch}",
                     "unreadable": "the answer of GitHub on whether it can be merged could not be read"}[answer]
            why("main_" + answer, f"Main merge waits: pull request #{number}: {cause}.", number, head)
            return True
        key = ("main", goal, task, head)
        tried = f"Main merge: pull request #{number} already had its one try for this head, so it is not tried again."
        capped = (f"Main merge: pull request #{number} already had {MAIN_MERGE_MAX} main merge tries today, so no new "
                  "try starts today.")
        main = None  # step 8: the tip the retry runs against, once a moved main allowed it; else the records read it
        if key in st.held:
            main = _retry_pair(ctx, goal, task, number, head)
            asked_done = _merge_done(ctx, goal, task, head)
            if main is not None and asked_done is not None and "asked" in asked_done:
                main = None  # the owner was already asked for this head: the queue row answers, not a new try
            if main is None:
                if asked_done is not None and "asked" in asked_done:
                    why("main_tried", f"Main merge: pull request #{number} still conflicts with main. It waits for you "
                                      "(see the queue).", number, head)
                else:
                    why("main_tried", tried, number, head)
                return True
            st.held.discard(key)
        done = _merge_done(ctx, goal, task, head)
        if done is None:
            why("main_events", f"Main merge waits: the event log of goal {goal} task {task} cannot be read.",
                number, head)
            return True
        if main is None and _merge_open(ctx, goal, task, head):
            done = _merge_done(ctx, goal, task, head)
            if "asked" in done:
                why("main_tried", f"Main merge: pull request #{number} still conflicts with main. It waits for you (see the queue).",
                    number, head)
                return True
            main = _retry_pair(ctx, goal, task, number, head)
            if main is None:
                why("main_tried", tried, number, head)
                return True
        if _merge_tries_today(ctx, goal, task, number) >= MAIN_MERGE_MAX:
            why("main_capped", capped, number, head)
            return True
        gh = shutil.which("gh")
        goalci.RUNS_WHY = ""
        runs = goalci.read_runs(gh, repo, head)
        if runs is None:
            why("main_runs", f"Main merge waits: the CI runs of pull request #{number} could not be read "
                             f"(reason {goalci.runs_word()}).", number, head)
            return True
        if any(r["status"] != "completed" for r in runs):
            why("main_going", f"Main merge waits: a CI run of pull request #{number} is not finished.", number, head)
            return True
        try:
            with _repair_locks(ctx, goal, task):
                if _merge_open(ctx, goal, task, head, main) != []:
                    why("main_taken", f"Main merge: the record of pull request #{number} changed before this loop could try it, so "
                                      "nothing was done.", number, head)
                    return True
                st.held.add(key)  # one try for this pair, however it ends (a moved main is a new pair)
                main_tip = _fresh_main_tip(ctx)
                if main_tip is None:
                    why("main_tip", f"Main merge waits: the tip of origin/main could not be read, so pull request "
                                    f"#{number} was not brought up.", number, head)
                    return True
                word = goalcombine.merge_main(ctx.root, goal, main_tip)
                if word[0] == "ok":
                    with gr.waited_goal_lock(ctx.root, ctx.env().sleep):
                        _merge_record(ctx, goal, task, "try", number, head, main_tip)
                    loop = goalcombine.recheck_loop(ctx.root, goal, tasks, word[1], when=ctx.when, env=ctx.env(),
                                                    say=ctx.say)
                    if loop[0] != "ok":
                        # the cap already said its one line and asked the owner; any other word is said here
                        if loop[0] != "cap":
                            ctx.say(f"Main merge: pull request #{number} conflicts with main, but nothing was "
                                    f"published ({loop[1]}).")
                        return True
                    if not goalcombine.push_goal(ctx.root, goal, loop[1], task, when=ctx.when):
                        ctx.say(f"Main merge: pull request #{number} was merged with main and its checks passed, but "
                                "it was not pushed. Nothing was published.")
                        return True
                    ran.append(True)
                    with gr.waited_goal_lock(ctx.root, ctx.env().sleep):
                        _merge_record(ctx, goal, task, "pushed", number, head, main_tip)
                    ctx.say(f"Main merge: main is merged into {branch}, its checks passed and pull request #{number} "
                            "was updated.")
                    return True
                if word[0] == "conflict":
                    _ask_conflict(ctx, goal, task, number, head, "conflict", ctx.env().sleep)
                    return True
                ctx.say(f"Main merge: pull request #{number} conflicts with main, but nothing was published ({word[1]}).")
                return True
        except gs.GoalLockBusy:
            why("main_lock", f"Main merge waits: another goal run or another goal command holds a goal lock.",
                number, head)
            return True
    return False


def _behind_and_stuck(ctx, goal, task, number, branch, head, repo) -> bool:
    """Q-0645, Q-0447: True when the pull request sits behind main and held: its CI is red, or both judges
    rejected it with fix tries left. Only then does the main merge step take a mergeable pull request like a
    conflicting one, so main is merged into the task branch once before the next fix try. Reads only; anything
    that cannot be read is False. No new git words: the behind check is the read `goal publish` already uses,
    and the merge itself is the conflicting path below."""
    from umwayi import goalfix, goalgit as gg  # late: only this read needs them

    try:
        behind = gg.branch_behind_origin(ctx.root, branch)
    except (UmwayiError, OSError, ValueError):
        return False
    if not behind:
        return False
    try:
        events = goalci._events(ctx, goal, task)
    except (UmwayiError, OSError):
        events = None
    if goalfix.failed_tries(events) >= goalfix.MAX_TRIES:
        return False  # the cap is reached: no fix try can start, so no merge starts for one
    gh = shutil.which("gh")
    if isinstance(gh, str) and gh.startswith("/"):
        try:
            runs = goalci.read_runs(gh, repo, head)
        except (UmwayiError, OSError, ValueError):
            runs = None
        if runs is not None and any(r.get("conclusion") == "failure" for r in runs):
            return True
        if runs and any(r.get("status") != "completed" for r in runs):
            return True  # Q-1373: its base moved and its CI is still running: main is merged in first, so that CI is not awaited for an old base
    if not events:
        return False  # the reject check below needs the log; red alone already answered above
    pending = None
    for e in events:
        if not (isinstance(e, dict) and isinstance(e.get("data"), dict)):
            continue
        if e.get("kind") == goallog.PANEL_KIND:
            pending = e["data"]
        elif e.get("kind") == goalfix.FIX_TRY_KIND and e["data"].get("result") == "passed":
            pending = None  # a passed try took the reject away
    return (isinstance(pending, dict) and pending.get("rejects") == 2
            and pending.get("head") == head)  # the reject is for the head GitHub shows now


def _bring_up(ctx, st, at, ran):
    def why(cause, line, number=None, head=None):
        goalci.once(ctx.say, st.said, cause, number, head, line)

    if kill.stopped(kill.state(ctx.root)):
        mine = goalci._published(ctx)
        if mine:
            why("main_kill", f"Main merge waits: the kill switch is on or cannot be read, so nothing is done for pull request "
                             f"{goalci.numbers(mine)}.", goalci.numbers(mine))
        return
    repo = goalpush.origin_repo(ctx.root)
    mine = goalci._published(ctx)  # the logbook only: with none, GitHub is asked nothing
    if not mine:
        return
    published = goalci.numbers(mine)
    if not repo:
        why("main_origin", f"Main merge waits: origin is not one GitHub repo, so pull request {published} is not looked at.",
            published)
        return
    open_now = goalpr.open_numbers(repo)
    if open_now is None:
        why("main_list", f"Main merge waits: the open pull requests of {repo} could not be read.", published)
        return
    shut = [m for m in mine if m[2] not in open_now]
    mine = [m for m in mine if m[2] in open_now]
    if shut:
        # Q-0646: a pull request GitHub says CLOSED without a merge is recorded and its task needs the owner,
        # so the stale line below stops. What is left (another branch, MERGED, unreadable, unrecorded) still waits.
        shut = goalci.note_closed_without_merge(ctx, ctx.say, repo, shut, open_now)
    if not mine:
        if not shut:
            return
        left = goalci.numbers(shut)
        why("main_not_open", f"Main merge waits: pull request {left} of a task in review is not open on {repo}.", left)
        return
    if _bring_up_goal(ctx, st, repo, open_now, mine, at, ran):
        return  # a combined goal's pull request is brought up on the goal branch, not on a task branch
    mine = [m for m in mine if not _is_goal_entry(ctx, m)]
    mine = goalci.one_of(ctx.root, "main", mine)
    if len(mine) != 1:
        why("main_two", f"Main merge waits: more than one published pull request is open ({goalci.numbers(mine)}), so main is "
                        "merged into none.", goalci.numbers(mine))
        return
    goal, task, number, branch = mine[0]
    at[0] = number
    answer, head = goalpr.merge_answer(repo, number, branch)
    at[1] = head
    if answer == "mergeable":
        # git sees no conflict when two branches each took the same known-limits number in a file of their own, and
        # main breaks once both are merged (2026-12-14, five times). Such a pull request is merged with main like one
        # that conflicts; the merge gives its part the next free number.
        if head is None or not goalpush.limit_number_clash(ctx.root, head, goalpush.limits_parts_of(ctx.root, head)):
            if head is not None and _behind_and_stuck(ctx, goal, task, number, branch, head, repo):
                # Q-0645, Q-0447: behind main and held (red, or both judges rejected with fix tries left): main is
                # merged into the branch first, by the conflicting path below, once, before the next fix try.
                # No new git words: the branch check and the merge below are the steps that already run for a
                # conflicting pull request.
                answer = "conflicting"
            else:
                return
        else:
            why("main_number", f"Main merge: a known limit of pull request #{number} has a number that main also has. Main is "
                               "merged into it, which gives it the next free number.", number, head)
            answer = "conflicting"
    if answer != "conflicting":
        cause = {"unknown": "GitHub does not yet say whether it can be merged",
                 "elsewhere": f"GitHub does not show it open on {branch}",
                 "unreadable": "the answer of GitHub on whether it can be merged could not be read"}[answer]
        why("main_" + answer, f"Main merge waits: pull request #{number}: {cause}.", number, head)
        return
    key = ("main", goal, task, head)
    tried = f"Main merge: pull request #{number} already had its one try for this head, so it is not tried again."
    capped = (f"Main merge: pull request #{number} already had {MAIN_MERGE_MAX} main merge tries today, so no new "
              "try starts today.")
    main = None  # step 8: the tip the retry runs against, once a moved main allowed it; else the records read it
    if key in st.held:
        main = _retry_pair(ctx, goal, task, number, head)  # a moved main is a new pair, not the tried one
        asked_done = _merge_done(ctx, goal, task, head)
        if main is not None and asked_done is not None and "asked" in asked_done:
            main = None  # the owner was already asked for this head: the queue row answers, not a new try
        if main is None:
            if asked_done is not None and "asked" in asked_done:
                why("main_tried", f"Main merge: pull request #{number} still conflicts with main. It waits for you "
                                  "(see the queue).", number, head)
            else:
                why("main_tried", tried, number, head)
            return
        st.held.discard(key)
    done = _merge_done(ctx, goal, task, head)
    sleep = ctx.env().sleep
    if done == ["try"]:  # G-0127: a loop ended during its fix try; under the repair lock no try is going
        with gr.repair_lock(ctx.root):
            if _merge_done(ctx, goal, task, head) != ["try"]:
                return
            main = _retry_pair(ctx, goal, task, number, head)
            if main is None:
                _ask_conflict(ctx, goal, task, number, head, "conflict", sleep)
                return
            # Else main moved since that unfinished try: fall through to a new try at the new pair instead of
            # asking the owner about the old one.
    if done is None:
        why("main_events", f"Main merge waits: the event log of goal {goal} task {task} cannot be read.", number, head)
        return
    if main is None and _merge_open(ctx, goal, task, head):
        done = _merge_done(ctx, goal, task, head)
        if "asked" in done:
            why("main_tried", f"Main merge: pull request #{number} still conflicts with main. It waits for you (see the queue).",
                number, head)
            return
        # Step 8: the one try is per pair of head and tip of main, not per head. When main moved since the
        # newest record, fall through to a new try at the new pair.
        main = _retry_pair(ctx, goal, task, number, head)
        if main is None:
            why("main_tried", tried, number, head)
            return
    if _merge_tries_today(ctx, goal, task, number) >= MAIN_MERGE_MAX:
        why("main_capped", capped, number, head)
        return
    gh = shutil.which("gh")
    goalci.RUNS_WHY = ""
    runs = goalci.read_runs(gh, repo, head)
    if runs is None:
        why("main_runs", f"Main merge waits: the CI runs of pull request #{number} could not be read "
                         f"(reason {goalci.runs_word()}).", number, head)
        return
    if any(r["status"] != "completed" for r in runs):
        why("main_going", f"Main merge waits: a CI run of pull request #{number} is not finished.", number, head)
        return
    waiting = ("wait", goal, task, head)
    if waiting in st.held and not gr.run_free(ctx.root):
        st.note(ctx, f"Main merge: the fix try of pull request #{number} waits until no goal run holds the run lock.")
        return
    with _repair_locks(ctx, goal, task) as alone:
        if _merge_open(ctx, goal, task, head, main) != []:  # another loop was there before the lock was ours
            why("main_taken", f"Main merge: the record of pull request #{number} changed before this loop could try it, so "
                              "nothing was done.", number, head)
            return
        st.held.add(key)  # one try for this pair, however it ends (a moved main is a new pair)
        with gr.time_limit(REPAIR_S):
            word = goalpush.merge_open(ctx.root, goal, task, repo, head, when=ctx.when)
            if word not in (goalpush.PUSHED, "unrecorded", "kill") and gr.time_left() == 0:
                word = "timeout"
            elif word == "conflict":  # G-0127: one fix try merges main by hand, inside the same time limit
                if alone:
                    ran.append(True)
                    word = _fix_conflict(ctx, goal, task, repo, number, head, sleep)
                else:  # a builder is running: no second helper on this root. A later pass tries.
                    word = "busy"
                    st.held.discard(key)
                    st.held.add(waiting)
            limit = gr.time_limit_seconds()
        st.said.add(("main_tried", number, head))  # each line below names how the try ended, so a later pass adds none
        if word == "busy":
            st.note(ctx, f"Main merge: the fix try of pull request #{number} waits until no goal run holds the run lock.")
        elif word == "owner":
            with gr.waited_goal_lock(ctx.root, sleep):
                _merge_record(ctx, goal, task, "asked", number, head, gr.gg.origin_main_tip(ctx.root))
            ctx.warn(f"{rules.ASK}: the fix try of pull request #{number} stopped and needs you. Nothing was published.")
        elif word == "timeout":
            ctx.warn(f"Main merge: the repair try of pull request #{number} was cut off after {limit} seconds. Nothing "
                     "was published and this loop does not try it again.")
        elif word == goalpush.PUSHED:
            with gr.waited_goal_lock(ctx.root, sleep):
                _merge_record(ctx, goal, task, "pushed", number, head, gr.gg.origin_main_tip(ctx.root))
            ctx.say(f"Main merge: main is merged into {branch}, its checks passed and pull request #{number} was updated.")
        elif word in taskqueue.CONFLICT_WHY:
            _ask_conflict(ctx, goal, task, number, head, word, sleep)
        else:
            ctx.say(f"Main merge: pull request #{number} conflicts with main, but nothing was published ({word}).")


def _holds_pull_request(ctx, goal, t) -> bool:
    """The owner, 2026-12-13 (G-0179 T-02 held its own goal and two others): True for a task that was answered, has work
    on its branch and whose pull request was opened. Such a task holds the one pull request slot, and every finished
    task waits for that slot. So it is never made to wait behind them (no start gate is asked), and it is worked on
    where its work is: by a fix try on its branch, not by a build from the start. What an operating system does for
    the holder of a lock that others wait for: it runs first."""
    from umwayi import goalfix
    try:
        return goalfix.holds_work(t) and gl._published(ctx, goal, t["id"])
    except (UmwayiError, KeyError, TypeError):
        return False


def _holds_branch(ctx, goal, t) -> bool:
    """Seen live on 2026-12-14 (G-0191 T-02, three answers of the owner): True for a task that was answered, has work
    on its branch, whose branch is still there, and whose pull request was never opened (it stopped at the tester, so
    nothing was published). `_holds_pull_request` passed it over, so it was built from the start, found its own branch
    in the way and stopped as `leftover`, on every yes. It is worked on where its work is, by a fix try, like the
    holder of a pull request. It holds no slot, so it does not go before anything. A branch that cannot be read is
    False: the task is then built from the start, as before."""
    from umwayi import goalfix, goalgit
    try:
        if not goalfix.holds_work(t) or gl._published(ctx, goal, t["id"]):
            return False
        return bool(goalgit.run_git("branch_exists", ctx.root, BRANCH=t["branch"]).ok)
    except (UmwayiError, KeyError, TypeError, ValueError, OSError):
        return False


def _holds_branch_fixable(ctx, goal, t) -> bool:
    """Muse try 5, step 10: a branch-holding task with fix tries left holds its goal back for its fix try, as before.
    One whose fix tries ran out holds nothing back: no fix try can start for it, and the plain start goes on from its
    branch instead (`goalrun.answered_cap_point`). Anything that cannot be read still holds, as before."""
    from umwayi import goalfix
    if not _holds_branch(ctx, goal, t):
        return False
    try:
        if goalfix.failed_tries(gl._events(ctx, goal, t["id"])[0]) >= goalfix.MAX_TRIES:
            return False
    except (UmwayiError, KeyError, TypeError, ValueError, OSError):
        pass
    return True


def _holder_goals(ctx) -> set:
    """The goals with a task that holds an open pull request (`_holds_pull_request`). No task of such a goal is built
    from the start: the fix try of the holder comes first. A branch-holding task whose fix tries ran out holds nothing
    back (muse try 5, step 10): the plain start goes on from its branch."""
    found = set()
    try:
        for g in gs.list_goals(ctx.root):
            if any(_holds_pull_request(ctx, g, t) or _holds_branch_fixable(ctx, g, t)
                   for t in _tasks_of_open_goal(ctx, g) or ()):
                found.add(g)
    except UmwayiError:
        pass
    return found


def _main_is_behind(ctx) -> bool:
    try:
        return gr.gg.stale(ctx.root)  # read only, through goalgit's own allowlist; this module starts no git itself
    except (UmwayiError, gr.gg.Refused, OSError):
        return False


def _rules_refuse(ctx, goal, task):
    """Q-0401: the id of a rule that refuses the goal's builder a file of the task, or None. Anything that cannot be
    read is None: the try then starts as before."""
    from umwayi import agents, goalgit, goalpacket, goalrefuse
    try:
        packet = goalpacket.packet_from_dict(gs.read_task(ctx.root, goal, task)["packet"])
        platform = agents.find(agents.load(ctx.root), gs.read_goal(ctx.root, goal)["builder"]).platform
        folder = goalgit.worktree_path(goalgit.real_root(ctx.root), goal, task)
        found = goalrefuse.refused(ctx.root, folder, packet.files, platform, ctx.when)
        return found[0][1] if found else None
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, AttributeError):
        return None


def _check_module_missing(ctx, goal, task):
    """G-0616: the module a check of the task runs with `python3 -m unittest` that is in no file of the repo and in no file of the task,
    or None. A goal planned before G-0611 can hold such a check; a fix try cannot repair it (it ended in ModuleNotFoundError, run e2e28).
    Anything that cannot be read is None: the try then starts as before."""
    from pathlib import Path

    from umwayi import goalpacket
    try:
        packet = goalpacket.packet_from_dict(gs.read_task(ctx.root, goal, task)["packet"])

        def size(rel):
            p = Path(ctx.root) / rel
            return p.stat().st_size if p.is_file() else None
        return goalpacket.check_module_problem(packet.checks, packet.files, (), size)
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, AttributeError):
        return None


LINE_RETRY_SKIP = "Loop: no fix try starts now for goal {g} task {t}: {why}."  # G-0697b (Q-1403): a skipped failed task is named once per slice


@contextlib.contextmanager
def _fix_claim(root, goal, task):
    """G-0705f (E37-03, e2e37 lines 106-107: build-2 and build-3 both said "Fix try 2 of 3 starts" for one task in the same second, and the
    second then waited). One claim of a fix try for each task, taken BEFORE a lane announces the start and held until the try ends. A
    flock that is never waited for: a lane that finds it held yields False and says nothing. As a Kubernetes Lease or an etcd compare and swap
    gives an item to one worker before that worker says it has it. The kernel frees it when its holder dies. A claim that cannot be made
    (no flock here, a folder in the way) yields True: the old task lock still keeps two tries apart."""
    try:
        import fcntl
        if not os.path.isdir(str(root)):
            yield True  # no root folder (a test double): nothing to claim in
            return
        os.makedirs(os.path.join(str(root), ".umwayi"), exist_ok=True)
        fd = os.open(os.path.join(str(root), ".umwayi", f"fixclaim-{goal}-{task}.lock"), os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0), 0o600)
    except (ImportError, OSError):
        yield True
        return
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            yield False
            return
        yield True
    finally:
        os.close(fd)  # closing the descriptor drops the flock


@contextlib.contextmanager
def _start_gate(ctx, st, goal, task):
    """G-0724d (Q-1828, e2e49: `goal G-M0175 task T-01 did not start: blocked by lock (held by another run of the same task)` one second after
    its start): two lanes picked the task before either took the task lock. The claim of `_fix_claim` is taken BEFORE the run starts and held to
    its end, so the lane that loses starts nothing and says the one line, once. A claim that cannot be made yields True (the task lock still holds)."""
    with _fix_claim(ctx.root, goal, task) as got:
        if not got:
            st.idle = True
            st.note_once(ctx, ("start_gate", goal, task), f"Loop: goal {goal} task {task} did not start: blocked by: lock (held by another run of goal {goal} task {task}).")
        yield got


def _fix_running_now(root, goal, task) -> bool:
    """G-0714e (E39-20): True only while some lane holds the fix claim of this task right now. `st.running_fix` remembers a claim that was held in an
    EARLIER pass; the try may have ended since, and then the halt line must not say `after the running fix try`. Asks the same flock `_fix_claim` takes
    (and gives it back at once). A claim that cannot be made reads as not running, as `_fix_claim` yields True then."""
    with _fix_claim(root, goal, task) as got:
        return not got


LINE_SLICE_END_HELD = "Loop: slice end held: {n} fix try(s) ready, {left} s left; they start before the loop ends, no new build starts."  # Q-1442 (G-0705f)


_FREE_SEEN = {}  # G-0716p (E42-37): (root, goal, task) -> the free restart count of the last start line
_RECORD_RESTARTS = {}  # G-0716p: (root, goal, task) -> restarts after a record fault since the last free restart


def _free_note(ctx, goal, task) -> str:
    """G-0711b (E38-40, e2e38: `Fix tries: 0 (0 failed)` after free restarts, so the cap of 3 never showed for G-M0137): the start line of a fix try says
    ` (free restart N of 3, not counted)` when the task's log holds N `free_restart` events since its last counted `fix_try`. N is the free
    restart the task has just had (the try that follows it is the one this line starts), at most `goalrun.FREE_RESTARTS`. Empty when no restart is on. Never raises."""
    try:
        from umwayi import goalfix
        n = 0
        for e in gl._events(ctx, goal, task)[0]:
            if isinstance(e, dict) and e.get("kind") == goalfix.FIX_TRY_KIND:
                n = 0
            elif isinstance(e, dict) and e.get("kind") == goallog.FREE_RESTART_KIND:
                n += 1
        key = (str(getattr(ctx, "root", "")), goal, task)
        seen = _FREE_SEEN.get(key)
        _FREE_SEEN[key] = n
        if n and seen == n:
            # G-0716p (E42-37, e2e42 lines 540 and 579 printed `free restart 3 of 3` again after the record fault restarts, and a 4th block was counted): no
            # `free_restart` event was written since the last start line, so this restart is not a free restart of the block count. Own counter, own label.
            r = _RECORD_RESTARTS[key] = _RECORD_RESTARTS.get(key, 0) + 1
            return f" (restart {r} after a record fault or an uncounted end, not counted; it is not one of the {gr.FREE_RESTARTS} free restarts)"
        _RECORD_RESTARTS.pop(key, None)
        if n >= gr.FREE_RESTARTS:  # G-0717y (E44-14): the free restarts are all used, so the same uncounted end of this try counts (`bound_free_restart`): one rule, one count
            return f" (the {gr.FREE_RESTARTS} free restarts are used, so this try is counted if it ends the same way)"
        return f" (free restart {n} of {gr.FREE_RESTARTS}, not counted)" if n else ""
    except Exception:  # noqa: BLE001  a line never stops the loop
        return ""


def fix_holds(ctx, goal, t) -> bool:
    """G-0725a (guide review G-0415, note 2): the `holds_work` input of `goalfix.fix_try_ready`, for the loop's count (`_ready_fix_tries`) and the
    driver's end hold (`Driver.fix_ready_keys`) alike: True for a task that holds a pull request or a kept branch (`_holds_pull_request`,
    `_holds_branch`). Only a task answered with yes can hold work (`goalfix.holds_work`), so a failed or stopped task is False here. Never raises."""
    try:
        return bool(_holds_pull_request(ctx, goal, t) or _holds_branch(ctx, goal, t))
    except Exception:  # noqa: BLE001
        return False


def _ready_fix_tries(ctx, goal, st):
    """Q-1442 (G-0705f): how many fix tries could start now: a failed task (or one that holds a branch or pull request) with tries left,
    not asked for at this count yet and not waiting for a lock. Reads only; any fault says 0."""
    from umwayi import goalfix
    n = 0
    try:
        for g in ([goal] if goal != ALL else list(gs.list_goals(ctx.root))):
            for t in _tasks_of_open_goal(ctx, g) or ():
                holds = fix_holds(ctx, g, t)
                if t["state"] != "failed" and not holds:
                    continue
                failed = goalfix.failed_tries(gl._events(ctx, g, t["id"])[0])
                key = ("retry", g, t["id"], failed)
                busy = st.busy.get(key)
                aside = key in st.held or (g, t["id"]) in st.nostart or (busy is not None and st.passes < busy[0])
                if goalfix.fix_try_ready(t["state"], holds, failed, aside):  # G-0721b: the one test the driver's end hold uses too, with the same `holds` (`fix_holds`)
                    n += 1
    except Exception:  # noqa: BLE001  a count that cannot be read is 0: the loop ends as before
        return 0
    return n


def _publish_measure(ctx, st):
    """G-0721b: write this slice's run seconds and the tasks the loop set aside (held, no start, or waiting for a lock) for the driver's end
    hold (`goalfix.write_measure`). Never raises."""
    try:
        skip = {(k[1], k[2]) for k in st.held if isinstance(k, tuple) and len(k) > 2} | set(st.nostart)
        skip |= {(k[1], k[2]) for k, b in st.busy.items() if st.passes < b[0]}
        goalfix.write_measure(ctx.root, _RUNS, skip, _loop_name().strip().strip("()").replace("loop ", ""))  # G-0726d: one file for each lane
    except Exception:  # noqa: BLE001  a note for the driver never stops the loop
        pass


def _drain_hold(ctx, goal, st):
    """Q-1442 (G-0705f, e2e36 line: six fix tries were ready when the slice ended): after SIGUSR1 a build lane with ready fix tries and time above
    the fix floor starts them before it ends. True when a fix try was asked for (the pass goes on), else False (the loop ends as before)."""
    if lane() == PLAN_LANE:
        return False
    left = _build_left()
    if left is None or left < fix_floor():
        return False
    ready = _ready_fix_tries(ctx, goal, st)
    if not ready:
        return False
    st.note_once(ctx, ("drain_hold", ready), LINE_SLICE_END_HELD.format(n=ready, left=left))
    with gr.drain_fix(_build_left):  # G-0707b: the end ask is still set, so this fix try may wait out a pause only while slice time is left
        return bool(_retry_failed(ctx, goal, st))


def _drain_short(ctx, goal, st):
    """Q-1930 (e2e56: the drain stopped every new build with 1240 s of loop time left and docs tasks queued). After SIGUSR1 a build lane goes on
    with the pass when the next task is a short docs or tests task that fits the loop's own time (`short_after_drain`): True, else False (the loop
    ends as before). It reads the pick with the file lock (`_guarded_pick`), so a task that overlaps a running one is not picked. At most
    `DRAIN_SHORT_PASSES` passes of one loop run go on this way (each pass that answers True counts, whether or not a run begins), so the loop never
    idles to the deadline. N39: the normal pass picks the task again with its own draw; the pick here is not handed on, so the two picks stay
    independent and a task that was taken meanwhile is not started twice."""
    if lane() == PLAN_LANE:
        return False
    if getattr(st, "drain_mark", None) != st.started:
        st.drain_mark, st.drain_n = st.started, 0
    if st.drain_n >= DRAIN_SHORT_PASSES:
        return False
    if not short_after_drain(("docs/x",))[0]:  # cheap: not even the shortest floor plus the margin is left
        return False
    pick = _guarded_pick(ctx, st, None if goal == ALL else goal, ())
    if pick is None or not short_after_drain(gr.plan_files(ctx.root, pick[0], pick[1]))[0]:
        return False
    st.drain_n += 1
    return True


RELEASE_MAX = 3  # G-0715i: how often one retry key is given back in a loop run (a try that keeps ending uncounted must not spin)


def _release_uncounted(ctx, st, key, g, t, before, ran=None):
    """G-0715i (E41-31, Q-1674): a fix try that ended and was NOT counted (a `proxy_body` free restart, a `record` failure) leaves the count of
    failed tries as it was, so its key `("retry", g, t, failed)` would stay held for this whole loop run and the try never started again
    (e2e41: 2 tries ready, 2 lanes idle for 8 minutes). The key is given back, at most RELEASE_MAX times, when `fix_run` answered a real non zero
    exit code (it says `NOT counted` and returns it) AND the count did not change. A counted try, a pass, or a double that answers no code keeps its key."""
    try:
        if not isinstance(ran, int) or isinstance(ran, bool) or ran == OK:
            return
        if len(gl._fix_results(ctx, g, t)) != before:
            return
        n = st.released.get(key, 0)
        if n >= RELEASE_MAX:
            return
        st.released[key] = n + 1
        st.held.discard(key)
        st.note(ctx, f"Loop: the fix try of goal {g} task {t} was not counted (a free restart or a record that was not written), so its key is released "
                     f"and the try is asked for again ({n + 1} of {RELEASE_MAX})." + _loop_name())
    except Exception:  # noqa: BLE001  a help: a fault or a test double keeps the key held, as before
        return


LINE_SLOT_WAIT = ("Loop: the fix try of goal {g} task {t} waits: its builder already said the task is satisfied, its branch holds the work, and {why}. "
                  "No builder runs for it now (it would find the same and cost about 100 UU). It goes on when a slot is free.")  # N-26 (Q-1909), N-27: {why} is true for the limit in use
SLOT_WHY_ONE = "pull request #{n} holds the one pull request slot"
SLOT_WHY_MANY = "{open} pull requests are open and the limit is {limit} (first #{n})"
SLOT_WHY_GOAL = "pull request #{n} of the same goal is open and its tasks go in order ({open} open, limit {limit})"


def slot_wait_why(holder, reason, n_open, limit) -> str:
    """N-27: the words after `and` in LINE_SLOT_WAIT, true for the limit in use (`goalpr.open_limit`). With a limit of 1 any open pull request holds the slot; with
    more, the count and the limit are named, because 1 open of 4 holds nothing back unless it is of the same goal. Pure."""
    if limit <= 1:
        return SLOT_WHY_ONE.format(n=holder)
    if reason == "goal":
        return SLOT_WHY_GOAL.format(n=holder, open=n_open, limit=limit)
    return SLOT_WHY_MANY.format(n=holder, open=n_open, limit=limit)


def _slot_wait_holder(ctx, g, t, split=None):
    """N-26 (Q-1909, e2e55 G-M0207 T-01: four already_done builder runs, 100 UU each, while the own PR 606 held the one slot). (the number of the
    open pull request that holds the slot, the reason word of `goalpr.slot`, the open pull requests counted, the limit) when this failed task should wait for it, else None. It waits only when a builder already said the
    task is satisfied (a logged free restart of the cause already_done), its branch exists and holds a tip past the base, and no pull request
    slot is free for it. A Kubernetes Job is not run again while it has finished and its output cannot be taken yet. Reads only; never raises, a
    doubt gives None and the try starts as before. Q-1924: `split` is a dict that the caller keeps for ONE pass; the first failed task asks GitHub for the
    open pull request list (`goalpr.open_split`) and the other failed tasks of the pass use that answer, so a pass reads the list once, not once per task."""
    try:
        from umwayi import goalgit
        if t.get("state") != "failed" or not t.get("branch"):
            return None
        events = gl._events(ctx, g, t["id"])[0]
        if not any(isinstance(e, dict) and e.get("kind") == goallog.FREE_RESTART_KIND and isinstance(e.get("data"), dict)
                   and e["data"].get("cause") == "already_done" for e in events):
            return None
        tip, base = t.get("tip"), t.get("base")
        if tip and base and tip == base:
            return None
        if not goalgit.run_git("branch_exists", ctx.root, BRANCH=t["branch"]).ok:
            return None
        repo = goalpush.origin_repo(ctx.root)
        if split is None:
            got = goalpr.open_split(repo) if repo else None
        else:
            if repo not in split:
                split[repo] = goalpr.open_split(repo) if repo else None
            got = split[repo]
        if got is None or got[0] is None:
            return None
        busy, outside = got
        own = goalpr.own_number(ctx.root, g, t["id"])
        free, holder, why = goalpr.slot(ctx.root, repo, g, own=() if own is None else (own,), busy=busy,
                                        outside=outside if own is None or own not in busy else ())
        if free is False and holder:
            return holder, why, len(busy) + len(outside), goalpr.open_limit(ctx.root)  # N-27: the line names the count and the limit it measured
        return None
    except Exception:  # noqa: BLE001  a doubt starts the try, as before
        return None


LINE_FREE_WAIT = "Loop: goal {g} task {t}: the next fix try waits {s} s (back-off after a free restart); the lane starts other work meanwhile."
LANE_GAP_SAY_S = 10  # Q-1942: a gap between the end of a fix try and the start of the next one is said from this many seconds
LINE_LANE_GAP = "Loop: lane gap: fix try {n} of goal {g} task {t} started {s} s after the try before it ended"


def _free_left(ctx, g, t) -> int:
    """Q-1942: the seconds the free restart back-off of this task still runs (`goalrun.free_wait_left`); 0 on any fault, so a try is never held by a guess."""
    try:
        return gr.free_wait_left(ctx.root, g, t, ctx.env().now())
    except Exception:  # noqa: BLE001
        return 0


def _gap_text(st, g, t, n):
    """Q-1942 (e2e56: 11 gaps of about 25 s between a failed fix try and the next one in build-1): one line with the seconds when the next try of a task
    starts LANE_GAP_SAY_S or more after the last one ended, so the next run shows what a gap costs. "" for a first try or a short gap."""
    ended = (getattr(st, "fix_end", None) or {}).pop((g, t), None)  # a test double of the state may have no such map
    if not isinstance(ended, (int, float)):
        return ""
    gap = int(_mono() - ended)
    return LINE_LANE_GAP.format(n=n, g=g, t=t, s=gap) if gap >= LANE_GAP_SAY_S else ""


def _fast_fix(ctx, goal, st):
    """Q-1942: the pass after a fix try asks for the next try first. Each pass ran `_observe`, the audit, the adopt, publish, combine and ready steps
    (GitHub reads and the goal lock, shared with the other lanes) before `_retry_failed`, so the next try started 20 to 26 s after the last one ended
    (e2e50-0442 lines 170 to 174, 200 to 206, 250 to 267). A try that ended in a task with fix tries left needs none of them first: its records are
    on disk and a task that went to review is published by the next normal pass. True when a try was asked for (the pass is over), else False and the
    normal pass runs. A scheduler dispatches the next ready job at once and does its bookkeeping beside it."""
    st.fast_fix = False
    goalpr.memo_start()
    retried = _retry_failed(ctx, goal, st)
    _publish_measure(ctx, st)
    return retried


def _retry_failed(ctx, goal, st):
    with contextlib.ExitStack() as claims:
        return _retry_failed_claimed(ctx, goal, st, claims)


def _retry_failed_claimed(ctx, goal, st, claims):
    """G-0256 (queue rows Q-0187 and Q-0202): a failed task gets a fix try by itself, on its own branch, while it has
    tries left (`goalfix.MAX_TRIES`). One try in a pass, and one for each count of failed tries in a run of the loop, so
    a try that could not start is not asked for again and again. It is the same `goal fix G T --run` the owner would
    type, with its rules, budget and locks. True when a try was asked for."""
    from umwayi import gapfeed, goalfix
    try:
        split_memo = {}  # Q-1924: the open pull request list, asked once in this pass
        goals = [goal] if goal != ALL else [g for g in gs.list_goals(ctx.root)]
        for g in goals:
            kept = _tasks_of_open_goal(ctx, g)
            for t in kept or ():
                holder = _holds_pull_request(ctx, g, t)
                kept = False if holder or t["state"] == "failed" else _holds_branch(ctx, g, t)
                if t["state"] != "failed" and not holder and not kept:
                    continue
                failed = goalfix.failed_tries(gl._events(ctx, g, t["id"])[0])
                key = ("retry", g, t["id"], failed)
                if t["state"] == "failed" and key not in st.held and gs.task_free(ctx.root, g, t["id"]) and gl.close_satisfied(ctx, g, t["id"]):
                    st.held.add(key)  # G-0724d (Q-1818): already satisfied on main: closed here, before a repeat hold or the cap can fail or restart it
                    continue
                same = t["state"] == "failed" and gapfeed.repeat_hold(ctx.root, g, t["id"])  # G-0714c (E40-04): two runs ended on one cause: held, one gap row
                if same:
                    st.held.add(key)
                    st.nostart.add((g, t["id"]))
                    st.note_once(ctx, ("same_cause", g, t["id"]), gapfeed.LINE_SAME_CAUSE % (g, t["id"], same[1], same[0], same[2], same[3]))
                    gapfeed.feed_same_cause(ctx.root, g, t["id"], same, ctx.when)
                    continue
                if failed >= goalfix.MAX_TRIES or key in st.held:
                    why = "the fix tries are used" if failed >= goalfix.MAX_TRIES else "the try for this count was already asked"
                    if failed >= goalfix.MAX_TRIES and t["state"] != "failed":  # G-0716p (E42-17): a queued task goes on from its kept work, not by a fix try; its file line is released
                        why += (f"; the task is {t['state']}, so it goes on from its kept work when its files are free "
                                "and the goals behind it do not wait for it")
                    st.note_once(ctx, ("retry_skip", g, t["id"], why), LINE_RETRY_SKIP.format(g=g, t=t["id"], why=why))  # G-0697b (Q-1403)
                    continue
                left = _free_left(ctx, g, t["id"])
                if left > 0:  # Q-1942: the back-off of a free restart belongs to the task, not to the lane: other work starts meanwhile
                    st.note_once(ctx, ("free_wait", g, t["id"], failed), LINE_FREE_WAIT.format(g=g, t=t["id"], s=left))
                    st.soon = True  # the wait after an idle pass is the short one, so the try starts as soon as the back-off ends
                    if goal == ALL:
                        continue
                    st.idle = True  # a loop of one goal waits and does not end on the failed task
                    return True
                busy = st.busy.get(key)
                if busy is not None and st.passes < busy[0]:
                    st.note_once(ctx, ("retry_skip", g, t["id"], "wait"), LINE_RETRY_SKIP.format(g=g, t=t["id"], why="it waits for a free lock or slot"))
                    if goal == ALL:
                        continue  # scan 7: the lock was busy; this goal waits for its next ask and the other goals go on
                    st.idle = True  # a loop of one goal waits and does not end on the failed task
                    return True
                rule = _rules_refuse(ctx, g, t["id"])
                if rule:
                    # Q-0401 (G-0180 T-01): a fix try cannot write a file that the rules refuse the builder. Three
                    # tries repeated the same refusal there. No try starts; the owner is told once.
                    st.held.add(key)
                    st.nostart.add((g, t["id"]))
                    st.note(ctx, f"Loop: no fix try starts for goal {g} task {t['id']}: rule {rule} refuses the builder a "
                                 "file of the task, so a try would end the same way. It is for you.")
                    continue
                module = _check_module_missing(ctx, g, t["id"])
                if module:
                    st.held.add(key)
                    st.nostart.add((g, t["id"]))
                    st.note(ctx, f"Loop: no fix try starts for goal {g} task {t['id']}: its check names the module {module}, which does not "
                                 "exist and which no task creates, so a try would end in ModuleNotFoundError. The plan needs a new check.")
                    continue
                waits_for = _slot_wait_holder(ctx, g, t, split_memo)
                if waits_for:  # N-26 (Q-1909): no builder run while the branch holds the work and only the pull request slot is busy
                    st.nostart.add((g, t["id"]))
                    st.note_once(ctx, ("slot_wait", g, t["id"]), LINE_SLOT_WAIT.format(g=g, t=t["id"], why=slot_wait_why(*waits_for)))
                    if goal == ALL:
                        continue
                    st.idle = True  # a loop of one goal waits and does not end on the failed task
                    return True
                if not build_may_start(lambda line: st.note_once(ctx, ("no_build", "fix"), line), "fix try", floor=fix_floor()):
                    st.nostart.add((g, t["id"]))
                    return False  # G-0514: no builder starts, the try is not marked held and not counted
                if not claims.enter_context(_fix_claim(ctx.root, g, t["id"])):
                    st.nostart.add((g, t["id"]))  # G-0705f (E37-03): another lane claimed this fix try first; it says the start, this lane says nothing
                    st.running_fix.add((g, t["id"]))  # G-0713d (E39-20): the halt line then says it is halted after that running try
                    continue
                if goalfix.failed_tries(gl._events(ctx, g, t["id"])[0]) != failed:
                    st.nostart.add((g, t["id"]))  # the lane that held the claim ended its try after this pass read the count: the next pass reads it again
                    continue
                if not gs.task_free(ctx.root, g, t["id"]):
                    st.nostart.add((g, t["id"]))
                    # G-0616: the task lock is held, so the try cannot start. Say it once (`st.note` drops a line said in the
                    # last pass), ask again after the same doubling wait, and do not announce a start that does not happen.
                    n = (busy[1] if busy else 0) + 1
                    if n <= RETRY_BUSY_MAX:
                        st.busy[key] = (st.passes + 2 ** n, n)
                        st.idle = True
                    if gs.holder_is_own_lane(ctx.root, g, t["id"]):  # G-0689b (R1-21): the holder is this loop's own other lane: not a foreign run
                        st.note(ctx, LINE_OWN_LANE.format(g=g, t=t["id"]))
                        return True
                    st.note(ctx, f"Loop: the fix try of goal {g} task {t['id']} waits: another umwayi goal run works on it."
                                 + (" It is asked for again after a wait." if n <= RETRY_BUSY_MAX else ""))
                    return True
                if t["state"] == "failed" and gl.close_satisfied(ctx, g, t["id"]):  # G-0706c (NEW-C-06): already satisfied on main: closed, no builder run
                    st.held.add(key)
                    continue
                if gr.worktrees_full(ctx.root):
                    # G-0681a (e2e33: "starts again after the cleanup" 13 times, no cleanup ever ran): sweep first, announce the start only
                    # when a slot is free. A full root that nothing can free backs off (2, 4, 8 passes) and says so once per goal.
                    freed = gr.free_worktrees(ctx.root)
                    shown = gl._said_once(ctx, "worktree_sweep", "sweep") if freed else None  # G-0696a (S3-16)
                    if shown:
                        st.note(ctx, gr.WORKTREE_SWEEP_LINE.format(n=len(freed)) + shown[len("sweep"):])
                    if not freed and gr.worktrees_full(ctx.root):
                        n = (busy[1] if busy else 0) + 1
                        st.busy[key] = (st.passes + 2 ** min(n, RETRY_BUSY_MAX), n)
                        st.idle = True
                        st.note_once(ctx, ("cap_wait", g, t["id"]), f"Loop: the fix try of goal {g} task {t['id']} waits: eight worktrees exist and none "
                                     "could be given back, every one is being worked on. It is asked for again after a wait; no try was used.")
                        if goal == ALL:
                            continue
                        return True
                st.held.add(key)
                st.nostart.discard((g, t["id"]))
                if holder:
                    ctx.say(f"Loop: goal {g} task {t['id']} was answered and its pull request is open. Fix try {failed + 1} of "
                            f"{goalfix.MAX_TRIES}{_free_note(ctx, g, t['id'])} starts by itself, on the task's own branch, before anything that waits for it." + _loop_name())
                elif kept:
                    ctx.say(f"Loop: goal {g} task {t['id']} was answered and its work is on its branch, with no pull request "
                            f"yet. Fix try {failed + 1} of {goalfix.MAX_TRIES}{_free_note(ctx, g, t['id'])} starts by itself, on the task's own branch, and "
                            "not a build from the start." + _loop_name())
                else:
                    ctx.say(f"Loop: goal {g} task {t['id']} failed. Fix try {failed + 1} of {goalfix.MAX_TRIES}{_free_note(ctx, g, t['id'])} starts by itself, "
                            "on the task's own branch." + _loop_name())  # G-0702c (E36-54): a fix try names its lane as a build does
                gap_line = _gap_text(st, g, t["id"], failed + 1)  # Q-1942
                if gap_line:
                    ctx.say(gap_line)
                lane_started = _lane_text(g, t["id"])  # G-0706e (E36-17, Q-1480): a fix try is work of a lane, as a build is
                if lane_started:
                    ctx.say(lane_started)
                _flush()  # G-0616: the start line leaves before the try writes (a try 3 verdict showed above its own start line)
                fix_mark = loopspend.mark()  # G-0698b (Q-1408)
                fix_began = _mono()  # G-0702c (E36-17, E36-54): the end line says how long the lane was busy
                try:
                    tries_before = len(gl._fix_results(ctx, g, t["id"]))
                    ran = gl.fix_run(ctx, g, t["id"])
                    _release_uncounted(ctx, st, key, g, t["id"], tries_before, ran)
                    _BUSY[0] += int(max(0, _mono() - fix_began))
                    goalfix.note_history(ctx.root, "fix", _mono() - fix_began)  # Q-1887: the history the next slice's floor reads
                    spent = loopspend.runs_text(loopspend.runs_since(fix_mark))
                    ctx.say(f"Loop: fix try {failed + 1} of goal {g} task {t['id']} ended after {int(max(0, _mono() - fix_began))} s.{spent}" + _loop_name())
                    lane_ended = _lane_text(g, t["id"], _mono() - fix_began)
                    if lane_ended:
                        ctx.say(lane_ended)
                    st.fast_fix = True  # Q-1942: the next pass asks for the next fix try before the publish and merge steps
                    if isinstance(getattr(st, "fix_end", None), dict):
                        st.fix_end[(g, t["id"])] = _mono()
                except gl.AskFirst as e:
                    # Scan 7 (Q-0373): a busy lock clears by itself (another loop's build ends). It was final for the
                    # whole loop run, and the next pass ended the loop on the failed task. Now the try is asked for
                    # again after a wait that doubles (2, 4, 8 ... passes), at most RETRY_BUSY_MAX times.
                    n = (busy[1] if busy else 0) + 1
                    if n <= RETRY_BUSY_MAX:
                        st.held.discard(key)
                        st.busy[key] = (st.passes + 2 ** n, n)
                        st.idle = True
                    if "another umwayi goal run" in str(e) and gs.holder_is_own_lane(ctx.root, g, t["id"]):  # G-0689b (R1-21): the race of two lanes on one task
                        st.note(ctx, LINE_OWN_LANE.format(g=g, t=t["id"]))
                        return True
                    st.note(ctx, f"Loop: the fix try of goal {g} task {t['id']} did not start. {e}"
                                 + (" It is asked for again after a wait." if n <= RETRY_BUSY_MAX else ""))
                except (gl.Refused, UsageError) as e:
                    st.note(ctx, f"Loop: the fix try of goal {g} task {t['id']} did not start. {e}")
                return True
    except gs.RecordFailed:
        raise
    except UmwayiError:
        st.note(ctx, "Loop: a failed task could not be read, so no fix try starts by itself.")
    return False


def _ready(ctx, st):
    """Step 4, third part (G-0131): mark the one open published draft ready, once, so that CI starts. Never merges."""
    if goalbranch.mode(ctx.root) == goalbranch.GOAL:
        return  # a goal's pull request is marked ready by `goalbranch.publish`, when its last task is in review
    try:
        _mark_ready(ctx, st)
    except gs.GoalLockBusy:
        st.note(ctx, "Ready waits: another goal command holds the goal lock.")
    except (UmwayiError, OSError):
        st.note(ctx, "Ready waits: a record could not be written or read, so nothing more was done.")


def _is_goal_entry(ctx, entry) -> bool:
    """True when a published entry is one task of a combined goal's pull request: those are marked ready, merged and
    repaired on the goal branch, never on a task branch. Reads only."""
    goal, _task, number, _branch = entry
    try:
        return bool(goalcombine.is_combined(gs.read_goal(ctx.root, goal))
                    and number == goalcombine.goal_pull_number(ctx.root, goal))
    except (UmwayiError, OSError):
        return False


def _mark_ready_goal(ctx, st, repo, open_now) -> bool:
    """Mark the one open combined goal pull request ready on its goal branch, once, so CI starts. True when one was
    looked at (marked or refused for this loop), else False. A task left out of the combine is not touched."""
    try:
        views = gs.view(ctx.root)
    except (UmwayiError, OSError):
        return False
    for goal in sorted(views):
        try:
            tasks = goalcombine.goal_pull_tasks(ctx.root, goal)
        except (UmwayiError, OSError):
            continue
        if len(tasks) < 2:
            continue
        number = goalcombine.goal_pull_number(ctx.root, goal)
        if number not in (open_now or ()):
            continue
        task = tasks[-1]
        if goalpr.ready_tried(ctx.root, goal, task, number):
            return True
        key = ("ready", goal, task, number)
        if key in st.held:
            return True  # the rule refused in this loop; a restarted loop asks again
        try:
            word = goalcombine.mark_goal_ready(ctx.root, goal, number, repo, when=ctx.when)
        except (UmwayiError, OSError):
            st.note(ctx, "Ready waits: a record could not be written or read, so nothing more was done.")
            return True
        if word == "marked":
            ctx.say(f"Ready: pull request #{number} of goal {goal} was marked ready, so that CI starts. Only you "
                    "merge it.")
        elif word in ("no", "ask", "unlogged"):
            st.held.add(key)
            ctx.warn(f"Ready: the goal_publish rule did not say Yes ({word}), so pull request #{number} of goal "
                     f"{goal} stays a draft.")
        elif word in ("failed", "unrecorded"):
            ctx.warn(f"Ready: marking pull request #{number} of goal {goal} ready was tried and not confirmed "
                     f"({word}). It is not tried again; look at it yourself.")
        return True
    return False


def _mark_ready(ctx, st):
    if kill.stopped(kill.state(ctx.root)):
        return
    repo = goalpush.origin_repo(ctx.root)
    mine = goalci._published(ctx) if repo else []  # the logbook only: with none, GitHub is asked nothing
    if all(goalpr.ready_tried(ctx.root, goal, task, number) for goal, task, number, _branch in mine):
        return
    open_now = goalpr.open_numbers(repo)
    if _mark_ready_goal(ctx, st, repo, open_now):
        return
    mine = [m for m in mine if m[2] in (open_now or ()) and not goalpr.ready_tried(ctx.root, m[0], m[1], m[2])
            and not _is_goal_entry(ctx, m)]
    if _mark_ready_goal(ctx, st, repo, open_now):
        return  # a combined goal's pull request is marked ready on the goal branch, not on a task branch
    mine = [m for m in mine if not _is_goal_entry(ctx, m)]
    mine = goalci.one_of(ctx.root, "ready", mine)
    if len(mine) != 1:
        return
    goal, task, number, _branch = mine[0]
    key = ("ready", goal, task, number)
    if key in st.held:
        return  # the rule refused in this loop; a restarted loop asks again
    word = goalpr.mark_ready(ctx.root, goal, task, repo, number, when=ctx.when)
    if word == "marked":
        ctx.say(f"Ready: pull request #{number} was marked ready, so that CI starts. "
                + gl._who_merges(ctx, "Only you merge it."))  # G-0686c (R3-01)
    elif word in ("no", "ask", "unlogged"):
        st.held.add(key)
        ctx.warn(f"Ready: the goal_publish rule did not say Yes ({word}), so pull request #{number} stays a draft.")
    elif word in ("failed", "unrecorded"):
        ctx.warn(f"Ready: marking pull request #{number} ready was tried and not confirmed ({word}). It is not tried again; "
                 "look at it yourself.")


READY_END_WAIT_S = 240  # N29 (E56-12): the most the slice end waits for the skipped draft runs of a pull request to finish
READY_END_LOOK_S = 10


def ready_at_end(ctx, *, sleep=time.sleep, mono=time.monotonic, wait_s=READY_END_WAIT_S, look_s=READY_END_LOOK_S) -> int:
    """N29 (E56-12, Q-1926): the end step that marks a draft ready when no loop pass is left to do it. e2e56 opened #608 in the last pass, every
    loop was asked to end, and nothing ran `_mark_ready` again: the draft held the one slot for ever with every CI job skipped. As a merge queue
    waits for its required checks before it acts, the step waits (at most `wait_s`) for the skipped draft runs to end, because a push and the
    ready mark together get the real run cancelled by the skipped one. It asks `goalpr.mark_ready` (or `goalcombine.mark_goal_ready`), so
    the `goal_publish` rule is asked as in a loop pass. Only the open pull requests the logbook says umwayi opened for a task in review, only
    while they are drafts, once each (the logbook says `tried`). One line each. Returns how many were marked. Never merges."""
    if kill.stopped(kill.state(ctx.root)):
        return 0
    repo = goalpush.origin_repo(ctx.root)
    if not repo:
        return 0
    try:
        mine = [m for m in goalci._published(ctx) if not goalpr.ready_tried(ctx.root, m[0], m[1], m[2])]
        open_now = goalpr.open_numbers(repo)
    except (UmwayiError, OSError):
        return 0
    todo = {}  # number -> (goal, task, is the goal pull request of a combined goal, branch)
    for goal, task, number, branch in mine:
        if number in (open_now or ()) and number not in todo:
            whole = _is_goal_entry(ctx, (goal, task, number, branch))
            todo[number] = (goal, task, whole, goalcombine.branch(goal) if whole else branch)
    begun, marked = mono(), 0
    gave_up = {n for n, (goal, task, _whole, _branch) in todo.items() if goalpr.ready_waited(ctx.root, goal, task, n)}
    while todo:
        for number, (goal, task, whole, branch) in sorted(todo.items()):
            view = goalpr.draft_view(repo, number)  # N30 (Q-1929): one gh read a poll, passed down
            if view is None or goalpr.is_draft(repo, number, branch, view=view) is not True:
                todo.pop(number)  # ready already, closed, merged or not readable: not this step's
                continue
            try:
                word = (goalcombine.mark_goal_ready(ctx.root, goal, number, repo, when=ctx.when, pr_view=view) if whole
                        else goalpr.mark_ready(ctx.root, goal, task, repo, number, when=ctx.when, pr_view=view))
            except (UmwayiError, OSError):
                todo.pop(number)
                ctx.warn(f"Ready at slice end: pull request #{number} stays a draft: a record could not be written or read.")
                continue
            if word == "waits":
                if number in gave_up:
                    todo.pop(number)  # N30 (Q-1928): a wait was spent on it before; one more try, no wait, no second warning
                continue
            todo.pop(number)
            if word == "marked":
                marked += 1
                ctx.say(f"Ready at slice end: pull request #{number} was marked ready after {int(mono() - begun)} s, when its skipped draft runs had "
                        "ended and no loop pass was left, so that CI starts. " + gl._who_merges(ctx, "Only you merge it."))
            elif word in ("no", "ask", "unlogged"):
                ctx.warn(f"Ready at slice end: the goal_publish rule did not say Yes ({word}), so pull request #{number} stays a draft.")
            elif word in ("failed", "unrecorded"):
                ctx.warn(f"Ready at slice end: marking pull request #{number} ready was tried and not confirmed ({word}). It is not tried again; "
                         "look at it yourself.")
        if not todo or mono() - begun + look_s > wait_s:
            break
        sleep(look_s)
    for number in sorted(todo):
        goal, task = todo[number][0], todo[number][1]
        if number in gave_up:
            continue
        goalpr.note_wait_gave_up(ctx.root, goal, task, number, when=ctx.when)
        ctx.warn(f"Ready at slice end: pull request #{number} is still a draft after {int(mono() - begun)} s: its draft runs did not end. "
                 "This is said once. It is tried again at the next slice end, with no wait.")
    return marked


EMPTY_CAUSE_WORDS = {
    "nothing_built": "the builder changed no file of the task and a file the task has to make is not there (no file)",
    "already_done": "the builder changed no file of the task and every file it lists was already there (no change)",
}  # E44-36: the task reason `empty` has these two causes


def empty_cause(ctx, goal, t) -> str:
    """E44-36 (e2e44 G-M0143 T-01: `failed (empty)` and nothing else): a sentence that names what was empty, read from the cause the failed
    try kept (`tries.json`). Empty text for a reason that is not `empty`. Never raises."""
    try:
        if t.get("reason") != "empty":
            return ""
        from umwayi import handover
        rows = handover.read_tries(ctx.root, f"{goal}-{t['id']}")
        word = rows[-1].get("cause") if rows else None
        said = EMPTY_CAUSE_WORDS.get(word)
        if said:
            return f"Empty means: {said}."
        return "Empty means: no output, no change or no file; the try kept no cause word, so read the goal report for the exit code."
    except Exception:  # noqa: BLE001  a line never stops the loop
        return ""


def _halt_why(ctx, goal, kept):
    """Muse try 6, step 2 (Q-0553): why a goal with a failed or stopped task stays halted. Names the owner stop, or the
    first queued task and the blocker that holds it (a shared plan file, an unreadable plan, or an earlier task that
    still holds). Fixed words and recorded names only."""
    for t in kept:
        if t["state"] != "queued":
            continue
        ok, info = gr.start_past(ctx.root, goal, t["id"])
        if ok:
            continue  # a later task starts past the blockers: the goal is not held by this one
        word, blocker, state, reason = info
        if (state, reason) == ("stopped", "owner"):
            return f"The owner stopped task {blocker}."
        if word == "overlap":
            return (f"Task {t['id']} shares a plan file with task {blocker} ({state} {reason}), "
                    "which the system stopped.")
        if word == "unreadable":
            return f"The plan of task {blocker} cannot be read."
        return f"Task {t['id']} waits behind task {blocker} ({state} {reason})."
    return "No later task of this goal can start."


def _feed_stuck(ctx, goal, t):
    """G-0502 (owner, 2026-12-23): a task that stays `failed` with no fix try left to ask for (the pass got here, so none was
    asked) is a gap, as a wait is (G-0495): one queue row for main goal creation, once per goal, task and reason. A stopped
    task is the owner's. Never raises."""
    if t["state"] != "failed":
        return
    try:
        from umwayi import gapfeed, goalfix
        used = goalfix.failed_tries(gl._events(ctx, goal, t["id"])[0])
        capped = used >= goalfix.MAX_TRIES
        # G-0711b (E38-19, e2e38: `Gap queued: Q-M0343 ... Fix tries: 2 of 3 failed` and then `Fix try 3 of 3 starts by itself`, and a plan from the row
        # while the try still ran): a task with a fix try left is the loop's work. Only a task all 3 tries were used on, or one no try can start
        # for (a rule refuses the builder a file, its check names a missing module), is a gap row.
        if not capped and not (_rules_refuse(ctx, goal, t["id"]) or _check_module_missing(ctx, goal, t["id"])):
            return
        gapfeed.feed_failed(ctx.root, goal, t["id"], t["reason"], capped, ctx.when)
    except Exception:  # noqa: BLE001  the loop never stops for a feed back
        pass


PANEL_DAY_WORDS = "with the panel for its day (shadow mode, no user): no action for you"
SHADOW_GAP_WORDS = "goes to the gap path (shadow mode, no user): the panel files its gap row or answers it; no action for you"  # G-0681b


def _shadow_panel(ctx, goal, task, reason):
    """G-0681b (e2e33: 18 `Waiting for you ... umwayi goal answer` lines in shadow mode, no user): True in shadow mode for a wait whose cause the
    panel routes (`needsyou.owner_cause` with `shadow=True` is None: leftover, config, worktree_cap, fix_cap, ask, unclear). Only a decision
    that is the owner's alone (money, a key, a security control, a guard file, a closed pull request) is False. Reads only; never raises."""
    try:
        if not gl._shadow_run(ctx) or needsyou.owner_cause(ctx.root, goal, task, reason, shadow=True) is not None:
            return False
        if reason == "ask":  # a named action (publish, money, push) stays with the user (`shadowresolve.STILL_USER`); a rule that says No is a queued task row
            from umwayi import shadowresolve
            blocked = gs.read_task(ctx.root, goal, task).get("blocked")
            return blocked is None or shadowresolve.gap_wait_ok(reason, blocked) or (isinstance(blocked, dict) and blocked.get("answer") == "No")
        return True
    except Exception:  # noqa: BLE001  closed: the wait stays on the list
        return False


def _panel_day(ctx):
    """G-0671 (B16): {(goal, task)} that waited out the shadow wait (`goalstate.SHADOW_WAIT_HOURS`, 2 h) and are in the panel's day (`goalstate.with_panel`). Such a task is handled, not
    waiting for the owner. Reads only; never raises."""
    try:
        return set(gs.with_panel(ctx.root, ctx.now))
    except Exception:  # noqa: BLE001
        return set()


def _hand_to_panel(ctx, st):
    """G-0646 (R12): an ask that nobody answered within the shadow wait (`goalstate.SHADOW_WAIT_HOURS`, 2 h) is not stopped in shadow mode: the panel has `goalstate.PANEL_GRACE_S` (6 h) more (`goalstate.with_panel`).
    One line per task and slice. Never raises."""
    try:
        for goal, task in gs.with_panel(ctx.root, ctx.now):
            st.note_once(ctx, ("to_panel", goal, task),
                         f"Loop: goal {goal} task {task} waited {gs.SHADOW_WAIT_HOURS} h for an answer (shadow mode, no user). It is not stopped: it goes to the panel "
                         f"for {gs.PANEL_GRACE_S // 3600} h more (about {gs.PANEL_GRACE_S // 2400} slices). {gs.ASK_RULE_WORDS} "
                         "While its gap row is open or the panel works on it, it is not denied.")
    except Exception:  # noqa: BLE001
        pass


def _close_stale(ctx, st, halted):
    """G-0646 (R12): in shadow mode a goal halted for 24 hours is closed by the panel, with a backup of its records and a line that says so
    (`shadowresolve.close_stale_goals`). The failed task got its queue row first (`_feed_stuck`, the repair path). Never raises."""
    _hand_to_panel(ctx, st)
    if not halted:
        return
    try:
        from umwayi import panelbackup, shadowresolve
        import datetime
        on = panelbackup.shadow_on(ctx.root)
        if not on:
            return

        def feed(goal, t):
            _feed_stuck(ctx, goal, t)

        def backup(goal, rels):
            return panelbackup.backup(ctx.root, "file", f"goal {goal}", panelbackup.read_old(ctx.root, rels), "panel", "stale halted goal closed, no user",
                                      datetime.datetime.now())

        shadowresolve.close_stale_goals(ctx.root, ctx.now, ctx.when, on, ctx.say, backup,
                                        lambda bid, after: panelbackup.seal(ctx.root, bid, after), feed=feed)
    except Exception:  # noqa: BLE001  the loop never stops for a closing
        pass


def _end(ctx, goal):
    """Step 5: None, or (exit code, line) when the loop has nothing more to do for this goal."""
    try:
        g = gs.read_goal(ctx.root, goal)
        if not g["approved"]:
            return NO, f"No: goal {goal} has no approved plan, so the loop has nothing to run."
        kept = [gs.read_task(ctx.root, goal, t) for t in gs.list_tasks(ctx.root, goal)]
    except UmwayiError:
        return NO, f"No: the records of goal {goal} cannot be read. The goal loop ends."
    kept = [t for t in kept if not t["dropped"]]
    for t in kept:
        if t["state"] in ("failed", "stopped"):
            if any(u["state"] == "queued" and gr.start_past(ctx.root, goal, u["id"])[0] for u in kept):
                return None  # Muse try 6, step 2 (Q-0553): a later queued task starts past it
            _feed_stuck(ctx, goal, t)
            return NO, (f"No: goal {goal} task {t['id']} is {t['state']} ({t['reason']}). {empty_cause(ctx, goal, t) + ' ' if t['reason'] == 'empty' else ''}{_halt_why(ctx, goal, kept)} "
                        f"The goal loop ends and starts nothing more. Read it with: umwayi goal report {goal}")
    if kept and all(t["state"] == "merged" for t in kept):
        goalclaim.release(ctx.root, goal)  # G-0352: the claim ends with the goal (a failed delete is ignored)
        return OK, f"Goal {goal} is done: every task is merged. The goal loop ends."
    return None


def _tasks_of_open_goal(ctx, goal):
    """The kept tasks of an approved goal that is not stopped, or None for any other goal."""
    g = gs.read_goal(ctx.root, goal)
    if not g["approved"] or g["stopped"]:
        return None
    return [t for t in (gs.read_task(ctx.root, goal, i) for i in gs.list_tasks(ctx.root, goal)) if not t["dropped"]]


def _end_all(ctx, st):
    """Step 5 of `loop all`: (end, halted). `end` is None or (exit code, line). `halted` holds the goals with a failed or stopped
    task, of which nothing more starts. A halted goal with a task that needs the owner still remains: the gate waits for it."""
    remains, halted, open_goals = False, {}, 0
    try:
        for goal in gs.list_goals(ctx.root):
            kept = _tasks_of_open_goal(ctx, goal)
            if kept is None:
                continue
            open_goals += 1
            bad = next((t for t in kept if t["state"] in ("failed", "stopped")), None)
            if bad is not None:
                # Muse try 6, step 2 (Q-0553): a later queued task that shares no plan file with any stopped task
                # starts past it, so the goal is not halted; a task the owner stopped holds the whole goal.
                if any(u["state"] == "queued" and gr.start_past(ctx.root, goal, u["id"])[0] for u in kept):
                    bad = None
                else:
                    halted[goal] = (bad, kept)
            if any(t["state"] == "needs owner" for t in kept) or (bad is None and any(t["state"] != "merged" for t in kept)):
                remains = True
            elif kept and bad is None:
                goalclaim.release(ctx.root, goal)  # G-0352: every task is merged, so the claim of this goal ends
    except UmwayiError:
        return (NO, "No: the records of a goal cannot be read. The goal loop ends."), set()
    from umwayi import goalfix  # late, as the other readers of fix tries in this module do
    for goal, (t, kept) in halted.items():
        _feed_stuck(ctx, goal, t)
        try:  # G-0686c (R2-09, e2e34 lines 419-421): "Nothing more starts" and a fix try of the same task seconds later said two things; one rule
            tried = t["state"] == "failed" and goalfix.failed_tries(gl._events(ctx, goal, t["id"])[0])
        except (UmwayiError, OSError, KeyError, TypeError):
            tried = False
        if tried is not False and tried < goalfix.MAX_TRIES and (goal, t["id"]) not in (lambda n: n if isinstance(n, (set, frozenset)) else ())(getattr(st, "nostart", None)):  # a refused or waiting try does not "start by itself"
            tail = (f"Its fix try {tried + 1} of {goalfix.MAX_TRIES} starts by itself; no later task of goal {goal} starts before it "
                    "ends, and the other goals go on. ")
        elif (goal, t["id"]) in getattr(st, "running_fix", ()) and _fix_running_now(ctx.root, goal, t["id"]):  # G-0713d (E39-20): a fix try of this task runs on another lane, so the goal is not stopped for good
            tail = f"Goal {goal} is halted after the running fix try; no later task of it starts before that try ends, and the other goals go on. "
        else:
            tail = f"Nothing more of goal {goal} starts; the other goals go on. "  # G-0658: it said the same twice and read as a stop of every goal
        st.note_once(ctx, ("halted", goal, t["id"], t["state"], t["reason"]),  # G-0646 (R12): once per slice, not each pass
                     f"Loop: goal {goal} task {t['id']} is {t['state']} ({t['reason']}), so goal {goal} is halted. "
                     f"{empty_cause(ctx, goal, t) + ' ' if t['reason'] == 'empty' else ''}{_halt_why(ctx, goal, kept)} {tail}"
                     f"Read it with: umwayi goal report {goal}")
    _close_stale(ctx, st, set(halted))
    if remains:
        return None, set(halted)
    if halted:
        return (NO, f"No: only halted goals remain ({', '.join(halted)}). The goal loop ends."), set(halted)
    if not open_goals:  # nothing was approved: "every task is merged" would say that work was done
        return (OK, "No goal is approved and not stopped, so there is no task to run. The goal loop ends."), set()
    return (OK, "Every task of every approved goal that is not stopped is merged. The goal loop ends."), set()


def _gate(ctx, own_goal_only=False):
    """Step 6: one line pair for each task, of any approved goal that is not stopped, that needs the owner.
    With `own_goal_only` (`loop all`) the line says that only the task's own goal waits."""
    return _gate_all(ctx, own_goal_only)[0]


def _gate_all(ctx, own_goal_only=False):
    """(lines, goals that wait for the owner, whether a record could not be read). See `_gate`."""
    lines, goals, unreadable = [], set(), False
    panel_day = _panel_day(ctx)
    for goal in gs.list_goals(ctx.root):
        try:
            g = gs.read_goal(ctx.root, goal)
            if not g["approved"] or g["stopped"]:
                continue
            for task in gs.list_tasks(ctx.root, goal):
                t = gs.read_task(ctx.root, goal, task)
                if t["state"] == "needs owner":
                    goals.add(goal)
                    shadow_quiet = gl._shadow_run(ctx)  # G-0681b: in shadow mode the block of `_say_waiting` says every handled wait once; no line per pass
                    got = gl.handled_gap(ctx.root, goal, task, t["reason"])
                    if got is not None:  # G-0547: the panel already handed this task to goal creation; nothing is asked of the owner
                        if shadow_quiet:
                            continue
                        lines.append(f"Handled, no action for you: goal {goal} task {task} needs goal creation (reason {t['reason']}): "
                                     f"gap row {got[0]} is with goal creation (round {got[1]} of {got[2]}). "
                                     f"Nothing more of goal {goal} starts until that row is built and merged.")
                        continue
                    if (wait := gl.waiting_gap(ctx.root, goal, task, t["reason"])) is not None:  # G-0556: the panel took this wait, it is no owner step
                        blocked = gl.gap_blocked(ctx.root, goal, task, t["reason"])
                        if shadow_quiet:
                            continue
                        label = "Blocked, the panel cannot free it" if blocked else "Handled, no action for you"  # G-0635: the panel's rule, one label
                        # G-0655: a blocked wait is queued as a task row (`gapfeed.feed_blocked`), so the line says what ends it
                        until = ("a held gap row is built and merged; the block is queued as a task row" if blocked
                                 else "the panel has handed it to goal creation or answered it")
                        lines.append(f"{label}: goal {goal} task {task} {wait}. Nothing more of goal {goal} starts until {until}.")
                        continue
                    if (goal, task) in panel_day or _shadow_panel(ctx, goal, task, t["reason"]):  # G-0671 (B16): the panel has it, so it is not also "waiting for you"; G-0681b: in shadow mode so is every routed cause
                        if shadow_quiet:
                            continue
                        lines.append(f"Handled, no action for you: goal {goal} task {task} ({t['reason']}) is {PANEL_DAY_WORDS}.")
                        continue
                    what = (f"Nothing more of goal {goal} starts until you answer; the other goals go on."
                            if own_goal_only else "Nothing more starts until you answer.")
                    if shadow_quiet:  # G-0714d (E40-07): no user in shadow mode; the panel decides this wait next, so nothing tells anyone to answer
                        lines.append(f"The panel decides next: goal {goal} task {task} needs an answer ({t['reason']}) and no user answers in shadow mode. "
                                     f"Nothing more of goal {goal} starts until the panel has decided; no action for you.")
                        continue
                    lines.append(f"Waiting for you: goal {goal} task {task} needs you ({t['reason']}). {what} "
                                 f"Answer with: umwayi goal answer {goal} {task} yes   (or no)")
        except UmwayiError:
            unreadable = True
            lines.append(f"Waiting for you: the records of goal {goal} cannot be read. Nothing more starts.")
    return lines, goals, unreadable


def _only_this_goal_halted(ctx, goal):
    """True when the records say this goal is now stopped or has a failed or stopped task. Unreadable records are False."""
    try:
        kept = _tasks_of_open_goal(ctx, goal)
    except UmwayiError:
        return False
    return kept is None or any(t["state"] in ("failed", "stopped") for t in kept)


def budget_stop(ctx, o, picked=None) -> bool:
    """G-0666a (e2e 31: three loops each picked one task with 500 UU spent of 120 UU, each run stopped at once, and the first stop ended the
    whole loop): True when a run ended because its own task has no budget left. The word is `task_budget_spent`, or `state` when the task
    was still queued and the move to failed was refused (`goalrun.move`); then the record of the picked task says the budget is spent.
    Such a stop belongs to one task, not to the loop: as a work queue puts a job that failed on its own limits aside and serves the next one."""
    if o.exit == 0:
        return False
    if o.word == "task_budget_spent":
        return True
    return o.word == "state" and picked is not None and gr.task_budget_spent(ctx.root, picked[0], picked[1])


ODD_WORDS = ("unlogged", "record")  # G-0715i: fixed words of a run that could not write its record


def odd_exit(o, picked=None) -> bool:
    """G-0715i (E41-30, E41-46, E41-47; Q-1669, Q-1670): True when a task run ended with exit 2 and no end state: it is still `running`, or a record
    write failed (`unlogged`, `record`). It is a fault of that one task. As a Kubernetes Job or a Nomad task restarts the failed task and not the
    worker, the loop marks the task (`task_fault`) and goes on, so its lane stays alive and the slice exit code stays 0. Needs the picked task."""
    if o.exit != NO or picked is None or o.word == "waiting":
        return False
    return o.state == "running" or o.word in ODD_WORDS


def task_fault(ctx, st, o, picked):
    """G-0715i (E41-30): the task of an odd exit goes back to the queue (`gs.mark_lost_one`: queued `resumed`, at most three times, then
    stopped), a gap row names the cause (once more after a short wait when the logbook was busy), and one line says what was done. Never raises."""
    goal, task = picked
    cause = o.word if re.fullmatch(r"[a-z0-9_]{1,40}", o.word or "") else "unknown"
    moved = "its state was left as it is"
    before, was_fix = gs.resumes_of(ctx.root, goal, task)
    try:
        if gs.mark_lost_one(ctx.root, goal, task, when=ctx.when, now=ctx.now):
            now_state = gs.read_task(ctx.root, goal, task)["state"]
            moved = f"the task is now {now_state}"
            if now_state == "queued" and not was_fix:  # G-0716n (guide note 6): each resume says its cause word, before the gap row
                ctx.say(LINE_RESUMED.format(goal=goal, task=task, cause=cause, n=before + 1, max=gs.MAX_RESUMES) + _loop_name())
    except (UmwayiError, OSError) as e:
        moved = f"the task could not be moved ({type(e).__name__})"
    row = "a gap row names the cause"
    for attempt in range(2):
        try:
            taskqueue.add_gap(ctx.root, goal, task, "task_fault", ctx.when, cause)
            break
        except (UmwayiError, OSError) as e:
            if attempt == 0:
                time.sleep(TASK_FAULT_WAIT_S)
                continue
            row = f"the gap row could not be written ({type(e).__name__})"
    st.faults[(goal, task)] = st.faults.get((goal, task), 0) + 1
    ctx.say(f"Loop: goal {goal} task {task} ended in a way the loop did not expect (exit {o.exit}, state {o.state or 'none'}, cause {cause}). "
            f"It is a fault of that task, not of the loop: {moved}; {row}; this lane goes on with the next task (fault {st.faults[(goal, task)]} "
            "of this task in this loop run)." + _loop_name())


TASK_FAULT_WAIT_S = 1.0
LINE_RESUMED = "Loop: goal {goal} task {task} was resumed (odd exit, cause {cause}), resume {n} of {max}."  # G-0716n (guide note 6)


def _after(ctx, o, every_goal=None, picked=None):
    """What a run that started means for the loop: None to go on, or (exit code, line) to end. `every_goal` is the goal that
    ran under `loop all`: a task that failed there halts that goal only. An error that left no such record still ends the loop.
    G-0666a: a run that stopped on its task's own budget goes on (`budget_stop`); `picked` is the (goal, task) of the run."""
    if o.exit == 0:
        return None
    if budget_stop(ctx, o, picked):
        return None
    if odd_exit(o, picked):
        return None  # G-0715i (E41-30): the caller marks the task (`task_fault`); the loop goes on
    if o.exit == NO and every_goal and _only_this_goal_halted(ctx, every_goal):
        return None
    if o.exit == ASK:
        if o.word == "kill_switch" or o.reason == "kill":
            return ASK, f"{rules.ASK}: the kill switch is on. The goal loop ends."
        if o.state == "needs owner":
            return None  # the gate of the next pass says which task waits
        return ASK, f"{rules.ASK}: a task could not start ({o.word or 'refused'}). The goal loop ends."
    return NO, f"No: a task ended as {o.state or 'failed'} ({o.word or 'unknown'}). The goal loop ends."


def _waiting_plan_goals(ctx):
    """The goals with a plan the owner has not answered: a plan is recorded, no answer yet, not approved, not
    stopped. Reads only; a goal whose record cannot be read is left out."""
    try:
        names = gs.list_goals(ctx.root)
    except UmwayiError:
        return []
    found = []
    for name in names:
        try:
            g = gs.read_goal(ctx.root, name)
        except UmwayiError:
            continue
        if g["plan"] is not None and g["plan"]["answer"] is None and not g["approved"] and not g["stopped"]:
            found.append(name)
    return found


# A plan vote entry ends "; result owner (why)" since step 12 of try 6, and "; result owner" before it. Both are read:
# the plan of G-0241 was sent to the owner by the older form and held the lane on 2026-12-15.
_OWNER_RESULT = re.compile(r"; result (owner|approve)( \(|$)")


def _plan_owner_sent(entries, goal):
    """True when these logbook entries say the panel sent the plan of `goal` to the owner: a vote on the plan of
    this goal with result `owner` or `approve` (step 12 of this try records the reason word with the result, so a
    plan the panel has not judged yet has neither), or a retried-approval wait note for it. Reads only."""
    vote = f"Panel vote on the plan of goal {goal}:"
    wait = f"Panel plan wait for goal {goal} ("
    for e in entries:
        if e.added.startswith(vote) and _OWNER_RESULT.search(e.added):
            return True
        if e.added.startswith(wait):
            return True
    return False


_WHY_WORD = re.compile(r"; result (?:owner|approve|refuse) \(([a-z_]{3,30})\)")


def plan_owner_reason(entries, goal) -> str:
    """G-0653: the reason word of the newest panel line that sent the plan of `goal` to the owner (`shadow_not_enough`, `judges_split`, ...),
    read from the logbook entries; `no_panel_line` when the plan reached the owner list with no such line. Reads only."""
    vote, wait = f"Panel vote on the plan of goal {goal}:", f"Panel plan wait for goal {goal} ("
    for e in reversed(list(entries)):
        if e.added.startswith(vote) and (m := _WHY_WORD.search(e.added)):
            return m.group(1)
        if e.added.startswith(wait):
            return e.added[len(wait):].split(")", 1)[0] or "no_panel_line"
    return "no_panel_line"


_OWNER_LAST = {}  # root -> the goals last found sent to the owner: used when the logbook cannot be read (G-0619)


def _split_waiting(ctx):
    """(goals whose plan still waits for the panel, goals whose plan waits for the owner). A plan the panel sent
    to the owner waits on a person instead: it neither counts as the kept plan nor stops a new planning run.
    G-0619 (emulates a controller that does not act on a failed or stale read, Kubernetes staleness mitigation): the logbook is read
    again once when a read fails, and when it still fails the answer of the last good read stands, so a plan does not vanish from the
    owner list and return at the next pass. Reads only."""
    waiting = _waiting_plan_goals(ctx)
    if not waiting:
        return [], []
    entries = None
    for _try in range(2):
        try:
            entries = logbook.read_checked(ctx.root)
            break
        except (UmwayiError, OSError):
            continue
    key = str(ctx.root)
    if entries is None:
        owner = [g for g in waiting if g in _OWNER_LAST.get(key, ())]
    else:
        owner = [g for g in waiting if _plan_owner_sent(entries, g)]
        _OWNER_LAST[key] = tuple(owner)
    return [g for g in waiting if g not in owner], owner


def _owner_waiting_goals(ctx):
    """The waiting-plan goals whose plan the panel sent to the owner. At most MAX_OWNER_PLANS of them may exist:
    at that number the lane plans nothing new. Reads only."""
    return _split_waiting(ctx)[1]


def _owner_waiting_count(ctx):
    """How many plans wait for the owner. Reads only."""
    return len(_owner_waiting_goals(ctx))


def _owner_cap_count(ctx):
    """G-0653 (e2e 30: five plans waited for an owner who was not there and nothing was planned for 4 minutes): the number the cap
    `MAX_OWNER_PLANS` is tested against. In shadow mode nobody answers a plan, the panel retries it, so it holds no planning back: 0.
    Outside shadow mode it is `_owner_waiting_count`. Reads only."""
    try:
        from umwayi import panelbackup
        if panelbackup.shadow_on(ctx.root):
            return 0
    except (OSError, UnicodeDecodeError):
        pass
    return _owner_waiting_count(ctx)


def _plan_waits(ctx):
    """True when a goal has a plan that still waits for the panel. A plan the panel sent to the owner waits on a
    person instead and does not hold the lane."""
    return _waiting_plan_count(ctx) > 0


def _queued_count(ctx):
    """The approved tasks that wait to be built and may start. Each queued task of an approved goal that is not
    stopped counts, except one that waits behind a task of its own goal that the owner stopped or that needs the
    owner (`gr.start_past`, the halting rule of step 2; a task whose turn comes behind queued or running siblings
    still counts). A goal over budget builds nothing and counts none, as before. G-0721c (e2e48: `3 of at most 3 ready ... held by queued
    tasks`): a goal that waits on files (`_file_stuck`, the predicate `_runnable_goal_count` uses) counts none either, so the two counts agree."""
    n = 0
    stuck = _file_stuck(ctx)
    for goal in gs.list_goals(ctx.root):
        if goal in stuck:
            continue
        kept = _tasks_of_open_goal(ctx, goal)
        if kept is None:
            continue
        if _over_budget(ctx, goal) is not None:
            continue  # scan 2 (Q-0368): its next task cannot start, so the goal builds nothing and counts none
        for t in kept:
            if t["state"] != "queued":
                continue
            ok, info = gr.start_past(ctx.root, goal, t["id"])
            if ok:
                n += 1
            elif info[0] == "order" and info[2] in ("queued", "running"):
                n += 1  # its turn comes after its siblings: still work in hand
    return n


def _over_budget(ctx, goal):
    """Scan 2 (Q-0368): (task, `task` | `goal`) when the next queued task of `goal` would pass that budget, else None. Such
    a task was skipped with one line said once: it blocked the tasks behind it, it still counted as work that waits, so
    no new plan was made, and the owner's list did not name it. As a job a scheduler cannot place: it keeps a visible
    reason and is left out of the counts."""
    try:
        task = gr.next_queued(ctx.root, goal)
        which = gr.budget_block(ctx.root, goal, task) if task else None
    except UmwayiError:
        return None
    return (task, which) if which else None


def _recorded_planner(ctx, goal):
    """The goal file that names the guide and the plan budget: the loop's goal, or with `all` the newest approved goal
    that is not stopped. None when there is none."""
    for name in reversed(gs.list_goals(ctx.root)) if goal == ALL else (goal,):
        g = gs.read_goal(ctx.root, name)
        if g["approved"] and not g["stopped"]:
            return g
    return None


def _max_ready_plans(environ=None):
    """Muse try 6, step 3 (Q-0554): how many plans, or goals with a runnable task, the plan lane keeps ready."""
    try:
        n = int((os.environ if environ is None else environ).get(READY_PLANS_ENV) or "")
    except (TypeError, ValueError):
        return MAX_READY_PLANS
    return n if n >= 1 else MAX_READY_PLANS


def _waiting_plan_count(ctx):
    """Muse try 6, step 3 (Q-0554), repair (2026-12-15): how many goals hold a plan that still waits for the panel.
    A plan the panel sent to the owner waits on a person instead: it counts in `_owner_waiting_count` and neither
    counts here nor holds the lane. Reads only."""
    return len(_split_waiting(ctx)[0])


def _runnable_goal_count(ctx):
    """Muse try 6, step 3 (Q-0554): how many approved goals that are not stopped hold a queued task that may start
    (see `_runnable_goals`). Reads only."""
    return len(_runnable_goals(ctx))


def _runnable_goals(ctx):
    """Muse try 6, step 3 (Q-0554), M0306: the ids of the approved goals that are not stopped and hold a queued task that may start:
    none of their tasks waits for the owner (that holds the whole goal), and the next queued task is free and within
    budget. A failed or stopped sibling does not disqualify the goal: step 2 lets a later task start past it, and the
    repair (2026-12-15) counts the goal only when that start-past holds. The audit asks which goals, to see whether a goal
    holding work has a free window of its own. Reads only."""
    try:
        names = gs.list_goals(ctx.root)
    except UmwayiError:
        return []
    found = []
    stuck = _file_stuck(ctx)
    other = _other_module_goals(ctx)  # G-0686c (R2-21, R1-20): goals of another module wait their turn and fill no slot of this module's lane
    for name in names:
        try:
            g = gs.read_goal(ctx.root, name)
            if not g["approved"] or g["stopped"]:
                continue
            if name in other:
                continue
            kept = [t for t in (gs.read_task(ctx.root, name, i) for i in gs.list_tasks(ctx.root, name))
                    if not t["dropped"]]
            if not any(t["state"] == "queued" for t in kept):
                continue
            if any(t["state"] == "needs owner" for t in kept):
                continue
            if _over_budget(ctx, name) is not None:
                continue
            task = gr.next_queued(ctx.root, name)
            if task is None or not gs.task_free(ctx.root, name, task):
                continue
            if not gr.start_past(ctx.root, name, task)[0]:
                continue  # the step 3 repair: behind the owner, or behind a stop it shares files with, it cannot start yet
            if name in stuck:
                continue  # G-0677t: waits on files of another goal, so it is no ready work (see `_file_stuck`)
        except UmwayiError:
            continue
        found.append(name)
    return found


def _other_module_goals(ctx) -> set:
    """G-0686c (R2-21, R1-20, e2e34 lines 343-557: "3 of at most 3 ready of module Shadow mode; nothing was planned" while goals of other
    modules held the count): the goals planned from a queue row that names ANOTHER module than the root's current module. The lane
    count is per module, in module order, as a build runs one target set at a time from the core up: a goal of a later or earlier module
    runs when its turn comes and takes no slot of the current module. Empty when no module is named, when a row is not found (a goal
    that cannot be placed counts as before), or when anything cannot be read."""
    try:
        module = gl._main_module(ctx.root)
        if module is None:
            return set()
        rows = {r.id: r for r in taskqueue.list_rows(ctx.root)}
        out = set()
        for row_id, items in gl._row_goals(ctx).items():
            row = rows.get(row_id)
            if row is not None and not gl._row_of_module(row, module):
                out |= {name for name, _g in items}
        return out
    except (UmwayiError, OSError, ValueError, KeyError, TypeError, AttributeError):
        return set()


def _file_stuck(ctx):
    """G-0677t (e2e32: `9 of at most 3 ready`, `no plan is made`): {goal: (task, other goal, other task, files)} for the approved goals whose
    next queued task cannot start because its plan files overlap a busy task of another goal, or an unfinished task of an earlier goal.
    Such a goal is parked, not ready: it leaves the ready count, as a pod that no node fits leaves the active queue of the Kubernetes
    scheduler for the unschedulable queue and comes back when the cluster changes (the count is read again each pass, so it returns by
    itself when the other goal merges). Reads only; a fault reads as nothing stuck."""
    found = {}
    try:
        busy = goalfiles.busy_files(ctx.root, None)
        for name in gs.list_goals(ctx.root):
            g = gs.read_goal(ctx.root, name)
            if not g["approved"] or g["stopped"]:
                continue
            task = gr.next_queued(ctx.root, name)
            if task is None:
                continue
            hit = goalfiles.conflict(ctx.root, name, task, [b for b in busy if b[1] != name]) or goalfiles.earlier_conflict(ctx.root, name, task)
            if hit:
                found[name] = (task,) + tuple(hit)
    except (UmwayiError, OSError, KeyError, TypeError):
        return {}
    return found


def _stuck_line(stuck):
    """G-0677t: one fixed line that says which goals wait on which goal and that they are not counted ready (RC35, RC21: the reason once)."""
    parts = [f"goal {g} on goal {v[1]} ({', '.join(v[3][:2])})" for g, v in sorted(stuck.items())[:4]]
    more = f" and {len(stuck) - 4} more" if len(stuck) > 4 else ""
    return f"{len(stuck)} ready goal{'s' if len(stuck) != 1 else ''} wait on files, not counted ready so planning goes on: " + "; ".join(parts) + more


PLAN_STALE_S = 2 * 3600  # G-0711a (E38-33): a plan that waited longer than two slices of an hour does not count as ready for the plan cap


def _now_s(ctx):
    """The clock of the loop as seconds: `ctx.now` may be a number or a function."""
    n = getattr(ctx, "now", None)
    n = n() if callable(n) else n
    return float(n) if isinstance(n, (int, float)) and not isinstance(n, bool) else time.time()


def _fresh_waiting_plan_count(ctx):
    """G-0711a (E38-33, e2e38: 3 of at most 3 ready for 30 minutes because plans no vote had read counted as ready, so no new plan was made while 23
    rows waited): the plans that wait for the panel and are not older than PLAN_STALE_S. A stale plan is the panel's to vote, it holds no slot of
    the cap. Reads only."""
    waiting = _waiting_plan_count(ctx)
    if not waiting:
        return 0
    now, stale = _now_s(ctx), 0
    for name in _split_waiting(ctx)[0]:
        try:
            made = gs.read_goal(ctx.root, name).get("created")
        except UmwayiError:
            made = None
        if isinstance(made, (int, float)) and not isinstance(made, bool) and now - made > PLAN_STALE_S:
            stale += 1
    return max(0, waiting - stale)


def _ready_total(ctx):
    """Muse try 6, step 3 (Q-0554), repair (2026-12-15): the plans that still wait for the panel plus the goals with
    a runnable task. Plans that wait for the owner are bounded on their own (`MAX_OWNER_PLANS`) and count nothing
    here. G-0711a (E38-33): a plan older than two slices counts nothing either (`_fresh_waiting_plan_count`)."""
    return _fresh_waiting_plan_count(ctx) + _runnable_goal_count(ctx)


def _pr_open(ctx):
    """Muse try 6, step 3 (Q-0554): True when a pull request of the root's repo is open, False when none is, None
    when it cannot be read (then no extra plan is made). Reads only."""
    try:
        repo = goalpush.origin_repo(ctx.root)
    except UmwayiError:
        return None
    if repo is None:
        return False
    try:
        busy = goalpr.open_numbers(repo)
    except (UmwayiError, OSError):
        return None
    if busy is None:
        return None
    return len(busy) > 0


# The owner, 2026-12-13: planning, building and review are separate lanes that go side by side. The driver of a project
# with `lanes` starts one loop that only plans and its other loops that only build, and names the lane here. With no lane
# named (a loop started by hand, a project without `lanes`) one loop does both in turn, as before.
LANE_ENV = "UMWAYI_LANE"
PLAN_LANE, BUILD_LANE = "plan", "build"


def lane(environ=None):
    """The lane of this loop: PLAN_LANE, BUILD_LANE or None (any other value is None)."""
    word = (os.environ if environ is None else environ).get(LANE_ENV) or ""
    return word if word in (PLAN_LANE, BUILD_LANE) else None


LOOP_ENV = "UMWAYI_LOOP"  # G-0564: the driver names each loop of a project (build-1, build-2, plan-1)


def _loop_name(environ=None):
    """G-0564: ' (loop build-2)' for the task start line when the driver named this loop, else nothing. Only a short word
    with a number is taken."""
    word = (os.environ if environ is None else environ).get(LOOP_ENV) or ""
    return f" (loop {word})" if re.fullmatch(r"[a-z]{2,8}-[0-9]{1,2}", word) else ""


def _lane_text(goal, task, seconds=None, environ=None):
    """G-0706e (E36-17, Q-1480): the lane line of a build or a fix try, `Lane build-2: goal G task T started` and, at the end, `... ended (S s)`.
    Said only when the driver named the loop (`_loop_name`); a loop started by hand has no lane. Pure."""
    word = _loop_name(environ).strip().strip("()").replace("loop ", "")
    if not word:
        return None
    return f"Lane {word}: goal {goal} task {task} " + ("started" if seconds is None else f"ended ({int(max(0, seconds))} s)")


GUIDES_ENV = "UMWAYI_GUIDES"  # agent names with commas between them, from the project's `guides` (deploy/driver.py)


def guides_named(environ=None) -> tuple:
    """The names of GUIDES_ENV: one to twelve different agent names, else none."""
    text = (os.environ if environ is None else environ).get(GUIDES_ENV) or ""
    names = [n for n in text.split(",") if n]
    ok = 1 <= len(names) <= 12 and len(set(names)) == len(names) and all(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,39}", n) for n in names)
    return tuple(names) if ok else ()


def _newest_started_goal(ctx):
    """The newest goal that started a planning run: made by `goal next` (its text names the queue row it was planned
    from), with a guide, planned or refused. An unreadable goal record is skipped. None when no goal qualifies.
    Reads only."""
    try:
        names = gs.list_goals(ctx.root)
    except UmwayiError:
        return None
    for name in reversed(names):
        try:
            g = gs.read_goal(ctx.root, name)
        except UmwayiError:
            continue
        if not g.get("guide"):
            continue
        text = g.get("text") if isinstance(g.get("text"), str) else ""
        if gl._ROW_OF.match(text) is None:
            continue  # made by `goal start` by hand, not by `goal next`
        if g.get("plan") is None and not g.get("refused") and not g.get("approved"):
            continue  # made but its planning run left no plan and no refusal
        return g
    return None


def _guide_turn(ctx, g, environ=None):
    """(guide, model, effort) for the next goal the loop plans. The owner, 2026-12-12: every helper holds every role, so
    with a list of guides the name after the last guide that started a planning run plans next (muse try 6, fix 3,
    Q-0654: a refused plan is never approved, so the last approved goal's guide never moves on; the turn passes from
    the guide of the newest goal that started a run, planned or refused). A helper that picks its own model takes none;
    any other takes the model and effort recorded for a goal that this guide, or a guide of the same helper, planned.
    With nothing to go by, an agent that is not in agents.yaml, or no list, the last guide stays: nothing is invented."""
    same = (g["guide"], g["guide_model"], g["guide_effort"])
    try:
        names = guides_named(environ)
        if not names:
            return same
        from umwayi import agents, goal as gl
        loaded = agents.load(ctx.root)
        listed = {a.name: a for a in loaded}
        listed.update({old: a for a in loaded for old in a.aliases if old not in listed})  # G-0321: an old name is the same agent
        sg = _newest_started_goal(ctx)
        if sg is None or sg["guide"] == g["guide"]:
            last, last_words = g["guide"], (g["guide_model"], g["guide_effort"])
        else:
            last, last_words = sg["guide"], (sg.get("guide_model") or "", sg.get("guide_effort") or "")
        for line in roleseats.skip_lines(ctx.root, names, environ=environ):  # G-0575: the readiness record, said once per draw
            ctx.say(line)
        for line in roleseats.probe_skip_lines(ctx.root, "guide", names):  # G-0724c: a guide whose judge probe did not pass in this slice
            ctx.say(line)
        none = roleseats.none_line(ctx.root, "guide", names)
        if none:
            ctx.say(none)
            return None  # every guide is marked: the caller starts nothing and nothing is charged
        names = roleseats.pool(ctx.root, "guide", names, environ) or names  # G-0447: every helper that is on and can read takes part
        names = tuple(roleseats.lru(ctx.root, "guide", names, lambda n: getattr(listed.get(n), "platform", None)))  # longest ago first
        short = roleseats.short_line(ctx.root, "guide", names, lambda n: getattr(listed.get(n), "platform", None))  # G-0710c: every free guide is of one helper: drawn by agent
        if short and rolerotation.once(("short", "guide")):
            ctx.say(short)
        names = tuple(n for n in names if n != last) + ((last,) if last in names else ())  # the last guide sits only when no other is left
        start = 0
        held = rolerotation.last_helpers(ctx.root).get("guide")  # G-0439: the guide is drawn through the role record; no record, the old turn
        # a helper skip only when a guide of another helper is left; with all guides of one helper the old turn by agent stays
        skip = held is not None and any(getattr(listed.get(n), "platform", None) not in (None, held) for n in names)
        for name in names[start:] + names[:start]:
            if skip and getattr(listed.get(name), "platform", None) == held:
                continue  # the helper that held the guide seat last time sits out, unless no other candidate is left (the end below)
            if name == last:
                return (last,) + last_words
            if name == g["guide"]:
                return same
            mine = listed.get(name)
            if mine is None:
                continue
            if mine.platform in gl.OWN_MODEL:
                return name, "", ""
            for other in reversed(gs.list_goals(ctx.root)):
                try:
                    d = gs.read_goal(ctx.root, other)
                except UmwayiError:
                    continue  # an unreadable goal record is skipped, as for the turn itself
                theirs = listed.get(d.get("guide"))
                if theirs is not None and theirs.platform == mine.platform:  # also with no model word: the helper's default
                    return name, d.get("guide_model") or "", d.get("guide_effort") or ""
            return name, "", ""  # G-0713a (E39-15): no past goal names this helper: it plans with its default model, it is not skipped (e2e39: u-guide planned 3 of 3 goals)
        return (last,) + last_words
    except (UmwayiError, OSError, KeyError, TypeError, ValueError):
        return same


def _note_guide(ctx, guide) -> None:
    """G-0439: the guide of the goal about to be planned is written into the role record (`umwayi/rolerotation.py`), and a repeat
    (no other candidate was left) prints the one fixed line. Nothing readable, or a guide that is not listed, changes nothing."""
    try:
        from umwayi import agents
        plat = {a.name: a.platform for a in agents.load(ctx.root)}.get(guide)
        if plat is None:
            return
        if rolerotation.last_helpers(ctx.root).get("guide") == plat and rolerotation.last_agents(ctx.root).get("guide") in (None, guide):  # `_guide_turn` skips that helper, so it is the one left; G-0713a (E39-15): in the short case the line is for the SAME agent twice, not for a sibling agent
            rolerotation.say_repeat(ctx.say, guide, "guide")  # G-0630 (R15): once per slice, "one candidate" when the pool is one
            if rolerotation.once(("pool", "guide")):  # G-0686d (R2-15): the same moment says why the pool is small, by counted reason (the G-0524 rule stays: an unproven platform takes one seat a day)
                counts_line = roleseats.pool_line(ctx.root, "guide")
                if counts_line:
                    ctx.say(counts_line)
        rolerotation.save(ctx.root, "guide", guide, plat)
        roleseats.mark(ctx.root, "guide", plat, guide)  # G-0447; G-0686d: the agent name too
        roleseats.mark_guide_tried(ctx.root, plat)  # G-0524: a platform with no proven plan takes one guide seat a day
    except (UmwayiError, OSError, KeyError, TypeError, ValueError):
        return


def _gap_row_next(ctx) -> bool:
    """G-0652 (e2e30: 22 minutes with no build): True when the row goal creation plans next is a gap row, a row a task waits for.
    Such a row is planned at once, in any free lane: the owner plan cap, a waiting plan and queued tasks do not hold it, as they
    held the very row the waiting tasks need (a circular wait). Reads only; never raises."""
    try:
        from umwayi import gapfeed
        if not gapfeed.held_rows(ctx.root):
            return False
        row = _peek_row(ctx)
        return row is not None and gapfeed.MARK in row.title
    except Exception:  # noqa: BLE001
        return False


def _waiting_plan_files(ctx, goal):
    """G-0715h: the plan files that count (`goalfiles.counted`) of a goal whose plan waits, over every task of its packets, or None when they
    cannot be read (an unknown set is never taken as disjoint). Reads only."""
    try:
        found = set()
        for packet, _task in gl._packets(ctx, goal):
            files = goalfiles.counted(packet.files)
            if files is None:
                return None
            found |= files
        return found
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, AttributeError):
        return None


def _waiting_plan_hold(ctx):
    """G-0715h (Q-1637, E40-10b, e2e40: `3 of at most 3 ready ... held by a waiting plan`, 3 unrelated plans waited, no new goal was planned):
    why the plans that wait for the panel hold the next plan, as the word the plan lane line says, or None when nothing holds it.
    The owner flow: goals that share no file are made and built side by side; one goal holds another only when they share a file. The cap
    `_max_ready_plans` is the one count limit (`enough plans ready`). Below the cap the next row is held (`a waiting plan`) only when a file
    it names (`_row_files`) is a file of a waiting plan, or when the files of a plan or of the row cannot be read. A row that names no file
    shares nothing. The same rule as `rowpass.batch` and `goalfiles.conflict`; Bazel and Pants run the targets whose inputs are disjoint
    at the same time (docs/research-g0715h.md). Never raises: a fault holds, as before."""
    try:
        if _ready_total(ctx) >= _max_ready_plans():
            return "enough plans ready"
        if _pr_open(ctx) is None:
            return "a waiting plan"  # the fill's own rule (`_fill_hold`): while the pull requests cannot be read, one plan is kept and no second one is made. Q-1864: an open pull request does not hold a plan
        row = _peek_row(ctx)
        if row is None:
            return None  # no row: the pass says `no row` itself
        mine = set(_row_files(ctx, row))
        if not mine:
            return None
        for name in _split_waiting(ctx)[0]:
            theirs = _waiting_plan_files(ctx, name)
            if theirs is None or goalfiles.overlap(sorted(mine), theirs):
                return "a waiting plan"
        return None
    except Exception:  # noqa: BLE001  a help: with a fault the plan lane holds as before
        return "a waiting plan"


def _wants_plan(ctx, goal, held=None, gap=False):
    """The goal record to plan with, or None when no planning run may start now. When the owner gate, a waiting plan
    or enough queued tasks is why, its name is appended to `held` for the plan lane's line (G-0303)."""
    held = [] if held is None else held
    if _halt(ctx, goal):
        return None
    if _owner_cap_count(ctx) >= MAX_OWNER_PLANS and not gap:
        return None  # the step 3 repair: too many plans wait for the owner; `_keep_ready` says so in one line
    quiet = dataclasses.replace(ctx, out=lambda line: None)  # the pass says its own lines about halted goals
    end, halted = _end_all(quiet, _State()) if goal == ALL else (_end(ctx, goal), set())
    # Q-0322 (the third run with lanes, 2026-12-13): one goal with a stopped task was the only approved goal left, so
    # no plan was wanted, nothing was built, and the driver's rounds ended as failed. A halted goal needs a person; it
    # does not keep the next piece of work from being planned. Records that cannot be read still hold (no goal named).
    if end and end[0] != OK and not (goal == ALL and halted):
        return None
    if _gate(ctx):
        _own, waiting, unreadable = _gate_all(ctx) if goal == ALL else ([], set(), False)
        if goal != ALL or unreadable or not waiting:
            held.append("the gate")
            return None
    # The plan lane plans while a task is being built: a planning run holds the plan lock, not the run lock (G-0120).
    if _plan_waits(ctx) and not gap:
        why = _waiting_plan_hold(ctx)  # G-0715h (Q-1637, E40-10b): a waiting plan holds the next plan only when they share a file
        if why:
            held.append(why)
            return None
    if gap and _ready_total(ctx) >= _max_ready_plans():  # G-0666d (e2e31: 4 of at most 3 ready): a gap row passes a waiting plan, never the cap itself
        held.append("enough plans ready")
        return None
    if _queued_count(ctx) >= MIN_QUEUED and not gap:
        held.append("queued tasks")
        return None
    if lane() != PLAN_LANE and not gr.run_free(ctx.root):
        return None
    return _recorded_planner(ctx, goal)


def _refused_to_retry(ctx):
    """G-0256 (queue row Q-0104): the newest goal whose plan was refused because the guide's last tool call got Ask me
    first, when the rules now answer Yes to that kind of call and no later goal has the same text. Its goal record, or
    None. The rules are asked without a logbook entry: this only looks. Anything that cannot be read is None."""
    import json
    try:
        names = gs.list_goals(ctx.root)
        for i in range(len(names) - 1, -1, -1):
            g = gs.read_goal(ctx.root, names[i])
            ask = g.get(gs.REFUSED_ASK_KEY)
            if not g.get("refused") or not isinstance(ask, dict) or g.get("stopped"):
                continue
            if any(gs.read_goal(ctx.root, later).get("text") == g.get("text") for later in names[i + 1:]):
                return None  # it was planned again already
            action = {"type": ask["type"]}
            if "command" in ask:
                action["command"] = ask["command"]
            decision, _logged = rules.check_and_log(json.dumps(action), ctx.root / "rules.yaml", ctx.root, ctx.when, log=False,
                                                    kill_state=kill.state(ctx.root))
            return g if decision.answer == rules.YES else None
    except (UmwayiError, OSError, KeyError, TypeError):
        return None
    return None


def _wants_extra_plan(ctx, goal):
    """Muse try 6, step 3 (Q-0554): the goal record to plan one more goal with, or None. The same halt, end, owner
    gate and run-lock checks as `_wants_plan`, but a waiting plan or queued tasks never stop it: the fill counts
    them instead (`_ready_total`) and stops when enough plans or runnable goals exist. At most MAX_OWNER_PLANS plans
    that wait for the owner may exist: at that number nothing is planned. Reads only."""
    if _halt(ctx, goal):
        return None
    if _owner_cap_count(ctx) >= MAX_OWNER_PLANS:
        return None
    quiet = dataclasses.replace(ctx, out=lambda line: None)  # the pass says its own lines about halted goals
    end, halted = _end_all(quiet, _State()) if goal == ALL else (_end(ctx, goal), set())
    # Q-0322: a halted goal needs a person, but it does not keep the next piece of work from being planned.
    if end and end[0] != OK and not (goal == ALL and halted):
        return None
    if _gate(ctx):
        _own, waiting, unreadable = _gate_all(ctx) if goal == ALL else ([], set(), False)
        if goal != ALL or unreadable or not waiting:
            return None
    # The plan lane plans while a task is being built: a planning run holds the plan lock, not the run lock (G-0120).
    if lane() != PLAN_LANE and not gr.run_free(ctx.root):
        return None
    try:
        return _recorded_planner(ctx, goal)
    except UmwayiError:
        return None


def _peek_row(ctx):
    """Muse try 6, step 3 (Q-0554): the next open queue task row, or None. The same choice `goal next` would plan
    from, but said nowhere: the lines go to a muted context, while a row the guide found already done is still
    closed. Reads (and closes covered rows) only; it starts nothing, so a fill that finds nothing costs no planning
    run and no `goal next` call."""
    quiet = dataclasses.replace(ctx, out=lambda line: None, err=lambda line: None)
    try:
        return gl._next_row(quiet)
    except UmwayiError as e:
        if str(e).startswith(_NO_ROW):
            return None
        raise


def _seed_plan_failures(ctx, st):
    """Read the failures on record into the loop's state once: the newest goals in a row that were refused as
    `builder`, oldest first (muse try 6, fix 3, Q-0656). An unreadable goal record ends the row. Reads only."""
    if st.plan_fail_seeded:
        return
    st.plan_fail_seeded = True
    try:
        names = gs.list_goals(ctx.root)
    except UmwayiError:
        return
    row = []
    for name in reversed(names):
        try:
            g = gs.read_goal(ctx.root, name)
        except UmwayiError:
            break
        if g.get("refused") != "builder" or not g.get("guide"):
            break
        row.append((g["guide"], "builder"))
    row.reverse()
    st.plan_fail_hist = row


def _note_plan_failure(ctx, st, used, before):
    """Remember one failed planning run in the loop's state: (guide, word) of the newest goal it made when that goal
    was refused, else (the guide that ran, "failed"). Reads only; writes nothing."""
    try:
        names = [n for n in gs.list_goals(ctx.root) if n not in before]
    except UmwayiError:
        names = []
    for name in reversed(names):
        try:
            g = gs.read_goal(ctx.root, name)
        except UmwayiError:
            continue
        if g.get("refused") and g.get("guide"):
            st.plan_fail_hist.append((g["guide"], g["refused"]))
            return
    st.plan_fail_hist.append((used, "failed"))


def _fail_parts(hist):
    """(guide, way, count) of the failures, each pair once in the order it first failed."""
    order, counts = [], {}
    for guide, way in hist:
        if (guide, way) not in counts:
            order.append((guide, way))
            counts[(guide, way)] = 0
        counts[(guide, way)] += 1
    return [(guide, way, counts[(guide, way)]) for guide, way in order]


def _plan_give_up(ctx, st):
    """True when the plan lane plans nothing more in this loop run (muse try 6, fix 3, Q-0656): the same guide failed
    the same way (a plan refused as `builder`, or the planning run failed) 3 times in a row, and every guide of the
    list has failed at least once since the last plan that was made. A plan lane whose back-off never engaged made a
    goal every pass for a guide that always fails; a loop restart, which makes a new state, does not forget it: the
    count is also read from the goal records. Reads only; writes nothing."""
    _seed_plan_failures(ctx, st)
    hist = st.plan_fail_hist
    if len(hist) < 3:
        return False
    by_guide = {}
    for guide, way in hist:
        by_guide.setdefault(guide, []).append(way)
    if not any(len(ways) >= 3 and ways[-1] == ways[-2] == ways[-3] and ways[-1] in ("builder", "failed")
               for ways in by_guide.values()):
        return False
    return all(name in by_guide for name in guides_named())


def _plan_give_up_line(ctx, st):
    """The one line said when the plan lane stops planning: which guides failed, how many times, and that the owner
    should look at the last refused goal and the logbook. Fixed words and recorded names and numbers only."""
    parts = []
    for guide, way, n in _fail_parts(st.plan_fail_hist):
        word = "refused as builder" if way == "builder" else "planning run failed" if way == "failed" else f"refused as {way}"
        parts.append(f"{guide} failed {n} {'time' if n == 1 else 'times'} ({word})")
    last = None
    try:
        for name in reversed(gs.list_goals(ctx.root)):
            try:
                g = gs.read_goal(ctx.root, name)
            except UmwayiError:
                continue
            if g.get("refused"):
                last = name
                break
    except UmwayiError:
        last = None
    look = f" Look with: umwayi goal show {last} and the logbook." if last else " Look at the logbook."
    return (f"Loop: nothing more is planned in this run: {', '.join(parts)} since the last plan that was made.{look}")


def _plan_once(ctx, goal, g, st):
    """Muse try 6, step 3 (Q-0554): plan one goal from the next open queue task row with the recorded planner, the
    way `_keep_ready` always did. `made` when a plan now waits for approval, `nothing` when no row could be planned
    from, `failed` when the planning run failed. Says what `_keep_ready` said; a failure counts as a miss, so the
    fill and the later passes back off instead of running a failing guide again. A peek first means no `goal next`
    call goes out when no row is left to plan from. A failure is also remembered in the loop's state (muse try 6,
    fix 3, Q-0656), and a plan that is made clears it."""
    try:
        before = set(gs.list_goals(ctx.root))
    except UmwayiError:
        st.note(ctx, "Loop: no plan was made, a record could not be read.")
        st.plan_fail_hist.append((g["guide"], "failed"))
        return "failed"
    st.plan_misses += 1  # set back to 0 below when a plan was made
    for _try in range(MAX_COVERED):  # a row the guide finds already done is closed, and the next row is planned at once
        said, warned = [], []
        held = dataclasses.replace(ctx, now=ctx.env().now(), out=said.append, err=warned.append)
        again = _refused_to_retry(ctx)
        row = None
        used = g["guide"]
        if again is None:
            try:
                row = _peek_row(ctx)
                if row is None:
                    st.plan_held.append("no row")
                    return "nothing"  # no row left to plan from: no `goal next` call goes out for it
            except UmwayiError:
                pass  # not merely no row (records unreadable): the real call below says it, exactly as before
        try:
            if again is not None:  # Q-0104: the same text once more, now that a rule answers Yes to what was asked
                ctx.say("Loop: a plan was refused on an Ask me first that a rule now answers with Yes. The same goal is "
                        "planned once more.")
                used = again["guide"]
                code = gl.start(held, again["text"], again["guide"], again["plan_budget_uu"], again.get("guide_model") or "",
                                again.get("guide_effort") or "")
            else:
                turn = _guide_turn(ctx, g)
                if turn is None:  # G-0575: every guide is marked not ready, the line is said: nothing starts, nothing is charged
                    st.plan_held.append("no guide ready")
                    return "nothing"
                guide, guide_model, guide_effort = turn
                used = guide
                _note_guide(ctx, guide)  # G-0439
                if guide != g["guide"]:
                    ctx.say(f"Loop: the guide of the next goal is {guide}: the guides of this project take turns.")
                code = gl.next_goal(held, guide, g["plan_budget_uu"], guide_model, guide_effort)
        except gs.RecordFailed:
            raise
        except UmwayiError as e:
            if str(e).startswith(_NO_ROW):
                st.plan_held.append("no row")
                return "nothing"
            if isinstance(e, gs.GoalLockBusy) and "plan lock" in str(e):  # G-0671 (F12): a busy plan lock is a wait, not a fault: no failure is counted
                if gr.PLAN_WANT_REL in str(e):  # Q-1991: the lane yields to the update of main, it is not a planning run that holds the lock
                    st.note_once(ctx, ("plan_lock", "update"), "Loop: the plan lane waits: the update of main needs the plan lock first "
                                 f"({gr.PLAN_WANT_REL}). Nothing is wrong and no failure is counted; the lane tries again in its next pass.")
                else:
                    st.note_once(ctx, ("plan_lock", "plan"), "Loop: the plan lane waits: another planning run holds the plan lock "
                                 f"(.umwayi/goal.plan.lock{_plan_holder_text(ctx)}). Nothing is wrong and no failure is counted; the lane tries again in its next pass.")
                st.plan_held.append("plan lock")
                st.plan_misses = max(0, st.plan_misses - 1)  # Q-1991: a wait is not a miss; the count above is undone, so the back-off does not grow on it
                return "nothing"
            ctx.warn(f"Loop: no plan was made. {_plan_error_text(ctx, e, before, row)}")
            _note_burned_id(ctx, before)  # G-0668 (B34)
            _note_plan_failure(ctx, st, used, before)
            return "failed"
        new = [name for name in gs.list_goals(ctx.root) if name not in before]
        if code != OK:
            if new and _is_covered(ctx, new[-1]):
                ctx.say(f"Loop: the guide of goal {new[-1]} found its queue task already done. Nothing is built for it.")
                before = set(gs.list_goals(ctx.root))
                continue
            for line in said:  # G-0525: a refused plan still says which row it came from and which round it was (e2e 16 said nothing)
                if line.startswith(("Goal creation:", "Planning from queue row")):
                    ctx.say(line)
            if row is not None and new:
                used = _row_used(ctx, said, row)  # G-0711b (E38-31)
                ctx.say(f"Loop: goal {new[-1]} was planned from queue row {used.id} ({used.title}) and no plan came of it.")
            elif new:
                _note_burned_id(ctx, before)  # G-0668 (B34): a goal id was taken and no line said so
            ctx.warn(f"Loop: no plan was made. {(warned or said or ['goal next refused.'])[-1]}")
            _note_plan_failure(ctx, st, used, before)
            return "failed"
        ctx.say(*said)
        ctx.warn(*warned)
        what = f"the plan of goal {new[-1]}" if new else "a new plan"
        if _panel_decides(ctx, new[-1] if new else None):  # G-0619: the panel can still decide this plan; the manual command is for the rest
            ctx.say(f"Loop: {what} waits for the panel, which decides first. The loop does not approve it.")
        else:
            ctx.say(f"Loop: {what} waits for your approval. The loop does not approve it.")
        if row is not None and new:
            used = _row_used(ctx, said, row)  # G-0711b (E38-31): the row the plan call used, not the row this loop peeked at
            ctx.say(f"Loop: goal {new[-1]} was planned from queue row {used.id} ({used.title}).")
        st.plan_misses = 0
        st.plan_fail_hist = []
        return "made"
    return "nothing"


_PLANNING_ROW = re.compile(r"^Planning from queue row (Q-[A-Z]?\d{4,})\.")


def _row_used(ctx, said, peeked):
    """G-0711b (E38-31, e2e38: `Planning from queue row Q-M0345` and then `planned from queue row Q-M0346`): the row the plan call took is the one
    its own line `Planning from queue row ID.` names; the peek before the call can pick another row. Returns that row, or the peeked row when the
    line is missing or the row is not open any more. Never raises."""
    try:
        for line in reversed(said):
            m = _PLANNING_ROW.match(line) if isinstance(line, str) else None
            if m:
                if m.group(1) == peeked.id:
                    return peeked
                for r in taskqueue.open_tasks(ctx.root):
                    if r.id == m.group(1):
                        return r
                return dataclasses.replace(peeked, id=m.group(1)) if dataclasses.is_dataclass(peeked) else peeked
    except Exception:  # noqa: BLE001  a line never stops the loop
        pass
    return peeked


def _note_burned_id(ctx, before):
    """G-0668 (B34, e2e 31: G-M0125): a planning run that fails after it took a goal id leaves a goal with no plan and no line. One line names
    the id and says no plan came of it. Reads only; says nothing when no id was taken or the records cannot be read."""
    try:
        new = [name for name in gs.list_goals(ctx.root) if name not in before]
    except UmwayiError:
        return
    if new:
        ctx.say(f"Loop: goal {new[-1]} was created and no plan came of it. Its id is not used again.")


def _plan_error_text(ctx, e, before, row):
    """G-0638 (R6): the text after `no plan was made` for an error. A record value outside its pattern names the goal, the
    field and the value (`goalstate.pattern_error`); when it did not name a goal, the loop adds the goal or queue row it
    was working on. One queue row is added for it (`gapfeed.feed_plan`), so main goal creation plans the fix."""
    text = str(e)
    if "outside its pattern" not in text:
        return text
    from umwayi import gapfeed  # late, as at the other call (goalfix and gapfeed load after this module)
    try:
        new = [name for name in gs.list_goals(ctx.root) if name not in before]
    except UmwayiError:
        new = []
    goal = new[-1] if new else None
    if goal is None:
        m = re.search(r"goal (G-[A-Z]?\d{4,})", text)
        goal = m.group(1) if m else None
    if goal is not None and f"goal {goal}" not in text:
        text += f" (goal {goal})"
    elif goal is None and row is not None:
        text += f" (queue row {row.id})"
    if goal is not None:
        gapfeed.feed_plan(ctx.root, goal, "plan_value", ctx.when)
    return text


SUMMARY_WORDS = (("queued", "queued"), ("running", "running"), ("in review", "in review"), ("needs owner", "need the owner"),
                 ("failed", "failed"), ("stopped", "stopped"), ("merged", "merged"))


def summary_line(module, rows, order, shadow=False) -> str:
    """G-0674b (e2e31 F13): one line per slice that shows the modules flow, as the summary Bazel prints at the end of a build and a CI run prints
    in its header: the current module, each approved goal with its task states and its pull request, and the order (`order` maps a goal to the goal
    it waits for, from the core up). `rows` is a list of (goal, {state: count}, pull request number or None). Fixed words, ids and numbers only."""
    parts = []
    words = tuple((k, "wait for the panel") if shadow and k == "needs owner" else (k, w) for k, w in SUMMARY_WORDS)  # G-0686e (R1-11): no owner in shadow mode
    for goal, counts, number in rows:
        states = ", ".join(f"{counts[k]} {word}" for k, word in words if counts.get(k))
        bit = f"{goal} ({states or 'no task'}; " + (f"pull request #{number}" if number else "no pull request") + ")"
        if goal in order:
            bit += f" after {order[goal]}"
        parts.append(bit)
    head = f"module {module}" if module else "no current module"
    return f"Loop: slice summary: {head}; {len(rows)} goal{'s' if len(rows) != 1 else ''}, from the core up: " + "; ".join(parts) + "."


def _limits_line(ctx, st):
    """G-0698b: `loopspend.limits_line` once per loop run and once per slice (`saidmemo.once`), inside a driver slice only. Never raises."""
    if ("limits",) in st.said or not loopspend.in_slice():
        return
    st.said.add(("limits",))
    try:
        text = loopspend.limits_line(ctx.root, ctx.when, start_floor(), median_run_s(), len(_RUNS))
        if saidmemo.once(ctx.root, "limits", text, ctx.now) is not None:
            ctx.say(text)
    except Exception:  # noqa: BLE001  a notice never fails the loop
        return


def _slice_summary(ctx, st):
    """G-0674b (F13): say `summary_line` once per loop run (`note_once`) when at least one approved goal that is not stopped exists. A record
    that cannot be read says nothing. Never raises."""
    if ("summary",) in st.said:
        return  # said already: the logbook is not read again each pass
    try:
        views = gs.view(ctx.root)
        rows = []
        for goal in sorted(views):
            v = views[goal]
            if not v.approved or v.stopped:
                continue
            counts = {}
            number = None
            for tid, t in sorted(v.tasks.items()):
                counts[t.state] = counts.get(t.state, 0) + 1
                number = number or goalpr.own_number_read(ctx.root, goal, tid)[0]
            rows.append((goal, counts, number))
        if not rows:
            return
        order = {g: other for g, (other, _files) in goalfiles.order_map(ctx.root, views).items()}
        rows.sort(key=lambda r: (r[0] in order, r[0]))  # goals that wait for another come after it: the core first
        st.note_once(ctx, ("summary",), summary_line(gl._main_module(ctx.root), rows, order, shadow=gl._shadow_run(ctx)))
    except Exception:  # noqa: BLE001  a notice never fails the loop
        return


def _audit(ctx, st):
    """G-0687h (Q-1378): `auditor.audit` once per loop run: grades the open work, queues one gap row per partial or idle item, says one line. Never raises."""
    if ("audit",) in st.said:
        return
    st.said.add(("audit",))
    try:
        from umwayi import auditor
        n = _runnable_goal_count(ctx)
        runnable_goals = _runnable_goals(ctx)  # M0306: the audit asks whether a goal holding work has a free window of its own
        if len(runnable_goals) != n:
            runnable_goals = None  # the two reads disagree: the summed lanes decide, as before
        def say_once(text, *more):  # G-0692a (e2e35: two lanes at the same second printed the same Audit line): said once per run
            # G-0702c (E36-06, e2e36 lines 1095-1098: the Audit line three times in 3 seconds, only its `Gaps queued` tail changed): the head
            # (done, partial, idle, blocked) is gated on its own words; the tail is a line of its own, said only when gap ids are new
            head, sep, tail = text.partition(" Gaps queued: ")
            if not sep:
                shown = saidmemo.once(ctx.root, "audit", text, getattr(ctx, "now", None))
                if shown is not None:
                    ctx.say(shown, *more)
                return
            shown = saidmemo.once(ctx.root, "audit", head, getattr(ctx, "now", None))
            if shown is not None:
                ctx.say(f"{shown} Gaps queued: {tail}", *more)
                saidmemo.once(ctx.root, "audit_gaps", re.sub(r"\s*\(\d+ held back by the cap\)", "", tail), getattr(ctx, "now", None))  # the tail is now known
                return
            ids = re.sub(r"\s*\(\d+ held back by the cap\)", "", tail)
            if "Q-" in ids:  # a changed head is said whole above; here the head stood, so only new gap ids are news
                again = saidmemo.once(ctx.root, "audit_gaps", ids, getattr(ctx, "now", None))
                if again is not None:
                    ctx.say(f"Audit: gaps queued: {tail}", *more)
        auditor.audit(ctx.root, ctx.when, say=say_once, runnable=n, plan_free=n < _max_ready_plans(), runnable_goals=runnable_goals)
    except Exception:  # noqa: BLE001  an audit never fails the loop
        return


def _plan_holder_text(ctx) -> str:
    """G-0674b (e2e31 F12): `, held by process N for S s` (`, held by this process` when it is the loop's own), or nothing when the holder wrote
    no record. Numbers only, as a Kubernetes Lease shows its holderIdentity and renewTime. Never raises."""
    try:
        got = gr.plan_lock_holder(ctx.root)
        if got is None:
            return ""
        pid, age = got
        return ", held by this process" if pid == os.getpid() else f", held by process {pid} for {age} s"
    except Exception:  # noqa: BLE001  a notice never fails for this
        return ""


def _plan_lock_busy(ctx) -> bool:
    """G-0668: True when another planning run holds the plan lock now. A probe: the lock is taken and let go. Reads only."""
    try:
        with gr.plan_lock(ctx.root):
            return False
    except gs.GoalLockBusy:
        return True
    except (UmwayiError, OSError):
        return False


def _keep_ready(ctx, goal, st):
    """Step 9 (G-0134): call `goal next` once in a loop run, and never approve its plan. The lines of that command are
    held until it ends: a plan shows them all, a refusal shows one line only. No open task row says nothing.

    What the attempt did: `made` (a plan now waits), `nothing` (no plan was wanted, or no row was left), `failed`
    (the planning run failed), `capped` (at most MAX_OWNER_PLANS plans that wait for the owner exist, so nothing is
    planned and one line says so), `stopped` (the same guide failed the same way 3 times in a row and every guide
    of the list has failed since the last plan that was made, so the lane plans nothing more in this run) or
    `skipped` (this lane, or the wait between attempts, plans nothing now). Muse try 6, step 3 (Q-0554) starts
    more goals after it (`_fill_ready`)."""
    st.plan_held = []
    if finish.asked():  # G-0723a: finish mode takes in no new plan and no queue row
        st.note_once(ctx, ("finish", "plan"), finish.LINE_LOOP.format(what="no plan is asked for"))
        return "skipped"
    gap = False
    if lane() == BUILD_LANE:  # a build lane never plans: the plan lane of its project does, unless a gap row waits (G-0652)
        gap = _gap_row_next(ctx)
        if not gap:
            return "skipped"
        if _plan_lock_busy(ctx):  # G-0668 (B15): the plan lane holds the plan lock, so a build lane would only lose it
            st.note_once(ctx, ("plan_lock", "build"), "Loop: a planning run holds the plan lock, so this build lane leaves the gap row to it.")
            return "skipped"
    gl.free_held_rows(ctx)  # G-0641: where planning waits, a gap row whose plan was made or refused is still freed
    left = _build_left()
    if left is not None and left < start_floor():  # G-0615: a plan made now cannot be built in this slice
        st.note_once(ctx, ("no_build", "plan"), f"Loop: no plan is made, {max(left, 0)} s left, no build could start in this slice")
        return "skipped"
    owner = _owner_waiting_goals(ctx)
    gap = gap or _gap_row_next(ctx)  # G-0652: a gap row is planned past the cap, as the tasks that wait for it cannot wait for the owner
    if len(owner) >= MAX_OWNER_PLANS and _owner_cap_count(ctx) >= MAX_OWNER_PLANS and not gap:  # the step 3 repair: plans without end while nobody answers help nobody
        first = sorted(owner)[0]
        st.note(ctx, f"Loop: {len(owner)} plans wait for the owner (at most {MAX_OWNER_PLANS} may wait), so nothing "
                     f"is planned. Show one with: umwayi goal show {first} (then {gl.APPROVE_COMMAND % first}).")
        return "capped"
    if _plan_give_up(ctx, st):  # muse try 6, fix 3 (Q-0656): a guide that always fails made a goal every pass
        st.note(ctx, _plan_give_up_line(ctx, st))
        return "stopped"
    if st.planned and _backoff_over(ctx, st):
        st.planned, st.plan_passes = False, 0
    if st.planned:
        # Scan 11 (Q-0377): it was once in a loop run, so a busy plan lock or one refusal ended planning until the loop
        # was started again. The need is looked at again (level triggered, as a reconcile loop), after a wait that
        # doubles with each try that left no plan, so a guide that keeps failing is not run every pass.
        st.plan_passes += 1
        if st.plan_passes < min(PLAN_AGAIN_PASSES * 2 ** min(st.plan_misses, 4), PLAN_AGAIN_MAX):
            return "skipped"
    try:
        g = _wants_plan(ctx, goal, held=st.plan_held, **({"gap": True} if gap else {}))
        if g is None:
            return "nothing"
    except UmwayiError:
        st.note(ctx, "Loop: no plan was made, a record could not be read.")
        return "nothing"
    st.planned, st.plan_passes = True, 0
    st.ready_at_plan = _ready_total(ctx)
    return _plan_once(ctx, goal, g, st)


def _backoff_over(ctx, st) -> bool:
    """G-0721c (e2e48: the wait between plan attempts, 10 passes and doubling, outlasted a slot that a merge freed): True when the ready count is
    lower than at the last plan attempt, so a slot is free and the back-off ends at once. A scheduler requeues a held item on the event that
    can free it (the queueing hints of the Kubernetes scheduler), it does not wait out a timer. Never raises: a fault keeps the wait."""
    try:
        return st.ready_at_plan is not None and _ready_total(ctx) < st.ready_at_plan
    except Exception:  # noqa: BLE001  a help
        return False


def _fill_ready(ctx, goal, st, prior):
    """Muse try 6, step 3 (Q-0554): after the single kept plan, start goals from the next open queue task rows until
    MAX_READY_PLANS plans or goals with a runnable task exist. Only right after `_keep_ready` made a fresh plan
    (`prior` is `made`, never `nothing`, `failed`, `capped` or `skipped`): while a plan waits for the panel, or
    anything else stops the keep, the keep's own gates stay authoritative and no second guess plans. A plan that
    waits for the owner neither counts here nor stops the fill. Only when no pull request is open, and when no
    planning failure is outstanding (`plan_misses`, so a failing guide is not run every pass). Each extra plan spends
    the recorded plan budget through the same `goal next` as the first: no budget number changes, and only rows of
    the module the root's `main-goal.md` names when it names one."""
    if lane() == BUILD_LANE:  # a build lane never plans: the plan lane of its project does
        return
    if finish.asked():  # G-0723a: no goal is started from a queue row in finish mode
        return
    module = gl._main_module(ctx.root)
    hold = _fill_hold(ctx, goal, st, prior)  # G-0702c (E36-15): the reason no goal is planned in this pass, or None; the pass line says "took" only when a plan can follow
    skip = _row_batch(ctx, st, module, hold)  # G-0678: rows that share a file with a row taken wait for a later pass. G-0681c: the pass runs and says its line whenever rows are open, also when no plan was made (e2e33: no line in a whole slice)
    if hold is not None:
        return
    gl._BATCH_SKIP[str(ctx.root)] = skip
    try:
        cap = _fill_cap(ctx)
        for _ in range(cap):
            if _ready_total(ctx) >= cap:
                return
            g = _wants_extra_plan(ctx, goal)
            if g is None:
                return
            outcome = _plan_once(ctx, goal, g, st)
            if outcome == "made":
                continue
            if outcome == "nothing" and module is not None:
                waiting = gl.off_module_count(ctx, module)  # G-0706c (NEW-A-03): untitled rows never join the module; say how many and what to do
                st.note(ctx, f"Loop: no open queue task row of module {module} is left to plan. "
                             f"A row is marked for the module when its title starts with \"{gl._module_mark(module)}\"."
                             + (f" {waiting} other open row(s) have no such title and are not planned. {gl.RETITLE_HINT}" if waiting else ""))
            return
    finally:
        gl._BATCH_SKIP.pop(str(ctx.root), None)


def _say_plan_while_pr(ctx, st):
    """Q-1864 (owner decision 2026-12-29): one line per open pull request when goal creation goes on while it is open. A merge queue and Zuul test
    ahead and serialize only the merge (docs/research-n19.md). Never raises."""
    try:
        for n in sorted(goalpr.open_numbers(goalpush.origin_repo(ctx.root)) or []):
            st.note_once(ctx, ("plan_while_pr", n), f"Goal creation: planning goes on while pull request #{n} is open (planning writes no pull request).")
    except Exception:  # noqa: BLE001  a help
        pass


def _fill_hold(ctx, goal, st, prior):
    """G-0702c (E36-15, e2e36: "Goal creation pass: took 5 row(s), 20 waiting" three times, 15 rows taken, no goal made, the backlog grew to 22):
    why `_fill_ready` plans nothing in this pass, as one fixed phrase, or None when it will plan. The same gates the fill used to check
    after it had said "took": no fresh plan (`prior`), a failed plan lately, an open pull request, goals already runnable at the cap, and
    no goal that can be planned (a halt, an owner gate, a run lock). Never raises: a fault is no hold."""
    try:
        if prior != "made":
            return f"the plan lane made no new plan in this pass ({prior})"
        if st.plan_misses > 0:
            return "a plan failed lately, so the guide is not asked again at once"
        opened = _pr_open(ctx)
        if opened:
            _say_plan_while_pr(ctx, st)  # Q-1864: planning writes no pull request, so an open one does not hold the fill; publishing still waits
        if opened is None:
            return "the pull requests could not be read"
        cap = _fill_cap(ctx)
        ready = _ready_total(ctx)
        if ready >= cap:
            return f"{ready} goal(s) are already runnable or waiting for the panel, at the cap of {cap}"
        if _wants_extra_plan(ctx, goal) is None:
            return "no goal can be planned now (a halt, an owner gate or a run lock)"
    except Exception:  # noqa: BLE001  a help: with a fault the fill goes on as before
        return None
    return None


def _named_paths(row) -> tuple:
    """G-0714d (E40-09): the repo paths a row names in its words, at most 6 (`goal.named_paths`, G-0715h: one place for goal creation and its batch)."""
    return gl.named_paths(row)


def _row_files(ctx, row):
    """G-0678: the files of a queue row, in the notion of `goalfiles` (`counted`: files that tasks write by right do not count). A gap row
    (`G-NNNN T-NN` before the mark) names the task whose packet holds them; any other row has no plan yet and so shares nothing."""
    if gl.gapfeed.MARK not in row.title:
        return _named_paths(row)  # G-0714d (E40-09): a scan row names its file in its words; two rows on one file are one piece of work
    parts = row.title.partition(gl.gapfeed.MARK)[0].split()
    if len(parts) != 2:
        return ()
    task = gs.read_task(ctx.root, parts[0], parts[1])
    return goalfiles.counted(gp.packet_from_dict(task["packet"]).files) or ()


def _fill_cap(ctx) -> int:
    """G-0694b (e2e35 S3-03: goal creation takes 3 rows a pass and its queue never shrank while 11 gap rows were parked): the plans one fill keeps
    ready. At least `_max_ready_plans`; with more gap rows open than that, up to `gapfeed.MAX_OPEN` (the gap rows already bound the number), so the
    rows that block waiting tasks are planned sooner. Never raises."""
    base = _max_ready_plans()
    try:
        gaps = sum(1 for r in taskqueue.open_tasks(ctx.root) if gl._gap_first(r))
        return max(base, min(gl.gapfeed.MAX_OPEN, gaps))
    except Exception:  # noqa: BLE001  a help: the old cap
        return base


def _row_batch(ctx, st, module, hold=None):
    """G-0678 (G-0677s `rowpass`, e2e 32 RB5: 2 goals in 9 minutes while 12 gap rows waited): the row ids this fill leaves for a later
    pass. The waiting rows are taken in the order of `goal._next_row`, then `rowpass.batch` keeps those that share no file with a row
    taken before them, nor with a task of another goal that is running or in review (the busy files `_file_stuck` reads). The cap is
    `_max_ready_plans`. The rows are planned one after the other in this one pass: one planning run per root holds the plan lock and the
    helper lock (see docs/research-g0678.md), so no two guides run at once. One fixed line says how many were taken. Never raises: a fault
    leaves the old pace (no row is held back)."""
    try:
        planned = gl._row_goals(ctx)
        opened = taskqueue.open_tasks(ctx.root)
        blocking = {r.id: gl.gapfeed.blocked_by(ctx.root, r.title) for r in opened if gl._gap_first(r)}
        rows = sorted(opened, key=lambda r: (not gl._gap_first(r), -blocking.get(r.id, 0)))
        by_id, ids, in_work = {}, [], set()
        for r in rows:
            if module is not None and not gl._row_of_module(r, module):
                continue
            if taskqueue.asks_the_owner(r.title):
                continue
            if any(w not in gl.REPLAN_WORDS for w in gl._row_words(ctx, planned.get(r.id, []))):
                in_work |= set(_row_files(ctx, r))  # G-0714d (E40-09): the files of a row with a goal in work are held for the other rows
                continue  # a goal of it waits, is approved or runs: the row is in work
            by_id[r.id] = r
            ids.append(r.id)
        busy = {f for f, _o, _t in goalfiles.busy_files(ctx.root, None)} | in_work
        taken, waiting = rowpass.batch(ids, lambda i: _row_files(ctx, by_id[i]), _fill_cap(ctx), busy=busy)
        if ids and hold is not None:  # G-0702c (E36-15): no plan follows, so no row was "taken": one line with the reason, once for each reason
            st.note_once(ctx, ("rowpass_held", hold), rowpass.held_line(taken, waiting, hold))
        elif ids:
            st.note_once(ctx, ("rowpass", tuple(taken), tuple(waiting)), rowpass.pass_line(taken, waiting))
        return set(waiting) if taken else set()
    except Exception:  # noqa: BLE001  a help: with a fault the rows are planned as before
        return set()


def _is_covered(ctx, goal):
    try:
        return gs.read_goal(ctx.root, goal)["refused"] == gp.COVERED
    except UmwayiError:
        return False


def _tree_observe(ctx, st):
    """The merges the tree sync reads: `observe_merges` for every approved goal that is not stopped, under the goal
    lock, the same observation step 3 of the build lane makes. A busy lock or a record that cannot be read skips the
    fresh merges with one fixed line, and the pass goes on."""
    try:
        with gr.waited_goal_lock(ctx.root, ctx.env().sleep):
            env = ctx.env()
            for goal in gs.list_goals(ctx.root):
                try:
                    g = gs.read_goal(ctx.root, goal)
                except UmwayiError:
                    continue
                if g["approved"] and not g["stopped"]:
                    gr.observe_merges(env, goal)
    except Exception:  # noqa: BLE001 a busy lock, an unreadable record, or git that cannot be read
        st.note(ctx, "Loop: tree sync waits: merges could not be observed.")


def _vet_count(root, node):
    """G-0705f: how many times the grow pass vetted this leaf again (`deploy.maingoal.BACK_FILE`, written after each vetting). Never raises; 0 when unread."""
    import json
    try:
        with open(os.path.join(str(root), ".umwayi", "back-revets.json"), encoding="utf-8") as f:
            n = json.load(f).get(str(node), 0)
        return n if isinstance(n, int) and not isinstance(n, bool) else 0
    except (OSError, ValueError, AttributeError):
        return 0


def _tree_sync(ctx, st):
    """Auto-6, step A: run `treesync.run` once per pass. It is idempotent, so running it again changes nothing new.
    One logbook entry, only when it changed a node. Never an error that stops the pass: any problem is one fixed
    line and the pass goes on."""
    try:
        found = treesync.run(ctx.root)
    except Exception:  # noqa: BLE001 a tree, a record or a queue row that cannot be read or written
        st.note(ctx, "Loop: tree sync waits: the tree could not be synced.")
        return
    if isinstance(found, dict) and found.get("locked"):
        from umwayi import fsutil as _fsutil
        st.note(ctx, _fsutil.LOCK_BUSY_TEXT)
        return
    applied, seen = [], set()
    for a in found.get("applied", ()):
        if isinstance(a, dict) and (a.get("node"), a.get("word")) not in seen:  # G-0705f (E37-01, e2e37 lines 95-96): one change a leaf and word, the sync may list a leaf for each event
            seen.add((a.get("node"), a.get("word")))
            applied.append(a)
    done = sum(1 for a in applied if a.get("word") == "done")
    back = sum(1 for a in applied if a.get("word") == "back")
    st.note(ctx, f"Loop: tree sync: {done} leaf(s) done, {back} sent back for vetting.")
    if not (done or back):
        return
    for a in applied:
        if a.get("word") == "back":  # G-0702c (E36-14): the next line of a sent back leaf; the grow pass prints "vetted again" when it ran
            st.note_once(ctx, ("leaf_back", a.get("node"), _vet_count(ctx.root, a.get("node"))),  # G-0705f (E37-01): once for each send back (the key moves with each vetting), not once for each pass
                         f"Loop: leaf {a.get('node')} is back: its goal is halted. The grow pass vets it again, "
                         "then it is planned as a new goal.")  # G-0705f: the text promised a split into tasks that no pass makes (E36-14 residual)
    try:
        logwrite.append(ctx.root, logbook.Entry(ctx.when, "umwayi goal loop",
                                               f"Tree sync: {done} leaf(s) done, {back} sent back for vetting.",
                                               "the recorded goals and tasks",
                                               "No task was planned, approved or built by this entry."))
    except Exception:  # noqa: BLE001 a logbook that cannot be written does not undo the sync
        st.note(ctx, "Loop: tree sync waits: the logbook could not be written.")


def _tree_draw(ctx, st, tree):
    """Auto-6, step B: when fewer open treed rows of the current module than the plan lane keeps ready, queue the
    missing number (at most three) of vetted leaves the tree holds and the queue lacks. Only open rows that carry
    a tree node tail count, so older untreed rows of the module no longer block drawing vetted leaves. Nothing runs
    and nothing is said when nothing is missing or no vetted leaf waits. Never an error that stops the pass."""
    try:
        module = treedraw.current_module(ctx.root, tree)
    except Exception:  # noqa: BLE001 a module that cannot be read draws nothing
        st.note(ctx, "Loop: tree draw waits: the module could not be read.")
        return
    try:
        open_rows = taskqueue.open_tasks(ctx.root)  # a missing queue.md simply has none
    except Exception:  # noqa: BLE001 a queue that cannot be read draws nothing
        st.note(ctx, "Loop: tree draw waits: the queue could not be read.")
        return
    def _carries_tail(r):
        return (goaldraw.node_of(getattr(r, "title", None)) is not None
                or goaldraw.node_of(getattr(r, "recommendation", None)) is not None)
    if module:
        have = sum(1 for r in open_rows
                   if not taskqueue.asks_the_owner(r.title) and gl._row_of_module(r, module) and _carries_tail(r))
    else:
        have = sum(1 for r in open_rows
                   if not taskqueue.asks_the_owner(r.title) and _carries_tail(r))
    missing = _max_ready_plans() - have
    if missing <= 0:
        return
    try:
        rows, _held, _module = treedraw.draw_rows(ctx.root, min(missing, 3))
    except Exception:  # noqa: BLE001 a tree that cannot be drawn queues nothing
        st.note(ctx, "Loop: tree draw waits: the tree could not be drawn.")
        return
    if not rows:
        return  # no vetted leaf waits to be queued: nothing runs and nothing is said
    try:
        found = treedraw.run(ctx.root, limit=min(missing, 3))
    except Exception:  # noqa: BLE001 a queue or tree that cannot be written queues nothing
        st.note(ctx, "Loop: tree draw waits: its rows could not be queued.")
        return
    if isinstance(found, dict) and found.get("locked"):
        from umwayi import fsutil as _fsutil
        st.note(ctx, _fsutil.LOCK_BUSY_TEXT)
        return
    added = found.get("added", ())
    st.note(ctx, f"Loop: tree draw: {len(added)} row(s) queued.")


def _tree_steps(ctx, st):
    """Auto-6, steps A and B in the plan lane pass: after the loop has seen merges, sync the tree once and draw the
    missing rows. No tree: neither step runs and nothing is printed, as before. Never an error that stops the pass."""
    try:
        tree = goaltree.read(ctx.root)
    except Exception:  # noqa: BLE001 a tree that cannot be read syncs and draws nothing
        st.note(ctx, "Loop: tree sync waits: the goal tree could not be read.")
        return
    if tree is None:
        return
    _tree_observe(ctx, st)
    _tree_sync(ctx, st)
    _tree_draw(ctx, st, tree)


def _requeue_stale_task(ctx, goal, task, t):
    """The owner's yes without the answer: the same state change `answer_approval` makes for yes, with reason
    `answered` replaced by `root_current`. No `Approval answered` entry is written, because the owner did not answer;
    the queue row is answered and closed as the root being current again. One logbook entry names the goal, the task
    and the fixed reason word `root_current`, with no helper text."""
    next_state, reason = gp.reason_for("root_now_current")
    a = t.get("approval") or {}
    row = a.get("row")
    try:
        gs.change_state(ctx.root, goal, task, next_state, reason, when=ctx.when, now=ctx.now,
                        close_row=(row, "Root current") if row else None)
    except (UmwayiError, OSError):
        return False
    try:
        logwrite.append(ctx.root, logbook.Entry(ctx.when, "umwayi goal loop",
                                               "requeued %s %s root_current" % (goal, task),
                                               "none", "nothing"))
    except Exception:  # noqa: BLE001 the entry is visibility only
        pass
    return True


def _requeue_stale(ctx, st):
    """Auto-7: `stale` is not a decision, it is the reason of the cause `main_behind_origin`: the root was behind
    origin/main when the task tried to start. When the loop sees a task that needs the owner with reason `stale` and
    the root now holds origin/main (the read-only question of `umwayi/goalsync.py`, through `goalgit.stale`), the loop
    puts the task back in `queued` itself and says one line. When the root is still behind, or git cannot say, the task
    waits for the owner as before. The panel code and the owner's answer command are unchanged."""
    try:
        goals = gs.list_goals(ctx.root)
    except UmwayiError:
        return
    try:
        with gr.waited_goal_lock(ctx.root, ctx.env().sleep):
            for goal in sorted(goals):
                try:
                    tasks = gs.list_tasks(ctx.root, goal)
                except UmwayiError:
                    continue
                for task in sorted(tasks):
                    try:
                        t = gs.read_task(ctx.root, goal, task)
                    except UmwayiError:
                        continue
                    if t["state"] != "needs owner" or t.get("reason") != "stale":
                        continue
                    try:
                        behind = gr.gg.stale(ctx.root)
                    except (UmwayiError, gr.gg.Refused, OSError):
                        continue  # git cannot say: the task waits for the owner as before
                    if behind:
                        continue
                    cause = gr.merge_failed_cause(ctx.root, goal, task)
                    if cause and not (cause == "root_dirty" and gr.merge_noise_once(ctx.root, goal, task, lambda line: st.note(ctx, line))):
                        continue  # G-0522: the merge tool failed for this very branch, the owner's answer starts it again
                        # G-0526: except a tree that held only the loop's own files: cleaned, and one extra attempt per tip
                    if _requeue_stale_task(ctx, goal, task, t):
                        st.note(ctx, f"Loop: goal {goal} task {task} waited for the owner (stale), but the root is "
                                    "current now. It is queued again.")
    except gs.GoalLockBusy:
        return  # another goal command holds the goal lock: the next pass looks again
    except (UmwayiError, OSError):
        return


def _prune_own(ctx, goal, task, st):
    """G-0520: `goalworktree.prune_once` for a task whose leftover is a registration of a folder that is gone. True when the
    record is gone and the branch is kept; the fixed line goes through `st`."""
    from umwayi import goalworktree
    pruned, line = goalworktree.prune_once(ctx.root, goal, task, when=ctx.when)
    if line:
        (st.note(ctx, line) if st is not None else ctx.say(line))
    return pruned


def goalbudget_ids(root):
    """G-0681f: the run ids of the ledger now; empty when it cannot be read. Never raises."""
    try:
        return frozenset(budget.read_ledger(root).reserves)
    except Exception:  # noqa: BLE001
        return frozenset()


def settle_notes(root, before, environ=None, own=None):
    """G-0681f: the `Budget: run R reserved ... released` lines of the runs settled since `before` (at most four), only inside a driver slice
    (`UMWAYI_SLICE_ID`), so a plain run keeps its bytes. G-0715k (E41-17: four amendment judge runs of the panel were tagged `(loop build-2)`):
    with `own` (the run ids this lane counted, `loopspend.runs_since`) a run of another process is not named under this lane. Never raises."""
    try:
        if not (environ if environ is not None else os.environ).get("UMWAYI_SLICE_ID"):
            return []
        notes = budget.new_settle_notes(budget.read_ledger(root), before)
        if own is not None:
            notes = [n for n in notes if (re.match(r"Budget: run (\S+) ", n) or [None, None])[1] in own]
        # G-0686e (R2-13: the same four run ids with the same numbers after each of three runs; `before` is what ONE loop saw at its start, so a run that
        # another loop settled meanwhile looked new to each): a run id is said once in a slice
        # G-0687c: the cap of four is applied while the notes are marked as said, newest first. The old order marked every note, kept the
        # first four (the oldest) and lost the newer ones for good.
        out = []
        for note in reversed(notes):
            if len(out) >= 4:
                break
            got = re.match(r"Budget: run (\S+) ", note)
            if got and saidmemo.once(root, "settle:" + got[1], note, int(time.time()), environ=environ) is None:
                continue
            out.append(note)
        return out[::-1]
    except Exception:  # noqa: BLE001
        return []


def _clear_leftover_task(ctx, goal, task, t, st=None):
    """G-0518 (e2e 15, G-M0024 T-01): the loop's own answer to a wait whose reason is `leftover` when nothing in the way holds
    work: its clean worktree (or only files of the loop's own) is removed, the branch stays, and the task is queued as the
    owner's yes would queue it. No `Approval answered` entry, because the owner did not answer. Counted as one automatic
    answer (`needsyou.bump`), so a task that parks again goes to the owner after MAX_RECHECKS. True when it was queued."""
    from umwayi import goalgit, needsyou
    if kill.stopped(kill.state(ctx.root)) or not needsyou.enabled() \
            or not needsyou.recheck_left(ctx.root, goal, task, "leftover"):
        return False
    kinds = {kind for kind, _what in goalgit.leftover(ctx.root, goal, task)}
    if not kinds or not kinds <= {"folder", "registration", "task-branch"}:
        return False
    if "folder" in kinds:
        if not needsyou.clean_leftover(ctx.root, goal, task) or not needsyou.remove_clean(ctx.root, goal, task):
            return False
    elif "registration" in kinds:
        if not _prune_own(ctx, goal, task, st):  # G-0520: the one prune of the task's own missing folder
            return False
        if {kind for kind, _what in goalgit.leftover(ctx.root, goal, task)} - {"task-branch"}:
            return False
    elif kinds != {"task-branch"}:
        return False
    a = t.get("approval") or {}
    row = a.get("row")
    next_state, reason = gp.reason_for("owner_answered_yes")
    try:
        gs.change_state(ctx.root, goal, task, next_state, reason, when=ctx.when, now=ctx.now,
                        close_row=(row, "Leftover cleared") if row else None)
    except (UmwayiError, OSError):
        return False
    needsyou.bump(ctx.root, goal, task, "leftover")
    try:
        logwrite.append(ctx.root, logbook.Entry(ctx.when, "umwayi goal loop",
                                               "requeued %s %s leftover_cleared" % (goal, task), "none", "nothing"))
    except Exception:  # noqa: BLE001 the entry is visibility only
        pass
    return True


def _clear_leftover(ctx, st):
    """G-0518: `_clear_leftover_task` for every task that needs the owner with the reason `leftover`. The loop answers a plain
    leftover itself, so it does not wait for the panel or the owner. Never raises."""
    try:
        goals = gs.list_goals(ctx.root)
    except UmwayiError:
        return
    try:
        with gr.waited_goal_lock(ctx.root, ctx.env().sleep):
            for goal in sorted(goals):
                try:
                    tasks = gs.list_tasks(ctx.root, goal)
                except UmwayiError:
                    continue
                for task in sorted(tasks):
                    try:
                        t = gs.read_task(ctx.root, goal, task)
                        if t["state"] != "needs owner" or t.get("reason") != "leftover":
                            continue
                        if _clear_leftover_task(ctx, goal, task, t, st):
                            st.note(ctx, f"Loop: goal {goal} task {task} waited for the owner (leftover). Its worktree held "
                                         "no work, so it was removed (the branch stays) and the task is queued again.")
                    except (UmwayiError, OSError, ValueError, gr.gg.Refused):
                        continue
    except gs.GoalLockBusy:
        return  # another goal command holds the goal lock: the next pass looks again
    except (UmwayiError, OSError):
        return


LINE_CAP_ENDED = ("Panel answer: goal {g} task {t} waited for a free worktree (worktree_cap) and all {n} retries were used. The panel "
                  "answered no (shadow mode, not the owner), so the task is stopped. Queue row {row} plans it again as a new goal.")


def _end_capped(ctx, st, goal, task, t):
    """G-0703c (Q-1435, e2e36: a task held by the worktree cap sat as `needs owner` after its retries, waiting for a person in a run with none):
    after the retries of `_requeue_capped` (needsyou.recheck_limit) the panel answers no, by the same state move `answer_approval` makes for no, with
    the `Approval answered` entry. The stopped task sends its leaf back to be refined (`treesync`, `goalrefine`), and a queue task row plans the
    work again as a new goal. Never raises."""
    try:
        next_state, reason = gp.reason_for("owner_answered_no")
        row = (t.get("approval") or {}).get("row")
        gs.change_state(ctx.root, goal, task, next_state, reason, when=ctx.when, now=ctx.now,
                        pre=[gs.approval_answered_entry(ctx.when, goal, task, "no")],
                        close_row=(row, "No") if row else None)
        n = needsyou.recheck_limit(ctx.root, "worktree_cap")
        made, _added = taskqueue.add_once(
            ctx.root, "task", f"Worktree cap: plan goal {goal} task {task} again",
            f"Task {task} of goal {goal} waited {n} times for a free worktree and was stopped by the "
            "panel. Plan the same work again as a smaller goal.", ctx.when)
        st.note(ctx, LINE_CAP_ENDED.format(g=goal, t=task, n=n, row=made.id))
    except Exception:  # noqa: BLE001  a help: the next pass looks again
        pass


def _requeue_capped(ctx, st):
    """G-0687d (owner, chat 2026-12-26): in shadow mode a task held by the worktree cap (`worktree_cap`) files no gap row. This is its retry, as a
    kubelet retries a pod that waits for a node with room: the loop gives idle trees back (`goalrun.free_worktrees`), and when the cap is no longer
    met it queues the task again with one fixed line. Counted as one automatic answer per time (`needsyou.bump`, up to MAX_RECHECKS), so a task that
    parks again and again ends at the panel's timer. No `Approval answered` entry, because nobody answered. Never raises."""
    try:
        from umwayi import gapfeed
        if kill.stopped(kill.state(ctx.root)) or not gapfeed.shadow_on_root(ctx.root):
            return
        for goal in sorted(gs.list_goals(ctx.root)):
            for task in sorted(gs.list_tasks(ctx.root, goal)):
                t = gs.read_task(ctx.root, goal, task)
                if t["state"] != "needs owner" or not gapfeed.cap_held(ctx.root, goal, task):
                    continue
                if not needsyou.recheck_left(ctx.root, goal, task, "worktree_cap"):
                    _end_capped(ctx, st, goal, task, t)  # G-0703c (Q-1435): the retries are used: a named panel answer ends the wait, never a person
                    continue
                gr.free_worktrees(ctx.root)
                if gr.worktrees_full(ctx.root):
                    continue
                next_state, reason = gp.reason_for("owner_answered_yes")
                row = (t.get("approval") or {}).get("row")
                gs.change_state(ctx.root, goal, task, next_state, reason, when=ctx.when, now=ctx.now,
                                close_row=(row, "Worktree free") if row else None)
                needsyou.bump(ctx.root, goal, task, "worktree_cap")
                st.note(ctx, f"Loop: goal {goal} task {task} waited for a free worktree (worktree_cap, shadow mode). Trees were given back, "
                             "so it is queued again. No gap row was made.")
    except Exception:  # noqa: BLE001  a help: the next pass looks again
        pass


def _may_start(ctx, goal, st):
    """Steps 5 and 6: (True, None, halted goals), or (False, what the pass returns, None) when nothing may start."""
    end, halted = _end_all(ctx, st) if goal == ALL else (_end(ctx, goal), set())
    if end and end[0] != OK and halted and goal == ALL and lane() == BUILD_LANE:
        # Q-0322: for the build lane this is "nothing to build now", not a failed loop: the plan lane plans the next work
        end = (OK, f"Only halted goals remain ({', '.join(sorted(halted))}). The build lane has nothing to build and "
                   "ends. The plan lane plans the next work.")
    if end:
        if end[0] == OK:
            _keep_ready(ctx, goal, st)  # every task is merged: the last chance of this run to have a plan waiting
        (ctx.say if end[0] == OK else ctx.warn)(end[1])
        return False, end[0], None
    gate = _gate(ctx)
    if not gate:
        return True, None, halted
    own, waiting, unreadable = _gate_all(ctx, own_goal_only=True) if goal == ALL else ([], set(), False)
    if goal != ALL or unreadable or not waiting:  # one goal's loop, records that cannot be read, or a gate with no goal named
        st.idle = True
        for line in gate:
            st.note(ctx, line)
        return False, None, None
    for line in own:
        m = _GAP_WAIT_LINE.search(line)
        if m:  # G-0674b (B23): a wait for a free gap row is said once per task and loop: its counts and holders change, the wait does not
            st.note_once(ctx, ("gap_wait", m.group(1), m.group(2)), line)
        else:
            st.note(ctx, line)
    return True, None, set(halted) | waiting  # `loop all`: a goal that waits for the owner starts nothing; the others go on


def no_start_line(ctx, waits, waiting, held):
    """G-0681a (RB-09): the one line of a pass that started nothing. `Waiting for a merge` is said only when a finished task of `waiting`
    or a goal in `held` really waits for a pull request; otherwise the real causes are named (`none_queued_line`). G-0583 (Q-1281)."""
    if waits and (waiting or held):
        return "Loop: no task can start now. Waiting for a merge."
    return none_queued_line(ctx)


def none_queued_line(ctx):
    """G-0635: NONE_QUEUED, with the real cause when something holds the plan lane or the tasks: plans that wait for the
    panel or the owner, tasks that wait on gap rows or on an answer. Read from the records, not guessed. Reads only."""
    causes = []
    try:
        panel_plans, owner_plans = _split_waiting(ctx)
        if gl._shadow_run(ctx):  # G-0671 (B18): nobody reads a plan in shadow mode, so every waiting plan waits for the panel; one word, one count
            panel_plans, owner_plans = list(panel_plans) + list(owner_plans), []
        if panel_plans:
            causes.append(f"{len(panel_plans)} plan{'s' if len(panel_plans) != 1 else ''} wait{'s' if len(panel_plans) == 1 else ''} for the panel")
        if owner_plans:
            causes.append(f"{len(owner_plans)} plan{'s' if len(owner_plans) != 1 else ''} wait{'s' if len(owner_plans) == 1 else ''} for you")
        gap = ask = queued = 0
        for goal in gs.list_goals(ctx.root):
            g = gs.read_goal(ctx.root, goal)
            if g["stopped"] or not g["approved"]:
                continue
            for task in gs.list_tasks(ctx.root, goal):
                t = gs.read_task(ctx.root, goal, task)
                if not t["dropped"] and t["state"] == "queued":
                    queued += 1  # G-0694e (S3-04): a queued task is an approved task, so the line must not say none is queued
                if t["dropped"] or t["state"] != "needs owner":
                    continue
                if gl.handled_gap(ctx.root, goal, task, t["reason"]) is not None or gl.waiting_gap(ctx.root, goal, task, t["reason"]) is not None:
                    gap += 1
                else:
                    ask += 1
        if gap:
            causes.append(f"{gap} task{'s' if gap != 1 else ''} wait{'s' if gap == 1 else ''} on gap rows")
        if ask:
            causes.append(f"{ask} task{'s' if ask != 1 else ''} need{'s' if ask == 1 else ''} an answer")
    except (UmwayiError, OSError, KeyError, TypeError):
        return NONE_QUEUED
    if queued:
        causes.insert(0, f"{queued} approved task{'s' if queued != 1 else ''} {'are' if queued != 1 else 'is'} queued and wait{'s' if queued == 1 else ''} "
                         f"for {'their' if queued != 1 else 'its'} turn")
        return "Loop: no task can start now. " + "; ".join(causes) + "."
    if not causes:
        return NONE_QUEUED
    return "Loop: no task can start now. No approved task is queued, and " + "; ".join(causes) + "."


def _queued_waits(ctx, held, halted, full):
    """Muse try 5, step 10 (G-0210 T-02, G-0191 T-03, 2026-12-14): one line per queued task the pass did not start,
    naming what it waits for. Said through `st.note`, so a line repeats only when it changed: once per task and state.
    Fixed words and recorded names only. A goal that is not approved or is stopped names nothing: nothing starts there."""
    lines = []
    try:
        goals = gs.list_goals(ctx.root)
    except UmwayiError:
        return []
    for goal in goals:
        try:
            g = gs.read_goal(ctx.root, goal)
            if not g["approved"] or g["stopped"]:
                continue
            kept = [t for t in (gs.read_task(ctx.root, goal, i) for i in gs.list_tasks(ctx.root, goal))
                    if not t["dropped"]]
        except UmwayiError:
            continue
        holder = next((h["id"] for h in kept
                       if _holds_pull_request(ctx, goal, h) or _holds_branch_fixable(ctx, goal, h)), None)
        for t in kept:
            if t["state"] != "queued":
                continue
            tid = t["id"]
            blocked = gr.budget_block(ctx.root, goal, tid)
            where = f"goal {goal} task {tid} is queued ({t['reason']}) and waits"
            if goal in full:
                lines.append(f"{where}: the finished tasks of goal {goal} wait to be published.")
            elif goal in held and holder is not None:
                if holder == tid:
                    lines.append(f"{where}: its fix try on its own branch comes first.")
                else:
                    lines.append(f"{where} behind goal {goal} task {holder}: "
                                 "the fix try of the answered task comes first.")
            elif goal in halted:
                lines.append(f"{where}: {_halt_why(ctx, goal, kept)}")
            elif blocked is not None:
                lines.append(f"{where}: it would pass its {blocked} budget.")
            elif not gs.task_free(ctx.root, goal, tid):
                lines.append(f"{where}: another run holds it; the next pass tries again.")
            else:
                lines.append(f"{where}: {wait_reason(ctx, goal, tid)}.")  # G-0715i (E41-36): a reason word, never "for its turn" alone
    return lines


def wait_reason(ctx, goal, task) -> str:
    """G-0715i (E41-36, Q-1679: "2 approved tasks are queued and wait for their turn" with no reason while a lane was free): one reason word and
    its detail for a queued task that no pass started, in the order the pick checks them (`_start_block`, `gl._next_runnable`, `gr.start_past`).
    `window`, `order`, `earlier_task`, `files`, `no_blocker` (nothing holds it: the next pass of a free lane starts it). Reads only; never raises."""
    try:
        if _running_count(ctx, goal) >= goalwindow.limit(ctx.root, goal):
            return f"reason window: the goal already runs {goalwindow.limit(ctx.root, goal)} task(s), the most its window allows"
        held = goalfiles.order_map(ctx.root).get(goal)
        if held:
            return f"reason order: it waits for goal {held[0]}, which changes {', '.join(held[1][:3])}"
        ok, past = gr.start_past(ctx.root, goal, task)
        if not ok:
            word, other, state, _why = past
            return f"reason earlier_task: task {other} of the goal ({state or word}) must end first ({word})"
        hit = goalfiles.conflict(ctx.root, goal, task, [b for b in (goalfiles.busy_files(ctx.root, None) or ()) if b[1] != goal] or None)
        if not hit:
            hit = goalfiles.earlier_conflict(ctx.root, goal, task)
        if hit:
            return f"reason files: its files ({', '.join(hit[2][:3])}) overlap goal {hit[0]} task {hit[1]}"
    except Exception:  # noqa: BLE001  a line never stops the loop
        return "reason unreadable: the records could not be read for this line"
    return "reason no_blocker: no goal, file, window or budget holds it, so a free lane starts it in the next pass"


def _note_past(ctx, st, goal, task):
    """Muse try 6, step 2 (Q-0553): when the picked task starts past tasks the system stopped, one line says so, with
    each skipped task and the reason it ended. Said through `st.note`, so once. Fixed words and recorded names only."""
    try:
        ok, skipped = gr.start_past(ctx.root, goal, task)
    except UmwayiError:
        return
    if not ok or not skipped:
        return
    past = []
    for blocker in skipped:
        try:
            b = gs.read_task(ctx.root, goal, blocker)
            past.append(f"task {blocker} ({b['state']} {b['reason']})")
        except UmwayiError:
            past.append(f"task {blocker}")
    st.note(ctx, f"Loop: goal {goal} task {task} starts past {', '.join(past)}, which the system stopped or gave up on. "
                 "Their plan files do not overlap.")


def _held_back(ctx, st, every=False):
    """G-0149: the goal of the one open published pull request when it conflicts with main or has a failed CI run on its
    head, else None. One line for each head says why. Not in goal pull request mode, where the loop repairs nothing.

    Scan 1 (Q-0383): it held back every new task of every goal, also after the loop had given up repairing it, so one
    broken pull request stopped the whole root until a person came. As a merge queue that takes a failing entry out and
    lets the rest go on: under `loop all` only the goal of that pull request is held (its tasks are stacked on it);
    the other goals start from main and go on. A loop of one goal is as before."""
    if goalbranch.mode(ctx.root) == goalbranch.GOAL:
        st.fail_open = False
        return None
    try:
        found = goalci.start_block_of(ctx)
    except Exception:
        # `GateUnreadable` or any other error of the gate: its own read cannot decide, so a start below is fail open.
        st.fail_open = True
        return None  # as with an answer of GitHub that cannot be read
    if found is None:
        st.fail_open = False  # readable answers hold nothing back, so a start below is not a fail open one
        return None
    goal, number, head, cause = found
    if every:
        goalci.once(ctx.say, st.said, "start_held", number, head,
                    f"Loop: pull request #{number} {cause}, so no new task of goal {goal} starts until that is repaired. "
                    "The other goals go on.")
    else:
        goalci.once(ctx.say, st.said, "start_held", number, head,
                    f"Loop: pull request #{number} {cause}, so no new task starts until that is repaired.")
    return goal


def _lane_line(ctx, prior, held=()):
    """One line that says what the plan lane did in this pass and why: how many plans wait for the owner, how many
    are ready of at most MAX_READY_PLANS (and of which module, when one is named), and what came of the planning.
    A pass that planned nothing also names what held it, when that has a name (`held`, G-0303): the gate, no row, a
    waiting plan or queued tasks. Which row a made plan came from is said where it was made (`_plan_once`). Reads
    only."""
    owner = _owner_waiting_count(ctx)
    ready, most = _ready_total(ctx), _max_ready_plans()
    module = gl._main_module(ctx.root)
    where = f" of module {module}" if module else ""
    did = {"made": "a plan was made", "nothing": "nothing was planned",
           "failed": "the planning run failed", "skipped": "planning waits",
           "stopped": "planning stopped after repeated failures"}.get(prior, "nothing was planned")
    if prior == "nothing" and held:
        did += f", held by {held[0]}"
    if prior == "failed":  # G-0619 6b: a refused plan is not a failed run; name the refusal cause that the line above said
        try:
            newest = gs.list_goals(ctx.root)[-1]
            cause = refusalnote.cause_of(ctx.root, newest) if gs.read_goal(ctx.root, newest)["refused"] else ""
        except (UmwayiError, OSError, KeyError, IndexError, TypeError, ValueError):
            cause = ""
        if cause:
            did = f"the plan of goal {newest} was refused ({cause})"
    plans = "plan waits" if owner == 1 else "plans wait"
    who = "the panel to try again (shadow mode, no owner)" if gl._shadow_run(ctx) else "the owner"  # G-0660: nobody reads the plans in shadow mode
    stuck = _file_stuck(ctx)
    if stuck:  # G-0677t: what was done about ready goals that cannot build: they are parked, so the count holds and planning goes on
        did += "; " + _stuck_line(stuck)
    over = ""
    if ready > most:  # G-0681b (N7-B5, e2e33 `4 of at most 3 ready`): the cap limits NEW plans, never the goals that already have a runnable task
        over = f" (+{ready - most} already runnable, over the cap, no new plan is made)"  # so the number before `of at most` never passes the cap
        ready = most
    return (f"Loop: plan lane: {owner} {plans} for {who}, {ready} of at most {most} ready{over}{where}; {did}.")


def _ended_by(ctx, what):
    """G-0303: a plan lane loop that the guard or a drain ends says so in its plan lane line. Another lane says nothing.
    The counts of the line are read from records; when they cannot be read the line goes without them, so the line never
    changes how the loop ends."""
    if lane() != PLAN_LANE:
        return
    try:
        line = _lane_line(ctx, "nothing", [what])
    except (UmwayiError, OSError, KeyError, TypeError, ValueError):
        line = f"Loop: plan lane: nothing was planned, held by {what}."
    ctx.say(line)


def _say_halt(ctx, halt):
    """Say the line that ends the loop, after the plan lane line when a drain is what ends it."""
    if halt == (OK, DRAIN_LINE):
        _ended_by(ctx, "the drain")
    text = halt[1]
    if halt == (OK, DRAIN_LINE):  # G-0619: each loop of a slice (build-1.., plan-1) gets SIGUSR1 and says it: the line names its loop, so the four are told apart
        text = DRAIN_LINE.replace("(SIGUSR1).", f"(SIGUSR1{_loop_name().replace(' (', ', ').rstrip(')')}).", 1)
    (ctx.say if halt[0] == OK else ctx.warn)(text)
    return halt[0]


def _plan_pass(ctx, goal, st):
    """One pass of the plan lane: it keeps a plan ready and does nothing else. It starts no task, publishes nothing,
    repairs nothing and records no merge: those are the build lane's. It asks for a plan in every pass in which the
    queue is low and no plan waits for the panel (`_wants_plan`, also while a task is being built), then waits. A
    plan that waits for the owner neither counts nor stops the planning."""
    st.note(ctx, "Loop: this is the plan lane. It keeps a plan ready and builds nothing.")
    if finish.asked():  # G-0723a: finish mode: the plan lane takes in nothing new
        st.note_once(ctx, ("finish", "planlane"), finish.LINE_LOOP.format(what="the plan lane plans nothing"))
        st.idle = True
        return None
    # each pass may plan: `_wants_plan` says no while a plan waits or enough tasks are queued. G-0716n (Q-1687): once the guide refused a plan
    # (`plan_fail_hist` is not empty; a pass with no row is no refusal) AND a plan already waits (the lane has what it keeps ready), the next
    # passes back off as `_keep_ready` does for a loop run (10 passes, doubling, at most PLAN_AGAIN_MAX), so a guide that refuses is not asked in
    # every round. With no plan waiting the lane asks every pass: the give up of Q-0656 (3 equal failures) ends that.
    st.planned = bool(st.plan_fail_hist) and bool(_waiting_plan_goals(ctx))
    try:
        _tree_steps(ctx, st)  # Auto-6: after merges, sync the tree once and draw the missing rows
        _requeue_stale(ctx, st)  # Auto-7: a stale wait whose root is current goes back to queued
        # Muse try 6, step 3 (Q-0554): then more, until enough plans or runnable goals exist.
        prior = _keep_ready(ctx, goal, st)
        _fill_ready(ctx, goal, st, prior)
        if prior != "capped":  # the cap says its own line; every other pass says what the lane did and why
            lane_text = _lane_line(ctx, prior, st.plan_held)
            shown = saidmemo.once(ctx.root, "planlane", lane_text, ctx.now)  # G-0686e (R1-18): the same lane line is said when it changes, not each pass
            if shown is None:
                st.now.append(lane_text)
            else:
                st.note(ctx, shown)
    except gs.GoalLockBusy:
        st.note(ctx, "Another umwayi goal command holds the goal lock. The loop tries again.")
    st.idle = True
    return None


NONE_QUEUED = "Loop: no task can start now. No approved task is queued, so the plan lane makes the next plan."


def _pass(ctx, goal, st):
    try:
        return _pass_steps(ctx, goal, st)
    finally:
        goalpr.memo_end()


def _pass_steps(ctx, goal, st):
    """One pass. None to go on (st.idle says whether to wait first), or the exit code that ends the loop."""
    st.begin()
    for line in gs.take_stale_releases():  # G-0686c (R1-21): a task lock of a holder that is gone is released, with one line each
        st.note(ctx, line)
    for line in logbook.take_hold_lines():  # E38-36: a logbook lock held over 5 s by this process: PID, command, step and seconds in the run log
        st.note(ctx, line)
    halt = _halt(ctx, goal)
    if halt == (OK, DRAIN_LINE) and _drain_hold(ctx, goal, st):  # Q-1442 (G-0705f): a ready fix try starts after the signal while time is left
        return None
    if halt == (OK, DRAIN_LINE) and _drain_short(ctx, goal, st):  # Q-1930: a short docs or tests task still fits the time the drain left
        halt = None
    if halt:
        return _say_halt(ctx, halt)
    try:
        gl._guard(ctx)
    except (gl.AskFirst, guidance.AskFirst):
        _ended_by(ctx, "the guard")
        raise
    _limits_line(ctx, st)  # G-0698b (guide G-0399 asks 1, 4): the stops that remain and the start floor, once per loop run
    if lane() == PLAN_LANE:
        return _plan_pass(ctx, goal, st)
    if st.fast_fix and _fast_fix(ctx, goal, st):  # Q-1942: the next fix try before the steps that took 20 s and more
        return None
    try:
        _observe(ctx)
    except gs.GoalLockBusy:
        st.idle = st.soon = True
        st.note(ctx, "Another umwayi goal command holds the goal lock. The loop tries again.")
        return None
    _slice_summary(ctx, st)  # G-0674b (F13): the modules flow in one line, once per loop run
    _audit(ctx, st)  # G-0687h: the standing audit of the open work, once per loop run
    _window_events(ctx, st)  # G-0564: failures and merges move the window of a goal
    _requeue_stale(ctx, st)  # Auto-7: a stale wait whose root is current goes back to queued
    _clear_leftover(ctx, st)  # G-0518: a leftover that holds no work is cleared by the loop itself
    _requeue_capped(ctx, st)  # G-0687d: a shadow task held by the worktree cap is queued again once a tree is free
    every = goal == ALL
    _adopt(ctx, st)
    _publish(ctx, st, every)
    _combine(ctx, st)  # step 18: a ready combined goal goes out as its one pull request
    goalpr.memo_start()  # Q-0376: the steps from here to the start of a task only read the open pull requests
    if _conflict(ctx, st):  # a helper ran: the kill switch or a stop may have come meanwhile
        halt = _halt(ctx, goal)
        if halt:
            (ctx.say if halt[0] == OK else ctx.warn)(halt[1])
            return halt[0]
    _ready(ctx, st)
    retried = _retry_failed(ctx, goal, st)
    _publish_measure(ctx, st)  # G-0721b: what this pass set aside is known to the driver's end hold
    if retried:  # G-0256: a failed task with tries left is worked again before anything ends the loop
        return None  # the next pass looks again at once: another try, a publish, or the end check
    go_on, code, halted = _may_start(ctx, goal, st)
    if not go_on:
        if any(st.passes < at for at, _n in st.busy.values()):
            st.idle = True  # scan 7: a fix retry waits for a busy lock to clear, so the loop does not end on its task
            return None
        return code
    worked = (False if goalbranch.mode(ctx.root) == goalbranch.GOAL  # the line of `_goal_mode_waits` was said in this pass
              else goalci.step(ctx, ctx.say, st.held, repair_s=REPAIR_S, said=st.said))  # `once` stops repeats, not `st.note`
    if worked:  # a fix try or its publish ran: look again at what may stop a start, then go on
        halt = _halt(ctx, goal)
        if halt:
            (ctx.say if halt[0] == OK else ctx.warn)(halt[1])
            return halt[0]
        go_on, code, halted = _may_start(ctx, goal, st)
        if not go_on:
            return code
    broken = _held_back(ctx, st, every)  # G-0149: asked after the repair tries of this pass, so the repair comes first
    if broken and not every:
        st.idle = not worked
        _keep_ready(ctx, goal, st)
        return None
    waiting = _unpublished(ctx)  # not gl._ready_count: that is the stricter gate of `goal run`
    if waiting is None:
        st.idle = not worked
        st.note(ctx, "Loop: the logbook view cannot be read (LOGBOOK.md or LOGBOOK.record: check it with umwayi logbook verify), so no task starts.")
        _keep_ready(ctx, goal, st)
        return None
    waiting = _task_pending(ctx, waiting)  # G-0564: a goal that combines never publishes a task alone, so its tasks do not count
    full = {g for g in {g for g, _t in waiting} if sum(1 for w, _t in waiting if w == g) > MAX_WAITING}
    names = ", ".join(f"goal {g} task {t}" for g, t in waiting)
    pick = None
    held = _holder_goals(ctx)  # their next step is the fix try of the task that holds the pull request, not a build
    if len(waiting) <= MAX_WAITING_ALL and (every or goal not in full | held):  # a loop of one goal stays with its goal
        pick = _guarded_pick(ctx, st, None if every else goal, tuple(halted) + tuple(sorted(full | held | ({broken} if broken else set()))))
    if pick is None and _DRAIN.is_set():  # Q-1930: after the drain with no task to start the loop ends, it does not wait for one
        ctx.say(NO_NEW_LINE)
        return OK
    if pick is None and (full or len(waiting) > MAX_WAITING_ALL):
        st.idle = not worked
        st.note(ctx, f"Loop: {len(waiting)} finished tasks wait to be published ({names}). No new task starts while two "
                     "or more wait.")
        _keep_ready(ctx, goal, st)
        return None
    if pick is None:
        st.idle = not worked
        waits = _queued_waits(ctx, held, halted, full)
        # G-0681a (e2e33: "Waiting for a merge" with no pull request open): the merge is named only when a finished task or a holder waits for one
        st.note(ctx, no_start_line(ctx, waits, waiting, held))  # G-0583 (Q-1281): with no queued task the wait is for a plan, not a merge
        for line in waits:
            st.note(ctx, line)
        for g, v in sorted(_file_stuck(ctx).items())[:6]:  # G-0677t (RC35, RC21): why nothing can start, once per goal and holder
            st.note_once(ctx, ("idle_why", g, v[1]), f"Loop: goal {g} task {v[0]} cannot start: its files overlap goal {v[1]} task {v[2]} ({', '.join(v[3][:3])}).")
        # Muse try 6, step 3 (Q-0554): the pass starts nothing, so the plan lane starts more goals until enough
        # plans or runnable goals exist.
        _fill_ready(ctx, goal, st, _keep_ready(ctx, goal, st))
        return None
    if full:
        st.note(ctx, f"Loop: {len(waiting)} finished tasks wait to be published ({names}). No new task of "
                     f"{'that goal' if len(full) == 1 else 'those goals'} starts; another goal goes on.")
    pick_files = gr.plan_files(ctx.root, pick[0], pick[1])
    if _DRAIN.is_set():  # G-0491: the drain came during this pass (publish, repair): a task that never builds is not prepared
        got = short_after_drain(pick_files)  # Q-1930: except a short docs or tests task that fits the loop's own time
        if not got[0]:
            ctx.say(NO_NEW_LINE)
            return OK
        ctx.say(LINE_SHORT_AFTER_DRAIN.format(g=pick[0], t=pick[1], floor=got[1], left=got[2], margin=got[3]))
    floor = build_start_floor(pick_files)  # Q-1324: a docs or tests task fits a shorter floor
    if not build_may_start(lambda line: st.note_once(ctx, ("no_build", "build"), line), floor=floor, files=pick_files):  # G-0501: the cheap steps above ran; a build would only be cut
        st.idle = True
        _keep_ready(ctx, goal, st)
        return None
    picked_goal, task = pick
    _note_past(ctx, st, picked_goal, task)
    goalpr.memo_end()  # a task may run from here on, and it takes long
    taken = goalsync.take_main(ctx.root)
    if taken.busy and not taken.moved:
        if goalsync.refresh_origin(ctx.root, task=f"{picked_goal}-{task}"):  # G-0688b: once per task and head in a slice; G-0687b (R2-26): a run holds the lock, so main stays; the remote main is current
            st.note_once(ctx, ("fetch_origin", picked_goal, task), f"Loop: before goal {picked_goal} task {task}, {goalsync.FETCH_LINE}"
                          + (f" Cause: {taken.line.partition(': ')[2].rstrip('.')}." if ": " in taken.line else ""))  # G-0702c (E36-38): the line named no cause
        else:  # G-0694e (S1-12): a failed fetch is said; the start then judges main by the last fetch, and the line must not hide that
            st.note_once(ctx, ("fetch_failed", picked_goal, task), f"Loop: before goal {picked_goal} task {task}, the remote main could not be fetched, "
                                                                  "so the start judges how far main is behind by the last fetch.")
    st.note(ctx, f"Loop: before goal {picked_goal} task {task}, {taken.line}"
                 + (" The task builds on main as it is (the next start after the run ends brings main up first)."  # G-0686c (R2-26): say which base the task has
                    if taken.busy and not taken.moved and not _main_is_behind(ctx) else ""))
    if taken.busy and _main_is_behind(ctx):
        # Scan 3 and 5 (Q-0369, Q-0371): main could not be updated because a goal run or a planning run holds the lock
        # (only that: a root with a changed file does not clear by itself, and is said as before), and it is behind origin. A start now is refused as stale, and that was `needs owner`: a wait for the owner for
        # something that clears by itself. The task stays queued and the next pass looks again.
        st.idle = True
        gr.want_run(ctx.root)  # no new task run starts beside the running ones, so the update gets its turn
        if goalsync.PLANNING_BUSY in taken.line:  # Q-1991 (e2e65): a planning run keeps the update out, so no new planning start begins beside it
            gr.want_plan(ctx.root)
        st.note(ctx, f"Loop: main is behind origin/main and could not be updated now, so goal {picked_goal} task {task} "
                     "does not start in this pass. It stays queued.")
        return None
    if taken.moved:
        st.moved = True
        gl._guard(ctx)  # the update may have changed a file the guard pins
    # G-0635: "starts next" is said with the first line of the run, or after a run that began; a run that began nothing
    # says only "did not start" (no false start line, no report of the earlier runs)
    start_line, real_out = [f"Loop: goal {picked_goal} task {task} starts next." + _loop_name()], ctx.out

    def _out_after_start_line(text):
        if start_line:
            real_out(start_line.pop())
            lane_started = _lane_text(picked_goal, task)  # G-0706e (E36-17): the lane line follows the start line
            if lane_started:
                real_out(lane_started)
        real_out(text)
    began = _mono()
    spend_mark = loopspend.mark()  # G-0698b (Q-1408): the runs counted from here on are this task run's
    ids_before = goalbudget_ids(ctx.root)  # G-0681f: the runs the ledger already held, so the end line can name the new ones
    try:
        with _start_gate(ctx, st, picked_goal, task) as got:  # G-0724d (Q-1828): one start gate for each task
            if not got:
                return None
            o = gl._run_one(dataclasses.replace(ctx, out=_out_after_start_line), picked_goal, task if task != gr.next_queued(ctx.root, picked_goal) else None)  # G-0563: the task the pick named, when it is not the one the supervisor takes first
    except gl.AskFirst:
        st.idle = st.soon = True
        st.note(ctx, "Another umwayi goal command holds the goal lock. The loop tries again.")
        return None
    st.started += 1 if o.word != "waiting" else 0
    if o.word != "waiting":
        goalnever.started(st, picked_goal, task)  # N-16: a run began, so the count of passes in a row ends
    if start_line and o.word != "waiting":
        ctx.say(start_line.pop())
        lane_started = _lane_text(picked_goal, task)
        if lane_started:
            ctx.say(lane_started)
    parallel = st.parallel.pop((picked_goal, task), None)  # G-0686c (R2-25): said only when the start began, not when it ended as leftover
    if parallel and o.word != "waiting" and not (o.state == "needs owner" and o.reason in NOT_BEGUN_REASONS):
        ctx.say(parallel)
    if o.word != "waiting":  # G-0655: the run's own lines reach the log together, so the end line says how long the run took
        state_word = "waits for the panel" if o.state == "needs owner" and gl._shadow_run(ctx) else (o.state or "no state")  # G-0686e (R3-18): no owner in shadow mode
        _RUNS.append(int(max(0, _mono() - began)))  # G-0694a: the measure the start floor follows
        _BUSY[0] += _RUNS[-1]
        goalfix.note_history(ctx.root, "build", _RUNS[-1])  # Q-1887
        _publish_measure(ctx, st)  # G-0721b: the driver's end ask reads these runs
        ctx.say(f"Loop: goal {picked_goal} task {task} run ended after {int(max(0, _mono() - began))} s: {state_word}"
                + (f" ({o.reason})" if o.reason else "") + "." + loopspend.runs_text(loopspend.runs_since(spend_mark)) + _loop_name())  # G-0698b (Q-1408)
        for note in settle_notes(ctx.root, ids_before, own=frozenset(run for _role, run, _uu in loopspend.runs_since(spend_mark))):  # G-0681f (e2e33: 0 settle notes in the log): the goal build's own result lines never reach this log
            ctx.say(note + _loop_name())
        lane_ended = _lane_text(picked_goal, task, _RUNS[-1])  # G-0706e (E36-17, Q-1480)
        if lane_ended:
            ctx.say(lane_ended)
        _flush()
    if o.word == "waiting":  # G-0615: the line above said a start; the supervisor read the state again and started nothing
        why = blocked_by(ctx, picked_goal, task, taken)  # G-0621: one line, each blocking filter, as the Kubernetes scheduler event
        ctx.say(f"Loop: goal {picked_goal} task {task} did not start" + ("" if start_line else " after all (the start line above began no run)") + ": "  # G-0696a (S3-17)
                + (f"blocked by: {why}" if why else f"no run began ({o.state or 'no state'}"
                   + (f", {o.reason}" if o.reason else "") + ")")
                + ".")
        goalnever.waited(ctx, st, picked_goal, task, why, goalfix_max())  # N-16: the same task named and not begun on that many passes in a row goes to the owner with its cause
    if st.fail_open:
        trouble.report(ctx.root, "repair_first_fail_open", ctx.when, queue=False)
    end = _after(ctx, o, picked_goal if every else None, (picked_goal, task))
    if odd_exit(o, (picked_goal, task)):  # G-0715i (E41-30): mark the task, queue its gap row, keep the lane alive
        task_fault(ctx, st, o, (picked_goal, task))
    if budget_stop(ctx, o, (picked_goal, task)):  # G-0666a: the pick passes this task over from now on; the loop goes to the next one
        st.started -= 1 if o.word != "waiting" else 0  # it began no work: the slice end line must not read as a slice that built something
        st.stops.append((picked_goal, task))
        ctx.say(f"Loop: goal {picked_goal} task {task} stopped on its own task budget. The loop goes on with the next task."
                + _loop_name())
    if end:
        ctx.warn(end[1])
        return end[0]
    st.idle = o.word in IDLE_WORDS  # a run that started nothing waits; a task that reached review goes on at once
    _keep_ready(ctx, goal, st)  # after the run, so a task that just failed or needs you starts no planning
    return None


def _open_mode(ctx) -> bool:
    """Muse try 6, step 19 (Q-0616): True when the owner's units.yaml turns the budget mode open. An unreadable or
    invalid file is not open: the wait text reads as today (capped). Reads only."""
    try:
        return not budget.limited(units.load(ctx.root, ctx.when))
    except (UmwayiError, OSError, ValueError):
        return False


def _plan_why(ctx, goal) -> str:
    """G-0653: the reason word of a plan on the owner list (`plan_owner_reason`). Never raises."""
    try:
        return plan_owner_reason(logbook.read_checked(ctx.root), goal)
    except (UmwayiError, OSError, ValueError):
        return "no_panel_line"


def waiting_for_owner(ctx):
    """G-0256 (queue row Q-0201): everything that waits for the owner, in one list, each with its command. Ids and fixed
    words only. A record that cannot be read is one line that says so."""
    lines = []
    try:
        if kill.stopped(kill.state(ctx.root)):
            lines.append("the kill switch is on: umwayi kill off")
        panel_day = _panel_day(ctx)
        panel_goals = set(_split_waiting(ctx)[0]) if _panel_on(ctx) else set()  # G-0619: one read of the logbook for the whole list
        for goal in gs.list_goals(ctx.root):
            g = gs.read_goal(ctx.root, goal)
            if g["stopped"]:
                continue
            if g["plan"] is not None and not g["approved"] and not g["refused"]:
                if gl._shadow_run(ctx):
                    continue  # G-0680e (N-1): in shadow mode no user reads the list; a plan the panel cannot vote on is a wait, `handled_lines` says it
                if goal in panel_goals or gs.read_goal(ctx.root, goal)["approved"]:  # G-0619: read again: approved since the first read is not listed
                    continue  # G-0619: the panel can still decide this plan, so `handled_lines` says it; this line is for a plan only a person can approve
                lines.append(f"the plan of goal {goal}: umwayi goal show {goal}, then {gl.APPROVE_COMMAND % goal} (reason: {_plan_why(ctx, goal)})")  # G-0655: the full command; G-0653: with its reason word
            if not g["approved"]:
                continue
            for task in gs.list_tasks(ctx.root, goal):
                t = gs.read_task(ctx.root, goal, task)
                if t["dropped"]:
                    continue
                if t["state"] == "needs owner":
                    if gl.handled_gap(ctx.root, goal, task, t["reason"]) is not None or gl.waiting_gap(ctx.root, goal, task, t["reason"]) is not None:
                        continue  # G-0527: the gap row is with goal creation, `handled_lines` says it (G-0556: or the panel holds the wait)
                    if (goal, task) in panel_day or _shadow_panel(ctx, goal, task, t["reason"]):
                        continue  # G-0671 (B16): the panel's day, `handled_lines` says it; G-0681b: in shadow mode so is every routed cause
                    lines.append(f"goal {goal} task {task} needs you ({t['reason']}): umwayi goal answer {goal} {task} yes|no")
                elif t["state"] == "in review":
                    number, readable = goalpr.own_number_read(ctx.root, goal, task)  # G-0635: an unreadable logbook is not "not published"
                    if readable and gl._shadow_run(ctx):
                        continue  # G-0694e (S3-14, e2e35 line 1607): in shadow mode the loop publishes the task and the panel merges its pull request after the checks; nobody is asked, so it is not an owner item
                    lines.append(f"goal {goal} task {task} is in review: merge pull request #{number}" if number
                                 else f"goal {goal} task {task} is in review and not published yet" if readable
                                 else f"goal {goal} task {task} is in review: its pull request number cannot be read from the logbook now: umwayi goal status {goal}")
                elif t["state"] in ("failed", "stopped"):
                    if gl.failed_wait(ctx.root, goal, task, t["state"], t["reason"]) is not None or gl.shadow_failed(ctx.root, goal, task, t["state"], t["reason"]) is not None:
                        continue  # G-0677r (RC9): in shadow mode a failed task is the panel's, `handled_lines` says it  # G-0674b (B20): a halted goal whose gap row waits for a free slot is the panel's, `handled_lines` says it
                    word = f"{t['reason']}, {gp.ALREADY_DONE_SENTENCE}" if gl._causes(ctx).get((goal, task)) == "already_done" else t["reason"]  # G-0648
                    lines.append(f"goal {goal} task {task} is {t['state']} ({word}): umwayi goal report {goal}")
            over = _over_budget(ctx, goal)
            if over is not None:
                lines.append(f"goal {goal} task {over[0]} cannot start, it would pass its {over[1]} budget, and nothing more "
                             f"of goal {goal} starts: umwayi goal status {goal}")
        if _open_mode(ctx) and not gl._shadow_run(ctx):  # Muse try 6, step 19: open mode restarts nothing by itself; this line says what does. G-0660: in shadow mode no user reads it
            lines.append("the budget mode is open (limits.mode is open in units.yaml): a task that waits only because "
                         "a counted budget was spent is not restarted by this step; set it going again with umwayi goal "
                         "answer GOAL TASK yes (needs owner), umwayi goal fix GOAL TASK --run (failed), or a new "
                         "umwayi goal start (a stopped goal is not reopened); no counted budget refuses the new run")
    except (UmwayiError, OSError, KeyError, TypeError):
        lines.append("a goal record cannot be read: umwayi goal status")
    lines.extend(needsyou.login_lines(ctx.root))  # N52 (e2e58): a Claude login that fails the gate is one owner row, said once by the list memory
    return lines


def _panel_on(ctx):
    """True when the panel acts at all: the panel is on (`needsyou.enabled`) and the kill switch is not."""
    try:
        return needsyou.enabled() and not kill.stopped(kill.state(ctx.root))
    except (UmwayiError, OSError):
        return needsyou.enabled()


def _panel_decides(ctx, goal=None):
    """G-0619 (owner list item: a plan is the owner's only when the panel cannot decide it): True when the panel is on and has not
    sent the plan of `goal` to the owner, has not approved it and has not refused it. A plan the panel sent to the owner (a vote that
    says owner, or a retried approval that waits) or a plan with the panel off is the owner's and gets the manual command. With no
    `goal` (a plan just made, which no vote has read) it is the panel's whenever the panel is on."""
    if not _panel_on(ctx):
        return False
    if goal is None:
        return True
    return goal in _split_waiting(ctx)[0]


def _panel_first(ctx):
    return _panel_on(ctx)


def handled_lines(ctx):
    """G-0527 (Q-1239, owner: automation first): the tasks that need the owner by state but whose gap row is open, so the panel and goal
    creation act and the owner does not. Fixed words and ids only. Reads only."""
    lines = []
    panel_day = _panel_day(ctx)
    try:
        if _panel_on(ctx):  # G-0612: a plan the panel has not sent to the owner is the panel's to decide
            lines.extend(f"the plan of goal {goal} waits for the panel, which decides first" for goal in _split_waiting(ctx)[0])
        if gl._shadow_run(ctx):  # G-0680e (N-1): the same rule as a failed task (G-0677r, RC9): no owner item in shadow mode
            for goal in gs.list_goals(ctx.root):
                g = gs.read_goal(ctx.root, goal)
                if not g["stopped"] and g["plan"] is not None and not g["approved"] and not g["refused"] and goal not in _split_waiting(ctx)[0]:
                    lines.append(f"the plan of goal {goal} waits for the panel, which cannot vote on it yet (shadow mode, no user)")
        for goal in gs.list_goals(ctx.root):
            g = gs.read_goal(ctx.root, goal)
            if g["stopped"] or not g["approved"]:
                continue
            for task in gs.list_tasks(ctx.root, goal):
                t = gs.read_task(ctx.root, goal, task)
                if not t["dropped"] and (wait := gl.failed_wait(ctx.root, goal, task, t["state"], t["reason"]) or gl.shadow_failed(ctx.root, goal, task, t["state"], t["reason"])) is not None:
                    lines.append(f"goal {goal} task {task} ({t['state']} {t['reason']}): {wait}")  # G-0674b (B20): a halted goal waits for a free gap row
                    continue
                if t["dropped"] or t["state"] != "needs owner":
                    continue
                got = gl.handled_gap(ctx.root, goal, task, t["reason"])
                if got is not None:
                    lines.append(f"goal {goal} task {task} ({t['reason']}): " + gl.HANDLED % got)
                elif (wait := gl.waiting_gap(ctx.root, goal, task, t["reason"])) is not None:  # G-0556
                    if gl.gap_blocked(ctx.root, goal, task, t["reason"]):  # G-0635: blocked is not handled; `_say_waiting` says it apart
                        continue
                    lines.append(f"goal {goal} task {task} ({t['reason']}): {wait}")
                elif (goal, task) in panel_day:  # G-0671 (B16)
                    lines.append(f"goal {goal} task {task} ({t['reason']}): {PANEL_DAY_WORDS}")
                elif _shadow_panel(ctx, goal, task, t["reason"]):  # G-0681b: one fixed phrase, never "Waiting for you"
                    tag = "config_no_row" if t["reason"] == "config" else t["reason"]  # G-0686b (R1-26): config is no panel cause unless a gap row exists; this branch has none
                    lines.append(f"goal {goal} task {task} ({tag}): {SHADOW_GAP_WORDS}")
    except (UmwayiError, OSError, KeyError, TypeError):
        pass
    return lines


def blocked_lines(ctx):
    """G-0635: the tasks that wait for a gap row and that the panel's rule calls blocked (`goal.gap_blocked`). Reads only."""
    lines = []
    from umwayi import gapfeed  # late, as the other calls here
    try:
        for goal in gs.list_goals(ctx.root):
            g = gs.read_goal(ctx.root, goal)
            if g["stopped"] or not g["approved"]:
                continue
            for task in gs.list_tasks(ctx.root, goal):
                t = gs.read_task(ctx.root, goal, task)
                if t["dropped"] or t["state"] != "needs owner":
                    continue
                if gl.handled_gap(ctx.root, goal, task, t["reason"]) is None and gl.gap_blocked(ctx.root, goal, task, t["reason"]) \
                        and not gapfeed.said_blocked(ctx.root, goal, task):  # G-0706d (E37-20): a task the panel said blocked is not said again in this list
                    lines.append(f"goal {goal} task {task} ({t['reason']}): {gl.waiting_gap(ctx.root, goal, task, t['reason'])}")
    except (UmwayiError, OSError, KeyError, TypeError):
        pass
    return lines


_BUDGET_NOTE = "the budget mode is open"
_LAST_SAID = {}  # G-0612: (root, block) -> (digest, time, said unchanged): survives a new loop state in the same process


def _memo_get(ctx, key):
    """G-0655: what was said for `key` in this run: the file the loops of the run share (`saidmemo`), else this process's own
    dict. (digest, time, said unchanged) or None."""
    got = saidmemo.get(ctx.root, key)
    if isinstance(got, list) and len(got) == 3:
        return tuple(got)
    return _LAST_SAID.get((str(ctx.root), key))


def _memo_put(ctx, key, value):
    _LAST_SAID[(str(ctx.root), key)] = value
    saidmemo.put(ctx.root, key, list(value), ctx.now)


def _memo_drop(ctx, key):
    _LAST_SAID.pop((str(ctx.root), key), None)
    saidmemo.drop(ctx.root, key, ctx.now)


_GAP_WAIT_LINE = re.compile(r"goal (\S+) task (\S+) waits for a free gap row")
_GAP_COUNTS = re.compile(r"\(\d+ of \d+ open, held by [^)]*\)")  # G-0674b (B23): the text of `goal.HANDLED_WAIT[gapfeed.FULL]` between its brackets


_ITEM_ID = re.compile(r"goal (\S+) task (\S+) (?:needs you )?\(?(\w+)?")


def _short_items(items, limit=12):
    """G-0681b: one line for a block in shadow mode: `G-M0117 T-01 (leftover), ...`, at most `limit` items, then `and N more`."""
    out = []
    for line in items[:limit]:
        m = _ITEM_ID.match(line)
        # G-0687c (R3-01, e2e34 line 689: `G-M0090 T-01 (is)`): a line `goal G task T is in review ...` or `is failed (reason) ...` named the word `is`
        state = re.match(r"goal \S+ task \S+ is (in review|failed|stopped)(?: \((\w+)\))?", line)
        word = (state.group(1) + (f" {state.group(2)}" if state.group(2) else "")) if state else (m.group(3) if m else None)
        out.append(f"{m.group(1)} {m.group(2)}" + (f" ({word})" if word else "") if m else line[:60])
    return ", ".join(out) + (f", and {len(items) - limit} more" if len(items) > limit else "")


# G-0686b (e2e34 R1-26, R2-33: `G-M0120 T-01 (config)` was listed as handled with no word of what the panel does, and the list ended `and 3 more`):
# the cause of each handled wait in plain words, and the list grouped by cause, so every item is named once.
CAUSE_WORDS = {
    "fix_cap": "fix cap reached: back to goal creation as a gap row, or one more start on a fresh builder",
    "ask": "an ask the panel answers from the rules and the repo",
    "unclear": "an unclear check: another tester tries",
    "leftover": "a worktree left over: the loop gives it back, or a gap row is filed",
    "config": "a helper or route fault: its gap row is with goal creation",
    "config_no_row": "a helper or route fault with no gap row yet: the panel files one on its next pass (config is no panel cause without a row)",
    "other": "a plan that waits for the panel",
    "stale": "the root was behind the remote main: the loop queues it again when the root is current",
    "failed": "a failed task: waits for a free gap row",
}


def _grouped_items(items, per_group=8):
    """G-0686b: the one line of the handled block in shadow mode: `cause in words (count): ids; ...`. No id is dropped but past `per_group`
    in one group, which says `and N more` for that group only. Pure."""
    groups: dict = {}
    for line in items:
        m = _ITEM_ID.match(line)
        word = (m.group(3) if m and m.group(3) else "") or "other"
        groups.setdefault(word, []).append(f"{m.group(1)} {m.group(2)}" if m else line[:60])
    out = []
    for word, ids in sorted(groups.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        said = ", ".join(ids[:per_group]) + (f" and {len(ids) - per_group} more" if len(ids) > per_group else "")
        out.append(f"{CAUSE_WORDS.get(word, word)} ({len(ids)}): {said}")
    return "; ".join(out)


def _say_block(ctx, st, key, head, items, extra=(), short=False):
    """G-0612 (emulates CI log folding and change-only output): say a numbered block when its items changed or an
    hour passed; the first pass after that says one short line that it is unchanged; later passes say nothing.
    G-0655: the digest covers exactly the printed items (sha256, the same in every process) and the memory is shared by
    the loops of the run, which are separate processes, not kept per loop."""
    digest = saidmemo.digest(sorted(_GAP_COUNTS.sub("(gap rows)", line) for line in items))  # G-0671 (B21): the order of the lines is not a change; G-0674b (B23): nor are the counts and holders of a full gap row
    got = {}

    def decide(memo):
        if not (isinstance(memo, (list, tuple)) and len(memo) == 3):
            memo = _LAST_SAID.get((str(ctx.root), key))  # as `_memo_get`: this process's own memory when the file has none
        memo = tuple(memo) if isinstance(memo, (list, tuple)) and len(memo) == 3 else None
        if memo is None or memo[0] != digest or ctx.now - memo[1] >= OWNER_LIST_AGAIN_S:
            got["what"], got["value"] = "full", (digest, ctx.now, False)
        elif not memo[2]:
            got["what"], got["value"] = "unchanged", (digest, memo[1], True)
        else:
            got["what"], got["value"] = "", None
        return got["value"]

    used, _old = saidmemo.exchange(ctx.root, key, decide, ctx.now)  # G-0671 (B21): decide and write under one lock
    if not used:
        decide(None)
    if got["what"] == "full" and short:  # G-0681b: shadow mode prints one short line, not the list of 7, 9 or 15 items again
        ctx.say(f"{head} ({len(items)}): " + (_grouped_items(items) if key == "handled" else _short_items(items)) + "."
                + (" The panel decides these next; no user answers in shadow mode." if key == "owner" else ""), *extra)  # G-0686b: the handled block names each cause; G-0714d (E40-07): and who decides the owner list
    elif got["what"] == "full":
        ctx.say(f"{head} ({len(items)}):", *[f"  {n}. {line}" for n, line in enumerate(items, 1)], *extra)
    elif got["what"] == "unchanged":
        ctx.say(f"{head}: unchanged ({len(items)} items)")
    if got["value"] is not None:
        _LAST_SAID[(str(ctx.root), key)] = got["value"]


def without_handled(lines, handled):
    """G-0668 (B17, B22): the owner list and the handed list were read apart, so one task could stand on both (a gap row made between
    the two reads). A task is on one list: an owner line `goal G task T ...` is dropped when a handed or blocked line names the same
    goal and task. Other lines stay. Pure."""
    seen = set()
    for line in handled:
        m = re.match(r"goal (\S+) task (\S+) ", line)
        if m:
            seen.add(m.groups())
    out = []
    for line in lines:
        m = re.match(r"goal (\S+) task (\S+) ", line)
        if not (m and m.groups() in seen):
            out.append(line)
    return tuple(out)


def _say_waiting(ctx, st):
    """Before a wait: the list of what waits for the owner, said again only when it changed since the last time. The
    budget mode note is not an item: it follows the list unnumbered and is not counted (G-0612)."""
    every = tuple(waiting_for_owner(ctx))
    notes = tuple(line for line in every if line.startswith(_BUDGET_NOTE))
    done = tuple(handled_lines(ctx))
    blocked = tuple(blocked_lines(ctx))  # G-0635
    lines = without_handled(tuple(line for line in every if line not in notes), done + blocked)  # G-0668 (B17, B22): one answer per task
    if lines:
        memo = _memo_get(ctx, "budget_note")  # G-0635: the long mode note is said again only when it changed or an hour passed
        again = memo is None or memo[0] != saidmemo.digest(notes) or ctx.now - memo[1] >= OWNER_LIST_AGAIN_S
        _say_block(ctx, st, "owner", "Owner list", lines, extra=notes if again else (), short=gl._shadow_run(ctx))
        if notes and again:
            _memo_put(ctx, "budget_note", (saidmemo.digest(notes), ctx.now, False))
    else:
        _memo_drop(ctx, "owner")
    st.waiting = lines
    if done:
        if gl._shadow_run(ctx):  # G-0681b: the panel's waits are said as one short line per change, with a name that says who has them
            _say_block(ctx, st, "handled", "Handled by the panel (shadow mode, no user), no action for you", done, short=True)
        else:
            _say_block(ctx, st, "handled", "Handled, no action for you", done)
    else:
        _memo_drop(ctx, "handled")
    st.handled = done
    if blocked:
        _say_block(ctx, st, "blocked", "Blocked, the panel cannot free it", blocked)
    else:
        _memo_drop(ctx, "blocked")


def _restart_due(ctx, st):
    """G-0135: before a wait, take a moved `origin/main`. True when the loop must restart: nothing is going and `main`
    moved, now or before an earlier start of this loop."""
    taken = goalsync.take_main_idle(ctx.root)
    if taken is None:
        return False
    if taken.moved or (taken.current and st.moved):
        ctx.say(RESTART_LINE)
        return True
    if not taken.current:
        st.note(ctx, f"Loop: while idle, {taken.line}")
    return False


NO_BUILD_WAIT_S = 300


def _no_build_wait(wait_s, st):
    """G-0636 (R4): fewer seconds are left than a build needs, so a pass every `wait_s` finds nothing to build. The wait is
    longer (at most the seconds left), and a drain still ends it within a second. As a Kubernetes controller backs off
    for an item it cannot act on, the loop polls less while the cause stays."""
    left = _build_left()
    longer = max(wait_s, NO_BUILD_WAIT_S)
    return max(wait_s, min(longer, left)) if left is not None else wait_s


def soon_wait(wait_s, pid=None):
    """Scan 9 (Q-0375): the wait after a pass that met a busy goal lock. The loops of a project start at the same moment
    with the same wait, so after one collision they stayed in step and met again, each time losing a whole wait. A
    lock is held for a moment, so the wait is short, and it differs from loop to loop (by the process id), as the
    random backoff of senders that share a line. Never longer than the usual wait."""
    pid = os.getpid() if pid is None else pid
    return max(1, min(wait_s, SOON_S + pid % SOON_SPREAD))


def fallback_text(fallbacks):
    """G-0691b (guide ask 4): the sentence that names the two fallbacks of a slice, `(stories, notes)`: tasks where umwayi told its fixed story, and
    tasks whose builder report with no research id was accepted with a note. Empty when both are zero."""
    stories, notes = fallbacks or (0, 0)
    parts = ([f"umwayi told its fixed story in {stories} task(s)"] if stories else []) + (
        [f"{notes} builder report(s) with no research id were accepted with a note"] if notes else [])
    return "Fallback used this slice: " + "; ".join(parts) + "." if parts else ""


def fallback_counts(root, since):
    """G-0691b: `(stories, notes)`, how many tasks have a `story_fallback` and a `source_note` event stamped at or after `since` (epoch seconds),
    read from the task logs. Reads only; an unreadable log counts as none."""
    stamp = goallog._stamp(since)
    counts = {goallog.STORY_FALLBACK_KIND: 0, goallog.SOURCE_NOTE_KIND: 0}
    try:
        goals = gs.list_goals(root)
    except (UmwayiError, OSError):
        return 0, 0
    for goal in goals:
        try:
            tasks = gs.list_tasks(root, goal)
        except (UmwayiError, OSError):
            continue
        for task in tasks:
            try:
                events = goallog.read(fsutil.read_regular(gs.events_path(root, goal, task), goallog.MAX_LOG + goallog.MAX_LINE + 1))[0]
            except (OSError, ValueError, UmwayiError):
                continue
            for kind in {e["kind"] for e in events if isinstance(e, dict) and e.get("kind") in counts and str(e.get("at")) >= stamp}:
                counts[kind] += 1
    return counts[goallog.STORY_FALLBACK_KIND], counts[goallog.SOURCE_NOTE_KIND]


def nearby_counts(root, since):
    """G-0714a: `(runs, failed)`, the `nearby_run` events of the task logs stamped at or after `since` (epoch seconds) and how many of them failed the try.
    Reads only; an unreadable log counts as none."""
    stamp, runs, failed = goallog._stamp(since), 0, 0
    try:
        goals = gs.list_goals(root)
    except (UmwayiError, OSError):
        return 0, 0
    for goal in goals:
        try:
            tasks = gs.list_tasks(root, goal)
        except (UmwayiError, OSError):
            continue
        for task in tasks:
            try:
                events = goallog.read(fsutil.read_regular(gs.events_path(root, goal, task), goallog.MAX_LOG + goallog.MAX_LINE + 1))[0]
            except (OSError, ValueError, UmwayiError):
                continue
            for e in events:
                if isinstance(e, dict) and e.get("kind") == goallog.NEARBY_RUN_KIND and str(e.get("at")) >= stamp:
                    runs += 1
                    failed += 1 if (e.get("data") or {}).get("failed") == 1 else 0
    return runs, failed


def slice_end_text(started, left, asks, gaps, plans=0, halted=0, stops=(), shadow=False, causes=None, opened=(), holders="", fallbacks=None, nearby=None):
    """G-0615: the one line of a loop that ends having begun no task run: why no pull request can come from it.
    G-0652 (e2e30): the holds come first, with counts (answers, gap rows, plans that wait, halted goals). The clock is named only
    when nothing else holds: 22 minutes of held tasks were blamed on the 900 s floor."""
    why = []
    if stops:  # G-0666a (e2e 31): a task that stopped on its own budget is the cause, not a wait for the owner
        why.append("a task stopped on its own task budget and nothing else could start: "
                   + ", ".join(f"goal {g} task {t}" for g, t in stops)
                   + (f" ({max(left, 0)} s of the slice were left; the panel's yes gives it a new budget)" if left is not None and left >= start_floor() else ""))
    if causes:  # G-0681a (e2e33: "9 task(s) wait for your answer at ask" when they were leftover and config): each count under its true cause
        for word, n in sorted(causes.items(), key=lambda kv: (-kv[1], kv[0])):
            why.append(f"{n} task(s) wait on {word}" + (" (the sweep and the panel clear it, nothing is asked of you)" if shadow and word != "ask" else "")
                       if word != "ask" else f"{n} task(s) wait for {'the panel' if shadow else 'your answer'} at ask")
    elif asks:
        why.append(f"{asks} task(s) wait for your answer at ask")
    if gaps:
        why.append(f"{gaps} wait for gap rows" + (f" (held by {holders})" if holders else ""))  # G-0686e (R3-19): the item names the rows that hold the slots
    if plans:
        why.append(f"{plans} plan(s) wait for the panel (shadow mode, no owner)" if shadow  # G-0671 (B18): the same word as the lane line
                   else f"{plans} plan(s) wait for the panel or you")
    if halted:
        why.append(f"{halted} goal(s) are halted")
    if not why and left is not None and left < start_floor():
        why.append(f"no build could start ({max(left, 0)} s left, a build needs {start_floor()} s)")
    if opened:  # G-0686c (R3-02, e2e34 line 734): a pull request came from this slice, so the line must not say "no PR"
        done = "Slice end: opened " + ", ".join(f"the pull request of goal {g} task {t}" for g, t in opened)
        return done + ("; nothing more could start because: " + "; ".join(why) if why else ".") + _fallback_tail(fallbacks) + _nearby_tail(nearby)
    return "Slice end: no PR because: " + ("; ".join(why) or "no task could start") + _fallback_tail(fallbacks) + _nearby_tail(nearby)


def _nearby_tail(nearby):
    """G-0714a: ` Nearby tests: N runs, M failed tries from them.` only when N is above 0."""
    from umwayi import nearby as nb
    runs, failed = nearby or (0, 0)
    text = nb.tail(runs, failed)
    return (" " + text) if text else ""


def _fallback_tail(fallbacks):
    text = fallback_text(fallbacks)
    return (" " + text) if text else ""


def late_approval_text(left):
    """G-0636 (R4): the words for a goal approved when fewer seconds are left in the slice than a build needs: its first task
    waits for the next slice. Nothing when the time is not known or enough is left. As Slurm backfill does not start a job
    that cannot finish before its window closes, nothing starts and the text says so."""
    if left is None or left >= start_floor():
        return ""
    return (f"No task starts in this slice: {max(left, 0)} s left, a build needs at least {start_floor()} s. "
            "The first task starts in the next slice.")


def needs_causes(ctx):
    """G-0681a (RC-01): ({reason word: n} of the tasks of approved goals that need an answer and sit on no gap row, n of tasks on gap rows),
    read from the task records, not from the printed owner list. None when the records cannot be read."""
    causes, gap = {}, 0
    try:
        for goal in gs.list_goals(ctx.root):
            g = gs.read_goal(ctx.root, goal)
            if g["stopped"] or not g["approved"]:
                continue
            for task in gs.list_tasks(ctx.root, goal):
                t = gs.read_task(ctx.root, goal, task)
                if t["dropped"] or t["state"] != "needs owner":
                    continue
                if gl.handled_gap(ctx.root, goal, task, t["reason"]) is not None or gl.waiting_gap(ctx.root, goal, task, t["reason"]) is not None:
                    gap += 1
                else:
                    causes[t["reason"]] = causes.get(t["reason"], 0) + 1
    except (UmwayiError, OSError, KeyError, TypeError):
        return None
    return causes, gap


def _published_now(ctx):
    """G-0694e: {(goal, task)} whose draft pull request the logbook records, or None when it cannot be read. Never raises."""
    try:
        return gl._published_set(ctx)
    except Exception:  # noqa: BLE001
        return None


def opened_this_slice(ctx, st):
    """G-0694e (S2-06, e2e35: "Slice end: no PR because" while PR 571 was open): the (goal, task) pairs whose pull request came from this slice,
    by this loop (`st.opened`) or by another loop or the panel lane of the same slice: the records now minus the records at the loop's start."""
    found = list(st.opened)
    before, now = getattr(st, "published0", None), _published_now(ctx)
    if before is not None and now is not None:
        found += sorted(p for p in now - before if p not in found)
    return tuple(found)


def _lane_busy_line(ctx, st):
    """Q-1442 item 3 (G-0705f, E36-20: 23 percent of the lane time idle and no line said which lane): one line when a build lane ends, the seconds
    it was busy in builds and fix tries of the seconds it ran. Said once. Never changes how the loop ends."""
    try:
        word = _loop_name().strip().strip("()").replace("loop ", "")
        if lane() == PLAN_LANE or not word:
            return
        total = int(max(0, _mono() - _BEGUN[1]))
        st.note_once(ctx, ("lane_busy",), f"Lane {word} busy {min(_BUSY[0], total)} s of {total} s ({min(_BUSY[0], total) * 100 // max(total, 1)} percent).")  # G-0706d: the shape of the driver's slice end line
    except Exception:  # noqa: BLE001
        pass


def _other_lane_running(ctx) -> bool:
    """G-0716p (E42-58): True when a task of an approved goal is `running` in the records, so a lane of this slice still builds and the line
    `Slice end: no PR because` would be false. This lane began no task, so a running task is another lane's. A fault says False (the line is said). Reads only."""
    try:
        for goal, view in gs.view(ctx.root).items():
            if view.stopped:
                continue
            for task, tv in view.tasks.items():
                if tv.state == "running" and not ((goalfiles.idle_s(ctx.root, goal, task) or 0) >= goalfiles.IDLE_RELEASE_S):  # a quiet task with no helper (a dead run) is no lane
                    return True
        return False
    except Exception:  # noqa: BLE001
        return False


def _slice_end(ctx, st):
    """G-0615: say `slice_end_text` once, when the loop ends and no task run began in it. Reads only."""
    _lane_busy_line(ctx, st)
    if st.started:
        return
    if _other_lane_running(ctx):  # G-0716p (E42-58, e2e42 line 785: `Slice end: no PR because` while build-1 and build-2 still ran): the lane that ends last says it
        return
    try:
        every = waiting_for_owner(ctx)
        asks = sum(1 for line in every if " needs you (" in line)
        gaps = len(handled_lines(ctx))
        plans = sum(1 for line in every if line.startswith("the plan of goal"))
        halted = sum(1 for line in every if "umwayi goal report" in line)
        true = needs_causes(ctx)  # G-0681a: the counts come from the task records, each under its own cause
        if true is not None:
            gaps = true[1]
        from umwayi import gapfeed  # here and not at the top: the loop reads it in this one line
        st.note_once(ctx, ("slice_end",), slice_end_text(st.started, _build_left(), asks, gaps, plans, halted, tuple(st.stops), gl._shadow_run(ctx),
                                                         causes=(true[0] if true else None), opened=opened_this_slice(ctx, st),
                                                         holders=(gapfeed.holders(ctx.root) if gaps else ""),
                                                         fallbacks=fallback_counts(ctx.root, st.began), nearby=nearby_counts(ctx.root, st.began)))  # G-0660: once per run, not once per loop process
    except Exception:  # noqa: BLE001 - a line of text never changes how the loop ends
        pass


WAKE_FLOOR_S = 5  # G-0726a (Q-1797): an event ends a wait no sooner than this many seconds after it began, so a noisy writer cannot make the loop poll each second


def wake_mark(root):
    """G-0726a (Q-1797, Q-1796): what a lane watches while it waits, one tuple of modification times: the goals folder, the folder of each
    goal (a state file is written by an atomic rename, so a task that ends, fails, reaches review or merges changes its goal folder) and queue.md
    (a queue row). A running task only appends to its event file, which changes none of them. Stat calls only; a fault says an empty mark.
    As a Kubernetes watch carries a resource version, the wait compares the mark it took with the mark it sees."""
    marks = []
    try:
        base = os.path.join(os.fspath(root), gs.GOALS_REL)
        paths = [base, os.path.join(os.fspath(root), taskqueue.QUEUE_NAME)]
        with os.scandir(base) as it:
            paths += [e.path for e in it if e.is_dir(follow_symlinks=False)]
        for path in sorted(paths):
            try:
                marks.append((path, os.stat(path).st_mtime_ns))
            except OSError:
                marks.append((path, None))
    except OSError:
        pass
    return tuple(marks)


def _wait(ctx, goal, wait_s, sleep, mark=None):
    """Wait `wait_s` seconds in slices of one, looking for a stop after each. None, or the exit code that ends the loop.
    G-0726a (Q-1797): `wait_s` is the ceiling. With a `mark` (from `wake_mark`), a change of the mark after `WAKE_FLOOR_S` seconds ends the wait:
    a task that ended, failed, merged or was queued in another lane starts the next pass at once and not up to a minute later."""
    for n in range(wait_s):
        sleep(1)
        halt = _halt(ctx, goal)
        if halt:
            return _say_halt(ctx, halt)
        if mark is not None and n + 1 >= WAKE_FLOOR_S and wake_mark(ctx.root) != mark:
            return None
    return None


def run_loop(ctx, goal, wait_s=DEFAULT_WAIT_S, max_passes=None, sleep=None):
    """Repeat passes until one ends the loop (see the module text). `max_passes` and `sleep` are for a test: a loop that is
    given a number of passes ends with 0 after the last one. Every error is an exit code; usage errors are left for the
    dispatcher (64). While it runs, SIGUSR1 asks it to end after the work in hand (G-0256)."""
    _DRAIN.clear()
    gr.END_ASK.clear()
    roleseats.reset_standby()  # N39: a loop restarted in this process holds a judge seat again
    _BEGUN[0], _BEGUN[1] = _left_from_env(), _mono()
    _BUSY[0] = 0
    _HIST_ROOT[0] = getattr(ctx, "root", None)  # Q-1887
    # Q-1873 (e2e51: build-3 sat in one builder run past the end ask and the cut): once the end is asked, a builder that is still going is
    # stopped END_STOP_MARGIN_S before the loop's deadline, so it ends and keeps its work before the driver's grace (TERM_GRACE_S) runs out.
    gr.END_CUT[0] = None if _BEGUN[0] is None else _BEGUN[1] + _BEGUN[0] - gr.END_STOP_MARGIN_S
    del _RUNS[:]  # G-0694a: the run times of an earlier loop in this process say nothing about this slice
    with _drain_signal():
        return _run_loop(ctx, goal, wait_s, max_passes, sleep)


def _with_spend_tail(ctx):
    """G-0698b: `ctx` whose `out` adds ` [UU slice N, day M]` to each line that starts `Loop:`, inside a driver slice only. The tail is not part of a
    line the loop remembers (`_State.note` compares the raw line), so a changing total never makes a line say again."""
    if not loopspend.in_slice():
        return ctx
    base, real = frozenset(goalbudget_ids(ctx.root)), ctx.out

    def out(text):
        real(text + loopspend.tail(ctx.root, base, ctx.when) if isinstance(text, str) and text.startswith("Loop:") else text)
    return dataclasses.replace(ctx, out=out)


def _run_loop(ctx, goal, wait_s, max_passes, sleep):
    check_wait(wait_s)
    sleep = sleep or time.sleep
    ctx = _with_spend_tail(ctx)  # G-0698b (guide G-0399 ask 1): every `Loop:` line of a driver slice ends with the UU of the slice and the day
    st = _State(shared_said(ctx.root))
    st.published0 = _published_now(ctx)  # G-0694e (S2-06): the pull requests that were open before this loop began
    passes = 0
    try:
        while True:
            passes += 1
            pctx = dataclasses.replace(ctx, now=ctx.env().now())  # a fresh time for each pass
            pass_began = _mono()
            code = _pass(pctx, goal, st)
            planning = lane() == PLAN_LANE  # the build lane takes a moved main and says what waits for the owner
            if code is None and st.idle and not planning and _restart_due(pctx, st):
                code = RESTART
            _flush()
            if code is not None:
                _slice_end(pctx, st)
                return code
            if max_passes is not None and passes >= max_passes:
                return OK
            if st.idle:
                if not planning:
                    _say_waiting(pctx, st)
                mark = wake_mark(pctx.root)  # after this pass's own writes: only a change by another lane or a person wakes the wait
                pause = _no_build_wait(wait_s, st) if st.no_build and not st.soon else soon_wait(wait_s) if st.soon else wait_s
                if pause == wait_s:  # G-0726a (Q-1796): a fixed rate, as cron and a controller resync: a pass that took long leaves a short wait, because what blocked a task may have ended meanwhile
                    pause = max(WAKE_FLOOR_S if wait_s > WAKE_FLOOR_S else 1, wait_s - int(max(0, _mono() - pass_began)))
                code = _wait(pctx, goal, pause, sleep, mark)
                if code is not None:
                    _slice_end(pctx, st)  # G-0636: a drain that comes in a wait ends the loop here, and the line was never said
                    return code
    except (UsageError, ConfigError, guidance.GuidanceError):
        raise
    except (gl.AskFirst, guidance.AskFirst) as e:
        ctx.warn(str(e) if str(e).startswith(rules.ASK) else f"{rules.ASK}: {e}")
        return ASK
    except gs.GoalLockBusy as e:
        ctx.warn(f"{rules.ASK}: {e}")
        return ASK
    except gs.RecordFailed:
        ctx.warn(gs.RECORD_FAILED)
        return NO
    except gl.Refused as e:
        ctx.warn(f"No: {e}")
        return NO
    except UmwayiError as e:
        ctx.warn(f"umwayi: {e}")
        return NO
    except KeyboardInterrupt:
        ctx.say(f"The goal loop of {_name(goal)} was stopped by you. A running task, if any, was stopped by its supervisor.")
        return OK
