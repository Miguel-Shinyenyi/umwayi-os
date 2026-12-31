"""Starter outside the goal system: runs one project's goal loop for one slice of time, restarts it and ends it in order.

The starter outside the goal system (G-0256 T-03, T-06): runs one project's goal loop for one slice of time.

    python3 -m deploy.driver run PROJECT [--home DIR] [--slice-seconds N] [--projects FILE]
    python3 -m deploy.driver stop PROJECT [--home DIR]      set the stop flag: the loop ends after the work in hand
    python3 -m deploy.driver go PROJECT [--home DIR]        take the stop flag away

The goal loop starts no process of its own, and since G-0135 it never starts itself again: when `main` moved it prints the
command and exits 3. This file is the supervisor that an operating system would be for a service (as init or systemd):
it starts the loop, starts it again after such an exit, and ends it in order before its own time is up.

One slice, in this order:
  1. the project must be enabled in the projects file; the stop flag (a file `STOP` in the project's home) starts nothing,
     and neither does a day after the project's deadline;
  2. the first time, the project's public repo is cloned into its home, and the pre-push blocklist hook is installed;
  3. the day's spend is read from the project's own budget ledger; at or over the project's daily cap nothing starts;
  4. `umwayi goal loop all` is started as a child, with the tool this file belongs to. Its lines are passed on;
  5. every second: the stop flag, the cap and the clock. Any of them sends SIGUSR1, which lets the task in hand end
     and then ends the loop (a drain). A loop that is still there at the end of the slice gets SIGTERM, then SIGKILL;
  6. a loop that exits 3 with the restart line is started again, up to MAX_RESTARTS times in a slice. A project with
     `loops` above 1 runs that many loops side by side: each builds a task of another goal (a task has one supervisor);
  7. the owner is told what changed (`notify.py`): ids and counts only.

A kill in the middle (a container that ends) loses nothing that was logged: the next slice's loop marks the running task
as lost, and that task gets an open queue row so its work is planned again.

Exit codes: 0 the slice ended in order; 2 the loop ended with No or an error, or the clone failed; 3 Ask me first (the
project is not enabled, the cap is reached, the loop asked); 64 usage. Standard library only; it reads no secret.
"""
from __future__ import annotations

import argparse
import collections
import contextlib
import datetime
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from deploy import ghbatch, judgelog, notify, projects as pj, prune, quietlog, rootstate, safety, seed, shadow, slicehold, testmode, votepool
from umwayi import agents, amend, askclock, budget, finish, fsutil, headroom, logbook, mergewatch, rolerotation, trouble
from umwayi.errors import UmwayiError


def _shadow_on(root) -> bool:
    """G-0713e: True when the root's current module is Shadow mode (no owner to wait for). Closed: unreadable is False."""
    try:
        from umwayi import panelbackup
        return panelbackup.shadow_on(root) is True
    except Exception:  # noqa: BLE001
        return False


TOOL = str(Path(__file__).resolve().parent.parent)
STOP_FLAG = "STOP"
FINISH_FLAG = finish.FLAG  # G-0723a: the owner's second flag: no new work is taken in, the pipeline runs to its end
FINISH_STATE = "finish-state.json"
FINISH_LOOK_S = 15  # how often the pipeline is read while the loops run in finish mode
STATE_FILE = "driver-state.json"
SHADOW_FILE = "panel-shadow.jsonl"
STALE_PLAN_WORDS = ("judges_refuse", "judges_split")  # Q-1990: the vote words of a plan that was not approved and was never answered
WORD_OF_STALE = {"judges_refuse": "refused", "judges_split": "split"}
LINE_STALE_PLAN = "Panel: the plan of goal {goal} ({word}, never answered) was stopped, so it no longer holds a ready slot and the plan lane can plan again."
LINE_LANE_LEDGER = "Project %s: %s does not run this slice: the ledger cannot be read (%s), and every judge run needs a reservation in it."  # G-0716w (E43-05)
LINE_NO_VOTE = "Project {project}: no panel vote this slice ({why})."
LINE_ROWS = "Panel: the panel may approve alone after {n} more agreeing shadow rows ({cls})."


def rows_still_needed(rows, cls, needed):
    """Pure: how many more matching shadow rows of the class `cls` the panel needs before it may act alone, counted as
    `umwayi.panel.may_turn_on` counts them (a row that matches the owner's decision is good; a number that is not allowed
    counts as 20). None when a row of the class disagrees with the owner: more rows do not make the panel act then."""
    from umwayi import panel
    if not panel.needed_ok(needed):
        needed = panel.SHADOW_NEEDED
    mine = [r for r in rows or () if isinstance(r, dict) and r.get("class") == cls and not panel.is_silent(r)]
    if any(r.get("match") is False for r in mine):
        return None
    good = [r for r in mine if r.get("match") is True]
    return max(0, needed - len(good))
MAIN_GOAL_STATE = "main-goal-state.json"
CLIPS_DIR = "story-videos"  # clips of the stories of pull requests, when the owner's switch is on (deploy/storyclip.py)
FIX_WANTED = "fix-wanted.json"  # pull request -> the goal, task and head of a fix try after two rejects that could not start yet
MAX_FIX_STARTS = 3  # how often such a fix try is asked to start before it is left to the owner
MERGE_ASKED = "merge-asked.json"
CHECK_WORDS = ("ci_not_green", "checks_not_passed")  # refusals that end when the checks turn green at the same head
MERGE_CHECKS_SAID = "merge-checks-said.json"  # pull request -> the head the loop already said waits for its checks (Q-0478)
MERGE_WAITS = "merge-wait.json"  # pull request -> the head the panel accepted and the time its veto window ends  # pull request number -> the head the merge step refused it at (see `merge_judged`)
MERGE_ASK_COUNTS = "merge-ask-counts.json"  # Q-0506: pull request -> the day and how often the merge lane asked about it
MAX_MERGE_ASKS_PER_DAY = 3  # Q-0506: at most this many judging asks per pull request and day, however its head moves
SIGNIN_SAID_ENV = "UMWAYI_SIGNIN_SAID"  # G-0681e (e2e33 A3): `1` when the container's early sign-in pass said its lines, `0` when it waited for the seed step (a missing word means said)
SIGNIN_ENV = "UMWAYI_SIGNIN_STATES"  # G-0605: set by the container: the early sign-in states (`claude=1,codex=0` or `-`); the driver marks and probes after the seed step
WARM_ENV = "UMWAYI_WARM_OPENCODE"  # G-0468: "1" from the container: warm each OpenCode agent's database once the seed has placed agents.yaml
LOOP_ENV = "UMWAYI_LOOP"  # G-0564: the name of one loop of a project (build-1, plan-1); umwayi/goalloop.py names it in its task start line
LANE_ENV = "UMWAYI_LANE"  # umwayi/goalloop.py: "plan" or "build"; the driver of a project with `lanes` names it
MAX_PLAN_TRIES = 3  # how often one driver tries again to approve a plan both judges accepted and that still waits
END_LINES_BEFORE_S = 300  # G-0711a (E38-42): the slice end lines are said before the late panel steps when the slice deadline is this near
MAX_IDLE_VOTE_PASSES = 8  # G-0711a (E38-41): review passes of one slice, the one at the end ask included
AMEND_EARLY_KEY = "amend_lane_early"  # G-0711d: the slice file key of the review lane's one run of the amendment lane
LANE_PLAN_ROUNDS = 2  # E39-37: how many rounds a plan whose vote did not finish goes before the queue rows, then the queue is voted as before
MAX_REVIEW_ROUNDS = 4  # G-0711a (E38-46): rounds of the review lane's steps in one pass, so new pull requests are read between queue rows
REVIEW_GRACE_S = 120  # G-0711a: the review lane may run this long past the slice deadline to end its last vote
REVIEW_WAIT_S = 3600  # the longest the steps after a slice wait for the review lane of that slice
PLAN_END_AFTER_S = 30  # the plan lane is not asked to end in its first seconds: it must have started up to be asked
PANEL_FIRST_LOOK_S = 1  # G-0672p (Q-1326, e2e28: the review lane began 5 minutes after the build loops, which idled): with lanes, the panel is looked at in the first second too
PANEL_LOOK_S = 60      # how often, during a slice, the driver looks whether the panel has something to do (120 until 2026-12-13)
MAIN_GOAL_FILE = "main-goal.md"  # the owner's file in the root (deploy/maingoal.py); like a credit reading, it may wait uncommitted
VOTE_RESERVE = 0.3  # G-0453c: the end of a slice is kept for the panel steps; the goal loops stop at 70 percent of slice_seconds
RESERVE_MIN_SLICE_S = 600  # a smaller slice keeps the old rule: the loops use all of it
# G-0476 (e2e eleven: four waits that block a builder got no panel turn, because a long plan vote used up the answers' share first): the order of
# one panel phase is the order of what blocks work, as a scheduler's priority classes run. First the needs you answers (a builder waits on
# each), then the plans, then the queue decisions, which get what is left and at most QUEUE_MAX_SHARE of the reserve, so they never take the
# time of the first two. Each step's own end is a share of the reserve; a step that ends early leaves its time to the next one.
STEP_ANSWERS, STEP_PLANS, STEP_QUEUE = 0.3, 0.6, 1.0  # G-0453c, reordered by G-0476
QUEUE_MAX_SHARE = 0.5  # G-0476: the queue decisions take at most this share of the reserve
QUEUE_AGED_SHARE = 0.3  # G-0468: the share of an aged queue turn
ANSWER_ORDER = ("leftover", "unclear", "ask")  # G-0476: the reasons of a wait that blocks a builder, the first to answer
MAX_ANSWERS = 8  # G-0476: needs you answers asked in one slice; they are not counted with MAX_JUDGED, the time share limits them
MAX_SILENT_RETRIES = 3  # G-0536: a silent answer vote is asked again at most this many times per task
# G-0468 (e2e ten: the panel took the whole slice and no builder ran). Time slicing as a scheduler does it (weighted fair queueing, and the
# aging that keeps a low class from starving): the loop is the class with the weight. A plan or an answer that waits ends the loop only
# after it ran LOOP_MIN_SHARE of slice_seconds when a task waits to be built; a pull request whose checks ended always ends it. A queue
# decision runs in its reserved share at the end of the slice, and after QUEUE_AGE_SLICES slices that ended early it runs anyway, with
# only the length of that share, so it is never starved either.
LOOP_MIN_SHARE = 0.5
# G-0496 (e2e twelve: the panel took a turn at 574 s and the rest of the slice was not used while tasks waited). As a scheduler gives the
# processor back after an interrupt handler: when the panel step is done, time is left and the project has work, the loop starts again.
MIN_LOOP_RESTART_S = 120  # less loop time than this left in the slice: no restart
MAX_LOOP_RESTARTS = 3  # restarts of the loop in one slice, so a loop that exits at once cannot spin
AMEND_LANE_MAX_S = 300  # G-0714d (E40-10): the longest the amendment votes hold one review pass while a plan or an ask waits
OWN_PR_WAIT_S = 600  # G-0714d (E40-13): the longest the one `pull requests` pass after the loop deadline re-polls the checks of the loop's own pull requests
CI_SAY_S = 120  # Q-1830 (E49-24): the wait for checks says one progress line this often
CI_POLL_S = 30  # G-0686c (R3-07): the wait between two looks at the checks of a pull request the panel waits for
CI_WAIT_MAX_S = 600  # G-0686c: the longest the panel waits for the checks of one pull request in one look
CI_LOOK_S = 5  # N-07 (Q-1874): inside a wait for checks, the look for an answer or a plan that waits, this often (the checks are polled every CI_POLL_S)
READY_RESERVE_SHARE = 0.25  # N30 (Q-1928): the ready wait of the slice end takes at most this share of the reserve (review wait and panel steps)
CI_WAIT_MARGIN_S = 60  # G-0686c: the panel stops waiting for checks this long before the slice ends, so the merge step still has time
BUILD_MIN_S = 420  # G-0615: the loop's MIN_BUILD_START_S (umwayi/goalloop.py): fewer seconds left and no build starts. G-0694a: 900 before; the loop measures its own runs from here
LEFT_ENV = "UMWAYI_LOOP_LEFT_S"  # G-0501: umwayi/goalloop.py reads it: the seconds left before the loop's deadline when the loop starts
LINE_LOOP_NO_AGAIN = "Loop: not started again, the day's budget is spent (open mode is off)"  # G-0499
LINE_LOOP_AGAIN = "Loop: started again for the rest of the slice ({n} s left)"
LINE_END_ASKED = "Loop end asked (SIGUSR1): reason {word}; used {used} s, left {left} s"  # Q-1258: one line at each place the driver sends it, the word says why
LINE_SLICE_EARLY = "Slice ends early: nothing can start (reason {word})"  # Q-1258: e2e19 ended its loop at 1433 of 3600 s with only waits for the owner
QUEUE_AGE_SLICES = 2
LINE_QUEUE_LATER = "Panel: the queue decisions wait for the reserved end of a slice (the loop was ended early; {n} of {m})."
VOTE_SHARE = 0.6  # G-0453: the panel's vote steps after a slice (and the one before it) use at most this share of slice_seconds
LINE_VOTE_TIME = "Panel: vote time used up for this slice ({n} s), the rest waits for the next slice."
LINE_VOTE_LOG_FAULT = "Panel: a vote of one %s ended with log_fault (%s); it is NOT counted as a turn and starts again in the next pass (free restart)."  # G-0714e (Q-1615)
LINE_VOTE_FAULT = "Panel: a vote of one %s ended with a fault (%s); the counts and the later lists are kept and the pass goes on."  # G-0697b
LINE_ORDER = "Panel order: answers first (%d waiting, %d overdue), then pull requests and amendments, then plans (%d waiting) and queue decisions."  # G-0715j (E41-06)
LINE_ORDER_DONE = "Panel order: answers done before the first plan vote: %d of %d voted, %d not taken (%s)."  # G-0715j (E41-06)
LINE_SKIP = "Panel skipped {kind} {ident}: {word}."  # G-0538: one line per waiting item and slice; ids and a fixed word only
MAX_JUDGED = 3  # pull requests judged after one slice: each costs two helper runs


def cap_applies(root) -> bool:
    """G-0706b (E37-22, e2e37: `Panel skipped plan G-M0134: plan_cap` in every pass; owner 2026-12-26: nothing may limit umwayi-os in shadow mode): the
    count cap of plan votes (MAX_JUDGED) holds outside shadow mode only. In shadow mode the vote time of the slice (`vote_time_ok`) is the limit. Never raises."""
    try:
        from umwayi import panelbackup
        return panelbackup.shadow_on(root) is not True
    except Exception:  # noqa: BLE001  closed: the cap stands
        return True
REVET_MAX_DAYS = 3  # G-0401 (Q-1155): a plan that waited longer than this is stopped by the panel at the start of a slice
REVET_HEAD = "Re-vet: {n} waiting plans, {m} voted, {k} stopped."
REVET_ORDER = "Panel pick order of {n} waiting plans: {items}. Rule: the plan with the most tasks behind it first, then the newest goal."  # G-0674a (Q-1335, Q-1333)
MAX_ORDER_SHOWN = 8
REVET_VOTED = "Re-vet: goal {goal} plan voted again, result {word}."
REVET_KEPT = "Re-vet: goal {goal} plan was voted earlier in this slice and no judge was asked again, result {word}."  # G-0681d (RB-21)


def revet_line(goal, word, asked) -> str:
    """G-0681d (RB-21, e2e33: `voted again, result approved` after a vote of the same minute that asked nobody new): the line of a re-vet.
    `asked` is the number of judge asks it made (None: not counted). With none, the plan was only read again, so the line says so."""
    return (REVET_KEPT if asked == 0 else REVET_VOTED).format(goal=goal, word=word)
REVET_STOPPED = "Re-vet: goal {goal} stopped by the panel ({reason})."
SLICE_S = 6 * 3600
MIN_SLICE_S, MAX_SLICE_S = 60, 23 * 3600
MAX_RESTARTS = 20
WATCHDOG_S = 1800      # scan 12 (Q-0378): a loop that moved nothing for this long, with no task running, is started again
WATCHDOG_LOOK_S = 300  # how often the watchdog looks
RESTART_WINDOW_S = 3600  # scan 16 (Q-0382): the cap is a rate, as systemd's StartLimitBurst in StartLimitIntervalSec
TERM_GRACE_S = 30
WAIT_SECONDS = "60"
RESTART_MARK = "Start it with: umwayi goal loop"  # the line `goal loop` prints when main moved (umwayi/goal.py)
KEPT_LINES = 200
# G-0327 point 2: a line of the seat code ("Seat 2: ...", "Seat ?: ..."): fixed words, numbers and helper names only. The slice
# summary counts them so a misconfigured seat is seen at the end of a slice and not lost in the output of the loops.
SEAT_LINE = re.compile(r"(?:^|\s)(Seat (?:[A-Za-z0-9_.-]{1,40}|\?): .{1,200})$")
SEAT_FAULT = re.compile(r"\([A-Za-z_]\w*\)\.$")  # a fault line ends with the class of the exception (G-0328 point 3)
MAX_SEAT_LINES = 20  # different lines kept
# G-0705e: what the slice end lines read from the lines of the loops and the panel. Fixed words and numbers only.
LANE_END = re.compile(r"Loop: (?:goal \S+ task \S+ run ended|fix try [0-9] of goal \S+ task \S+ ended) after ([0-9]{1,6}) s.*\(loop ([a-z]{2,8}-[0-9]{1,2})\)")
VOTE_LINE = re.compile(r"Panel vote of .{1,200}?; ([0-9]{1,3}) asks?")
MAX_RUN_ROWS = 5000
SAME_PLATFORM_LINE = shadow.SAME_PLATFORM_START  # G-0709p2 (G-0402 ask 4), G-0711d: the one constant of deploy/shadow.py, so the counter and the line cannot drift
LINE_APPLIED_NONE = "Amendments applied: none"  # G-0714e (Q-1617): the start of the line; `amend_none_line` adds why
AMEND_LINE = re.compile(r"Amendment (A-[0-9?]+) ")
AMEND_NO_SEAT = re.compile(r"(?i)no (?:free )?(?:judge )?seat|fewer than 2 agents|no judge")
LINE_ROSTER = "Judge roster: %d agents of %d helpers, %d outside the projects.json panel."  # G-0714e (Q-1616)
LINE_SEATS = "Judge seats: %d votes seated, no vote seated one agent twice."
LINE_SEATS_TWICE = "Judge seats: %d votes seated, %d vote(s) seated one agent twice."
LINE_HELPER_PAIR = "Same helper votes: %d (two agents of one helper sat): both yes %d, split or silent %d (a split is a wait, never a yes)."  # G-0715g
LINE_ZERO = "Proof lines not printed this slice: %s. Checked and zero."  # G-0713d: `Amendments applied` is not named: its own line says `none`
SEAT_SHOWN = 5
STALE_DAYS = 14  # a goal with a stopped or failed task and no logbook event for this long is stale
MAX_STOPS = 20  # goals stopped in one slice
READING_FILE = "credits.yaml"  # the one tracked file the owner changes in the root between slices
REVIEW_PHASES_FILE = "review-phases.json"  # G-0711a (E38-47): the review lane's phase seconds for the main driver's `Panel phases` line
PHASE_NAMES = ("answers", "pull requests", "plans", "queue", "late", "amendments")
EXTRA_PHASES = ("seats", "review wait", "clip", "amendments")  # Q-1441 (E36-51): timed parts of the panel window, printed in `Panel phases` when above 0 s
MAX_SLICES = 24  # `run --slices N`: slices one after another in one call
KEEP_PAUSE_S, MIN_KEEP_PAUSE_S, MAX_KEEP_PAUSE_S = 600, 60, 3600  # `keep`: the wait between two rounds of slices
KEEP_STEP_S = 15       # how often the stop flag is looked at during that wait
MAX_KEEP_FAILS = 6     # rounds in a row that ended on a failed loop before `keep` gives up and says so
LEDGER_UNREADABLE = "ledger_unreadable"  # G-0716w (E43-04): how a slice ends when the project root's ledger cannot be read (exit 3, nothing starts); like daily_cap it is not in ENDED
GIVES_UP = ("not_enabled", "deadline_passed", "finish_empty")  # only a person changes these: `keep` ends
ENDED = ("loop_ended", "loop_asked", "loop_failed", "cut", "panel_work", "watchdog")  # how a slice ends when a further one may follow
MAX_OLD_PLANS = 40  # old plans that were never approved, stopped in one slice
OLD_PLAN_GRACE_DAYS = 1  # G-0681e (e2e33 A8): an old plan younger than this many days waits for the panel's vote at a lower priority instead of being stopped
NO_PLAN_DAYS = 1  # G-0525: a goal that has had no plan for this many days is stopped by the panel (a planning run that was cut leaves one)
ROOT_BEHIND_FILE = "root-behind.json"  # how many slices in a row the root care step left the root behind
_GOAL_ID = re.compile(r"(?<![\w-])(G-[A-Z]?\d{4,})(?!\d)")


class _LaneSkipped(Exception):
    """G-0716w: the amendment lane was left out because the ledger cannot be read (said once)."""


@dataclass(frozen=True)
class Result:
    exit: int
    reason: str  # one fixed word
    loop_code: int | None = None
    restarts: int = 0


def drain_window(slice_s: int) -> int:
    """How long before the end of the slice the drain is asked for: a quarter of it, at most 30 minutes."""
    return min(1800, slice_s // 4)


def loop_argv(root: str) -> list:
    return [sys.executable, "-m", "umwayi", "--root", root, "goal", "loop", "all", "--wait-seconds", WAIT_SECONDS]


def _spawn(argv, environ):
    return subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=environ,
                            cwd=TOOL, start_new_session=True, text=True, errors="replace")


def _clone(repo: str, root: str) -> bool:
    p = subprocess.run(["git", "clone", "--quiet", "--origin", "origin", repo, root], stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=1800, check=False)
    return p.returncode == 0


def _restart() -> None:
    """Start this very command again in this process, so the code that was just pulled is the code that runs."""
    os.execv(sys.executable, [sys.executable, "-m", "deploy.driver", *sys.argv[1:]])


def _git(root: str, *args):
    return subprocess.run(["git", "-C", root, *args], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          errors="replace", timeout=300, check=False)


_PLAIN = re.compile(r"[a-z0-9., -]{1,200}")


def _goal_stop(root: str, goal: str) -> bool:
    """umwayi's own `goal stop`, as a child process with the tool this file belongs to. True when it exited 0."""
    p = subprocess.run([sys.executable, "-m", "umwayi", "--root", root, "goal", "stop", goal], stdin=subprocess.DEVNULL,
                       capture_output=True, timeout=300, check=False, cwd=TOOL, env=dict(os.environ, PYTHONPATH=TOOL))
    return p.returncode == 0


def _today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


_STAMP = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z"
_STAMPED = re.compile(_STAMP + r"(?: |\Z)")
_RELAYED_STAMPED = re.compile(r"(\[[^\]\n]*\]) (" + _STAMP + r")(?: |\Z)")


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _stamped(line: str) -> str:
    """`line` with the UTC date and time in front (the format of `notify`'s log lines). A line that starts with such a
    time is unchanged. A relayed line of a child that stamped it itself (the review lane, a notify line) gets the
    child's time moved in front of the prefix, so it has one time only."""
    if _STAMPED.match(line):
        return line
    relayed = _RELAYED_STAMPED.match(line)
    if relayed:
        return f"{relayed[2]} {relayed[1]} {line[relayed.end():]}"
    return f"{_now().strftime('%Y-%m-%dT%H:%M:%SZ')} {line}"


def _print(line="") -> None:
    """The default output of the driver: each line with its time."""
    print("\n".join(_stamped(part) for part in str(line).split("\n")), flush=True)


def _tagged_print(tag):
    """G-0686e (R1-07, R3-15): the default output of a Driver: each line with its time (`_stamped`) and one project tag form, `[tag]`
    (`umwayi.logline.tagged`): `project self:` and `Project self:` become `[self]`, a line with no tag gets it."""
    from umwayi import logline

    def say(line="") -> None:
        print("\n".join(logline.tagged(_stamped(part), tag) for part in str(line).split("\n")), flush=True)
    return say


SEED_GOAL_IDLE = {"none": "nothing to seed (no seeded main goal waits)", "same": "nothing to push (this main goal was pushed before)"}
SEED_QUEUE_IDLE = {"none": "nothing to start (no seeded queue waits)", "stopped": "not started (a stop flag or the kill flag is set)"}


_SEAT_SAY_LOCK = threading.Lock()
_SEAT_SAY = {"depth": 0, "base": None}


@contextlib.contextmanager
def _seat_say(fn):
    """`shadow.SAY` is `fn` while a panel step runs. Two projects that run their panel steps at the same time (threads) each swap it:
    the first one in keeps the original and the last one out puts it back, so no project's lambda stays behind as the default
    (tests.test_g0681d_judges lost its lines to such a leftover after tests.test_deploy_proof)."""
    with _SEAT_SAY_LOCK:
        if _SEAT_SAY["depth"] == 0:
            _SEAT_SAY["base"] = shadow.SAY
        _SEAT_SAY["depth"] += 1
        shadow.SAY = fn
    try:
        yield
    finally:
        with _SEAT_SAY_LOCK:
            _SEAT_SAY["depth"] -= 1
            if _SEAT_SAY["depth"] == 0:
                shadow.SAY = _SEAT_SAY["base"]



class CiWatch:
    """N-07 (Q-1885, Q-1863; GitHub merge queue and Zuul gating: the checks run beside the queue and the change lands when they pass). One
    watch polls the checks of one pull request, every `poll_s`, in a side thread. `ended` is set when no check runs any more (or GitHub cannot
    say). The review lane reads the event; it never waits in series on GitHub. `step` is one poll (used with no thread, as the tests do)."""

    def __init__(self, check, root, number, sleep=time.sleep, mono=time.monotonic, poll_s=CI_POLL_S):
        self.check, self.root, self.number, self.sleep, self.mono, self.poll_s = check, root, number, sleep, mono, poll_s
        self.ended, self._quit, self._last, self.thread = threading.Event(), threading.Event(), mono(), None  # the caller looked just now: the first poll is due after `poll_s`

    def step(self) -> bool:
        """One poll when it is due. True once the checks ended."""
        if self.ended.is_set():
            return True
        now = self.mono()
        if now - self._last < self.poll_s:
            return False
        self._last = now
        try:
            if self.check(str(self.root), self.number) is not True:
                self.ended.set()
        except Exception:  # noqa: BLE001  a look that fails is a look that said nothing: the next one asks again
            pass
        return self.ended.is_set()

    def start(self) -> None:
        def run():
            while not self._quit.is_set() and not self.step():
                self.sleep(min(CI_LOOK_S, self.poll_s) or 0.01)
        self.thread = threading.Thread(target=run, name=f"ci-watch-{self.number}", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self._quit.set()


class Driver:
    environ = os.environ  # a test builds a Driver without __init__; __init__ always sets the real values
    sleep = staticmethod(lambda seconds: None)
    _open_seen = None
    cap_why = "spend over cap"

    def __init__(self, project, home=None, slice_s=SLICE_S, out=_print, spawn=_spawn, clone=_clone, mono=time.monotonic,
                 sleep=time.sleep, today=_today, environ=None, post=None, fetch=None, git=_git, goal_stop=_goal_stop):
        self.git, self.goal_stop = git, goal_stop
        self._born = mono()  # G-0711a (E38-42): the container's kill clock starts with this process, so the slice deadline is counted from here
        self.cap_why, self.cap_said, self._open_seen = "spend over cap", set(), None  # G-0593: see over_cap
        self.p, self.home = project, Path(home or project.home)
        self.root = self.home / "root"
        self.slice_s, self.out = slice_s, (_tagged_print(project.id) if out is _print else out)  # G-0686e: the default printer adds the one tag form
        self.spawn, self.clone, self.mono, self.sleep, self.today = spawn, clone, mono, sleep, today
        self.environ = dict(os.environ if environ is None else environ)
        self.environ.setdefault(notify.STATE_ENV, str(self.home / STATE_FILE))  # G-0619: the panel step and `tell` share one sent store
        self.environ.setdefault("UMWAYI_SLICE_ID", str(os.getpid()))  # G-0667: one memory id for the loops and the review lane (umwayi/saidmemo.py)
        self.post, self.fetch = post, fetch
        self.tail = collections.deque(maxlen=KEPT_LINES)
        self.seat_counts = collections.Counter()  # G-0327 point 2: the seat lines of the loops, by their fixed text
        self.run_log, self.lane_busy, self.vote_asks, self.vote_count, self._loop_total = [], collections.Counter(), 0, 0, 0  # G-0705e: the slice end lines
        self.same_platform_votes = 0  # G-0709p2
        self.amend_counts = collections.Counter()  # G-0714e (Q-1617): the lines of the amendment lane, by kind
        self._repairs_before = 0  # G-0711e: the repair lines the logbook held at the start of the slice
        self._openq_filed = 0  # G-0712c: new open questions filed in this slice (the cap of 2)
        self.now = time.time  # the wall clock of a veto window; it is kept in a file, so it outlives a restart
        self.code_root = Path(__file__).resolve().parent.parent  # where this driver's own code was loaded from
        self.restart, self.started_head = _restart, None
        self.spent = {"seed_goal": [], "seed_queue": []}  # G-0376: the requests the seed steps made this slice, measured

    # ---- the gates

    def stop_asked(self) -> bool:
        return (self.home / STOP_FLAG).exists() or getattr(self, "_finish_capped", False)  # G-0723a: the cap of finish mode falls back to STOP

    # ---- finish mode (G-0723a, owner order 2026-12-28)

    def finish_mode(self) -> bool:
        """True while the FINISH flag is in the home and STOP is not (STOP, or the cap, wins)."""
        home = Path(self.home)  # a stand-in driver in a test may hold the home as a string
        return (home / FINISH_FLAG).exists() and not (home / STOP_FLAG).exists() and not getattr(self, "_finish_capped", False)

    def finish_state(self) -> dict:
        """The finish memory of the home: `since` (epoch of the first slice in finish mode), `capped`, `owner` (key -> epoch first seen waiting). Closed: {}."""
        try:
            data = json.loads((self.home / FINISH_STATE).read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def save_finish_state(self, data) -> None:
        try:
            self.home.mkdir(parents=True, exist_ok=True)
            (self.home / FINISH_STATE).write_text(json.dumps(data, sort_keys=True), encoding="utf-8")
        except OSError:
            pass

    def finish_start(self) -> bool:
        """At the start of a slice: with no FINISH flag the memory is cleared and False comes back; with it the memory (first time, cap)
        is kept across slices. A cap that was reached stays reached (the run stops as with STOP) until the flag is taken away."""
        flag = (self.home / FINISH_FLAG).exists()
        if not flag:
            self._finish_capped = False
            self._finish_seen = None
            try:
                (self.home / FINISH_STATE).unlink(missing_ok=True)
            except OSError:
                pass
            return False
        state = self.finish_state()
        try:
            stamp = (self.home / FINISH_FLAG).stat().st_mtime  # the time the owner set the flag (the container copies it); the cap counts from the earlier time
        except OSError:
            stamp = self.now()
        if state.get("since") is None or stamp < state["since"]:
            state["since"] = min(stamp, self.now())
            self.save_finish_state(state)
        self._finish_capped = bool(state.get("capped"))
        return self.finish_mode()

    def fix_ready_keys(self) -> set:
        """The (goal, task) keys whose fix try the loop could start (see `fix_ready_count`). Never raises: the empty set.
        G-0725a (guide review G-0415, note 2): the input is the loop's. A failed task is ready with tries left. A queued task answered with yes
        that holds a kept branch (no pull request yet) or a pull request is ready too (`goalloop.fix_holds`, the call `_ready_fix_tries` makes).
        Old code counted only failed tasks, so a branch only task was ready for the loop and not for the end hold. A stopped task is never
        ready: the loop passes it over (`goalfix.holds_work` needs a queued task)."""
        try:
            from umwayi import gapfeed, goal as gl, goalfix, goalloop, goalstate as gs
            state = rootstate.read(self.root, self.today())
            aside = goalfix.read_measure(self.root)[1]
            ctx = None
            keys = set()
            for key, v in (state.tasks or {}).items():
                holds = False
                if v == "queued":
                    try:
                        ctx = ctx or gl.make_ctx(self.root, out=lambda s: None, err=lambda s: None)
                        holds = goalloop.fix_holds(ctx, key[0], gs.read_task(self.root, key[0], key[1]))
                    except Exception:  # noqa: BLE001
                        holds = False
                if v != "failed" and not holds:
                    continue
                tries = gapfeed.failed_tries(self.root, key[0], key[1])
                if goalfix.fix_try_ready(v, holds, 0 if tries is None else tries, key in aside):
                    keys.add(key)
            return keys
        except Exception:  # noqa: BLE001
            return set()

    def finish_pipeline(self):
        """The pipeline of the root now (`umwayi/finish.py`). None when the root cannot be read (never taken as empty)."""
        try:
            state = rootstate.read(self.root, self.today())
            if state.tasks is None:
                return None
            data = self.finish_state()
            seen = data.get("owner") if isinstance(data.get("owner"), dict) else {}
            now, waited, fresh = self.now(), {}, {}
            for key, v in state.tasks.items():
                if v == "needs owner":
                    name = f"{key[0]}/{key[1]}"
                    fresh[name] = seen.get(name, now)
                    waited[key] = now - fresh[name]
            if fresh != seen:
                data["owner"] = fresh
                self.save_finish_state(data)
            combined = [n for (g, t), n in self.loop_pulls(state).items() if t is None]
            return finish.pipeline(state.tasks, fix_ready=self.fix_ready_keys(), open_prs=combined, owner_waited=waited), dict(state.tasks)
        except Exception:  # noqa: BLE001
            return None

    def finish_report(self, said_status=False):
        """Print the status line once per slice, and a proof line for each item that left the pipeline since the last look. Returns the
        pipeline (or None). Closed on any fault."""
        got = self.finish_pipeline()
        if got is None:
            return None
        pipe, tasks = got
        now_ids = set(pipe.active)
        before = getattr(self, "_finish_seen", None)
        if not getattr(self, "_finish_said", False) and said_status:
            self._finish_said = True
            self.out(f"Project {self.p.id}: " + finish.LINE_STATUS.format(n=len(pipe.active), ids=finish.ids_text(pipe.active)))
        if before is not None:
            for ident in sorted(before - now_ids):
                self.out(f"Project {self.p.id}: " + finish.LINE_DONE.format(id=ident, word=self._finish_word(ident, tasks)))
        self._finish_seen = now_ids
        return pipe

    @staticmethod
    def _finish_word(ident, tasks) -> str:
        m = re.match(r"goal (\S+) task (\S+)$", ident)
        return (tasks.get((m.group(1), m.group(2))) or "gone") if m else "closed or merged"

    def finish_cap_check(self, pipe=None) -> bool:
        """True (and the cap line, once, and STOP behaviour from now on) when finish mode ran for `max_hours` or more with items left."""
        if getattr(self, "_finish_capped", False) or not (self.home / FINISH_FLAG).exists():
            return False
        hours = finish.max_hours(self.environ)
        if not finish.cap_reached(self.finish_state().get("since"), self.now(), hours):
            return False
        pipe = pipe if pipe is not None else (self.finish_pipeline() or (None,))[0]
        left = list(pipe.active) + list(pipe.left_over) if pipe is not None else []
        if not left:
            return False
        self._finish_capped = True
        data = self.finish_state()
        data["capped"] = True
        self.save_finish_state(data)
        self.out(f"Project {self.p.id}: " + finish.LINE_CAP.format(hours=finish.hours_text(hours), k=len(left), ids=finish.ids_text(left)))
        return True

    def finish_end(self) -> bool:
        """True (empty line said) when finish mode holds and the pipeline is empty. The left over items are named when there are some."""
        if not self.finish_mode():
            return False
        pipe = self.finish_report()
        if pipe is None or not pipe.empty:
            return False
        if pipe.left_over:
            self.out(f"Project {self.p.id}: Finish: {len(pipe.left_over)} item(s) wait on an owner answer and were left: {finish.ids_text(pipe.left_over)}.")
        self.out(f"Project {self.p.id}: " + finish.EMPTY_LINE)
        return True

    def start_self_state(self):
        """Q-0806: when UMWAYI_SELF_STATE_DIR is set (the owner sets it on the self project's slice only), a thread
        publishes the live state of this root for the admin page every 10 seconds (deploy/selfstate.py). Without the
        variable nothing starts. A failure to start never stops the driver."""
        if not self.environ.get("UMWAYI_SELF_STATE_DIR"):
            return None
        try:
            from deploy import selfstate

            return selfstate.start(self.root, self.home, self.environ, self.stop_asked, self.today)
        except Exception:  # noqa: BLE001  the page is an extra; the build goes on without it
            return None

    CAP_WHY = {"over": "spend over cap", "spend": "spend unreadable", "mode": "open mode unreadable"}
    CAP_READS = 2  # G-0593: an unreadable spend or mode is read again, CAP_WAIT_S later, before it closes anything
    CAP_WAIT_S = 5

    def cap_meter(self):
        """E2E 31 (F6, B14): `budget.metered` for today, or None when the ledger cannot be read. Reads only."""
        try:
            return budget.metered(budget.read_ledger(self.root), self.today())
        except (UmwayiError, OSError, AttributeError, ValueError):
            return None

    def ledger_words(self) -> str:
        """G-0716w (E43-01, E43-04, Q-1732): ` (cause: TYPE: text; logbook verify: its first problem)` for a ledger that cannot be read, or ` (a second
        read worked, so the cause was brief)` when it reads now. The type and the first 120 characters of a UmwayiError (no entry is ever quoted),
        and the first line of the read only `logbook.verify`. Reads only: it never recovers and never seals (owner commands). Never raises."""
        try:
            cause = budget.ledger_cause(self.root)
            if not cause:
                return " (a second read worked, so the cause was brief)"
            problem = budget.ledger_problem(self.root)
            return f" (cause: {cause}" + (f"; logbook verify: {problem}" if problem else "") + ")"
        except Exception:  # noqa: BLE001
            return ""

    def over_cap(self) -> bool:
        """True when the day's loops and votes must stop. G-0593: open mode (`limits.mode` in units.yaml) and test mode lift the day CAP: a spend
        over it ends nothing. A spend that cannot be read is another fault (no run can be reserved): it is read twice, `CAP_WAIT_S` apart, and then
        closes in every mode (the e2e23 ledger broke in the middle of a slice; going on would only have failed every task). An unreadable units
        file keeps what the last read said. `self.cap_why` holds the word of the branch that fired (`CAP_WHY`), for the 'Loop end asked' line."""
        test = testmode.on(self.environ)  # G-0593 (owner): test mode lifts the day cap, as open mode does
        day = self.today()
        for read in range(self.CAP_READS):
            spent = rootstate.spent_today_uu(self.root, day)
            if spent is None:
                if read + 1 < self.CAP_READS:
                    self.sleep(self.CAP_WAIT_S)
                continue
            if spent < self.p.daily_cap_uu or test:
                return False
            meter = self.cap_meter()  # G-0675: the cap judges measured spend plus work in flight; declared estimates are printed apart
            if meter is not None and meter["metered"] < self.p.daily_cap_uu:
                return False
            mode = budget.open_mode_read(self.root, day)
            if mode is not None:
                self._open_seen = mode
            if mode:
                return False
            if mode is None and getattr(self, "_open_seen", None):
                self.cap_note("Day budget: units.yaml is not readable; it was open on the last read, the loops go on")
                return False
            if mode is None and read + 1 < self.CAP_READS:
                self.sleep(self.CAP_WAIT_S)
                continue
            self.cap_why = self.CAP_WHY["over" if mode is False else "mode"]
            return True
        self.cap_why = self.CAP_WHY["spend"]
        return True

    def cap_note(self, line: str) -> None:
        """One line, once per driver, for an unreadable read that open mode lets pass."""
        said = self.__dict__.setdefault("cap_said", set())  # a test builds a Driver without __init__
        if line not in said:
            said.add(line)
            self.out(f"Project {self.p.id}: {line}.")

    def prepare(self) -> str | None:
        """Clone at the first start and install the hook. None, or the fixed word of what went wrong."""
        if not (self.root / ".git").exists():
            if self.fetch is not None and pj.public_problems(self.p, self.fetch):
                return "repo_not_public"
            try:
                self.home.mkdir(parents=True, exist_ok=True)
            except OSError:
                return "home_not_made"
            if not self.clone(self.p.repo, str(self.root)):
                return "clone_failed"
        try:  # the personal files of the seed (deploy/seed.py): absent ones only, never over a file that is there
            seed.place(self.home, self.root, self.out, self.p.id, git=lambda *a: self.git(str(self.root), *a),
                       token_ok=agents.cooperative_container(self.environ))  # n53: the word is set only for the admin's project (deploy/container.py child_environ)
        except OSError:
            self.out(f"project {self.p.id}: the seed could not be placed. The slice goes on.")
        self.recheck_amendments()
        self.rules_line()
        if not safety.install_hook(self.root, self.p.kind, TOOL, repo=self.p.repo):
            return "hook_not_installed"
        return None

    def rules_line(self) -> None:
        """G-0716n (guide G-0409 note 4): the boot line `Rules: N rules, K only in the owner copy`, said after the seed. N and K come from the
        rules.yaml on the root and the tracked template of the repo (`git show HEAD:rules.yaml`); no rule text is ever printed. A fault here never
        stops the slice."""
        try:
            from umwayi import rulesdiff
            shown = self.git(str(self.root), "show", "HEAD:rules.yaml")
            template = shown.stdout if shown.returncode == 0 else None
            self.out(f"Project {self.p.id}: " + rulesdiff.boot_line(rulesdiff.read_text(self.root / "rules.yaml"), template))
        except Exception:  # noqa: BLE001
            pass

    def recheck_amendments(self) -> None:
        """G-0715k (E41-45, Q-1668): after the seed, each amendment marked applied is checked against rules.yaml (`amend.recheck_applied`).
        One line every slice. A fault here never stops the slice."""
        try:
            from deploy import researchstep
            amend.recheck_applied(self.root, self.today(), out=lambda line: self.out(f"Project {self.p.id}: {line}"), ensure=researchstep.ensure)
        except Exception:  # noqa: BLE001
            self.out(f"Project {self.p.id}: Amendments applied: not checked (the check stopped by an unexpected error).")

    def warm_opencode(self, warm=None) -> int:
        """G-0468 (e2e ten): the OpenCode warm up ran in the container BEFORE this driver's seed step had placed and rewritten
        agents.yaml, and said `agents.yaml not readable`. It runs here, right after `prepare`, and reads the file the slice uses.
        Only when the container asked (`WARM_ENV`); a failure never stops a slice. Returns how many agents were warmed."""
        if self.environ.get(WARM_ENV) != "1":
            return 0
        try:
            from deploy import container
            done = (warm or container.warm_opencode_agents)(self.p, self.out, direct=True)
            if warm is None:
                container.check_agent_models(self.p, self.out)  # G-0483: a log line only, the files stay as they are
            return done
        except Exception:  # noqa: BLE001
            return 0

    def signin_marks(self, marks=None, probe_of=None) -> list:
        """G-0605 (e2e28): the container's sign-in marks ran before the seed step, with no readable agents.yaml, so no CLI was probed. They run
        here, right after `warm_opencode`, with the early states of the container (`SIGNIN_ENV`, names and booleans) and the real probe,
        direct (this driver is the project user). Only when the container asked; a failure never stops a slice. Returns the marked CLIs."""
        word = self.environ.get(SIGNIN_ENV)
        if word is None:
            return []
        try:
            from deploy import container
            env = dict(self.environ)
            env[container.PROBE_ENV] = "1"
            probe = (probe_of or container.signin_probe)(self.p, env, shutil.which, direct=True)
            early = container.signin_states_of(word)
            heard = []  # G-0714e (Q-1612): the `Sign-in check` lines of this pass, for the one line with the final state of each helper

            def hear(line=""):
                heard.append(str(line))
                self.out(line)
            got = (marks or container.signin_marks)(self.p, early, hear, probe=probe, environ=env, direct=True, said=early if self.environ.get(SIGNIN_SAID_ENV) != "0" else None)  # G-0674b (B3): the early pass said these lines
            result = self.signin_result_line(heard)
            if result:
                self.out(result)
            return got
        except Exception:  # noqa: BLE001
            return []

    SIGNIN_LINE = re.compile(r"Sign-in check: ([a-z][a-z0-9-]{1,30}) (signed in|not signed in|not known|switched off|out of free usage)")

    def signin_result_line(self, lines) -> str:
        """G-0714e (Q-1612, e2e39: the start line counted hermes working and the probe then said `not known`): one line after the probes with the final
        state of each helper that a `Sign-in check` line named, grouped by state. Empty when no such line was said. Never raises."""
        try:
            groups = {}
            for line in lines:
                m = self.SIGNIN_LINE.search(line)
                if m:
                    word = "out of usage" if m.group(2) == "out of free usage" else m.group(2)
                    groups.setdefault(word, [])
                    if m.group(1) not in groups[word]:
                        groups[word].append(m.group(1))
            if not groups:
                return ""
            return f"Project {self.p.id}: Sign-in result after the probes: " + "; ".join(f"{w} ({', '.join(c)})" for w, c in groups.items()) + "."
        except Exception:  # noqa: BLE001
            return ""

    def signin_watch(self, fresh=False, probe_of=None, watch=None) -> dict:
        """G-0647 (owner, 2026-12-25): the sign in flow after the marks: tell the owner once per helper, read a `done` or `skip` answer, probe
        a signed out helper again and draw it again when the probe passes (`deploy/signinwatch.py`). `fresh`: the marks just probed, so no
        probe runs in this step. Cheap, never raises, never blocks the loop."""
        try:
            from deploy import container, signinwatch
            env = dict(self.environ)
            env[container.PROBE_ENV] = "1" if container.probing_on(self.environ) else env.get(container.PROBE_ENV, "0")
            probe = (probe_of or container.signin_probe)(self.p, env, shutil.which, direct=True) or (lambda cli: None)
            by_cli = signinwatch.agents_by_cli(self.root)
            now = time.time()
            return (watch or signinwatch.step)(self.root, str(self.home / signinwatch.STATE_FILE), self.environ, now, probe, self.out,
                                               post=self.post, fetch=getattr(self, "reply_fetch", None), home=self.p.home,
                                               just_checked=tuple(by_cli) if fresh else ())
        except Exception:  # noqa: BLE001
            return {}

    def _behind_count(self) -> int:
        """How many slices in a row the root care step left the root behind, from a small file of the home."""
        try:
            data = json.loads((self.home / ROOT_BEHIND_FILE).read_text(encoding="utf-8"))
            count = data.get("count", 0) if isinstance(data, dict) else 0
            return count if isinstance(count, int) and count >= 0 else 0
        except (OSError, ValueError):
            return 0

    def _note_behind(self, why: str) -> int:
        """Remember one more slice in a row behind, and escalate the second one in a row to the trouble log, plus
        extra printed lines. It is said once for a streak: the third slice behind and each one after it only count.
        A failure here never stops the slice. Returns the new count."""
        try:
            count = self._behind_count() + 1
        except (OSError, ValueError):
            count = 1
        try:
            self.home.mkdir(parents=True, exist_ok=True)
            fsutil.atomic_write(self.home / ROOT_BEHIND_FILE, json.dumps({"count": count, "why": why}).encode("utf-8"))
        except OSError:
            pass
        if count != 2:
            return count  # the first stay only counts; from the third on the streak was said already, once
        self.out(f"Project {self.p.id}: the root stayed behind twice in a row ({why}). A person has to look.")
        self.out(f"Project {self.p.id}: the loop still starts on the old main. Fix the root by hand.")
        self._trouble_behind()
        try:
            # LOGBOOK.md is written only where git ignores it in the root. Elsewhere the new file would itself be a
            # change that is not committed, and the root care step would then refuse every later fast forward.
            if self.git(str(self.root), "check-ignore", "--quiet", logbook.LOGBOOK_NAME).returncode != 0:
                return count
            logbook.append(self.root, logbook.Entry(
                shadow.log_today(self.root, self.today()), "umwayi deploy",
                f"Root behind of project {self.p.id}: the root was not fast forwarded twice in a row ({why})",
                "the root care step left the root as it was, so the loop builds on an old main",
                "Nothing else was changed by this entry."))
        except Exception:  # noqa: BLE001
            pass
        return count

    def _trouble_behind(self) -> None:
        """One fixed word in the root's trouble log for a root behind twice in a row. No queue row: an uncommitted
        queue.md would hold the root back at the next slice. Written here and not through trouble.report because the
        shared kinds list has no word for a root behind; the word is fixed and carries no path or message."""
        line = f"{self.today()} {time.strftime('%H:%M:%SZ', time.gmtime())} root_behind\n".encode("ascii")
        try:
            (self.root / ".umwayi").mkdir(parents=False, exist_ok=True)
            flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
            fd = os.open(self.root / trouble.LOG_REL, flags, 0o600)
            try:
                if os.fstat(fd).st_size + len(line) <= trouble.MAX_BYTES:
                    os.write(fd, line)
            finally:
                os.close(fd)
        except OSError:
            pass

    def _clear_behind(self) -> None:
        """The root moved to main: the streak behind is over."""
        try:
            fsutil.atomic_write(self.home / ROOT_BEHIND_FILE, json.dumps({"count": 0}).encode("utf-8"))
        except OSError:
            pass

    def care_root(self) -> bool:
        """At every slice start: a clean root is fast forwarded to the current main of origin, so the loop builds on it.
        Only a fetch and a fast-forward-only merge touch the root. Anything else (a run that is going, a change not
        committed, a history that diverged, a git call that fails or raises) leaves the root as it was, prints one line
        that says why, and never stops the slice. The second slice in a row behind is escalated to the trouble log.
        True when the root is at the main of origin after the step."""
        try:
            # Q-0939: the driver's own state folder is never a change of the root. Written to the root's own
            # `.git/info/exclude`, so it is local and never committed; a root with no `.git` is left alone.
            seed._exclude(self.root, [".umwayi/"])
            from umwayi import goalsync
            if goalsync.helper_run_going(str(self.root)):  # Q-0505: a run the goal locks miss moves no file under the helper
                self.out(f"Project {self.p.id}: the root was not fast forwarded: another umwayi run holds the run lock.")
                self._note_behind("another umwayi run holds the run lock")
                return False

            def git(*args):
                return self.git(str(self.root), *args)
            status = git("status", "--porcelain")
            if status.returncode != 0:
                self.out(f"Project {self.p.id}: the root was not fast forwarded: its state could not be read.")
                self._note_behind("its state could not be read")
                return False
            changed = [line for line in status.stdout.splitlines() if line.strip()]
            if any(line not in (f" M {READING_FILE}", f" M {MAIN_GOAL_FILE}", f"?? {MAIN_GOAL_FILE}") for line in changed):
                self.out(f"Project {self.p.id}: the root was not fast forwarded: it has changes that are not committed.")
                self._note_behind("it has changes that are not committed")
                return False
            # a new credit reading alone (the owner writes it every two days) no longer holds the root on an old main,
            # and neither does the owner's main goal file, new or added to:
            # a fast-forward-only merge keeps the changed file, and git refuses by itself when main changed it too.
            # --no-autostash: with `merge.autostash` set, git would not refuse; it would move and could leave a conflict.
            if git("fetch", "--quiet", "origin", "main").returncode != 0:
                self.out(f"Project {self.p.id}: the root was not fast forwarded: main could not be fetched.")
                self._note_behind("main could not be fetched")
                return False
            if git("merge", "--ff-only", "--no-autostash", "--quiet", "FETCH_HEAD").returncode != 0:
                ancestor = git("merge-base", "--is-ancestor", "HEAD", "FETCH_HEAD").returncode
                if ancestor == 1:
                    why = "its history differs from main"
                elif ancestor == 0 and changed:
                    why = "git refused to move past its changes that are not committed"
                else:
                    why = "git refused the fast forward"
                self.out(f"Project {self.p.id}: the root was not fast forwarded: {why}.")
                self._note_behind(why)
                return False
            self._clear_behind()
            return True
        except Exception:  # noqa: BLE001  caring for the root never stops a slice
            self.out(f"Project {self.p.id}: the root was not fast forwarded: a git call failed.")
            try:
                self._note_behind("a git call failed")
            except Exception:  # noqa: BLE001
                pass
            return False

    # ---- the driver's own code (the owner, 2026-12-12: "does the command pull umwayi-os latest main before starting?")

    def code_head(self) -> str | None:
        """The commit the root is at, when this driver's own code was loaded from the root (the self build); else None.
        The driver fast forwards the root at every slice start, but Python loaded the driver's modules once, at the
        start: after a pull the files are new and the running driver is still the old one."""
        try:
            if self.code_root != self.root.resolve():
                return None
            p = self.git(str(self.root), "rev-parse", "HEAD")
            head = p.stdout.strip() if p.returncode == 0 else ""
            return head if re.fullmatch(r"[0-9a-f]{40}", head) else None
        except Exception:  # noqa: BLE001
            return None

    def new_code(self) -> bool:
        """True when the root moved to another commit since `keep` started: this process runs older code than the
        root holds."""
        head = self.code_head()
        return self.started_head is not None and head is not None and head != self.started_head

    # ---- old plans (they only ever stop a goal, with the same `goal stop` as the stale goals below)

    def old_plans(self) -> list:
        """Goals whose plan still waits for approval although a goal with a higher number was approved since, in id
        order. The owner, or the panel, chose later work; such a plan is rarely the one to build, and the panel would
        still vote on it, and a plan that waits keeps the loop from planning anything else."""
        from umwayi import goalstate as gs
        plans = rootstate.read(self.root, self.today()).plans
        if not plans:
            return []
        # G-0420: a goal id is `G-` then an optional side letter (Modal makes `G-M0011`) then digits. The numbers of one side are
        # compared with each other only: a plan of another side is never called old for a goal that side did not approve.
        def key(name):
            m = re.fullmatch(r"G-([A-Za-z]*)(\d+)", name) if isinstance(name, str) else None
            return (m.group(1), int(m.group(2))) if m else None
        newest = {}
        for name in gs.list_goals(self.root):
            try:
                k = key(name)
                if k is not None and gs.read_goal(self.root, name).get("approved"):
                    newest[k[0]] = max(newest.get(k[0], -1), k[1])
            except Exception:  # noqa: BLE001
                continue
        old = [g for g in plans if key(g) is not None and key(g)[1] < newest.get(key(g)[0], -1)]
        old = sorted(old, key=lambda g: (key(g)[0], key(g)[1]))
        # G-0681e (e2e33 A8): a plan younger than OLD_PLAN_GRACE_DAYS days is not stopped without a vote (its planning run was spent): it stays in the
        # queue of the panel, which votes in goal order, so it comes after the newer plans (a lower priority). A plan with no known day is stopped as before.
        today, kept = datetime.date.fromisoformat(self.today()), []
        for goal in list(old):
            day = rootstate.created_day(self.root, goal)
            if day is not None and (today - day).days <= OLD_PLAN_GRACE_DAYS:
                old.remove(goal)
                kept.append(goal)
        self.kept_old_plans = kept
        return old

    def unplanned_goals(self) -> list:
        """G-0525: goals that are not stopped, not refused and not approved, hold no plan, and were made more than NO_PLAN_DAYS
        days ago, in id order. A planning run that was cut (a slice end, a crash) leaves such a goal. It holds the queue row it was
        planned from as `in work` for ever and keeps Boot from starting, so the panel stops it; its row is then planned again
        (a stopped plan counts as one of the 6 rounds of goal creation). Reads only; an unreadable goal is left."""
        from umwayi import goalstate as gs
        today, out = datetime.date.fromisoformat(self.today()), []
        for name in gs.list_goals(self.root):
            try:
                g = gs.read_goal(self.root, name)
            except Exception:  # noqa: BLE001
                continue
            if g.get("stopped") or g.get("refused") or g.get("approved") is not False or g.get("plan") is not None:
                continue  # `approved` is False in a goal umwayi made; a record without the word is not judged
            day = rootstate.created_day(self.root, name)
            if day is not None and (today - day).days > NO_PLAN_DAYS:
                out.append(name)
        return out

    def stop_old_plans(self) -> list:
        """Before the loop: stop at most MAX_OLD_PLANS old plans (`old_plans`) with umwayi's own `goal stop`, one logbook entry
        each. A stop only makes things safer. A stopped goal cannot be started again; its text stays, so the owner can
        start a new goal with it. An error is one
        printed line and never keeps the slice from starting. Returns the ids that were stopped."""
        stopped = []
        try:
            unplanned = self.unplanned_goals()  # G-0525
            olds = self.old_plans()
            if getattr(self, "kept_old_plans", None):  # G-0681e (e2e33 A8): one fixed line; the plan goes to the vote after the newer ones
                self.out(f"Project {self.p.id}: {len(self.kept_old_plans)} old plan(s) kept for the panel's vote at a lower priority, not stopped "
                         f"(a goal with a higher number was approved; each is stopped only if it still waits after {OLD_PLAN_GRACE_DAYS} day): "
                         f"{', '.join(self.kept_old_plans)}.")
            for goal in (olds + unplanned)[:MAX_OLD_PLANS]:
                try:
                    if not self.goal_stop(str(self.root), goal):
                        continue
                except Exception:  # noqa: BLE001
                    continue
                stopped.append(goal)
                if goal in unplanned:
                    self.out(f"Project {self.p.id}: goal {goal} had no plan for more than {NO_PLAN_DAYS} day, so the panel stopped it.")
                else:  # G-0660: the reason of an old plan, in a line of its own (e2e30 read1 #17)
                    self.out(f"Project {self.p.id}: goal {goal} had a plan that waited for approval, and a goal with a higher number was approved since, so the panel stopped it.")
                try:
                    logbook.append(self.root, logbook.Entry(
                        shadow.log_today(self.root, self.today()), "umwayi deploy",
                        f"Old plan stop of project {self.p.id}: goal {goal} was stopped",
                        (f"it had no plan for more than {NO_PLAN_DAYS} day; it was stopped with umwayi goal stop" if goal in unplanned else
                         "its plan still waited for approval and a goal with a higher number was approved since; "
                         "it was stopped with umwayi goal stop"),
                        "Nothing else was changed by this entry."))
                except Exception:  # noqa: BLE001
                    pass
        except Exception as e:  # noqa: BLE001  G-0384 (Q-1117): the class only, never the text
            self.out(f"Project {self.p.id}: old plans could not be looked for (fault {type(e).__name__}).")
        if stopped:
            self.out(f"Project {self.p.id}: {len(stopped)} old plan(s) that were never approved were stopped: {', '.join(stopped)}.")
        return stopped

    # ---- stale goals

    def stale_goals(self) -> list:
        """Goals that are not stopped, have a stopped or failed task and no logbook event for STALE_DAYS days, in id order.
        A goal with no logbook event is aged from its creation time; when that cannot be read it is not stale.
        Raises when the root or the logbook cannot be read."""
        tasks = rootstate.read(self.root, self.today()).tasks
        if tasks is None:
            raise ValueError("goals not readable")
        bad = {g for (g, _t), s in tasks.items() if s in ("stopped", "failed")}
        if not bad:
            return []
        last = {}
        for e in logbook.read_checked(self.root):
            for g in _GOAL_ID.findall(f"{e.added} {e.checked}"):
                if g in bad and e.date > last.get(g, ""):
                    last[g] = e.date
        today = datetime.date.fromisoformat(self.today())
        stale = []
        for g in sorted(bad):
            day = datetime.date.fromisoformat(last[g]) if g in last else rootstate.created_day(self.root, g)
            if day is not None and (today - day).days >= STALE_DAYS:
                stale.append(g)
        return stale

    def _trouble(self, word: str) -> None:
        """One line of `.umwayi/trouble.log` for an error of the stale goal stop: a fixed word of `trouble.KINDS`, never
        the error's own text. No queue row: an uncommitted queue.md would hold the root back at the next slice."""
        trouble.report(self.root, word, self.today(), queue=False)

    def stop_stale(self) -> list:
        """Stop at most MAX_STOPS stale goals with umwayi's own `goal stop`, and no other goal command. Returns the
        ids that were stopped. A goal that cannot be stopped is left and the next one is tried."""
        stopped = []
        for goal in self.stale_goals()[:MAX_STOPS]:
            try:
                done = self.goal_stop(str(self.root), goal)
            except Exception:  # noqa: BLE001
                done = False
            if not done:
                self._trouble("stale_stop_failed")
                continue
            stopped.append(goal)
            try:
                logbook.append(self.root, logbook.Entry(
                    shadow.log_today(self.root, self.today()), "umwayi deploy",
                    f"Stale goal stop of project {self.p.id}: goal {goal} was stopped",
                    f"the goal had a stopped or failed task and no logbook event for {STALE_DAYS} days; "
                    "it was stopped with umwayi goal stop",
                    "Nothing else was changed by this entry."))
            except Exception:  # noqa: BLE001  the stop itself is already recorded by umwayi
                self._trouble("stale_stop_failed")
        return stopped

    def clear_worktrees(self, goals) -> tuple:
        """Remove the worktree of each task of the stopped goals when it is clean: `git worktree remove`, never a force
        flag. One with uncommitted changes, or one git refuses, is kept. (removed, kept)."""
        from umwayi import goalgit as gg, goalstate as gs
        removed = kept = 0
        for goal in goals:
            for task in gs.list_tasks(self.root, goal):
                try:
                    path = gg.worktree_path(gg.real_root(self.root), goal, task)
                except ValueError:
                    self._trouble("stale_worktree_failed")
                    continue
                if not os.path.lexists(path):
                    continue
                status = self.git(str(path), "status", "--porcelain")
                if status.returncode != 0:
                    self._trouble("stale_worktree_failed")
                    kept += 1
                elif status.stdout.strip():  # uncommitted work is kept: that is no error
                    kept += 1
                elif self.git(str(self.root), "worktree", "remove", str(path)).returncode == 0:
                    removed += 1
                else:
                    self._trouble("stale_worktree_failed")
                    kept += 1
        return removed, kept

    def care_goals(self) -> None:
        """Before the loop: stop the stale goals, tell the owner in one line, remove the clean worktrees of the stopped goals.
        An error in the stop, worktree or notify step is one line in trouble.log (`_trouble`) and never keeps the slice
        from starting."""
        stopped, removed = [], 0
        try:
            stopped = self.stop_stale()
        except Exception as e:  # noqa: BLE001
            self._trouble("stale_stop_failed")
            self.out(f"Project {self.p.id}: stale goals could not be stopped ({budget.cause_of(e)}).")  # G-0716w (E43-03, Q-1732): the type and the first 120 characters of a UmwayiError, never an entry
        try:
            removed = self.clear_worktrees(stopped)[0] if stopped else 0
        except Exception:  # noqa: BLE001
            self._trouble("stale_worktree_failed")
            self.out(f"Project {self.p.id}: worktrees of stopped goals could not be removed.")
        if not stopped:
            return
        self.out(f"Project {self.p.id}: {len(stopped)} stale goal(s) stopped, {removed} worktree(s) removed.")
        try:
            message = notify.stale(self.p.id, self.today(), stopped, removed)
            if message is None:
                return
            sent = notify.send(message, self.environ, **({} if self.post is None else {"post": self.post}))
            failed = not sent and notify.has_topic(self.environ)  # with no topic set nothing is meant to be sent
        except Exception:  # noqa: BLE001
            failed = True
        if failed:
            self._trouble("stale_notify_failed")
            self.out(f"Project {self.p.id}: the owner could not be told.")

    # ---- the loop child

    def note_line(self, line) -> None:
        """G-0705e: read one line of a loop, the review lane or the panel for the slice end lines: the runs with their UU (Q-1450), the seconds each
        lane was busy (Q-1442), and the asks of each vote (Q-1459). A line of another shape adds nothing; this never raises."""
        try:
            text = str(line)
            if "Loop: " in text and " ended after " in text:
                if len(self.run_log) < MAX_RUN_ROWS:
                    self.run_log.extend(budget.run_rows(text))
                m = LANE_END.search(text)
                if m:
                    self.lane_busy[m.group(2)] += int(m.group(1))
        except Exception:  # noqa: BLE001
            pass

    def note_amend(self, text) -> None:
        """G-0714e (Q-1617): count one amendment lane line (`deploy/amendlane.py` fixed texts) as filed, voted, refused, no seat, hard list or failed.
        A line is counted once per amendment and kind. Never raises."""
        try:
            aid = AMEND_LINE.search(text).group(1)
            if " proposed for rule " in text:
                kind = "filed"
            elif "refused by the hard list" in text:
                kind = "hard"
            elif "did not finish" in text:
                kind = "no_seat" if AMEND_NO_SEAT.search(text) else "failed"
            elif "the panel voted, result " in text:
                kind = "refused" if "result refused" in text else "voted_other"
            else:
                return
            seen = self.__dict__.setdefault("_amend_seen", set())
            if (aid, kind) not in seen or aid == "A-????":
                seen.add((aid, kind))
                self.amend_counts[kind] += 1
                if kind in ("refused", "voted_other"):
                    self.amend_counts["voted"] += 1
        except Exception:  # noqa: BLE001
            pass

    def roster_lines(self) -> list:
        """G-0714e (Q-1616, guide G-0406 proof 1): `Judge roster: N agents of M helpers, K outside the projects.json panel.` once per slice, and the seat
        counter of the slice: no vote seated one agent twice (`shadow.note_seats` counts it when the draw is made). Never raises: no line on a fault."""
        out = []
        try:
            names = list(self.judge_names())
            helpers = {p for p in shadow.platforms_of(self.root, names) if p}
            outside = [n for n in names if n not in set(self.p.panel)]
            out.append(LINE_ROSTER % (len(names), len(helpers), len(outside)))
        except Exception:  # noqa: BLE001
            pass
        try:
            from deploy import judgeslice
            got = judgeslice.tallies(self.root)
            seated, twice = got.get("seated", 0), got.get("twice", 0)
            out.append(LINE_SEATS % seated if not twice else LINE_SEATS_TWICE % (seated, twice))
        except Exception:  # noqa: BLE001
            pass
        return out

    def amend_none_line(self) -> str:
        """G-0714e (Q-1617, guide G-0406 proof 5): when no amendment is applied, the line says why, with the counts of the lane's lines:
        `Amendments applied: none (voted 3: refused 2, no seat 1; nothing filed).`"""
        c = getattr(self, "amend_counts", None) or {}
        voted = c.get("voted", 0)
        why = [f"{word} {c[key]}" for word, key in (("refused", "refused"), ("voted and not applied", "voted_other"), ("no seat", "no_seat"),
                                                    ("failed", "failed"), ("hard list", "hard")) if c.get(key)]
        filed = f"filed {c['filed']}" if c.get("filed") else "nothing filed"
        return f"{LINE_APPLIED_NONE} (voted {voted}" + (": " + ", ".join(why) if why else "") + f"; {filed})."

    def note_vote(self, line) -> None:
        """G-0705e (Q-1459): one `Panel vote of ...; N asks` line adds N asks and one vote to this slice's count. Every line the driver prints passes here,
        the review lane's lines too (`_read` prints them). Never raises."""
        try:
            text = str(line)
            if SAME_PLATFORM_LINE in text:
                self.same_platform_votes += 1  # G-0709p2 (G-0402 ask 4)
            if AMEND_LINE.search(text):  # G-0714e (Q-1617): what the amendment lane did, counted from its own fixed lines
                self.note_amend(text)
            if "Panel vote of " in text:
                m = VOTE_LINE.search(text)
                if m:
                    self.vote_asks += int(m.group(1))
                    self.vote_count += 1
        except Exception:  # noqa: BLE001
            pass

    def _read(self, proc, tail):
        for line in proc.stdout:
            line = line.rstrip("\n")
            tail.append(line)
            self.tail.append(line)
            self.note_line(line)
            if "did not start (main_behind_origin)" in line:  # G-0724a (E49-04): the tick looks at main once; the repeats of this line are said once
                self._behind_seen = True
                if not self._said_once(("behind_line", line.split("(main_behind_origin)")[0][-60:])):
                    continue
            if not self.__dict__.setdefault("_quiet", quietlog.Quiet()).show(line):  # Q-1826 (E49-20): a line that says the same again is counted, not printed
                continue
            seat = SEAT_LINE.search(line)
            if seat and (seat.group(1) in self.seat_counts or len(self.seat_counts) < MAX_SEAT_LINES):
                self.seat_counts[seat.group(1)] += 1
            self.out(f"[{self.p.id}] {line}")

    def _end(self, proc):
        for sig in (signal.SIGTERM, signal.SIGKILL):
            if proc.poll() is not None:
                return
            try:
                os.killpg(proc.pid, sig)
            except (ProcessLookupError, PermissionError):
                pass
            end = self.mono() + TERM_GRACE_S
            while proc.poll() is None and self.mono() < end:
                self.sleep(1)

    def _end_all(self, procs):
        """Q-1873 (e2e51: the cut ended two loops one after the other, 30 s each, and a loop that did not answer made the slice end 2): SIGTERM
        goes to every loop that still runs at the same moment, then one shared TERM_GRACE_S, then SIGKILL to those that are left (Kubernetes
        sends SIGTERM to all containers of a pod together and waits one grace period)."""
        for sig in (signal.SIGTERM, signal.SIGKILL):
            live = [p for p in procs if p.poll() is None]
            if not live:
                return
            for p in live:
                try:
                    os.killpg(p.pid, sig)
                except (ProcessLookupError, PermissionError):
                    pass
            end = self.mono() + TERM_GRACE_S
            while any(p.poll() is None for p in live) and self.mono() < end:
                self.sleep(1)

    def _say_unended(self, kids):
        """Q-1873: at the cut, one line for each loop that has not ended, with the last line it printed. Never raises."""
        try:
            for i, (proc, tail, _reader) in enumerate(kids, 1):
                if proc.poll() is None:
                    last = tail[-1] if tail else "(no line)"
                    self.out(f"Project {self.p.id}: loop {i} of {len(kids)} did not end; its last line: {str(last)[:300]}")
        except Exception:  # noqa: BLE001
            pass

    def _collect_research(self) -> None:
        """G-0657: the research step for the project's main goal text, before the loops start (a plan and a build carry the
        stored research). It never stops a slice; with UMWAYI_RESEARCH=0 it does nothing."""
        try:
            from deploy import maingoal, researchstep
            text = (self.root / maingoal.FILE).read_text(encoding="utf-8") if (self.root / maingoal.FILE).is_file() else ""
            if text:
                today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
                researchstep.ensure(self.root, maingoal._research_topic(text), today,
                                    out=lambda line: self.out(f"[{self.p.id}] {line}"), environ=self.environ)
        except Exception:  # noqa: BLE001
            pass

    def _start(self, env, argv=None):
        stop = getattr(self, "_loop_deadline", None)
        if stop is not None:  # G-0501: the loop does not start a build it has no time to finish (MIN_BUILD_START_S there)
            env = dict(env, **{LEFT_ENV: str(max(0, int(stop - self.mono())))})
        try:
            env = dict(env, UMWAYI_PROXY_CAPS="no call cap (only the 5 percent stop and the upstream limit)")  # G-0698b: the loop prints the caps (umwayi/loopspend.py); G-0706a: there is none by default
        except Exception:  # noqa: BLE001  a notice never stops a slice
            pass
        env = dict(env, PYTHONUNBUFFERED="1")  # G-0672p (B36, e2e28: many lines shared one stamp): the child's lines come as it prints them, so `_read` stamps each at its own time
        proc = self.spawn(argv or loop_argv(str(self.root)), env)
        tail = collections.deque(maxlen=KEPT_LINES)
        reader = threading.Thread(target=self._read, args=(proc, tail), daemon=True)
        reader.start()
        return [proc, tail, reader]

    def _builds_truly_ended(self, kids) -> bool:
        """True when every build loop (all but the last, planning kid) genuinely ended.

        A build that exited 3 with the restart line is started again, so it never ends the plan
        lane, even past the restart rate cap, where a later look starts it. A build that exited 3
        whose reader thread is still going may still print the restart line, so it counts as
        possibly restartable until its output is fully read. Only an exit the restart step would
        never take ends the plan lane."""
        for proc, tail, reader in kids[:-1]:
            if proc.poll() is None:
                return False
            if proc.poll() == 3 and (any(RESTART_MARK in line for line in tail) or reader.is_alive()):
                return False
        return True

    def once(self, deadline, drain_at, restarts=0) -> tuple:
        """The loop children of one slice: `loops` of them side by side, each on its own goal (a task has one
        supervisor, so two loops never build the same task). A child that asks to be started again is, while nothing
        asked for a drain. (the worst exit code, the fixed word of why it was drained or cut or None, restarts)."""
        env = dict(self.environ, PYTHONPATH=TOOL, PYTHONDONTWRITEBYTECODE="1")
        env["UMWAYI_PROJECT_KIND"] = self.p.kind  # umwayi/blocklist.py: a hackathon project with no blocklist pushes nothing
        env["UMWAYI_CLAIM"] = "1"  # G-0352: umwayi/goalclaim.py claims a goal on the remote first (a word, never a value)
        env["UMWAYI_SLICE_SECONDS"] = str(int(self.slice_s))  # G-0711b (E38-53): umwayi/gapfeed.row_slice_seconds parks a gap row after 2 slices
        env[finish.FILE_ENV] = str(self.home / FINISH_FLAG)  # G-0723a: the loops look at this file in every pass (finish mode)
        env["UMWAYI_QUEUE_SIDE"] = "M"  # G-0351: rows made on Modal read Q-M0969 (umwayi/taskqueue.py side_letter)
        env["UMWAYI_SEATS"] = "1"  # G-0332: umwayi/goalrun.py seats the builders (a word, never a value; docs/builder-seats.md)
        env.pop("UMWAYI_GUIDES", None)  # only the project's own list reaches the loop
        if getattr(self.p, "guides", ()):
            env["UMWAYI_GUIDES"] = ",".join(self.p.guides)  # umwayi/goalloop.py: the guides take turns
        # The owner, 2026-12-13: with `lanes` the project's loops only build and one more loop only plans, side by side
        # (umwayi/goalloop.py reads the lane). Without it no lane is named and each loop does both in turn, as before.
        lanes = getattr(self.p, "lanes", False) is True
        env.pop(LANE_ENV, None)
        env.pop(LOOP_ENV, None)
        count = getattr(self.p, "loops", 1)
        # G-0564: each loop has a name, its lane and its number (build-1, build-2, plan-1), said in its start line and in the
        # task start lines, so the five minute digest tells the loops of one project apart. A word and a number only.
        word = "build" if lanes else "loop"
        envs = [dict(env, **({LANE_ENV: "build"} if lanes else {}), **{LOOP_ENV: f"{word}-{i + 1}"}) for i in range(count)]
        if lanes:
            envs.append(dict(env, **{LANE_ENV: "plan", LOOP_ENV: "plan-1"}))
        self._loop_deadline = deadline
        self._collect_research()  # G-0657: research is stored before a loop plans or builds
        self.__dict__.pop("_catch_said", None)  # G-0724a: the lines about main are said once for each reason in a slice
        self._behind_seen = False
        kids = [self._start(e) for e in envs]
        for e in envs:
            self.out(f"[{self.p.id}] Loop {e[LOOP_ENV]} started")
        begun = self.mono()  # G-0468: the loop's own time in this slice, for its guaranteed share
        codes, why, tick, plan_asked = [], None, 0, False
        recent = []  # when the loops were started again in this slice (RESTART_WINDOW_S)
        watch = {}  # the watchdog's memory: the last mark and when it was first seen (`stuck`)
        try:
            while any(k[0].poll() is None for k in kids):
                self.sleep(1)
                tick += 1
                if tick % PANEL_LOOK_S == 0:
                    self.merge_watch()  # G-0717x: a green pull request with two accepts is told to the merge step at once
                    self.watch_merged()  # G-0724a (E49-08): a merge made by anyone is recorded within this pass
                    if getattr(self, "_behind_seen", False):  # G-0724a (E49-04): a plan lane refused for main_behind_origin: main follows origin once, the lane starts on it
                        self._behind_seen = False
                        self.catch_up_main("the planning run waits for main")
                if why is None:
                    if self.stop_asked():
                        why = "stop_flag"
                    elif self.finish_mode() and tick % FINISH_LOOK_S == 0 and self.finish_tick():
                        why = "finish_cap" if getattr(self, "_finish_capped", False) else "finish_empty"
                    elif self.mono() >= drain_at and not self.hold_drain(deadline):  # G-0702f (E36-53): not while a fix try is ready and can finish
                        why = "slice_end"
                    elif tick % 60 == 0 and self.over_cap():
                        why = "daily_cap"
                    elif tick % WATCHDOG_LOOK_S == 0 and self.stuck(watch):
                        why = "watchdog"
                        self.out(f"Project {self.p.id}: nothing moved for {WATCHDOG_S // 60} minutes and no task is being "
                                 "built. The loop ends after the work in hand and is started again.")
                    # G-0568: no branch for `fix_wanted` here. A fix try runs on its task's own worktree beside the loops (the shared
                    # run lock and its task lock), so it no longer ends them; `start_wanted_fix` starts it in the review lane and after the slice.
                    elif lanes and (tick % PANEL_LOOK_S == 0 or tick == PANEL_FIRST_LOOK_S):
                        if not self.review_going() and self.panel_work():
                            if self.review_beside(env):
                                self._review_starts = getattr(self, "_review_starts", 0) + 1  # G-0618: each start is its own pass, said as such
                                self.out(f"Project {self.p.id}: the panel has something to do (review pass {self._review_starts} of this slice). "
                                         "It acts now, in the review lane, while the loops go on.")
                            else:  # the review lane cannot be started: as without lanes, the loops end and the panel acts
                                why = "panel_work"
                    elif tick % PANEL_LOOK_S == 0 and self.loop_interrupted(self.mono() - begun):
                        why = "panel_work"
                        if self._work_kind == "pull" and self._work_pr is not None:  # G-0483: the proof of the interrupt, one line
                            self.out(f"Loop: interrupted for pull request #{self._work_pr} "
                                     f"({'checks finished' if self._work_done else 'checks still run, read meanwhile'})")
                        self.out(f"Project {self.p.id}: the panel has something to do (a pull request whose checks ended, "
                                 "or a plan or a question that waits). The loop ends after the work in hand, the panel "
                                 "acts, and the next slice starts.")
                    if why is not None:
                        self.out(LINE_END_ASKED.format(word=why if why != "daily_cap" else f"daily_cap ({self.cap_why})", used=int(self.mono() - begun), left=max(0, int(deadline - self.mono()))))
                        for proc, _tail, _reader in kids:
                            try:
                                proc.send_signal(signal.SIGUSR1)  # to the loop only: its children go to their own end
                            except (ProcessLookupError, PermissionError):
                                pass
                if (why == "slice_end" and lanes and tick % PANEL_LOOK_S == 0 and not self.review_going() and self.idle_vote_due(deadline)
                        and self.review_beside(env)):  # G-0711a (E38-41): after the end ask no build fits, the idle lanes' time goes to a plan or queue vote
                    self._review_starts = getattr(self, "_review_starts", 0) + 1
                    self.out(f"Project {self.p.id}: the end was asked and no build fits. The review lane votes the waiting plans and rows now "
                             f"(review pass {self._review_starts} of this slice).")
                if self.mono() >= deadline:
                    why = "cut"
                    self._say_unended(kids)  # Q-1873: the last line of each loop that did not end, so the cause shows
                    self._end_all([proc for proc, _tail, _reader in kids])  # Q-1873: all at once, not one after the other
                    break
                for i, (proc, tail, reader) in enumerate(kids):  # a loop that asked to be started again
                    if why is None and proc.poll() == 3 and any(RESTART_MARK in line for line in tail):
                        now = self.mono()
                        recent[:] = [t for t in recent if now - t < RESTART_WINDOW_S]
                        if len(recent) >= MAX_RESTARTS:
                            continue  # too many in the last hour: a later look, after the window moved on, starts it
                        reader.join(5)
                        restarts += 1
                        recent.append(now)
                        self.out(f"Project {self.p.id}: main moved. The loop is started again ({len(recent)} of "
                                 f"{MAX_RESTARTS} in the last hour).")
                        kids[i] = self._start(envs[i])
                # Every build loop ended: the plan lane is asked to end after the work in hand, and so the slice ends.
                # This runs after the restarts above, so a build loop that only exited to start again after main moved
                # never ends the plan lane: only genuine completion of every build loop asks it to end. Not in its
                # first seconds (a loop that has not started up yet would be ended by the signal, not asked), and again
                # each second until it has ended.
                if (lanes and tick >= PLAN_END_AFTER_S and kids[-1][0].poll() is None
                        and self._builds_truly_ended(kids)):
                    if not plan_asked:
                        plan_asked = True
                        self.out(f"Project {self.p.id}: every build loop ended. The plan lane is asked to end after the work in hand.")
                        self.out(LINE_END_ASKED.format(word="loop_ended", used=int(self.mono() - begun), left=max(0, int(deadline - self.mono()))))
                    try:
                        kids[-1][0].send_signal(signal.SIGUSR1)
                    except (ProcessLookupError, PermissionError):
                        pass
        finally:
            self._end_all([proc for proc, _tail, _reader in kids])
            for proc, _tail, reader in kids:
                reader.join(5)
                codes.append(proc.returncode)
        worst = 2 if any(c not in (0, 3) for c in codes) else (3 if 3 in codes else 0)
        return worst, why, restarts

    def seat_summary(self) -> None:
        """The seat lines of this slice, counted, at the end of the slice (G-0327 point 2). Nothing when there were none."""
        if not self.seat_counts:
            return
        total = sum(self.seat_counts.values())
        self.out(f"Project {self.p.id}: {total} seat lines in this slice, {len(self.seat_counts)} different:")
        for text, count in self.seat_counts.most_common(SEAT_SHOWN):
            self.out(f"Project {self.p.id}:   x{count} {text}")
        faults = sum(count for text, count in self.seat_counts.items() if SEAT_FAULT.search(text))
        if faults:
            self.out(f"Project {self.p.id}: Seat faults: {faults}")

    def cost_summary(self) -> None:
        """G-0484 (guide review G-0365, point 2): one line at the end of a slice with the spend of each task that reached
        review or merged today, and their total. Nothing when there were none. A failure never stops the slice."""
        try:
            from umwayi import goalcost
            line = goalcost.cost_line(self.root, self.today())
            goalcost.feed_over(self.root, self.today(), self.today())  # G-0677r (RC19): shadow mode, an over cap task gets a gap row (reason cost)
            if line:
                self.out(f"Project {self.p.id}: {line}")
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _flow_names(tasks, reasons, shadow=False) -> str:
        """G-0687c (R3-19, e2e34 line 809: `6 done, 27 waiting, 2 failed` named nothing): the waiting and the failed tasks by step, and a
        step that has reason words by those words, as counts: ` Waiting: queued 3, needs owner 24 (ask 2, fix_cap 5). Failed: failed 2 (tests 2).`
        Fixed state words and reason words only. Empty when nothing waits or failed."""
        def part(states):
            found = {}
            for key, state in tasks.items():
                if state in states:
                    word = reasons.get(key) if isinstance(reasons, dict) else None
                    if shadow and state == "needs owner" and word in notify.SHADOW_ROUTED:
                        state = "panel holds"  # G-0702g (E36-19): shadow mode, the panel stands in for the owner: only the kept causes are `needs owner`
                    found.setdefault(state, {})
                    if isinstance(word, str) and word:
                        found[state][word] = found[state].get(word, 0) + 1
                    found[state][None] = found[state].get(None, 0) + 1
            out = []
            for state in sorted(found):
                by = {k: v for k, v in found[state].items() if k is not None}
                out.append(f"{state} {found[state][None]}" + (" (" + ", ".join(f"{k} {v}" for k, v in sorted(by.items(), key=lambda kv: (-kv[1], kv[0]))[:6]) + ")" if by else ""))
            return ", ".join(out)
        waiting = part({v for v in tasks.values() if v not in ("merged", "failed", "stopped")})
        failed = part({"failed", "stopped"})
        return (f" Waiting: {waiting}." if waiting else "") + (f" Failed: {failed}." if failed else "")

    HOLD_LOOK_S = 15  # G-0702f: how often the drain hold reads the task states
    LINE_DRAIN_HELD = ("Loop: slice end held: {n} fix try(s) ready, {left} s left; the end is asked {when} s before the loop deadline "
                       "(a build needs {when} s)")  # G-0706d: the same first words as goalloop.LINE_SLICE_END_HELD

    def fix_ready_count(self) -> int:
        """G-0702f (E36-53): how many tasks have a fix try the loop could start. G-0721b (e2e 48: `slice end held: 10 fix try(s) ready` when the loop
        started none): the count asks the loop's own test (`goalfix.fix_try_ready`): a failed task,
        with fewer than `goalfix.MAX_TRIES` failed tries, and not among the tasks the loop set aside (`goalfix.read_measure`). Never raises: 0.
        G-0725a: a queued task that holds a kept branch or pull request counts, as in the loop (see `fix_ready_keys`)."""
        return len(self.fix_ready_keys())

    def end_floor(self) -> int:
        """G-0721b (e2e 48: the nearby tests of G-M0170 alone took 448 s, above the flat BUILD_MIN_S): the seconds the end ask leaves for a build or
        fix try. The loop's own number (`goalfix.end_floor`): BUILD_MIN_S raised to the upper quartile of the runs the loop measured in this slice
        (`goalfix.MEASURE_FILE`), never above the slice length less `goalfix.END_MARGIN_S`. BUILD_MIN_S on any fault."""
        try:
            from umwayi import goalfix
            cap = max(BUILD_MIN_S, int(self.slice_s) - goalfix.END_MARGIN_S)
            flat = goalfix.history_floor(self.root, None, BUILD_MIN_S, cap)  # Q-1887: the p90 of past runs (3 or more), 420 to 1500 s; BUILD_MIN_S with fewer
            return goalfix.end_floor(flat, goalfix.read_measure(self.root)[0], cap)
        except Exception:  # noqa: BLE001
            return BUILD_MIN_S

    def _clear_measure(self) -> None:
        """G-0721b: remove the loop's measure file at the start of a slice (the loop writes it again as its runs end). Never raises."""
        try:
            from umwayi import goalfix
            goalfix.clear_measure(self.root)  # G-0726d: the file of every lane
        except Exception:  # noqa: BLE001
            pass

    def finish_tick(self) -> bool:
        """G-0723a: while the loops run in finish mode, every FINISH_LOOK_S: proof lines for items that ended, the cap, and True when the loops
        may end (cap reached, or the pipeline is empty)."""
        pipe = self.finish_report()
        if self.finish_cap_check(pipe):
            return True
        return pipe is not None and pipe.empty

    def hold_drain(self, deadline) -> bool:
        """G-0702f (E36-53, e2e36: the loop was told to end at 1953 s of 2460 s with 6 fix tries ready, and the panel then ran 378 s with three lanes
        idle). The drain only keeps work from running past the loop deadline, and the loop starts nothing with fewer than `BUILD_MIN_S` left anyway.
        So while a fix try is ready and `BUILD_MIN_S` or more are left before the deadline, the drain is held and the lane may build the fix try
        (the Kubernetes Job deadline stops new starts, not the work in hand). True while held. The goal loop's own pick of a fix try is in
        `umwayi/goalloop.py`, a separate lane."""
        if self.finish_mode():  # G-0723a: no drain cut at the slice deadline while pipeline work exists; the hard deadline (`cut`) still ends it
            got = self.finish_pipeline()
            if got is None or not got[0].empty:
                if not getattr(self, "_hold_said", False):
                    self._hold_said = True
                    self.out(f"Loop: slice end held: finish mode, the pipeline is not empty; the loop ends at its hard deadline, {int(deadline - self.mono())} s left")
                return True
            return False
        now = self.mono()
        left = int(deadline - now)
        floor = self.end_floor()  # G-0721b: the measured floor, not the flat BUILD_MIN_S
        if left <= floor:
            return False
        last = getattr(self, "_hold_read", None)
        if last is None or now - last[0] >= self.HOLD_LOOK_S:
            self._hold_read = last = (now, self.fix_ready_count())
        if not last[1]:
            return False
        if not getattr(self, "_hold_said", False):
            self._hold_said = True
            self.out(self.LINE_DRAIN_HELD.format(n=last[1], left=left, when=floor))
        return True

    def ci_wait_cap(self) -> int:
        """N-11 (Q-1898, e2e52: the checks of PR 601 ended 616 s after they began, past the flat 600 s): the longest wait for the checks of one pull
        request, the p90 of the last 10 (`slicehold.ci_cap`), never below CI_WAIT_MAX_S. CI_WAIT_MAX_S on any fault."""
        try:
            return slicehold.ci_cap(self.root, CI_WAIT_MAX_S)
        except Exception:  # noqa: BLE001
            return CI_WAIT_MAX_S

    def note_ci(self, number) -> None:
        """N-11: keep the seconds the checks of a pull request took (from the dates the batch read already). Never raises."""
        try:
            secs = slicehold.ci_seconds_from(self.pr_batch().view(str(self.root), number))
            if secs is not None:
                slicehold.note_ci(self.root, number, secs)
        except Exception:  # noqa: BLE001
            pass

    def veto_hold(self) -> int:
        """N-11 (Q-1898): at the end of the slice, while a pull request is accepted and inside its veto window, the end is held (at most
        `slicehold.HOLD_CAP_S`) and the merge step finishes it. The STOP flag, the kill switch and the owner's veto file win. Never raises."""
        try:
            return slicehold.hold_for_veto(self)
        except Exception:  # noqa: BLE001
            return 0

    def flow_counts(self) -> str:
        """G-0681e (ledger RB-23): one line per slice, the steps of the owner flow as task counts: done (merged), waiting (queued, running, in review,
        needs owner), failed (failed or stopped), and the plans that wait for approval. Numbers only. Returns the line; never raises."""
        try:
            state = rootstate.read(self.root, self.today())
            tasks = state.tasks or {}
            done = sum(1 for v in tasks.values() if v == "merged")
            failed = sum(1 for v in tasks.values() if v in ("failed", "stopped"))
            waiting = len(tasks) - done - failed
            from umwayi import gapfeed, goalfix
            used = ready = 0
            for key, v in tasks.items():  # G-0684d (RB-23): of the failed tasks, how many have a fix try ready and how many used all of them
                if v in ("failed", "stopped"):
                    n = gapfeed.failed_tries(self.root, key[0], key[1])
                    if n is None or n < goalfix.MAX_TRIES:
                        ready += 1
                    else:
                        used += 1
            line = (f"Project {self.p.id}: Owner flow steps: {done} done, {waiting} waiting, {failed} failed; "
                    f"{len(state.plans or ())} plan(s) wait for approval. "
                    f"Failed goals: {ready} with a fix try ready, {used} with all {goalfix.MAX_TRIES} fix tries used."
                    + self._flow_names(tasks, getattr(state, "task_reasons", None) or {}, getattr(state, "shadow", False) is True))  # G-0687c (R3-19): the steps and the causes by name
            self.out(line)
            more = self.owner_causes_line(tasks, getattr(state, "task_reasons", None) or {})  # G-0702f (E36-19)
            if more:
                self.out(f"Project {self.p.id}: {more}")
            for text in self.open_question_lines():  # G-0712b: the open questions about the owner files, counted and listed
                self.out(f"Project {self.p.id}: {text}")
            return line
        except Exception:  # noqa: BLE001
            return ""

    def open_question_lines(self) -> list:
        """G-0712b: the lines of `openq.lines` (heading `Open questions for you (owner files)` with the count, one line each). Never raises."""
        try:
            from umwayi import openq
            return openq.lines(self.root)
        except Exception:  # noqa: BLE001
            return []

    OWNER_WHO = {  # G-0702f (E36-19): each `needs owner` reason word and who answers it in shadow mode (from the code named in docs/panel.md)
        "ask": "the panel votes; a named action (money, keys, publish, push to main) stays with the user",
        "unclear": "the panel votes, then a gap row for goal creation",
        "busy": "the loop tries again when the run lock is free",
        "dirty": "the loop clears the worktree and queues the task again",
        "leftover": "the loop clears the leftover and queues the task again",
        "stale": "the loop queues the task again when the root is current",
        "config": "the panel takes it as a gap row; a key or a sign in stays with the user",
        "fix_cap": "the panel takes it as a gap row for a fresh builder",
        "pr_closed": "the panel closes it as merged when main has its files, else a gap row plans the replacement",
    }

    def owner_causes_line(self, tasks, reasons) -> str:
        """G-0702f (E36-19, e2e36: `9 needs owner` and `nothing is asked of you`): one line that names each cause of the tasks in `needs owner`, the
        count, the word and who answers it. Fixed words. Empty when no task waits for the owner."""
        found = {}
        for key, state in tasks.items():
            if state == "needs owner":
                word = reasons.get(key) if isinstance(reasons, dict) else None
                word = word if isinstance(word, str) and word else "unknown"
                found[word] = found.get(word, 0) + 1
        if not found:
            return ""
        parts = [f"{word} {n} ({self.OWNER_WHO.get(word, 'no reader names this cause; it is a gap')})"
                 for word, n in sorted(found.items(), key=lambda kv: (-kv[1], kv[0]))]
        return f"Needs owner by cause, {sum(found.values())} task(s): " + "; ".join(parts) + "."

    def builder_lines(self) -> list:
        """G-0681e (ledger RB-22): beside the judge line `Panel: judge A has context ..`, one line for each builder that ran in this slice: what the
        data rule gives it (context, code map, main goal) and how many research items are stored. Fixed words and one number."""
        found = []
        try:
            from umwayi import agentresults, research
            names = sorted({r["a"] for r in agentresults.read(self.root) if r["r"] == "builder"})
            cache = {}
            count = len(research.load(self.root))
            for name in names:
                _text, line = shadow.context_facts(self.root, name, cache)
                line = line.replace("judge", "builder", 1)[:-1] + f", research {count}."
                self.out(line)
                found.append(line)
        except Exception:  # noqa: BLE001
            pass
        return found

    def helper_gaps(self, now=None) -> list:
        """G-0681e (ledger RA-4, RA-13): a helper that stays unusable for a day gets one gap row (`signinwatch.gap_watch`), with no probe call. gemini:
        agents are listed, the program is not installed. bedrock-aider: its agents are listed and every one has a live readiness mark, or they ran
        in this slice and none ended ok (the state the proxy and aider runs leave). A bad state is also said on the first sight, nothing is asked."""
        try:
            from deploy import signinwatch
            from umwayi import agentresults, roleseats
            by_cli = signinwatch.agents_by_cli(self.root)
            conds = {}
            if by_cli.get("gemini") and not shutil.which("gemini"):
                conds["gemini"] = "gemini is not installed in the image and its agents wait: install it, or remove its agents from agents.yaml"
            aider = by_cli.get("bedrock-aider") or []
            if aider:
                live = roleseats.not_ready(self.root)
                runs = [r for r in agentresults.read(self.root) if r["a"] in aider]
                marked = all(n in live for n in aider)
                failed_only = bool(runs) and not any(r["o"] == agentresults.OK for r in runs)
                if marked or failed_only:
                    conds["bedrock-aider"] = "bedrock-aider is not usable for a day (every agent is marked or every run failed): plan its repair"
            return signinwatch.gap_watch(self.root, conds, self.now() if now is None else now, self.today(), self.out)
        except Exception:  # noqa: BLE001
            return []

    def idle_whys(self, idle, loaded) -> dict:
        """G-0681e (e2e33 C11): `{agent: word}` for the agents that left no run record in this slice. A live readiness mark gives its fixed word
        (usage_limit, sign_in, not_installed, ...); an agent of a CLI the owner switched off says `off`; an agent whose helper drew a builder, tester
        or guide seat today says `seat drawn as ROLE, no run record` (the seat counters are per helper and per day, so this is a hint, not a run); the
        rest say `no seat`. Names and fixed words only."""
        from umwayi import clienable, rolerotation, roleseats
        by_name = {a.name: a for a in loaded}
        marks = roleseats.not_ready(self.root)
        drawn = {kind: rolerotation.used_agents_today(self.root, kind) for kind in ("builder", "tester", "guide")}  # G-0686d (R3-09): per agent, not per helper
        found = {}
        for name in idle:
            agent = by_name.get(name)
            cli = clienable.cli_of(agent.platform, getattr(agent, "provider", None)) if agent is not None else ""
            if name in marks:
                found[name] = marks[name]
            elif cli and not clienable.is_on(cli, self.environ):
                found[name] = "off"
            else:
                roles = [k for k, seats in drawn.items() if seats.get(name)]
                found[name] = f"seat drawn as {'/'.join(roles)}, no run record" if roles else "not drawn"
        return found

    def ledger_runs(self) -> list:
        """G-0717z (E44-35): [(agent, role, seconds)] of the runs the loops counted this slice, the agent as the budget ledger reserved it (the one the `Run` lines
        name). Never raises: an empty list."""
        try:
            led = budget.read_ledger(self.root)
            found = []
            for r in budget._one_try_rows(getattr(self, "run_log", []), led):
                res = led.reserves.get(r["run"]) if led is not None else None
                if res is not None and getattr(res, "agent", None):
                    found.append((res.agent, r["role"], int(r["seconds"]) if isinstance(r.get("seconds"), (int, float)) else 0))
            return found
        except Exception:  # noqa: BLE001
            return []

    def agent_results(self) -> None:
        """G-0659 (owner 2026-12-25): the table of the agents that worked in this slice, from the run records, and the same table in
        `.umwayi/agent-results/DATE.md`. Fixed words and numbers only. A failure never stops the slice."""
        try:
            from umwayi import agentresults, agents
            loaded = agents.load(self.root)
            roster = [(a.name, a.platform) for a in loaded]
            tab = agentresults.table(agentresults.join_ledger(agentresults.read(self.root), self.ledger_runs()), roster)  # G-0717z (E44-35): an agent of the run ledger ran
            try:  # G-0681e (e2e33 C11): every agent that did not run gets one cause word; a seat drawn for it names the role
                tab["why"] = self.idle_whys(tab["idle"], loaded)
            except Exception:  # noqa: BLE001  a word that cannot be made leaves the name bare
                pass
            lines = agentresults.render(tab)
            self.builder_lines()  # G-0681e (RB-22)
            for line in lines:
                self.out(line)
            agentresults.write_file(self.root, lines, self.today())
        except Exception:  # noqa: BLE001
            pass

    def _timed(self, phase, fn):
        """G-0485: run `fn` and add its seconds (this driver's clock) to the panel phase `phase`."""
        start = self.mono()
        try:
            return fn()
        finally:
            self._phase_s[phase] = self._phase_s.get(phase, 0) + (self.mono() - start)

    def phases_line(self, wall=None) -> str:
        """`wall` (G-0702f, E36-51: panel 378 s, phases named 115 s): the panel's own seconds. With it the line ends with `other N s`, what no phase
        names (the votes' waits, the pull request reads, the session save), so the parts add up to the wall time. Without it the line is as before."""
        s = getattr(self, "_phase_s", {})
        names = ("answers", "pull requests", "plans", "queue", "late")
        text = "Panel phases: " + ", ".join(f"{name} {int(s.get(name, 0))} s" for name in names)
        extra = [(name, int(s[name])) for name in EXTRA_PHASES if int(s.get(name, 0)) > 0]  # Q-1441: the parts of the panel window that no phase named
        text += "".join(f", {name} {sec} s" for name, sec in extra)
        if wall is not None:
            named = sum(int(s.get(name, 0)) for name in names) + sum(sec for _n, sec in extra)
            text += f", other {max(0, int(wall) - named)} s (of {int(wall)} s)"
        lane = self.review_phases()  # G-0711a (E38-47): the review lane ran in a program of its own, its phases are inside `review wait`
        if lane:  # E39-41: the lane runs beside the loops, so its phases are the whole lane, not the part inside `review wait`
            wall = self.review_wall()
            text += "; review lane (whole lane" + (f", {wall} s" if wall else "") + "): " + ", ".join(f"{name} {sec} s" for name, sec in lane)
        return text

    def review_wall(self) -> int:
        """E39-41: seconds the review lane ran in this slice (from `REVIEW_PHASES_FILE`), 0 when it is not known."""
        try:
            data = json.loads((self.home / REVIEW_PHASES_FILE).read_text(encoding="utf-8"))
            return int(data.get("wall") or 0) if str(data.get("slice")) == str(self.environ.get("UMWAYI_SLICE_ID")) else 0
        except (OSError, ValueError, AttributeError, TypeError):
            return 0

    def review_phases(self) -> list:
        """G-0711a (E38-47): (name, seconds) of the review lane in this slice, from `REVIEW_PHASES_FILE`; empty without it or for another slice."""
        try:
            data = json.loads((self.home / REVIEW_PHASES_FILE).read_text(encoding="utf-8"))
            if str(data.get("slice")) != str(self.environ.get("UMWAYI_SLICE_ID")):
                return []
            ph = data.get("phases") or {}
            return [(name, int(ph[name])) for name in PHASE_NAMES if isinstance(ph.get(name), (int, float)) and int(ph[name]) > 0]
        except (OSError, ValueError, AttributeError, TypeError):
            return []

    def save_review_phases(self) -> None:
        """G-0711a (E38-47): the review lane adds its phase seconds to `REVIEW_PHASES_FILE` (one file per slice id). Never raises."""
        try:
            ph = getattr(self, "_phase_s", None) or {}
            wall_now, self._lane_wall_s = int(getattr(self, "_lane_wall_s", 0) or 0), 0
            if not ph:
                return
            path, slice_id = self.home / REVIEW_PHASES_FILE, str(self.environ.get("UMWAYI_SLICE_ID"))
            try:
                old = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                old = {}
            total = dict(old.get("phases") or {}) if str(old.get("slice")) == slice_id else {}
            for name in PHASE_NAMES:
                if ph.get(name):
                    total[name] = int(total.get(name, 0)) + int(ph[name])
            fsutil.atomic_write(path, (json.dumps({"slice": slice_id, "phases": total, "wall": (int(old.get("wall") or 0) if str(old.get("slice")) == slice_id else 0) + wall_now}, sort_keys=True) + "\n").encode("utf-8"), 0o600)
        except Exception:  # noqa: BLE001  a figure for the log never stops the lane
            pass

    def ledger_ids(self) -> frozenset:
        """G-0702f: the run ids in the ledger now, for the end of slice spend line. Empty when it cannot be read."""
        try:
            return frozenset(budget.read_ledger(self.root).reserves)
        except Exception:  # noqa: BLE001
            return frozenset()

    def merged_keys(self) -> frozenset:
        """G-0706d (NEW-A-04, NEW-C-04): the (goal, task) pairs the root state calls merged now. Never raises: an empty set."""
        try:
            return frozenset(k for k, v in (rootstate.read(self.root, self.today()).tasks or {}).items() if v == "merged")
        except Exception:  # noqa: BLE001
            return frozenset()

    def spent_line(self, minutes) -> str:
        """G-0702f (E36-52): one end of slice line from the ledger: the runs of this slice with the measured and declared UU, the UU reserved and the UU
        given back, and why the reserve is larger than the figure. Fixed words and numbers. Empty when the ledger cannot be read."""
        try:
            from umwayi import units
            led = budget.read_ledger(self.root)
            before = getattr(self, "_ids_before", frozenset())
            reserved = measured = declared = unknown = released = runs = open_runs = 0
            for run, r in led.reserves.items():
                if run in before:
                    continue
                runs += 1
                reserved += r.micros
                st = led.settles.get(run)
                if st is None:
                    open_runs += 1
                    continue
                released += max(0, r.micros - st.micros)
                if st.tag == "measured":
                    measured += st.micros
                elif st.tag == "declared":
                    declared += st.micros
                else:
                    unknown += st.micros
            uu = units.uu
            mode = "open" if budget.open_mode(self.root, self.today()) else "capped"
            state = rootstate.read(self.root, self.today())
            tasks = (state.tasks or {}).values()
            merged_now = {k for k, v in (state.tasks or {}).items() if v == "merged"}  # G-0706d (NEW-A-04): this slice's merges beside the running total
            merged_here = len(merged_now - set(getattr(self, "_merged_before", ())))
            text = (f"Slice spent: {runs} runs, measured {uu(measured)} UU, declared {uu(declared)} UU, unknown {uu(unknown)} UU, reserved {uu(reserved)} UU "
                    f"(released {uu(released)} UU, {open_runs} not settled); merged this slice {merged_here}, total {len(merged_now)}, "
                    f"in review {sum(1 for v in tasks if v == 'in review')}, minutes {int(minutes) // 60}. "
                    f"Each run reserves the per run cap of units.yaml ({mode} mode) and gives back what it did not use; the cap is an owner file.")
            try:  # Q-1452: a fast failure shows its raw reading beside the cut figure and keeps its tag
                cuts = budget.fast_failure_cuts(logbook.read_checked(self.root), before)
                if cuts:
                    text += (f" Fast failures cut: {len(cuts)}, raw {uu(sum(c[2] for c in cuts))} UU cut to {uu(sum(c[3] for c in cuts))} UU "
                             f"(tags {', '.join(sorted({c[1] for c in cuts}))} kept).")
            except Exception:  # noqa: BLE001
                pass
            return text
        except Exception:  # noqa: BLE001
            return ""

    def top_cost_line(self) -> str:
        """G-0715k (E41-48): `Top 3 cost` stands as a line of its own after `Slice spent` (Q-1450, G-0400 ask 1: where the UU went, the three largest runs).
        The rows apart use the ledger's not settled runs, so the figure agrees with the `not settled` count of the spend line. Empty on a fault."""
        try:
            return budget.top_line(getattr(self, "run_log", []), budget.read_ledger(self.root), before=getattr(self, "_ids_before", frozenset()))
        except Exception:  # noqa: BLE001
            return ""

    def prune_step(self) -> None:
        """G-0714e (Q-1614, owner 2026-12-27): old outside patches and docker leftovers go (`deploy/prune.py`, a fixed allow list; `UMWAYI_PRUNE=0` turns it
        off). The bytes the container pruned before this slice (the Volume side) are added. Never raises."""
        try:
            prune.run_home(self.root, self.home, self.out, environ=self.environ)
            self._pruned = prune.take(self.home) if prune.on(self.environ) else 0
        except Exception:  # noqa: BLE001
            self._pruned = 0

    def run_table_lines(self) -> list:
        """G-0714e (Q-1613): `budget.run_table` of the runs the loops counted this slice. Never raises: an empty list."""
        try:
            return budget.run_table(getattr(self, "run_log", []), budget.read_ledger(self.root))
        except Exception:  # noqa: BLE001
            return []

    def _repairs_now(self) -> int:
        """G-0711e: the repair lines in the logbook now (`goalstate.repairs_logged`). Never raises."""
        try:
            from umwayi import goalstate
            return goalstate.repairs_logged(self.root)
        except Exception:  # noqa: BLE001
            return 0

    def lane_names(self) -> list:
        """G-0705e (Q-1442 item 3): the loop names of this project as `_start` gives them (build-1.. with lanes, loop-1.. without, plan-1 as the plan lane)."""
        lanes = getattr(self.p, "lanes", False) is True
        names = [f"{'build' if lanes else 'loop'}-{i + 1}" for i in range(getattr(self.p, "loops", 1))]
        return names + (["plan-1"] if lanes else [])

    def slice_end_lines(self) -> list:
        """G-0705e: the fixed lines after `Slice spent:`. `Votes: N judge runs for M asks in V votes.` (Q-1459, guide G-0401 ask 8), one
        `Lane NAME busy S s of T s (P percent).` for each loop (Q-1442 item 3, E36-20), and the amendments that are applied with their revert command
        (Q-1460, `umwayi.amend.applied_lines`, built in its own lane: until it exists nothing is printed). Numbers and fixed words only. Never raises."""
        lines = []
        try:
            runs = judgelog.COUNTS["runs"]
            try:
                from deploy import judgeslice
                runs = max(runs, judgeslice.tallies(self.root).get("runs", 0))
            except Exception:  # noqa: BLE001
                pass
            lines.append(f"Votes: {runs} judge runs for {self.vote_asks} asks in {self.vote_count} votes.")
        except Exception:  # noqa: BLE001
            pass
        lines.extend(self.roster_lines())
        lines.append(prune.LINE_TOTAL % prune.mb(getattr(self, "_pruned", 0)) + ("" if prune.on(self.environ) else " (UMWAYI_PRUNE=0, the housekeeping is off)") + ".")
        zero = []  # G-0713d (E39 reader C): the counters that were checked and are 0, said in one line so a reader sees they were not forgotten
        if getattr(self, "same_platform_votes", 0) > 0:  # G-0709p2 (G-0402 ask 4): votes where two judges of one platform sat
            lines.append(f"Same platform votes: {self.same_platform_votes} (both judges had to say yes).")
        else:
            zero.append("Same platform votes")
        try:  # G-0715g (guide G-0404 ask 5): the votes whose two judges were agents of one helper, and how many ended with both yes; a split is a wait
            from deploy import judgeslice
            got = judgeslice.tallies(self.root)
            pair, yes = got.get("helper_pair", 0), got.get("helper_yes", 0)
            lines.append(LINE_HELPER_PAIR % (pair, yes, pair - yes))
        except Exception:  # noqa: BLE001
            pass
        repairs = self._repairs_now() - getattr(self, "_repairs_before", 0)  # G-0711e (guide G-0403 ask 1): repair lines of this slice, read from the logbook
        if repairs > 0:
            lines.append(f"Repairs: {repairs} (a task file ahead of the logbook; the logbook won).")
        else:
            zero.append("Repairs")
        try:  # G-0712b: `Open questions: N` only when N is above 0
            from umwayi import openq
            said = openq.end_line(self.root)
            if said:
                lines.append(said)
            else:
                zero.append("Open questions")
        except Exception:  # noqa: BLE001
            pass
        try:  # G-0716u (guide G-0410 note 4): the tasks that ended tries on a free rule block, so a loop on one block shows (nothing is printed for 0)
            from umwayi import goalfix
            said = goalfix.free_blocks_line(self.root)
            if said:
                lines.append(said)
        except Exception:  # noqa: BLE001
            pass
        try:  # G-0716u (guide G-0410 note 7): a judge start that agent run refused by a rule (no owner row is filed for it), counted in the slice file
            from deploy import judgeslice
            refused = judgeslice.tallies(self.root).get("rule_refused", 0)
            if refused > 0:
                lines.append(f"Refused judge starts: {refused} (a rule refused the start of a judge run; no owner row is filed)." + judgeslice.refused_rule_words(self.root))
        except Exception:  # noqa: BLE001
            pass
        if zero:
            lines.append(LINE_ZERO % ", ".join(zero))
        total = int(self._loop_total)
        if total > 0:
            for name in self.lane_names():
                busy = min(int(self.lane_busy.get(name, 0)), total)
                lines.append(f"Lane {name} busy {busy} s of {total} s ({busy * 100 // total} percent).")
        try:  # G-0706d (Q-1460): a plain import and a direct call, so the slice end line has a caller that a test and a reader can see
            got = list(amend.applied_lines(self.root))
            lines.extend(got if got else [self.amend_none_line()])
        except Exception:  # noqa: BLE001
            pass
        return lines

    def pool_pass(self) -> None:
        """G-0715l (owner, 2026-12-27): one pass of the elastic agent pool before the draws of the slice (`umwayi/pool.py`): at most 2 spin ups
        and one discard, the lines printed every slice. Only when the container set `UMWAYI_POOL=1`. A fault here never stops the slice."""
        if self.environ.get("UMWAYI_POOL") != "1":
            return
        try:
            from umwayi import pool
            done = pool.slice_pass(self.root, self.queued_tasks(), self.unplanned_goals(), out=self.out, environ=self.environ)
            self._pool_ups = getattr(self, "_pool_ups", 0) + len(done.get("up") or ())  # G-0716n: counted for the slice end line
            self._pool_downs = getattr(self, "_pool_downs", 0) + len(done.get("down") or ())
        except Exception:  # noqa: BLE001
            pass

    def print_role_candidates(self) -> None:
        """G-0485: one line with the candidates of each role from the project's agents.yaml, and one fixed warning line when a role has
        fewer than MIN_CANDIDATES. A failure here never stops the slice."""
        try:
            from umwayi import agents, rolerotation
            counts = rolerotation.role_candidates(agents.load(self.root))
            self.out(rolerotation.candidates_line(counts))
            if rolerotation.thin_roles(counts):
                self.out(rolerotation.LINE_FEW)
            from umwayi import roleseats
            for kind in ("guide",):  # G-0681d: a seat with fewer than two agents left says why (the reasons, counted)
                drawn, total, _why = roleseats.pool_counts(self.root, kind)
                if total and drawn < 2:
                    self.out(roleseats.pool_line(self.root, kind))
        except Exception:  # noqa: BLE001
            pass

    def ask_clock_mark(self, start=False) -> None:
        """G-0718c (E44-16): the slice ran now (`umwayi/askclock.py`). At a slice start, a stop since the last mark is said once: the asks keep their
        wait for that time. Never raises."""
        try:
            stop = askclock.mark(self.root, self.now())
            if start:
                self._ask_stop = stop
            if start and stop:
                self.out(f"Project {self.p.id}: {askclock.line(stop, os.environ.get(askclock.RESTART_ENV) == '1')}")  # H04 (Q-1832)
                if askclock.cap_line(stop):  # G-0719b
                    self.out(f"Project {self.p.id}: {askclock.cap_line(stop)}")
        except Exception:  # noqa: BLE001  a clock file never stops a slice
            pass

    def run(self) -> Result:
        self.ask_clock_mark(start=True)
        self._slice_deadline, shadow.DEADLINE = None, None  # G-0453b: set again by `slice`
        self._reserve_start, self._reserve_s, self._step_until, self._later_pending, self._done_first = None, 0, None, [], 0
        self._passed_over = {}  # G-0501: pull request number -> head the panel passed over this slice while its checks ran
        self._answer_skips = []
        self._clear_measure()  # G-0721b: the runs of the slice before say nothing about this one
        self._hold_said, self._hold_read, self._ids_before = False, None, self.ledger_ids()  # G-0702f: the drain hold line once a slice; the runs before the slice
        self._pool_ups, self._pool_downs = 0, 0  # G-0716n: the pool pass of this slice counts again
        self._merged_before = self.merged_keys()  # G-0706d (NEW-A-04): the tasks merged before this slice, so the slice end line counts only the new ones
        self._phase_s, self._answer_turns = {}, (0, 0)  # G-0485: the seconds of each panel phase and the answers that got a turn
        self.run_log, self.lane_busy, self.vote_asks, self.vote_count, self._loop_total = [], collections.Counter(), 0, 0, 0  # G-0705e: counted again for each slice
        self._repairs_before = self._repairs_now()  # G-0711e
        self.amend_counts, self._amend_seen = collections.Counter(), set()  # G-0714e
        self._openq_filed = 0  # G-0712c
        if not getattr(self, "_out_noted", False):  # G-0705e (Q-1459): every line the driver prints is read once for the vote asks; the loops' lines are read in `_read`
            self._out_noted, plain = True, self.out
            self.out = lambda line="": (self.note_vote(line), plain(line))[1]
        if not self.p.enabled:
            self.out(f"Ask me first: project {self.p.id} is not enabled in the projects file. Nothing was started. "
                     "The owner enables the project in deploy/projects.json (one setting) before a slice runs.")
            return Result(3, "not_enabled")
        finishing = self.finish_start()  # G-0723a: the FINISH flag; a cap that was reached before is STOP from here on
        self._finish_said = False
        if self.stop_asked():
            self.out(f"Project {self.p.id}: the stop flag is set. Nothing was started.")
            return Result(0, "stop_flag")
        if self.p.past_deadline(self.today()):
            self.out(f"Ask me first: project {self.p.id} is past its deadline of {self.p.deadline}. Nothing was started.")
            return Result(3, "deadline_passed")
        problem = self.prepare()
        if problem:
            self.out(f"No: project {self.p.id} could not be prepared ({problem}). Nothing was started.")
            return Result(2, problem)
        self.print_boot_today()
        self.print_budget_mode()
        self.prune_step()  # G-0714e (Q-1614): the bounded housekeeping, once at the start of a slice
        self.warm_opencode()
        self.signin_marks()
        self.signin_watch(fresh=True)  # G-0647
        self.start_judge_slice()
        self.care_root()
        self.record_merged()
        self.care_goals()
        if finishing:  # G-0723a: a slice in finish mode with nothing in the pipeline ends here; the flag stays, so no later slice does more
            if self.finish_end():
                return Result(0, "finish_empty")
            self.finish_report(said_status=True)
        self.stop_old_plans()
        if not finishing:  # G-0723a: finish mode takes in no new work: no plan vote, no main goal, no queue rows, no first goal, no grow pass
            self.revet_plans()
            main_word = self.push_seeded_main_goal()
            self.push_seeded_queue(main_word=main_word)
        self.print_spent()
        if not finishing:
            self.boot_first_goal()
            self.ask_main_goal()
        self.standin_line()  # G-0676w: the slice start line says whether the stand-in flow is on
        if not finishing:
            self.shadow_flow()  # G-0672q: no user, so the panel agrees the main goal and its modules, and the grow pass turns them into goals
        self.log_helpers()
        self.print_role_candidates()  # G-0485
        self.pool_pass()  # G-0715l: the elastic agent pool, one pass a slice
        before = rootstate.read(self.root, self.today())
        shadow.BESIDE = getattr(self.p, "lanes", False) is True  # a judge of the review lane runs beside a build
        self._slice_from = int(time.time())  # G-0546: the slice start, for the reserve lines
        # G-0666a (e2e 31): read BEFORE the loop. The review lane queued a task during the loop; read after it, that task was "before" and no restart
        # followed. As a work queue wakes a worker for a job added after it went idle, a task queued from now on is new work for a restart.
        self._queued_before = self.queued_tasks()
        loop_from = slice_from = self.mono()
        self._slice_from_mono, self._end_said = slice_from, False
        result = self.slice()
        self.say_quiet_summary()
        loop_s = int(self.mono() - loop_from)
        self._loop_total += loop_s  # G-0705e: the loop time the lane lines are counted against
        panel_from = self.mono()
        self._slice_why = result.reason  # G-0468: `queue_turn` reads how the loop ended
        self.ready_at_slice_end()  # N29 (E56-12): a draft the last loop pass opened is marked ready here, before the panel waits on its checks
        self._timed("seats", self.seat_summary)  # G-0556: `_queued_before` (read before the loop, G-0666a) is what the restart is told from; Q-1441: timed
        self._timed("review wait", self.review_wait)  # the review lane of this slice ends before the steps after it: never two at once
        self._timed("clip", self.make_clip)
        again = 0
        self.panel_steps(loop_s, panel_from, again)
        self.tell(before)  # G-0618: after the panel step, so a wait the panel just answered or handed on is not announced as needing the owner
        self.signin_watch()  # G-0647: a sign in done during the loop is picked up at once
        while again < MAX_LOOP_RESTARTS and self.loop_restart_wanted(result):  # G-0496: the slice is not left idle while work waits
            again += 1
            left = int(self._reserve_start - self.mono())
            self.out(LINE_LOOP_AGAIN.format(n=left))
            loop_from = self.mono()
            self._queued_before = self.queued_tasks()  # G-0666a: the next restart is told from what was queued when this one began
            result = self.slice(until=self._reserve_start)
            self.say_quiet_summary()
            loop_s = int(self.mono() - loop_from)
            self._loop_total += loop_s
            panel_from = self.mono()
            self._slice_why = result.reason
            self.ready_at_slice_end()  # N29: the same after a loop that was started again
            self._timed("review wait", self.review_wait)
            self.panel_steps(loop_s, panel_from, again)
            self.tell(before)  # G-0618: the same order after a restart; a message already sent is not sent again (its key is kept)
        self.veto_hold()  # N-11 (Q-1898): the slice end waits for a veto window that is open, at most 15 minutes
        self.slice_early_line(result)
        self.say_end_lines()  # G-0702f, G-0705e: once; G-0711a (E38-42) it may have been said earlier, before the late panel steps
        if finishing and not self.stop_asked():  # G-0723a: after the panel steps (a merge was recorded), is anything left in the pipeline?
            self.finish_cap_check(self.finish_report())
            if not self.stop_asked() and self.finish_end():
                return Result(0, "finish_empty")
        self.maybe_scan()  # muse try 6, step 15: at most one scan a day, in an idle pass only, code only
        self.maybe_scan_dead()  # G-0505: the daily dead code scan feeds queue rows to goal creation
        return result

    def say_end_lines(self) -> None:
        """G-0711a (E38-42, e2e38: the kill came before the end lines): `Slice spent`, `Top 3 cost`, `Votes`, the lanes and the amendments applied, said
        once per slice. Called before the late panel steps when the slice end is near, at the end of the slice, and by the SIGTERM handler."""
        if getattr(self, "_end_said", False):
            return
        self._end_said = True
        self.ask_clock_mark()
        asked = askclock.end_line(getattr(self, "_ask_stop", None))  # G-0719b: the paused time in the end lines
        if asked:
            self.out(f"Project {self.p.id}: {asked}")
        line = self.spent_line(self.mono() - getattr(self, "_slice_from_mono", self.mono()))  # G-0702f (E36-52): one spend line at the end of the slice
        down = "" if line else self.ledger_down_words()  # G-0716w (E43-20, Q-1734): an unreadable ledger is said, never an empty place
        if line:
            self.out(f"Project {self.p.id}: {line}")
        elif down:
            self.out(f"Project {self.p.id}: Slice spent: not known ({down}).")
        top = self.top_cost_line()
        if top:
            self.out(f"Project {self.p.id}: {top}")
        elif down:
            self.out(f"Project {self.p.id}: Top 3 cost: not known ({down}).")
        rows = self.run_table_lines()
        for row in rows:  # G-0714e (Q-1613): the UU of each run, task, role, agent and seconds
            self.out(f"Project {self.p.id}: {row}")
        if not rows and down:
            self.out(f"Project {self.p.id}: Run table: not shown ({down}).")
        self.out(f"Project {self.p.id}: {self.pool_end_line()}")  # G-0716n (guide G-0409 note 3): every slice, 0 when the pool did nothing
        for extra in self.slice_end_lines():  # G-0705e: the votes, the lanes, the amendments applied
            self.out(f"Project {self.p.id}: {extra}")

    def ledger_down_words(self) -> str:
        """G-0716w: `the ledger cannot be read: CAUSE` when `budget.read_ledger` fails now, else '' (the spend line is empty for another reason). Never raises."""
        try:
            cause = budget.ledger_cause(self.root)
            return f"the ledger cannot be read: {cause}" if cause else ""
        except Exception:  # noqa: BLE001
            return ""

    def pool_end_line(self) -> str:
        """G-0716n (guide G-0409 note 3): `Pool: spun up N, discarded M, UU spent U` for this slice. The counts are those of this slice's pool pass
        (0 when the pool is off); the UU is measured from the ledger rows of pool agents that began in this slice. Never raises."""
        try:
            from umwayi import pool
            spent = pool.spent_uu(self.root, budget.read_ledger(self.root), getattr(self, "_ids_before", frozenset()))
            return pool.LINE_END % (getattr(self, "_pool_ups", 0), getattr(self, "_pool_downs", 0), spent)
        except Exception:  # noqa: BLE001
            ups, downs = getattr(self, "_pool_ups", 0), getattr(self, "_pool_downs", 0)  # G-0716w (E43-20, Q-1734): the counts are real, the spend is not known: never a made up zero
            return f"Pool: spun up {ups}, discarded {downs}, UU spent not known (the ledger cannot be read)"

    def end_lines_due(self) -> bool:
        """G-0711a: True when the slice end is within END_LINES_BEFORE_S (or past): the late steps must not be the reason the lines are lost."""
        stop = getattr(self, "_slice_deadline", None)
        return stop is not None and self.mono() >= stop - END_LINES_BEFORE_S

    def shadow_fix_wait(self, goal, task, voted, file) -> bool:
        """G-0653: in shadow mode a wait that the panel cannot answer by a vote goes to the fix path (`panelstep.shadow_fix`). True when the
        panel took it. A wait that stays with the user says why once (`shadowresolve.LINE_STAYS`)."""
        from deploy import panelstep
        from umwayi import shadowresolve
        got = panelstep.shadow_fix(str(self.root), goal, task, voted=voted, auto=bool(getattr(self.p, "panel_approves", False)), environ=self.environ,
                                   out=self.out, rows=shadow.read_rows(file), needed=self.p.panel_after)
        if got is None:
            return False
        self._fix_word = got[0]  # G-0666b: `handed` (a gap row is open) or `waits` (no free row yet) or an answer: the skip label says which
        if got[0] == "user":
            if (goal, task) not in self.__dict__.setdefault("_stays_said", set()) and self.said_once(f"stays:{goal}:{task}"):  # G-0666b: once per slice, across programs
                self._stays_said.add((goal, task))
                self.out(shadowresolve.LINE_STAYS % (goal, task, panelstep.reason_of(str(self.root), goal, task), got[1]))
            return False
        return True

    def said_once(self, key) -> bool:
        """G-0666b: True the first time `key` is asked in this slice, across the programs of the slice (`judgeslice.said_once`). Never raises."""
        try:
            from deploy import judgeslice
            return judgeslice.said_once(self.root, key)
        except Exception:  # noqa: BLE001  a line said twice is better than a slice that stops
            return True

    def fix_label(self) -> str:
        """G-0666b (e2e 31: `handed_to_goal_creation` for eight goals that had no gap row, only `waits for a free gap row`): the skip word that is
        true. `handed_to_goal_creation` only when the gap row is open; `gap_slots_full` when the panel took the wait but no row is free."""
        return "gap_slots_full" if getattr(self, "_fix_word", None) == "waits" else "handed_to_goal_creation"

    def slice_early_line(self, result) -> None:
        """Q-1258: the loop ended by itself with loop time left, and no restart follows: one fixed line says why the slice has nothing more to start.
        `no_task_startable` when no task is queued or open, `owner_waits_only` when rows exist but none became startable. Never changes the slice."""
        try:
            start = getattr(self, "_reserve_start", None)
            if result.reason != "loop_ended" or start is None or start - self.mono() < MIN_LOOP_RESTART_S:
                return
            self.out(LINE_SLICE_EARLY.format(word="owner_waits_only" if self.loop_has_work() else "no_task_startable"))
        except Exception:  # noqa: BLE001
            pass

    def panel_steps(self, loop_s, panel_from, restarts=0) -> None:
        """The panel's steps after the loop of a slice (G-0496: also after a loop that was started again).
        G-0677u (e2e 32): its `Panel` lines carry the project tag like the lines of the loop, and the seat lines the time too."""
        raw_out, tag = self.out, f"[{self.p.id}] "
        say = lambda line: raw_out(line if not str(line).startswith("Panel") else tag + str(line))  # noqa: E731
        self.out = say
        try:
            with _seat_say(lambda line: raw_out(tag + str(line))):
                self._panel_steps(loop_s, panel_from, restarts)
        finally:
            self.out = raw_out

    def _panel_steps(self, loop_s, panel_from, restarts=0) -> None:
        self.out("Panel steps: after the loop" if not restarts else f"Panel steps: after loop restart {restarts}")  # G-0671m (B40): each pass has a header, the last ones had none
        self.say_order()  # G-0715j (E41-06): the order of the steps, with what waits
        self.merge_green_first()  # G-0717x: a green pull request with two accepts merges before any vote
        self.vote_waiting(phase="answers")  # G-0476: the needs you answers first: a builder waits on each
        self.say_order_done()
        self._timed("pull requests", lambda: (self.judge_new(), self.merge_judged()))
        if not self.amend_done_early():  # G-0711d (E38-44): the review lane runs the amendment lane right after the pull requests, before the queue rows use up the seats
            self._timed("amendments", self.amend_lane)  # G-0702b (E36-01): a call that no rule matches, counted, becomes a vote on a new Yes rule; Q-1441: timed
        self.vote_waiting(phase="first")  # G-0476: then the plans and the queue decisions (G-0485: it times both itself)
        if self.end_lines_due():  # G-0711a (E38-42): the proof lines come before the last steps, a kill can no longer take them
            self.say_end_lines()
        self._timed("late", lambda: self.vote_waiting(phase="late"))  # the rechecks last
        self._timed("pull requests", lambda: self.own_pr_pass())  # G-0714d (E40-13): the last pass: a green own pull request is voted and merged, a pending one is re-polled for OWN_PR_WAIT_S
        self.out(f"Slice: loop {loop_s} s, panel {int(self.mono() - panel_from)} s, loop restarts {restarts}")  # G-0483, G-0499
        for line in judgelog.unasked_lines(self.root):
            self.out(line)  # G-0684d (RC-07): a refused ask that no later vote re-asked
        self.out(judgelog.counts_line(self.root))  # G-0618: the slice file, not this program only; G-0499: judge runs of the slice so far, with the slow_start and timeout lines
        self.out(self.phases_line(self.mono() - panel_from))  # G-0485; G-0702f: with the remainder, so the parts add up to the panel's seconds
        self.out(rolerotation.use_line(self.root))  # G-0504: who held a builder, tester or guide seat today
        if not getattr(self, "_seat_table_said", False):  # G-0676x: the table of seats per helper, once per slice
            self._seat_table_said = True
            for line in rolerotation.table_lines(self.root):
                self.out(line)
        for line in [headroom.use_line(self.root), *headroom.kept_lines(self.root, getattr(self, "_slice_from", 0))]:
            if line:
                self.out(line)  # G-0546: runs per helper inside its usage window, and a helper kept in reserve
        slice_turns = self._tally("turns", 0)  # G-0618: the last pass says its own turns, the slice says all of them
        self.out(f"Panel turns: answers {self._answer_turns[0]} of {self._answer_turns[1]} in the last pass"
                 + (f", {slice_turns} in this slice" if slice_turns > self._answer_turns[0] else ""))
        skips = getattr(self, "_answer_skips", [])
        if skips:  # G-0525: e2e 16 said `answers 0 of 2` and not why
            self.out("Panel answers not taken: " + ", ".join(skips[:8]) + (f", and {len(skips) - 8} more" if len(skips) > 8 else "") + ".")  # G-0653: none is dropped
            whys = [w for w in getattr(self, "_answer_whys", []) if self.said_once("why:" + w)]  # G-0666b: each reason once per slice, not again in every pass
            from deploy import panelstep as _ps
            again, whys = _ps.split_whys(whys)  # G-0696b (S3-14, e2e35 line 1667): the earlier line filed such a task under "handled by the panel"
            if again:
                self.out("Panel answers that need nobody, the loop or the panel starts them again by itself: " + "; ".join(again[:8])
                         + (f"; and {len(again) - 8} more" if len(again) > 8 else "") + ".")
            if whys:  # G-0610: why a voted wait stays with the owner, one fixed phrase per task
                self.out("Panel answers left to the owner, why: " + "; ".join(whys[:8]) + (f"; and {len(whys) - 8} more" if len(whys) > 8 else "") + ".")
            self._answer_whys = []
        self.cost_summary()  # G-0655: with the slice summary above, not between the loop end and the panel steps
        self.flow_counts()  # G-0681e (RB-23)
        self.helper_gaps()  # G-0681e (RA-4, RA-13)
        self.agent_results()  # G-0659: after the slice summary, the table of each agent's runs

    def say_order(self) -> None:
        """G-0715j (E41-06, Q-1651: 15 asks waited 2 h and the log never showed that answers come before plan votes; a scheduler logs its queue order): one line
        before the first step, the number of asks that wait, how many of them are overdue (the ones `answer_order` serves first), and the number of plans
        that wait. Counts and fixed words only. Never raises."""
        try:
            state = rootstate.read(self.root, self.today())
            asks = [k for k, st in (state.tasks or {}).items() if st == "needs owner"]
            over = sum(1 for g, t in asks if self.answer_order(g, t)[0] == 0)
            self.out(LINE_ORDER % (len(asks), over, len(state.plans or ())))
        except Exception:  # noqa: BLE001  a line never stops a slice
            pass

    def say_order_done(self) -> None:
        """G-0715j (E41-06): after the answers step, the proof that it ran before the first plan vote: asks voted, asks left and the fixed words that left them. Never raises."""
        try:
            done, total = getattr(self, "_answer_turns", (0, 0))
            skips = getattr(self, "_answer_skips", [])
            if total:
                words = sorted({str(x).rsplit(" ", 1)[-1] for x in skips})[:4]
                self.out(LINE_ORDER_DONE % (done, total, max(0, total - done), ", ".join(words) or "none"))
        except Exception:  # noqa: BLE001
            pass

    def judge_names(self) -> list:
        """G-0713a (E39-09): the roster of every judge draw, the project's panel first, then the other eligible judge agents of agents.yaml (`shadow.judge_roster`)."""
        return shadow.judge_roster(self.root, self.p.panel)

    def amend_done_early(self) -> bool:
        """G-0711d (E38-44): True when the review lane already ran the amendment lane in this slice (the lane is a program of its own, so the mark
        is in the slice file `judgeslice` keeps). Read only."""
        try:
            from deploy import judgeslice
            return judgeslice.was_said(self.root, AMEND_EARLY_KEY)
        except Exception:  # noqa: BLE001
            return False

    def ledger_lane_blocked(self, lane: str) -> bool:
        """G-0716w (E43-05, E43-23, Q-1740, Q-1736; e2e43: the amendment lane ran 447 s and every judge was silent, because each judge run reserves through the
        ledger and the ledger could not be read): True when `budget.read_ledger` fails now. The lane that needs a reservation is skipped, with ONE line
        per slice that names the cause. A ledger that reads is a plain False. Never raises."""
        try:
            cause = budget.ledger_cause(self.root)
            if not cause:
                return False
            try:
                from deploy import judgeslice
                first = judgeslice.said_once(self.root, "ledger_lane_skip")
            except Exception:  # noqa: BLE001
                first = True
            if first:
                self.out(LINE_LANE_LEDGER % (self.p.id, lane, cause))
            return True
        except Exception:  # noqa: BLE001
            return False

    def amend_lane(self) -> None:
        """G-0702b (E36-01, e2e36): the amendment lane of the panel (`deploy/amendlane.py`): count the calls that no rule matched, file a
        proposal for a new read only Yes rule, vote it with two judges of two platforms, and write it to the root's rules.yaml in shadow mode
        after a backup. One fixed line per step. A fault never stops the panel steps."""
        try:
            if self.ledger_lane_blocked("the amendment lane"):  # G-0716w (E43-05, Q-1740): its votes reserve through the ledger, so each would be refused
                raise _LaneSkipped
            from deploy import amendlane
            # G-0714d (E40-10): while a plan or an ask waits, the amendment votes take at most AMEND_LANE_MAX_S of one pass; the plans and the answers go next
            began = self.mono()
            limited = self._something_waits()
            amendlane.run(self.root, self.judge_names(), today=self.today(), out=self.out,
                          time_ok=(lambda: self.mono() - began < AMEND_LANE_MAX_S) if limited else None)
        except _LaneSkipped:
            pass
        except Exception:  # noqa: BLE001
            pass
        try:  # G-0712c: the trigger of the open questions for the owner files; at most 2 new ones in a slice, nothing waits
            from deploy import openqlane
            before = getattr(self, "_openq_filed", 0)
            self._openq_filed = before + len(openqlane.run(self.root, self.judge_names(), self.today(), out=self.out,
                                                           cap=openqlane.MAX_PER_SLICE - before))
        except Exception:  # noqa: BLE001
            pass

    def loop_has_work(self) -> bool:
        """G-0496: True when a goal task is queued or an open task row waits in the queue, what `goal next` would take. Read only."""
        if self.build_waits():
            return True
        try:
            from umwayi import taskqueue
            return bool(taskqueue.list_rows(self.root, status="open", kind="task"))
        except Exception:  # noqa: BLE001
            return False

    def loop_restart_wanted(self, result) -> bool:
        """G-0496: the loop ended because the panel had work, at least MIN_LOOP_RESTART_S of loop time are left and the project has work.
        G-0499: a restart follows the day budget as the first start does: in capped mode it does not start when the day's UU is spent
        (`over_cap`; open mode lifts the cap by design). The hard stop of 12 (`deploy/autocount.py`) does not apply: see docs/panel.md."""
        panel_ended = result.reason == "panel_work"
        if not panel_ended and result.reason == "loop_ended":
            # G-0556 (e2e19: every goal waited, the loop found no task to start and ended at 1433 of 3600 s; the panel then answered or handed the
            # waits): a loop that ended by itself starts again when the panel step made a task startable, so the slice is not left idle.
            panel_ended = bool(self.queued_tasks() - getattr(self, "_queued_before", frozenset()))
        if not panel_ended or self.stop_asked() or getattr(self, "_reserve_start", None) is None:
            return False
        if self.over_cap():
            self.out(LINE_LOOP_NO_AGAIN)
            return False
        return self._reserve_start - self.mono() >= MIN_LOOP_RESTART_S and self.loop_has_work()

    # ---- the review lane

    # The review lane is a process of its own, never a thread of this one (2026-12-13, the first run with lanes): the
    # logbook sets signal handlers around each write, and Python allows that in the main thread of a program only. In a
    # thread every write of the panel failed: two judges accepted the plan of G-0173, and neither the vote nor the
    # approval could be written. Nothing said so.

    def review_argv(self):
        """The command of the review lane: this driver's `review` command for the same project, home and projects file.
        None when the driver was not started from a projects file (a test, a caller of its own)."""
        if not getattr(self, "projects_file", None):
            return None
        argv = [sys.executable, "-m", "deploy.driver", "review", self.p.id, "--home", str(self.home),
                "--projects", str(self.projects_file), "--slice-seconds", str(int(self.slice_s))]
        left = self.deadline_left()
        if left is not None:  # G-0711a (E38-43, e2e38: the lane voted 1563 s past the slice end): it gets the slice end as a wall clock epoch
            argv += ["--deadline", f"{time.time() + left:.1f}"]
        return argv

    def deadline_left(self):
        """G-0711a: seconds to the slice deadline on this driver's clock, or None when no slice runs."""
        stop = getattr(self, "_slice_deadline", None)
        return None if stop is None else stop - self.mono()

    def set_deadline_epoch(self, epoch) -> None:
        """G-0711a (E38-43): the review lane's slice end from the epoch the main driver gave: `vote_time_ok` and the check waits stop by it."""
        self._slice_deadline = self.mono() + (float(epoch) - time.time())
        shadow.DEADLINE = self._slice_deadline if self.mono is time.monotonic else None

    def review_going(self) -> bool:
        lane = getattr(self, "_review", None)
        return lane is not None and lane[0].poll() is None

    def review_steps(self) -> None:
        """What the panel does, in the order of the steps after a slice. An error changes nothing: it is said."""
        try:
            self.__dict__.setdefault("_phase_s", {})
            lane_from = self.mono()  # E39-41: the wall time of this lane pass
            self._lane_attempted = set()
            self._lane_plan_rounds = {}
            for _round in range(MAX_REVIEW_ROUNDS):  # G-0711a (E38-46): a pull request opened while the queue is voted is read before the next queue row
                self._lane_pulls = self.open_pull_numbers()
                for waiting in self._lane_attempted & self._lane_pulls:  # E39-37: a plan voted in the last round that still has no row
                    self._lane_plan_rounds[waiting] = self._lane_plan_rounds.get(waiting, 0) + 1
                self._in_review_lane = True
                self.merge_green_first()  # G-0717x: a green pull request with two accepts merges before any vote
                self.vote_early()
                self._timed("pull requests", lambda: (self.judge_new(), self.merge_judged()))  # G-0711a (E38-47): timed for the `Panel phases` line
                if self.said_once(AMEND_EARLY_KEY):  # G-0711d (E38-44): once per slice, after the pull requests and before the plans and the queue rows
                    self._timed("amendments", self.amend_lane)
                if self.said_once("panel_order"):
                    self.say_order()  # G-0715j (E41-06): once per slice in the lane too
                self.vote_waiting()
                if not self.pull_waits_in_lane() or not self.vote_before_deadline():
                    break
            self._timed("pull requests", lambda: self.own_pr_pass())  # G-0714d (E40-13): the loop's own pull requests merge in the lane, not only at the slice end
        except Exception:  # noqa: BLE001  the review lane never ends a slice
            self.out(f"Project {self.p.id}: the review lane met an error. Nothing more was done in it.")
        finally:
            self.close_ci_watches()  # N-07: the side threads end with the pass
            self._lane_wall_s = int(self.mono() - lane_from) if "lane_from" in locals() else 0
            self.save_review_phases()

    def open_pull_numbers(self) -> set:
        """G-0711a (E38-46, E38-33): what waits for a judge and has no vote row: `pr:N` for each pull request of the loop, `plan:G` for each
        plan that waits for the panel and (Q-1936) `ask:G:T` for each task that needs an answer. Empty on any fault."""
        try:
            rows = {r.get("pr") for r in shadow.read_rows(self.home / SHADOW_FILE)}
            ids = {r.get("id") for r in shadow.read_rows(self.home / SHADOW_FILE)}
            state = rootstate.read(self.root, self.today())
            found = {f"pr:{n}" for n in self.live_pulls(state).values() if n not in rows}
            # Q-1936 (e2e56: the needs owner answer of G-M0207 waited 10 min for the queue round, build-1 idle 914 s): `ask:G:T` for each task that
            # needs an answer and has no `answer:G:T` vote row, so the queue step of the lane ends for it as it does for a pull request or a plan
            asks = {f"ask:{g}:{t}" for (g, t), st in (state.tasks or {}).items() if st == "needs owner" and f"answer:{g}:{t}" not in ids}
            return found | asks | {f"plan:{g}" for g in (state.plans or ()) if f"plan:{g}" not in ids}
        except Exception:  # noqa: BLE001
            return set()

    def queue_time_gate(self):
        """G-0721c: the `time_ok` of the queue step, with `why()` naming the condition that failed last: `vote_time` (the share of the slice) or `pull_first`
        (a pull request or a finished check waits in the review lane). The skip line of each row then says which."""
        def ok() -> bool:
            if not self.vote_time_ok():
                self._queue_why = "vote_time"
                return False
            if self.pull_waits_in_lane():
                self._queue_why = "pull_first"
                return False
            return True
        ok.why = lambda: getattr(self, "_queue_why", "vote_time")
        return ok

    def pull_waits_in_lane(self) -> bool:
        """G-0711a (E38-46, e2e38: PR 576 waited 27 minutes behind 35 queue votes; E38-33: plans waited behind queue rows): True in the review lane
        when a pull request or a plan appeared after this round began and has no vote row. The queue step ends then, and the next round reads it
        first (pull requests, then plans, then the queue). False outside the lane."""
        if not getattr(self, "_in_review_lane", False):
            return False
        now = self.open_pull_numbers()
        if now - getattr(self, "_lane_pulls", set()):
            return True
        if self.own_ci_done():  # G-0714d (E40-13): a pull request passed over for its running checks is read as soon as they end
            return True
        if self.merge_due():  # G-0721a: a veto window that ended is finished at once, not after the queue rows
            return True
        # E39-37 (e2e39: two plans whose vote lost a judge to the logbook lock waited 15 to 17 minutes while 13 queue rows voted first): a plan
        # voted in this round that still has no vote row goes before the next queue row, in the next round, at most LANE_PLAN_ROUNDS times
        rounds = getattr(self, "_lane_plan_rounds", {})
        return any(p.startswith("plan:") and rounds.get(p, 0) < LANE_PLAN_ROUNDS for p in now & getattr(self, "_lane_attempted", set()))

    def review_beside(self, env=None) -> bool:
        """Start the panel's steps in a process of their own, so the loops go on. False when one is still going or
        when it cannot be started."""
        argv = self.review_argv()
        if self.review_going() or argv is None:
            return False
        self.review_wait()  # the reader of the one before
        try:
            self._review = self._start(dict(self.environ, PYTHONPATH=TOOL, PYTHONDONTWRITEBYTECODE="1") if env is None else env, argv)
        except OSError:
            self._review = None
            return False
        return True

    def review_wait(self) -> None:
        lane = getattr(self, "_review", None)
        if lane is not None:
            proc, _tail, reader = lane
            try:
                left = self.deadline_left()  # G-0711a (E38-43): the lane stops by the slice deadline; a little time lets it write its last vote
                proc.wait(timeout=REVIEW_WAIT_S if left is None else max(REVIEW_GRACE_S, min(REVIEW_WAIT_S, left + REVIEW_GRACE_S)))
            except subprocess.TimeoutExpired:
                self._end(proc)
            reader.join(5)
            self._review = None

    def stuck(self, watch: dict) -> bool:
        """Scan 12 (Q-0378): the driver only reacted to an exit, the stop flag, the cap, the slice end or panel work, so
        a loop that could move nothing held its slice to the end, up to six hours. As a watchdog (systemd WatchdogSec):
        True when what a slice can change (`mark`) has not changed for WATCHDOG_S and no task is running. A task that
        is being built is progress the mark does not show, so it is never cut. A mark that cannot be read is not
        stuck. The next loop starts fresh: what the old one had given up on in its memory is tried again."""
        try:
            now, mark = self.mono(), self.mark()
            if mark is None or any(state == "running" for _key, state in mark[1]):
                watch.clear()
                return False
            if watch.get("mark") != mark:
                watch.update(mark=mark, since=now)
                return False
            return now - watch["since"] >= WATCHDOG_S
        except Exception:  # noqa: BLE001
            return False

    def mark(self):
        """What a slice can change, as one value: the goals, each task's state, the plans that wait and the open task
        rows. Two equal marks mean the slice between them moved nothing. None when it cannot be read."""
        try:
            from umwayi import goalstate as gs, taskqueue
            state = rootstate.read(self.root, self.today())
            return (tuple(gs.list_goals(self.root)), tuple(sorted((state.tasks or {}).items())), tuple(state.plans or ()),
                    tuple(r.id for r in taskqueue.list_rows(self.root, status="open", kind="task")))
        except Exception:  # noqa: BLE001
            return None

    def run_many(self, slices: int) -> Result:
        """`run --slices N`: up to N slices one after another, so the work goes on while the queue has tasks (the owner,
        2026-12-12). Each slice is a whole `run`, with every gate of one. The next one starts only when the last one
        moved something (`mark`), the stop flag is not set and the day's cap is not reached; so a root where nothing
        can move ends after one slice, and never spins."""
        before = self.mark()
        result = self.run()
        for n in range(2, slices + 1):
            if result.reason not in ENDED:
                break
            after = self.mark()
            if result.reason != "panel_work" and (after is None or after == before):  # the panel just acted: its merge shows at the next start
                self.out(f"Project {self.p.id}: the last slice moved nothing. No further slice is started.")
                break
            if self.stop_asked() or self.over_cap():
                self.out(f"Project {self.p.id}: the stop flag is set or the day's cap is reached. No further slice is started.")
                break
            if self.new_code():
                break  # the root took new code of the driver itself: `keep` starts again on it before the next slice
            self.out(f"Project {self.p.id}: slice {n} of at most {slices} starts.")
            before, result = after, self.run()
        return result

    def push_seeded_main_goal(self, **seams) -> str:
        """G-0367 (owner 2026-12-20): a main goal the seed wrote goes through main goal creation before Boot starts the first
        goal: the helpers get the context and the code map in their one session, then one grow pass makes the vetted tree
        (`deploy/seedgoal.py`). A fault is one line and never stops the slice."""
        try:
            from deploy import seedgoal
            word = seedgoal.step(self.root, out=lambda line: self.out(f"Project {self.p.id}: {line}"), today=self.today(),
                                 spent=self.spent["seed_goal"], **seams)
            self.seed_idle_line("seed_goal", "UMWAYI_SEED_GOAL", word, SEED_GOAL_IDLE)
            return word
        except Exception as e:  # noqa: BLE001
            self.out(f"[{self.p.id}] Main goal: the seeded main goal could not be pushed ({type(e).__name__}), the slice goes on.")
            return "failed"

    def push_seeded_queue(self, main_word="none", **seams) -> str:
        """G-0368 (owner 2026-12-20): the open task rows of a seeded queue go through goal creation after the main goal, before
        Boot starts the first goal: `goal next` is started up to ten times, oldest row first, within the day's cap and a third of
        the slice (`deploy/seedqueue.py` says how and what it records). This file starts the commands; the module starts none.
        A fault is one line and never stops the slice."""
        try:
            from deploy import boot, container, first_goal, seedqueue
            from umwayi import kill

            def start(argv, timeout_s) -> tuple:  # this file is one of the files that start processes
                try:
                    done = subprocess.run(argv, cwd=first_goal.TOOL, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                          check=False, timeout=timeout_s,
                                          env=seedqueue.child_env(os.environ, first_goal.TOOL, container.CHILD_TOKEN_NAMES))
                    return done.returncode, (done.stdout or "") + (done.stderr or "")
                except (OSError, subprocess.SubprocessError):
                    return -1, ""
            seams.setdefault("run", start)
            seams.setdefault("guide_of", lambda root: boot.pick_guide(root, getattr(self.p, "guides", ())))
            word = seedqueue.step(self.root, out=lambda line: self.out(f"Project {self.p.id}: {line}"), cap_uu=(testmode.LIFTED if testmode.on(self.environ) or budget.open_mode(self.root, self.today())
                                          else self.p.daily_cap_uu),  # G-0593: test mode and open mode lift the day cap
                                  spent_uu=rootstate.spent_today_uu(self.root, self.today()), main_word=main_word,
                                  kill_stopped=kill.stopped(kill.state(self.root)), stop_asked=self.stop_asked(),
                                  budget_s=self.slice_s // 3, mono=self.mono, environ=self.environ, today=self.today(),
                                  spent=self.spent["seed_queue"], **seams)
            self.seed_idle_line("seed_queue", "UMWAYI_SEED_QUEUE", word, SEED_QUEUE_IDLE)
            return word
        except Exception as e:  # noqa: BLE001
            self.out(f"[{self.p.id}] Queue: the seeded rows could not be pushed ({type(e).__name__}), the slice goes on.")
            return "failed"

    def seed_idle_line(self, name, env_name, word, table) -> None:
        """G-0384 (Q-1118): a seed step whose switch is ON and that did nothing and printed nothing says so in one line. The
        word is the fixed word the step returned; only the words in `table` print, and nothing else is said."""
        try:
            if str(self.environ.get(env_name, "")).strip() == "1" and word in table:
                self.out(f"Project {self.p.id}: {name}: {table[word]}")
        except Exception:  # noqa: BLE001  a report line never stops the slice
            pass

    def print_boot_today(self) -> None:
        """G-0386 (guide G-0354 point 3, Q-1123): `Boot today: T of N starts, U UU planned`, the first line the driver prints. The
        container prints the switch line before the root is restored, and the counter lives in the root, so this line follows it
        directly. A report line never stops the slice."""
        try:
            from deploy import autocount, boot
            if testmode.on(self.environ):  # G-0534: one fixed line, the first of the slice log
                self.out(f"[{self.p.id}] " + testmode.LINE)
            autocount.reset_said()  # G-0537: a new slice says the hard stop once per reason again
            self.out(f"[{self.p.id}] " + autocount.today_line(self.root, self.today(), self.environ))  # G-0459: the first line of a slice
            self.out(f"[{self.p.id}] " + boot.today_line(self.root, self.today(), self.environ))
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def worst_case_line(limits, open_mode) -> str:
        """G-0684b (guide G-0395 ask 4): one fixed line per slice with the worst case of the size class budgets (`taskuu.SIZE_FALLBACK_UU`):
        one 9+ file task and one plan of `goalpacket.MAX_TASKS` such tasks, without and with `goalfix.MAX_TRIES` fix tries, from the real
        limits and `budget.task_worst_case_uu`."""
        from umwayi import goalfix, goalpacket, needsyou, taskuu
        run, day, n, r, k = limits["per_run"], limits["per_day"], goalpacket.MAX_TASKS, needsyou.MAX_RECHECKS, goalfix.MAX_TRIES
        big = min(taskuu.SIZE_FALLBACK_UU["9+"], taskuu.CEILING_UU)
        sizes = ", ".join(f"{c} files {v} UU" for c, v in taskuu.SIZE_FALLBACK_UU.items())
        return (f"Budget worst case ({'open' if open_mode else 'capped'} mode; task budgets with no history: {sizes}): a task of 9+ files "
                f"{budget.task_worst_case_uu(big, run, r, open_mode, day)} UU, {budget.task_worst_case_uu(big, run, r, open_mode, day, k)} UU with {k} fix tries; "
                f"a plan of {n} such tasks {budget.slice_worst_case_uu(big, run, r, open_mode, n, day)} UU, "
                f"{budget.slice_worst_case_uu(big, run, r, open_mode, n, day, k)} UU with fix tries (per run {run} UU, per day {day} UU, {r} renewals)")

    def print_budget_mode(self) -> None:
        """G-0510 (guide G-0371 point 1): one fixed line per slice that says the budget mode, so an open mode is not forgotten. The
        per run ceiling is the owner's `limits.per_run`. A report line never stops the slice."""
        try:
            from umwayi import gapfeed, goalfix, needsyou, units
            ceiling = units.load(self.root, self.today()).limits["per_run"]
            self.out(self.worst_case_line(units.load(self.root, self.today()).limits, budget.open_mode(self.root, self.today())))  # G-0684b
            if budget.open_mode(self.root, self.today()):
                # G-0676v (guide G-0393 ask 1, on purpose): the worst case of the panel's renewals, computed from the real constants
                # G-0684b: the figure counts the task budget too (the old one, renewals times the per run ceiling, left it out)
                from umwayi import taskuu
                big = min(taskuu.SIZE_FALLBACK_UU["9+"], taskuu.CEILING_UU)
                task_worst = budget.task_worst_case_uu(big, ceiling, needsyou.MAX_RECHECKS, True)
                self.out(f"Budget mode: open (limits.mode in units.yaml); a task may end over its limit by up to one run, "
                         f"the per run ceiling is {ceiling} UU; worst case of panel renewals: {task_worst} UU for one task of {big} UU "
                         f"({needsyou.MAX_RECHECKS + 1} allowances, each ends at most one run of {ceiling} UU over), {task_worst * gapfeed.MAX_OPEN} UU for a slice "
                         f"with {gapfeed.MAX_OPEN} open gap rows; with {goalfix.MAX_TRIES} fix tries in each allowance "
                         f"(a paper bound: a yes of the panel does not give counted fix tries again, a task with its tries used ends at fix_cap): "
                         f"{budget.task_worst_case_uu(big, ceiling, needsyou.MAX_RECHECKS, True, None, goalfix.MAX_TRIES)} UU")  # G-0690h (G-0397 ask 1); Q-1410: the old text said a yes starts the tries again, the code does not (tests/test_g0698c_open_chain.py)
            else:
                # G-0690h (guide G-0397 ask 1): the capped line states its worst case too, from the same function as the open one
                from umwayi import bedrockgate, taskuu
                big = min(taskuu.SIZE_FALLBACK_UU["9+"], taskuu.CEILING_UU)
                day, k = units.load(self.root, self.today()).limits["per_day"], goalfix.MAX_TRIES
                self.out(f"Budget mode: capped (limits.mode in units.yaml); every counted limit stops a run, "
                         f"the per run ceiling is {ceiling} UU; worst case: {budget.task_worst_case_uu(big, ceiling, needsyou.MAX_RECHECKS, False, day)} UU "
                         f"for one task of {big} UU ({budget.task_worst_case_uu(big, ceiling, needsyou.MAX_RECHECKS, False, day, k)} UU with {k} fix tries), "
                         f"never more than the day cap of {day} UU; open mode would allow {budget.task_worst_case_uu(big, ceiling, needsyou.MAX_RECHECKS, True)} UU; "
                         f"the Bedrock stop at {bedrockgate.STOP_PERCENT} percent of the credits ends Bedrock runs first")
        except Exception:  # noqa: BLE001
            pass

    def print_spent(self) -> None:
        """G-0376 (guide G-0347 point 4): one line with the MEASURED requests of each spending step of this slice. The container
        measured the session probe and the model rows and passed the two numbers in the environment; this slice measured the seed
        steps. Printed only when the container asked, so a run of the driver alone prints nothing new."""
        try:
            from umwayi import switches
            if switches.SPENT_ENV_SESSION not in self.environ:
                return
            self.out(switches.spent_line(self.environ.get(switches.SPENT_ENV_SESSION), self.environ.get(switches.SPENT_ENV_ROWS),
                                         sum(self.spent["seed_goal"]), sum(self.spent["seed_queue"])))
        except Exception:  # noqa: BLE001  a report line never stops the slice
            pass

    def boot_first_goal(self, **seams) -> bool:
        """G-0343 (Q-0940): a slice with no approved goal starts the first planning goal itself (`deploy/boot.py` says how
        and what it never does). True when a goal was started. A failure here never stops the slice."""
        try:
            from deploy import boot, first_goal
            from umwayi import kill
            if getattr(self, "_boot_tried", False):  # G-0384: the day limit is off, so one try per slice is kept here
                self.out(f"[{self.p.id}] {boot.LINE_SKIP_SLICE}")
                return False
            self._boot_tried = True

            def start(argv) -> int:  # this file is one of the files that start processes; boot.py starts none
                try:
                    return subprocess.run(argv, cwd=first_goal.TOOL, stdin=subprocess.DEVNULL, check=False, timeout=boot.START_TIMEOUT_S,
                                          env={**os.environ, "PYTHONPATH": first_goal.TOOL}).returncode
                except (OSError, subprocess.SubprocessError):
                    return -1
            seams.setdefault("run", start)
            seams.setdefault("stop", start)  # G-0397 (Q-1137): Boot stops its own goal that got no plan, with the same runner
            seams.setdefault("rows_needed", self.rows_needed("plan"))  # G-0383 (Q-1114): said next to the waiting plan
            return boot.step(root=self.root, project_id=self.p.id, guides=getattr(self.p, "guides", ()),
                             panel_approves=bool(getattr(self.p, "panel_approves", False)),
                             daily_cap_uu=self.p.daily_cap_uu, spent_uu=rootstate.spent_today_uu(self.root, self.today()),
                             today=self.today(), environ=self.environ, kill_stopped=kill.stopped(kill.state(self.root)),
                             stop_asked=self.stop_asked(), out=lambda line: self.out(f"[{self.p.id}] {line}"),
                             log=lambda added, checked, not_done: logbook.append(self.root, logbook.Entry(
                                 shadow.log_today(self.root, self.today()), "umwayi deploy", added, checked, not_done)),
                             **seams)
        except Exception as e:  # noqa: BLE001
            self.out(f"[{self.p.id}] Boot: it failed ({type(e).__name__}), the slice goes on.")
            return False

    def ask_main_goal(self, run=None) -> bool:
        """The owner, 2026-12-12: a project has a main goal, and the queue is fed from it. Before a slice, when the root
        has a `main-goal.md` in shape and fewer than `maingoal.LOW_ROWS` open task rows can be planned, the guide of the
        newest goal is asked once: are we there, and what is left? What it names becomes task rows (`deploy/maingoal.py`),
        which the slice then plans and builds. The same question (the same file and the same rows) is never asked twice,
        and at most `maingoal.MAX_ASKS_A_DAY` questions are asked a day; both are kept in a small file of the home. So
        the queue grows when the owner adds to the main goal, and a project that is there stays quiet. True when the
        guide was asked. A failure here never stops the slice."""
        try:
            from deploy import maingoal
            from umwayi import goalstate as gs
            if not (self.root / maingoal.FILE).is_file() or maingoal.plannable(self.root) >= maingoal.LOW_ROWS:
                return False
            key = maingoal.key(self.root)
            if key is None:
                self.out(f"Project {self.p.id}: {maingoal.FILE} is not in shape (python3 -m deploy.maingoal ROOT says why). "
                         "The main goal was not asked about.")
                return False
            path, today = self.home / MAIN_GOAL_STATE, self.today()
            try:
                state = json.loads(path.read_text(encoding="utf-8"))
                state = state if isinstance(state, dict) else {}
            except (OSError, ValueError):
                state = {}
            asks = state.get("asks", 0) if state.get("day") == today and isinstance(state.get("asks"), int) else 0
            if state.get("key") == key or asks >= testmode.ceiling(maingoal.MAX_ASKS_A_DAY, self.environ):
                return False
            guides = [g for g in (gs.read_goal(self.root, n).get("guide") for n in reversed(gs.list_goals(self.root))) if g]
            if not guides:
                self.out(f"Project {self.p.id}: no goal names a guide yet, so the main goal was not asked about.")
                return False
            kw = {} if run is None else {"run": run}
            maingoal.ask(self.root, guides[0], today, out=lambda line: self.out(f"Project {self.p.id}: {line}"), **kw)
            after = maingoal.key(self.root)  # the rows just added are part of the question that was asked
            fsutil.atomic_write(path, json.dumps({"key": after, "day": today, "asks": asks + 1}).encode("utf-8"))
            return True
        except Exception:  # noqa: BLE001
            self.out(f"Project {self.p.id}: the main goal could not be asked about.")
            return False

    def standin_line(self) -> bool:
        """G-0676w: one line at the slice start for a project that names a panel of three and a guide: whether the stand-in flow (the main
        goal talk with no user and the grow pass) is on. UMWAYI_STANDIN_FLOW=0 is off, anything else is on. True when the line was printed.
        Never raises."""
        try:
            if len(tuple(getattr(self.p, "panel", ()) or ())) < 3 or not getattr(self.p, "guides", ()):
                return False
            word = "off (UMWAYI_STANDIN_FLOW=0)" if self.environ.get("UMWAYI_STANDIN_FLOW") == "0" else "on (UMWAYI_STANDIN_FLOW=0 turns it off)"
            self.out(f"Project {self.p.id}: the stand-in main goal flow is {word}.")
            return True
        except Exception:  # noqa: BLE001
            return False

    def shadow_flow(self, run=None) -> bool:
        """G-0672q (Q-1316, Q-1329, Q-1330, Q-1317): the owner's flow with no person in it, for a project in shadow mode (it
        names a panel of three and a guide). (1) No `main-goal.md`: an existing project with a README is taken in
        (`deploy/absorb.py`: code map, bigger context, a draft with a Refactor module first), and the draft, taken in or left
        by the project's seed, goes through the stand-in talk of `deploy/maingoal.py`: the panel researches, votes, and the talk
        writes the file. At most two talks a day. (2) A main goal that is in shape: the grow pass runs in a thread beside the
        loops (`maingoal.grow_due(make_tree=True)`), so a module becomes goals with no heading written by a person; one thread
        at a time, and the pass keeps its own day limits. True when a talk or a grow pass was started. Never raises, never
        stops the slice. UMWAYI_STANDIN_FLOW=0 switches it off."""
        try:
            panel, guides = tuple(getattr(self.p, "panel", ()) or ()), tuple(getattr(self.p, "guides", ()) or ())
            if len(panel) < 3 or not guides or self.environ.get("UMWAYI_STANDIN_FLOW") == "0":
                return False
            from deploy import absorb, maingoal
            say = lambda line: self.out(f"Project {self.p.id}: {line}")  # noqa: E731
            if not (self.root / maingoal.FILE).exists():
                draft, today = self.root / maingoal.DRAFT_FILE, self.today()
                if not draft.is_file():
                    absorb.absorb_if_due(self.root, today=today, out=say)  # G-0678: `absorb.due` (a README or code, never over a main goal or a draft)
                if not draft.is_file():
                    return False
                path = self.home / "standin-talk.json"
                try:
                    state = json.loads(path.read_text(encoding="utf-8"))
                    tries = state.get("tries", 0) if state.get("day") == today and isinstance(state.get("tries"), int) else 0
                except (OSError, ValueError, AttributeError):
                    tries = 0
                if tries >= 2:
                    return False
                fsutil.atomic_write(path, json.dumps({"day": today, "tries": tries + 1}).encode("utf-8"))
                kw = {} if run is None else {"run": run}
                maingoal.standin_talk(self.root, guides[0], list(panel[:3]), today, out=say, **kw)
                return True
            old = getattr(self, "_grow_thread", None)
            if old is not None and old.is_alive():
                return False
            kw = {} if run is None else {"run": run}
            self._grow_thread = threading.Thread(
                target=lambda: maingoal.grow_due(self.root, when=self.today(), out=say, guides=list(guides), panel=list(panel),
                                                 make_tree=True, **kw), daemon=True)
            self._grow_thread.start()
            return True
        except Exception:  # noqa: BLE001
            return False

    def maybe_scan(self) -> bool:
        """Muse try 6, step 15: the scan runs at most once per day and project, in an idle pass (no task
        running, no pull request waiting on it), the way the driver runs its other daily work. Code only:
        the scan starts no helper and spends no UU. Never raises, never stops the slice."""
        if self.finish_mode():  # G-0723a: a scan files new queue rows: new work
            return False
        try:
            from umwayi import scan as _scan
            day = self.today()
            return bool(_scan.maybe_scan(self.root, self.home, day, self.out,
                                         is_idle=lambda root: _scan.idle_now(
                                             root, read_state=lambda: rootstate.read(root, day))))
        except Exception:  # noqa: BLE001  a scan that cannot start waits for a later pass
            return False

    def maybe_scan_dead(self) -> bool:
        """G-0505 (owner, 2026-12-23): once per UTC day and project the read only dead code scan runs (`umwayi/scan_dead.py`):
        at most 3 new queue rows a day for goal creation to plan. The main goal text is read to drop what it names and goes
        nowhere else. Never raises, never stops the slice."""
        if self.finish_mode():  # G-0723a
            return False
        try:
            from deploy import maingoal
            from umwayi import scan_dead
            try:
                goal_text = maingoal.read(self.root)
            except Exception:  # noqa: BLE001  no main goal: the scan runs without it
                goal_text = ""
            return bool(scan_dead.maybe_run(self.root, self.home, self.today(), goal_text,
                                            out=lambda line: self.out(f"Project {self.p.id}: {line}")))
        except Exception:  # noqa: BLE001
            return False

    def keep(self, pause_s: int = KEEP_PAUSE_S, rounds=None) -> Result:
        """`keep`: the owner starts this once and no slice is started or restarted by hand after it (the owner,
        2026-12-12). A round is `run_many(MAX_SLICES)`: slices one after another while they move something. When a round
        ends (nothing moved, the day's cap is reached, the loop asked or failed, the root could not be prepared) it waits
        `pause_s` and starts the next round, so new task rows, an owner's answer, a merged pull request, a grown main goal
        or a new day are picked up by themselves. It ends only on the stop flag (also during the wait), on a project
        that is not enabled or past its deadline, or after MAX_KEEP_FAILS rounds in a row that ended on a failed loop:
        then a person has to look. `rounds` bounds it for a test. Every gate of a slice holds in every round.

        It runs the newest code by itself. Before every round the root is fast forwarded, and when that moved the root
        to another commit than the one this process started on, and the driver's code is the root's (the self build),
        the same command is started again in this process. So a merged pull request that changes the driver, the panel
        step or the loop is in use at the next round, with no restart by hand. Between two slices of a round the same
        check ends the round early."""
        fails, n = 0, 0
        self.started_head = self.code_head()
        self.start_self_state()
        self.out(f"Project {self.p.id}: the goal tree grows on its own: start the grow runner with "
                 "python3 -m deploy.maingoal keep in the root.")
        while True:
            if self.started_head is not None and not self.stop_asked():
                self.care_root()
                if self.new_code():
                    self.out(f"Project {self.p.id}: the root took new code from main. The driver starts again on it now.")
                    try:
                        self.restart()
                    except OSError:
                        self.out(f"Project {self.p.id}: the driver could not start again. It goes on with the code it has.")
                        self.started_head = self.code_head()
                    else:
                        return Result(0, "new_code")
            n += 1
            result = self.run_many(MAX_SLICES)
            if result.reason == "stop_flag" or self.stop_asked():
                self.out(f"Project {self.p.id}: the stop flag is set. Keeping on ends here.")
                return result
            if result.reason in GIVES_UP:
                return result
            fails = fails + 1 if result.reason == "loop_failed" else 0
            if fails >= MAX_KEEP_FAILS:
                self.out(f"Ask me first: project {self.p.id}: the loop failed in {fails} rounds in a row. Keeping on ends "
                         "here; read the lines above, then start it again.")
                return result
            if rounds is not None and n >= rounds:
                return result
            if self.new_code():
                continue  # no pause: the driver starts again on the new code first
            self.out(f"Project {self.p.id}: round {n} ended ({result.reason}). The next one starts in {pause_s} seconds; "
                     "stop it with: python3 -m deploy.driver stop " + self.p.id)
            waited, mark, had_work = 0, self.pause_mark(), self.panel_work()
            while waited < pause_s and not self.stop_asked():
                step = min(KEEP_STEP_S, pause_s - waited)
                self.sleep(step)
                waited += step
                why = self.pause_over(mark, had_work, waited)
                if why:
                    self.out(f"Project {self.p.id}: {why}, so the wait ends after {waited} seconds and the next round "
                             "starts now.")
                    break
            if self.stop_asked():
                self.out(f"Project {self.p.id}: the stop flag is set. Keeping on ends here.")
                return result

    def pause_mark(self):
        """What the wait between two rounds watches: the state of every task, the plans that wait, the open decision
        rows and the kill switch, as one value. None when the root cannot be read: then the wait runs its whole time."""
        try:
            state = rootstate.read(self.root, self.today())
            return (tuple(sorted((state.tasks or {}).items())), tuple(state.plans or ()), tuple(state.owner_rows or ()),
                    state.kill)
        except Exception:  # noqa: BLE001
            return None

    def pause_over(self, mark, had_work: bool, waited: int) -> str | None:
        """The owner, 2026-12-13: "the 10 minute pause is a huge waste of time unless it is for good reason". The good
        reason is a root in which nothing can move: then a round every few seconds would only spin. So the wait ends
        early, with its reason as words, as soon as something did move: the root's tasks, plans or open questions are
        not what they were when the wait began (a goal was approved, an answer was given, a task was merged or planned),
        or the panel has something to do that it did not have then (the checks of a pull request ended). Work the last
        round already saw and left is no reason: that would spin. Read only; None while nothing changed."""
        now = self.pause_mark()
        if mark is not None and now is not None and now != mark:
            return "the root's tasks, plans or open questions changed"
        if not had_work and waited % PANEL_LOOK_S == 0 and self.panel_work():
            return "the panel has something to do"
        return None

    def _video_state(self) -> tuple:
        """(settled, failed_once): pull request numbers this driver already settled (made, refused, no script, or read
        failed twice) and ones read exactly once with no answer. Memory only, next to the files in the home's
        story-videos folder that carry the same facts across slices."""
        if getattr(self, "_video_settled", None) is None:
            self._video_settled = set()
        if getattr(self, "_video_once", None) is None:
            self._video_once = set()
        return self._video_settled, self._video_once

    def make_clip(self, pull_of=None, make=None) -> int:
        """The owner's video line in the root's units.yaml (2026-12-12): after a slice, the story of one pull request in review that has
        no clip yet is made into a short video in the home's `story-videos` folder (`deploy/storyclip.py`: free, local,
        no helper run, measured against the owner's video parameters before it is handed over). One clip a slice, and a
        pull request never waits for it. A pull request with no video script, or one whose clip was made or refused,
        is passed over. A pull request that could not be read is tried once more on a later slice, and never a third
        time. Off unless units.yaml has a video line with mode on and caps above 0 (`units.video_gate`, estimate 0 UU:
        a local render). One logbook entry, counts only. A failure here never
        changes how the slice ended. Returns how many clips were handed over."""
        if self.stop_asked():
            return 0
        try:
            from deploy import storyclip
            from umwayi import goalpr
            if goalpr.video_word(self.root, self.today()) != "within_cap":
                return 0
            out = self.home / CLIPS_DIR
            state = rootstate.read(self.root, self.today())
            settled, once = self._video_state()
            for (goal, task), number in sorted((state.pulls or {}).items(), key=lambda kv: kv[1]):
                if (state.tasks or {}).get((goal, task)) != "in review":
                    continue
                if number in settled:
                    continue  # settled before: made, refused, no script, or read failed twice
                if (out / f"pr-{number}.mp4").exists():
                    settled.add(number)
                    continue
                work = out / f"pr-{number}"
                marker = work / "read-failed"
                if work.exists() and not marker.exists():
                    settled.add(number)
                    continue  # made, refused, or no script: final
                retry = number in once or marker.exists()
                if retry:  # read failed once before: this is the one more try, never a third time
                    once.discard(number)
                    try:
                        marker.unlink()
                    except OSError:
                        pass
                else:
                    work.mkdir(parents=True, exist_ok=True)
                try:
                    got = (pull_of or storyclip.read_pull)(str(self.root), number)
                except Exception:  # noqa: BLE001  a failed read counts as a failed read, and is tried once more
                    got = None
                if got is None:
                    if retry:
                        settled.add(number)  # read failed twice: never a third time
                    else:
                        once.add(number)
                        try:
                            marker.write_text("the pull request could not be read once", encoding="utf-8")
                        except OSError:
                            pass
                    continue
                if storyclip.scenes_of(got[0]) is None:
                    settled.add(number)
                    continue
                said = []
                try:
                    from umwayi import blocklist
                    blocked = tuple(blocklist.words(self.environ) or ())
                except Exception:  # noqa: BLE001
                    blocked = ()
                try:
                    clip = (make or storyclip.make)(number, got[0], out, link=got[1], say=said.append, blocked=blocked)
                finally:
                    settled.add(number)  # made or refused: final either way, never read again
                for line in said:
                    self.out(f"Project {self.p.id}: {line}")
                try:
                    logbook.append(self.root, logbook.Entry(
                        shadow.log_today(self.root, self.today()), "umwayi deploy",
                        f"Story video of project {self.p.id}: pull request {number}, 0 units (local render, free), "
                        + ("handed over" if clip else "not handed over"),
                        "the video line of units.yaml is on and the estimate of 0 UU is within its caps; the words on screen were scanned and the file was measured "
                        "against the video parameters before it was handed over",
                        "Nothing was posted. Posting a video is the owner's act."))
                except Exception:  # noqa: BLE001
                    pass
                return 1 if clip else 0
        except Exception:  # noqa: BLE001
            self.out(f"Project {self.p.id}: the video of a story could not be made.")
        return 0

    def log_helpers(self) -> bool:
        """G-0263: one logbook entry at every slice start with the installed helper versions and the pin, as the
        container read them. So a later break can be traced to a version change. With nothing read (a run on a laptop,
        outside the container) nothing is written. A failure here never stops the slice."""
        versions = self.environ.get("UMWAYI_HELPER_VERSIONS")
        if not versions or not _PLAIN.fullmatch(versions):
            return False
        pin = self.environ.get("UMWAYI_HELPER_PIN") or "none"
        pin = pin if _PLAIN.fullmatch(pin) else "unreadable"
        try:
            from umwayi import logbook
            logbook.append(self.root, logbook.Entry(shadow.log_today(self.root, self.today()), "umwayi deploy",
                                                    f"Slice start of project {self.p.id}: helper versions: {versions}; pin: {pin}",
                                                    "the container read each helper's version flag before the slice",
                                                    "Nothing was started by this entry."))
            return True
        except Exception:  # noqa: BLE001
            return False

    def _revet_marker(self) -> Path:
        return Path(self.root) / ".umwayi" / f"revet-{self.today()}"

    def _plan_age_days(self, goal):
        """How many days the plan of `goal` has waited: the age of its plan file. None when that cannot be read."""
        try:
            from umwayi import goalstate as gs
            return (time.time() - os.stat(gs.goal_dir(self.root, goal) / "plan.json").st_mtime) / 86400.0
        except Exception:  # noqa: BLE001
            return None

    def revet_plans(self, plan=None) -> int:
        """G-0401 (Q-1155, the owner, 2026-12-21): at the start of a slice, before Boot, each plan that waits for approval goes
        through the panel vote again by itself, at most once a goal and a day, so the owner does not vet old plans by hand.
        It is the same step as `vote_waiting` (`panelstep.plan`): the panel approves alone only with `panel_after` agreeing rows,
        as before; a plan both judges refuse, or one that waited more than REVET_MAX_DAYS, is stopped (the panel acts only
        when the project says so, as in `vote_waiting`), and then Boot is no longer blocked by it. A vote with a silent judge
        stops nothing. The votes read the failure context lines (G-0400). A failure here never stops the slice. Returns how many
        plans were voted again."""
        try:
            state = rootstate.read(self.root, self.today())
            waiting = self.plan_pick_order(sorted(state.plans or (), reverse=True))  # G-0674a (Q-1335): a plan that holds a build is judged before one that holds none
            if not waiting or self._vote_skipped() is not None:
                return 0
            from deploy import panelstep
            from umwayi import goalstate as gs
            marker = self._revet_marker()
            try:
                done_today = set(marker.read_text(encoding="utf-8").split()) if marker.exists() else set()
            except OSError:
                return 0  # fail closed: a marker that cannot be read means no new vote
            file = self.home / SHADOW_FILE
            shadow.settle(self.root, file)
            auto = bool(getattr(self.p, "panel_approves", False))
            kw = dict(shadow_file=file, auto=auto, out=self.out, environ=self.environ, needed=self.p.panel_after)
            if self.post is not None:
                kw["post"] = self.post
            lines, voted, stopped = [], 0, 0
            if len(waiting) > 1:  # G-0674a (C7, Q-1333): the order is said once, with the number of tasks that wait behind each plan
                self.out(REVET_ORDER.format(n=len(waiting), items=", ".join(f"{g} ({self.plan_blocks(g)})" for g in waiting[:MAX_ORDER_SHOWN])
                                            + (f" and {len(waiting) - MAX_ORDER_SHOWN} more" if len(waiting) > MAX_ORDER_SHOWN else "")))
            for pos, goal in enumerate(waiting):
                if goal in done_today or (voted >= MAX_JUDGED and cap_applies(self.root)):  # G-0706b (E37-22)
                    self.skip_say("plan", goal, "revet_done" if goal in done_today else "plan_cap")
                    continue
                if not self.vote_time_ok():  # G-0453
                    for rest in waiting[pos:]:
                        self.skip_say("plan", rest, "vote_time")
                    break
                if not self.build_time_ok():  # G-0615: an approved plan draws roles that no build can use now
                    for rest in waiting[pos:]:
                        self.skip_say("plan", rest, "no_build_time")
                    break
                guide, also = self.plan_author(goal)
                if not self.author_ok(guide):
                    self.skip_say("plan", goal, "author_unknown")
                    continue
                try:  # marked before the vote: a vote that fails still counts for the day, and a marker that cannot be written votes nothing
                    marker.parent.mkdir(parents=True, exist_ok=True)
                    with open(marker, "a", encoding="utf-8") as f:
                        f.write(goal + "\n")
                except OSError:
                    self.skip_say("plan", goal, "marker_unwritable")  # G-0674a (Q-1333): every route of a plan says a word
                    continue
                age = self._plan_age_days(goal)
                if auto and age is not None and age > REVET_MAX_DAYS:
                    if self.stop_refused_plan(goal, why="the plan waited more than %d days" % REVET_MAX_DAYS):
                        stopped += 1
                        lines.append(REVET_STOPPED.format(goal=goal, reason="plan_old"))
                    continue
                more = {"builders": tuple(self.p.builders)} if getattr(self.p, "builders", ()) else {}
                if getattr(self.p, "testers", ()):
                    more["testers"] = tuple(self.p.testers)
                if also:
                    more["also"] = also  # G-0538: the guide of the goal record sits out as well
                jl = judgelog.JudgeLog(self.out)
                what = (plan or panelstep.plan)(str(self.root), goal, guide, self.judge_names(), **kw, **more,
                                                **({"run": jl.run, "recheck_ok": self.vote_time_ok} if plan is None else {}))
                jl.summary(f"goal {goal}")
                asked = jl.asks if plan is None else None
                voted += 0 if asked == 0 else 1  # G-0681d (RB-21): a re-vet that asked no judge is not a vote
                lines.append(revet_line(goal, what, asked))
                if auto and what == "replan" and self.stop_refused_plan(goal, why="its plan was refused and is made again from its row"):  # G-0437
                    stopped += 1
                    lines.append(REVET_STOPPED.format(goal=goal, reason="replan"))
                if auto and what == "refuse" and self.stop_refused_plan(goal):
                    stopped += 1
                    lines.append(REVET_STOPPED.format(goal=goal, reason="judges_refuse"))
            if voted or stopped or lines:
                self.out(REVET_HEAD.format(n=len(waiting), m=voted, k=stopped))
                for line in lines:
                    self.out(line)
            return voted
        except Exception as e:  # noqa: BLE001  the class only, never the text (G-0666b: but a PanelError, whose text is a fixed umwayi sentence)
            self.out(f"Project {self.p.id}: the waiting plans could not be voted again ({_fault_words(e)}).")
            return 0

    def plan_blocks(self, goal) -> int:
        """G-0674a (Q-1335): how many unfinished tasks wait behind this waiting plan (`gapfeed.blocked_by`: the tasks of the goal that are not merged
        or dropped). 0 for a goal with none or one that cannot be read. Never raises."""
        try:
            from umwayi import gapfeed
            return gapfeed.blocked_by(self.root, goal)
        except Exception:  # noqa: BLE001
            return 0

    def plan_pick_order(self, waiting) -> list:
        """G-0674a (Q-1335, Q-1333, C7): `waiting` (newest goal first) ordered so a plan that blocks a build is judged first: the most tasks
        behind it first, a stable sort, so the newest goal first within equal counts, as before. Same idea as the merge queue that takes the
        item other items wait for first. Never raises: on a fault the order stands."""
        try:
            return sorted(waiting, key=lambda g: -self.plan_blocks(g))
        except Exception:  # noqa: BLE001
            return list(waiting)

    def start_judge_slice(self) -> None:
        """G-0453: a new slice stamp for `deploy/judgeslice.py`: the judges out for the last slice are in again."""
        self._panel_fault = False  # G-0668: a new slice tries the panel again
        try:
            from deploy import judgeslice
            judgeslice.begin(self.root, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.now())))
            judgelog.reset_counts()  # G-0499
            self._review_starts = 0  # G-0618
        except Exception:  # noqa: BLE001  a record of judges never stops a slice
            pass

    def vote_before_deadline(self) -> bool:
        """G-0455: True while the slice's own end has not passed. It ignores the share of a step: the queue step takes at least 3 rows."""
        stop = getattr(self, "_slice_deadline", None)
        return stop is None or self.mono() < stop

    def step_until(self, share) -> None:
        """G-0453c: the end of one panel step as a share of the reserved end of the slice (None: only the slice's own end)."""
        start, length = getattr(self, "_reserve_start", None), getattr(self, "_reserve_s", 0)
        self._step_until = None if share is None or start is None or not length else start + share * length

    def step_queue(self) -> None:
        """G-0476: the end of the queue step: what is left of the reserve, and at most QUEUE_MAX_SHARE of it counted from now."""
        start, length = getattr(self, "_reserve_start", None), getattr(self, "_reserve_s", 0)
        self._step_until = None if start is None or not length else min(start + STEP_QUEUE * length, self.mono() + QUEUE_MAX_SHARE * length)

    def answer_rank(self, goal, task) -> int:
        """G-0476: the place of a needs you wait among the answers: leftover, check unclear, the budget ask, then the rest."""
        try:
            from umwayi import goalstate as gs
            reason = gs.read_task(self.root, goal, task).get("reason")
            return ANSWER_ORDER.index(reason) if reason in ANSWER_ORDER else len(ANSWER_ORDER)
        except Exception:  # noqa: BLE001
            return len(ANSWER_ORDER)

    def answer_order(self, goal, task) -> tuple:
        """G-0714d (E40-01, e2e40: four asks sat past their deadline, were renewed unanswered, and the first vote came 50 minutes into the next run
        behind a cap of MAX_ANSWERS and the reason order): an ask whose deadline has passed, or that was renewed once, goes before every other, the
        oldest deadline first (an earliest-deadline-first queue, as a scheduler serves what is overdue); the rest keep `answer_rank`. A key
        `(0 or 1, deadline, rank)`; an unreadable ask is not overdue."""
        rank = self.answer_rank(goal, task)
        try:
            from umwayi import goalstate as gs
            a = gs.read_task(self.root, goal, task).get("approval") or {}
            deadline = a.get("deadline")
            if isinstance(deadline, int) and not isinstance(deadline, bool) and (a.get("renewed") is True or self.now() >= deadline):
                return (0, deadline, rank)
        except Exception:  # noqa: BLE001
            pass
        return (1, 0, rank)

    def reset_vote_clock(self) -> None:
        """G-0453: a new slice starts the vote time again; it is counted from the first vote step that asks for it."""
        self._vote_t0, self._vote_said = None, False
        self._skip_said = set()

    def skip_say(self, kind, ident, word) -> None:
        """G-0538: one fixed line for a waiting plan, pull request or queue row the panel did not take, once per item and slice. It names the
        kind, the id and one word (`plan_cap`, `already_voted`, `author_unknown`, `vote_time`, `step_time`, `slice_end`, `queue_later`, ...),
        so the log always says why a waiting item was passed over. Never raises."""
        try:
            said = self.__dict__.setdefault("_skip_said", set())
            if (kind, ident) not in said:
                said.add((kind, ident))
                self.out(LINE_SKIP.format(kind=kind, ident=ident, word=word))
        except Exception:  # noqa: BLE001
            pass

    def plan_author(self, goal) -> tuple:
        """G-0538: (author, also) of the plan of a goal for the vote. The author is the agent that really made the plan (`goalstate.planner_of`,
        the `planned by agent` entry: a guide swapped at its usage limit plans on as another agent), else the guide of the goal record. `also`
        holds the guide of the goal record when it differs: it sat out of the vote as well, so neither can judge the plan."""
        from umwayi import goalstate as gs
        guide = gs.read_goal(self.root, goal).get("guide")
        real = gs.planner_of(self.root, goal)
        if real and real != guide:
            return real, (guide,)
        return guide, ()

    def author_ok(self, author) -> bool:
        """G-0538: True when the judges can be drawn for the work of this author: its helper is one of the panel's seats (`seated`), or at least a
        helper that may sit on a panel (`panel.PANEL_PLATFORMS`). `shadow.judges_for` leaves out only the author's own helper, so an author
        of a helper with no name on the panel (u-agy, u-cursor, a second guide) needs no seat. An unknown name stays out."""
        if not (isinstance(author, str) and author):
            return False
        return self.seated(author) or shadow.platforms_of(self.root, [author])[0] in shadow.panel.PANEL_PLATFORMS

    def build_time_ok(self) -> bool:
        """G-0615: False when fewer seconds are left in this slice than a build needs to start (the loop's MIN_BUILD_START_S): a plan
        approved now draws a builder and a tester that nothing can use before the slice ends, and the draw burns a rotation turn. The
        plan then waits for the next slice. True when the slice end is not known."""
        stop = getattr(self, "_slice_deadline", None)
        if stop is None or getattr(self, "slice_s", 0) < 3 * BUILD_MIN_S:  # a slice under three build minimums is no build slice
            return True
        return stop - self.mono() >= BUILD_MIN_S

    def _say_cannot_move(self, gapfeed, goal, task) -> None:
        """G-0694e (S3-02, e2e35: `Vote skipped` 12 times for the same waits): the line goes through the slice memory (`saidmemo.once`), so the loops and the
        passes of one slice say it once for a task while its words stay the same; the per Driver memory stays as the first guard."""
        from umwayi import saidmemo
        line = gapfeed.cannot_move_line(self.root, goal, task)  # G-0706c (E37-02): names the older wait or the holders, never `held by none`
        shown = saidmemo.once(self.root, f"vote_skipped:{goal}:{task}", line, int(time.time()), environ=self.environ)
        if shown:
            self.out(shown)

    def vote_time_ok(self) -> bool:
        """G-0453: True while the vote steps of this slice have time: VOTE_SHARE of slice_seconds, counted from the first call.
        The first call that finds it used up says one fixed line, and every later call is False with no more text."""
        now = self.mono()
        until = getattr(self, "_step_until", None)
        if until is not None and now >= until:  # G-0453c: this step has had its share of the reserve; the next step goes on
            return False
        stop = getattr(self, "_slice_deadline", None)
        if stop is not None and now >= stop:  # G-0453b: the slice's own deadline has passed: no new vote ask, the rest waits
            if not getattr(self, "_vote_said", False):
                self._vote_said = True
                t0 = getattr(self, "_vote_t0", None)
                self.out(LINE_VOTE_TIME.format(n=int(now - t0) if t0 is not None else 0))
            return False
        if getattr(self, "_vote_t0", None) is None:
            self._vote_t0, self._vote_said = now, False
        used = now - self._vote_t0
        if used < int(self.slice_s * VOTE_SHARE):
            return True
        if not getattr(self, "_vote_said", False):
            self._vote_said = True
            self.out(LINE_VOTE_TIME.format(n=int(used)))
        return False

    def vote_waiting(self, plan=None, answer=None, phase=None) -> int:
        """For a project that names a panel: the two judges vote on each plan that waits for approval and on each task
        that needs an answer, once each, at most MAX_JUDGED after a slice. Every vote is a shadow row next to what the
        owner then does (`shadow.settle` fills that in). With `panel_approves` in the projects file the panel also acts:
        it approves a plan or answers a retry, and only with 20 matching rows of that kind and the owner's Yes rule
        (`panel_approve`, `panel_answer`). Without them it only votes. A failure here never changes how the slice
        ended. Returns how many votes were taken.
        G-0453c: `phase` "first" takes the first votes of plans, the needs you answers and the queue decisions, each in its own share
        of the reserved end of the slice, and keeps the rechecks; "late" takes only those rechecks; None takes all, as before.
        G-0476: the order is the needs you answers, the judging of pull requests, the plans, the queue decisions. `phase` "answers" takes the
        first of these only; "first" after it takes the plans and the queue decisions (with no "answers" before it, the answers as well)."""
        why = self._vote_skipped()
        if why is not None:
            if why and self._something_waits():  # G-0383 (Q-1113): a skip is said once, and only when something waits
                self.out(LINE_NO_VOTE.format(project=self.p.id, why=why))
            return 0
        if getattr(self, "_panel_fault", None):  # G-0668 (B12): a PanelError is the same each time, so the slice does not try it again
            return 0
        taken = phase == "first" and getattr(self, "_answers_taken", False)  # G-0476: the answers of this slice ran before the pull requests
        done = getattr(self, "_done_first", 0) if phase == "late" or taken else 0
        try:
            from deploy import panelstep
            from umwayi import goalstate as gs
            file = self.home / SHADOW_FILE
            shadow.settle(self.root, file)
            voted = {r.get("id") for r in shadow.read_rows(file)}
            state = rootstate.read(self.root, self.today())
            auto = bool(getattr(self.p, "panel_approves", False))
            kw = dict(shadow_file=file, auto=auto, out=self.out, environ=self.environ, needed=self.p.panel_after)
            if self.post is not None:
                kw["post"] = self.post
            rows = {r.get("id"): r for r in shadow.read_rows(file)}
            later = list(getattr(self, "_later_pending", ())) if phase == "late" or taken else []  # G-0453: split votes and answers to ask again, taken last
            first_pass = phase != "late"
            self._answers_taken = phase == "answers"
            do_answers = first_pass and not taken
            do_rest = first_pass and phase != "answers" and not self.finish_mode()  # G-0723a: finish mode votes no plan and no queue row
            self.step_until(STEP_ANSWERS if first_pass else None)  # G-0476: the needs you answers come first

            def more_of(guide, also=()):
                more = {"builders": tuple(self.p.builders)} if getattr(self.p, "builders", ()) else {}
                if getattr(self.p, "testers", ()):
                    more["testers"] = tuple(self.p.testers)
                if also:
                    more["also"] = tuple(also)  # G-0538: the guide of the goal record sat out of the plan too
                return more

            def vote_plan(goal, guide, rc, also=(), out=None):
                out = out or self.out  # G-0696b (S3-19): a vote that runs beside another keeps its lines in its own `out` (deploy/votepool.py)
                jl = judgelog.JudgeLog(out)  # G-0385 (Q-1129): what each judge did is said, for the default judge run only
                what = (plan or panelstep.plan)(str(self.root), goal, guide, self.judge_names(), **dict(kw, out=out), **more_of(guide, also),
                                                **({"run": jl.run, "recheck_ok": rc} if plan is None else {}))
                out(panelstep.plan_verdict_line(str(self.root), goal, what))  # G-0538, G-0653: one line, the verdict and where the plan went
                jl.summary(f"goal {goal}")
                if auto and what == "replan":
                    self.stop_refused_plan(goal, why="its plan was refused and is made again from its row")  # G-0437
                if auto and what == "refuse":
                    self.stop_refused_plan(goal)
                return what

            def vote_answer(goal, task, builder, rc, out=None):
                out = out or self.out  # G-0696b (S3-19)
                jl = judgelog.JudgeLog(out)
                more = {"builders": tuple(self.p.builders)} if getattr(self.p, "builders", ()) and answer is None else {}  # G-0437
                what = (answer or panelstep.answer)(str(self.root), goal, task, builder, self.judge_names(), **dict(kw, out=out), **more,
                                                    **({"run": jl.run, "recheck_ok": rc} if answer is None else {}))
                jl.summary(f"goal {goal} task {task}")
                if auto and what == "answered_yes":
                    self.clear_task(goal, task)
                return what

            def hold():  # G-0453: the first pass never rechecks a split vote: that comes last
                return False
            hold.later = True  # G-0618: `panelstep` says `the rechecks of this slice` for this gate, not `the slice time is used up`

            asked_n = 0
            answer_batch, plan_batch = [], []
            answers_from = self.mono()  # G-0485
            if do_answers:
                self._answer_turns = (0, sum(1 for st in (state.tasks or {}).values() if st == "needs owner"))  # G-0485
                self._answer_skips = []  # G-0525
                self._answer_whys = []
            for (goal, task), st in (shadow.deferred_first(self.root, sorted((state.tasks or {}).items(), key=lambda kv: (self.answer_order(*kv[0]), kv[0])), lambda kv: f"answer-{kv[0][0]}-{kv[0][1]}") if do_answers else ()):  # G-0706b (Q-1488)
                builder = gs.builder_of(self.root, goal, task) if st == "needs owner" else None
                if st != "needs owner":
                    continue
                if auto and panelstep.chain_end_due(str(self.root), goal, task, self.environ):  # G-0706b (E37-23): the chain end asks no judge and needs no gap row, so no cap, no kept vote and no full gap slots hold it
                    if (ended := vote_answer(goal, task, builder, hold)) != "answered_no":
                        self._answer_skips.append(f"{goal} {task} chain_end_{ended}")
                    done += 1
                    continue
                if asked_n >= MAX_ANSWERS or not self.answer_builder_ok(builder):  # G-0525: a task the panel did not take says why
                    self._answer_skips.append(f"{goal} {task} " + ("turn_cap" if asked_n >= MAX_ANSWERS else "builder_unknown"))
                    continue
                if f"answer:{goal}:{task}" in voted:
                    if auto and self.recheck_due(goal, task, rows.get(f"answer:{goal}:{task}")):
                        later.append(("answer", goal, task, builder))  # G-0453: a vote asked again is a recheck: it goes last
                        continue
                    if auto and panelstep.hand_voted(str(self.root), goal, task, rows.get(f"answer:{goal}:{task}"), out=self.out,
                                                     environ=self.environ):  # G-0545: a kept yes or no ends in the gap row, no new vote
                        self._answer_skips.append(f"{goal} {task} {panelstep.hand_word(str(self.root), goal, task)}")
                        continue
                    if not (auto and self.silent_retry_due(file, goal, task)):  # G-0536: a silent vote is no vote
                        if self.shadow_fix_wait(goal, task, True, file):  # G-0653: shadow mode: a voted wait that still waits goes to the fix path
                            self._answer_skips.append(f"{goal} {task} {panelstep.hand_word(str(self.root), goal, task)}")
                            continue
                        self._answer_skips.append(f"{goal} {task} already_voted")
                        if not panelstep.with_goal_creation(str(self.root), goal, task):  # G-0666b: a wait whose gap row is open is not left to the owner
                            self.__dict__.setdefault("_answer_whys", []).append(f"{goal} {task} {panelstep.owner_why_of(str(self.root), goal, task)}")  # G-0610
                        continue
                if (only := panelstep.owner_only(str(self.root), goal, task, auto=auto, environ=self.environ, rows=shadow.read_rows(file),
                                                 needed=self.p.panel_after)) is not None:  # G-0618: no judge run on a wait the panel can never answer
                    if self.shadow_fix_wait(goal, task, False, file):  # G-0653: shadow mode: it goes to the fix path, not to the owner
                        self._answer_skips.append(f"{goal} {task} {panelstep.hand_word(str(self.root), goal, task)}")
                        continue
                    self._answer_skips.append(f"{goal} {task} owner_decides")
                    if not panelstep.with_goal_creation(str(self.root), goal, task):  # G-0666b
                        self._answer_whys.append(f"{goal} {task} {only[1]}")
                    if (goal, task) not in self.__dict__.setdefault("_owner_only_said", set()):
                        self._owner_only_said.add((goal, task))
                        self.out(panelstep.LINE_NO_JUDGE % (goal, task, only[0], only[1]))
                    continue
                from umwayi import gapfeed  # late, as the other uses of this module here
                if (full := gapfeed.cannot_move(str(self.root), goal, task)) is not None:  # G-0681c (RC-15): a vote on a wait whose gap slots are all held changes nothing
                    self._answer_skips.append(f"{goal} {task} {full}")
                    if (goal, task) not in self.__dict__.setdefault("_cannot_move_said", set()):
                        self._cannot_move_said.add((goal, task))
                        gapfeed.say_cannot_move_once(self.root, goal, task, self.out)  # G-0694b (S3-03): once across passes, not each slice
                    continue
                if not self.vote_time_ok():
                    break
                asked_n += 1  # G-0696b (S3-19): the asks are collected here and voted side by side after the loop (deploy/votepool.py)
                answer_batch.append((goal, task, builder))
            if answer_batch:
                vfaults: list = []  # G-0697b: a job fault is said and the counts and later lists are finished
                ran = votepool.run([(lambda o, g=g, t=t, b=b: vote_answer(g, t, b, hold, o)) for g, t, b in answer_batch],
                                   votepool.workers(self.environ), self.out, ok=self.vote_time_ok, faults=vfaults)
                for e in vfaults:
                    self.out(LINE_VOTE_LOG_FAULT % ("answer", e) if getattr(e, "log_fault", False) else LINE_VOTE_FAULT % ("answer", type(e).__name__))
                for (g, t, b), what in zip(answer_batch, ran):
                    if what is votepool.FAULT:
                        continue
                    if what is votepool.SKIPPED:
                        asked_n -= 1
                        continue
                    done += 1
                    if what == panelstep.DEFERRED:
                        later.append(("answer", g, t, b))
                self._answer_turns = (asked_n, self._answer_turns[1])
            if do_answers:
                ph = self.__dict__.setdefault("_phase_s", {})
                ph["answers"] = ph.get("answers", 0) + (self.mono() - answers_from)
                self._tally("turns", asked_n)  # G-0618
            self.step_until(STEP_PLANS if do_rest else None)
            if phase == "answers":  # G-0476: the pull requests are judged next; plans and queue decisions follow
                self._later_pending, self._done_first = later, done
                self.step_until(None)
                return done
            plans_n = 0
            plans_from = self.mono()  # G-0485
            waiting_plans = shadow.deferred_first(self.root, sorted(state.plans or (), reverse=True), lambda g: f"plan-{g}") if do_rest else []  # G-0706b (Q-1488): a plan whose vote no seat could finish goes first
            for pos, goal in enumerate(waiting_plans):  # the newest plan first: an old plan that waits is rarely the one to build
                guide, also = self.plan_author(goal)
                # Both judges accepted this plan before and it still waits (2026-12-13: the approval of G-0173 could not
                # be written): the approval is tried again with no new vote, a few times in the life of this driver.
                row = rows.get(f"plan:{goal}") or {}
                tried = self._plan_tries = getattr(self, "_plan_tries", {})
                if (auto and row.get("panel") == shadow.panel.MERGE and row.get("match") is None
                        and tried.get(goal, 0) < MAX_PLAN_TRIES and self.author_ok(guide)):
                    if not self.build_time_ok():  # G-0711a (E38-38): the retry of an approval also needs BUILD_MIN_S of the slice, as a new vote does (G-0615)
                        self.skip_say("plan", goal, "no_build_time")
                        continue
                    tried[goal] = tried.get(goal, 0) + 1
                    panelstep.approve_voted(str(self.root), goal, shadow_file=file, out=self.out, needed=self.p.panel_after,
                                              environ=self.environ,
                                              **({} if self.post is None else {"post": self.post}), **more_of(guide))
                    continue
                if plans_n >= MAX_JUDGED and cap_applies(self.root):  # G-0706b (E37-22)
                    self.skip_say("plan", goal, "plan_cap")
                    continue
                if f"plan:{goal}" in voted:
                    if auto and row.get("match") is None and row.get("word") in STALE_PLAN_WORDS and self.retire_stale_plan(goal, row):  # Q-1990
                        continue
                    self.skip_say("plan", goal, "approve_tries_used" if auto and row.get("panel") == shadow.panel.MERGE
                                  and row.get("match") is None else "already_voted")
                    continue
                if not self.author_ok(guide):
                    self.skip_say("plan", goal, "author_unknown")
                    continue
                if not self.vote_time_ok():  # G-0453
                    for rest in waiting_plans[pos:]:
                        if f"plan:{rest}" not in voted:
                            self.skip_say("plan", rest, "vote_time")
                    break
                if not self.build_time_ok():  # G-0615
                    for rest in waiting_plans[pos:]:
                        if f"plan:{rest}" not in voted:
                            self.skip_say("plan", rest, "no_build_time")
                    break
                plans_n += 1
                plan_batch.append((goal, guide, also))  # G-0696b (S3-19): voted side by side after the loop
            if plan_batch:
                vfaults: list = []  # G-0697b: as for the answers above
                ran = votepool.run([(lambda o, g=g, gd=gd, a=a: vote_plan(g, gd, hold, a, o)) for g, gd, a in plan_batch],
                                   votepool.workers(self.environ), self.out, ok=self.vote_time_ok, faults=vfaults)
                for e in vfaults:
                    self.out(LINE_VOTE_LOG_FAULT % ("plan", e) if getattr(e, "log_fault", False) else LINE_VOTE_FAULT % ("plan", type(e).__name__))
                for (g, gd, a), what in zip(plan_batch, ran):
                    self.__dict__.setdefault("_lane_attempted", set()).add(f"plan:{g}")  # E39-37
                    if what is votepool.FAULT:
                        continue
                    if what is votepool.SKIPPED:
                        plans_n -= 1
                        continue
                    done += 1
                    if what == panelstep.DEFERRED:
                        later.append(("plan", g, None, (gd, a)))
            if do_rest:
                ph = self.__dict__.setdefault("_phase_s", {})
                ph["plans"] = ph.get("plans", 0) + (self.mono() - plans_from)
            queue_from = self.mono()  # G-0485
            author = (tuple(getattr(self.p, "builders", ())) or tuple(self.p.panel))[0]
            self.step_queue() if do_rest else self.step_until(None)  # G-0476: the queue gets what is left, at most half
            queue_why = None if not do_rest else ("not_auto" if not auto else "author_unknown" if not self.author_ok(author)
                                                   else "slice_end" if not self.vote_before_deadline() else None)
            if do_rest and queue_why is None and not self.queue_turn():
                queue_why = "queue_later"
            if do_rest and queue_why is None:  # G-0441: the open decision rows of the queue, at most 3 per tick
                jl = judgelog.JudgeLog(self.out)
                kwq = {"time_ok": self.queue_time_gate(), "hard_ok": self.vote_before_deadline,
                       "skipped": lambda row_id, word: self.skip_say("queue", row_id, word)}
                panelstep.queue_decisions(str(self.root), author, self.judge_names(), when=None, out=self.out, environ=self.environ,
                                          auto=auto, run=jl.run, **kwq)
                jl.summary("the queue decisions")
            elif do_rest and queue_why != "not_auto":  # G-0538: a decision row that waits says why the panel did not take it
                self.queue_skips(queue_why)
            if do_rest:
                ph = self.__dict__.setdefault("_phase_s", {})
                ph["queue"] = ph.get("queue", 0) + (self.mono() - queue_from)
            self.step_until(None)
            if phase in ("first", "answers"):  # the rechecks wait until the other panel steps of the slice have run
                self._later_pending, self._done_first = later, done
                return done
            for kind, goal, task, who in later:  # G-0453: the rechecks last; they stop when the vote time is used up and go on next slice
                if not self.vote_time_ok():
                    break
                if kind == "answer" and self.skip_full_wait(goal, task):  # G-0686d (R2-17): a recheck of a wait whose gap slots are all held changes nothing either
                    continue
                done += 1
                if kind == "plan":
                    if self.finish_mode():  # G-0723a: a plan that is not approved is new work
                        continue
                    vote_plan(goal, who[0], self.vote_time_ok, who[1])
                else:
                    vote_answer(goal, task, who, self.vote_time_ok)
        except Exception as e:  # noqa: BLE001
            from umwayi import panel as _panel
            if isinstance(e, _panel.PanelWait):  # G-0677p: too few helpers ready is a wait, one fixed line and no fault
                self.out(f"Project {self.p.id}: {e.line()}.")
                self.step_until(None)
                return done
            self.out(f"Project {self.p.id}: the panel could not vote on what waits ({_fault_words(e)}).")  # G-0666b: the same words in both lines
            self._panel_fault = _fault_is_fixed(e)  # G-0668 (B12)
        self.step_until(None)
        total = self._tally("votes", done) or done  # G-0618: the slice total over every pass and program, as the words say
        if done or total != getattr(self, "_votes_said", None):  # G-0671m (B40): a pass that voted nothing and left the total as it was says nothing again
            self._say_votes(total, done)
        self._votes_said = total
        self._rows_line()
        return done

    def _say_votes(self, total, done) -> None:
        """G-0344 point 4: each vote spends helper allowance, so the count is said. G-0696a (S3-04, e2e35: `Panel: 0 votes this slice` at every pass): a
        pass that voted nothing says the same count once for the slice, whatever Driver object or program prints it (`saidmemo.once`)."""
        line = f"Panel: {total} votes this slice" + (f" ({done} in this pass)" if total != done else "")
        if not done:
            from umwayi import saidmemo
            line = saidmemo.once(self.root, "panel_votes", line, int(time.time()), environ=self.environ)
        if line:
            self.out(line)

    def _tally(self, key, n) -> int:
        """G-0618: add `n` to the slice count `key` (`deploy/judgeslice.py`) and return the slice total; with no file, `n`."""
        try:
            from deploy import judgeslice
            return judgeslice.tally(self.root, key, n) if n else judgeslice.tallies(self.root).get(key, 0)
        except Exception:  # noqa: BLE001  a count never breaks a slice
            return n

    def queue_skips(self, word) -> None:
        """G-0538: one skip line for each open decision row of the queue when the panel takes none of them in this slice. Reads only."""
        try:
            from umwayi import queuedecide
            if queuedecide.enabled(self.environ):
                for row in queuedecide.candidates(self.root, queuedecide.MAX_ROWS_PER_SLICE):
                    self.skip_say("queue", row.id, word)
        except Exception:  # noqa: BLE001  a line about a skip never breaks a slice
            pass

    def answer_builder_ok(self, builder) -> bool:
        """G-0536: True when the panel may vote on an answer for a task of this builder. The builder must be a name of agents.yaml. A builder
        whose helper has no seat on the panel (codex, vibe, cursor, a helper that is no panel platform) needs none: nobody is left out of
        the judges (`shadow.judges_for` reads its helper from agents.yaml). Before this such a task was skipped as `builder_not_seated`."""
        if not (isinstance(builder, str) and builder):
            return False
        return self.seated(builder) or shadow.platforms_of(self.root, [builder])[0] is not None

    def skip_full_wait(self, goal, task) -> bool:
        """G-0686d (R2-17, e2e 34: G-M0116 was voted twice by two judges, then `waits for a free gap row`): the recheck loop took votes the first
        pass already refuses (`gapfeed.cannot_move`). True (with the one fixed line, once per wait) when every gap slot is held. Never raises."""
        try:
            from umwayi import gapfeed
            if gapfeed.cannot_move(str(self.root), goal, task) is None:
                return False
            self._answer_skips.append(f"{goal} {task} {gapfeed.WORD_CANNOT_MOVE}")
            if (goal, task) not in self.__dict__.setdefault("_cannot_move_said", set()):
                self._cannot_move_said.add((goal, task))
                gapfeed.say_cannot_move_once(self.root, goal, task, self.out)  # G-0694b (S3-03)
            return True
        except Exception:  # noqa: BLE001  a help: with a fault the vote is taken as before
            return False

    def silent_retry_due(self, file, goal, task) -> bool:
        """G-0536: True when the newest vote row of this answer is unsettled and silent (a judge gave no verdict: out at its limit, or no
        well formed line) and fewer than MAX_SILENT_RETRIES such rows exist. A vote nobody gave is not a vote, so it is asked again."""
        key = f"answer:{goal}:{task}"
        mine = [r for r in shadow.read_rows(file) if r.get("id") == key]
        if not mine or mine[-1].get("match") is not None or not shadow.panel.is_silent(mine[-1]):
            return False
        return sum(1 for r in mine if shadow.panel.is_silent(r)) < MAX_SILENT_RETRIES

    def recheck_due(self, goal, task, row) -> bool:
        """G-0441: True when the vote kept for this task was settled (the task left `needs owner` after it, so this is a new wait),
        its reason is one the panel rechecks and it has rechecks left (`umwayi/needsyou.py`, at most 5). Reads only."""
        try:
            from umwayi import goalstate as gs, needsyou
            reason = gs.read_task(self.root, goal, task).get("reason")
            return (isinstance(row, dict) and row.get("match") is not None and needsyou.enabled(self.environ)
                    and needsyou.recheckable(reason) and needsyou.recheck_left(self.root, goal, task, reason))
        except Exception:  # noqa: BLE001  closed: no recheck
            return False

    def _vote_skipped(self):
        """Why `vote_waiting` takes no vote: None when it may, else a fixed phrase. The empty phrase means `panel_ok` already
        said why in its own line (G-0383, Q-1113: before this the other three reasons were silent). Decides nothing new."""
        if len(getattr(self.p, "panel", ())) < shadow.panel.MIN_PANEL:
            return "panel too small"
        if self.stop_asked():
            return "stop asked"
        if self.over_cap():
            if getattr(self, "cap_why", None) == self.CAP_WHY["spend"]:
                return "ledger cannot be read" + self.ledger_words()  # G-0716w (E43-04): the cap is not reached, the spend is unknown
            return "daily cap reached"
        return "" if not self.panel_ok() else None

    def idle_vote_due(self, deadline) -> bool:
        """G-0711a (E38-41, e2e38: after the end ask six fix tries waited and three build lanes idled for 202 s): True when the end was asked, fewer than
        `BUILD_MIN_S` are left before the loop deadline (no build starts), at least `MIN_LOOP_RESTART_S` of the slice remain for a vote, a plan or an
        answer waits, and fewer than MAX_IDLE_VOTE_PASSES passes ran. A vote needs no worktree, so it is the cheap use of the idle lanes."""
        if int(deadline - self.mono()) > BUILD_MIN_S or getattr(self, "_review_starts", 0) >= MAX_IDLE_VOTE_PASSES:
            return False
        stop = getattr(self, "_slice_deadline", None)
        return (stop is None or stop - self.mono() >= MIN_LOOP_RESTART_S) and self._something_waits()

    def _something_waits(self) -> bool:
        """True when a plan waits for approval or a task needs an answer. A root that cannot be read says False: quiet."""
        try:
            state = rootstate.read(self.root, self.today())
            return bool(state.plans) or any(st == "needs owner" for st in (state.tasks or {}).values())
        except Exception:  # noqa: BLE001  a line about a skip never breaks a slice
            return False

    def rows_needed(self, cls):
        """How many more matching shadow rows the class `cls` needs before the panel may act alone (`panel_after` of the
        project), or None when the panel does not act, a row disagrees, or the rows cannot be read. Reads, never writes."""
        try:
            if not getattr(self.p, "panel_approves", False) or not getattr(self.p, "panel", ()):
                return None
            return rows_still_needed(shadow.read_rows(self.home / SHADOW_FILE), cls, self.p.panel_after)
        except Exception:  # noqa: BLE001
            return None

    def silent_rows(self, cls) -> int:
        """How many rows of the class are silent (a judge gave no verdict) and so are not counted. 0 when unreadable."""
        try:
            from umwayi import panel
            rows = shadow.read_rows(self.home / SHADOW_FILE)
            return sum(1 for r in rows if isinstance(r, dict) and r.get("class") == cls and panel.is_silent(r))
        except Exception:  # noqa: BLE001
            return 0

    def _rows_line(self) -> None:
        """One line per class that waits and still needs shadow rows (G-0383, Q-1113): the owner sees when the panel may act."""
        try:
            state = rootstate.read(self.root, self.today())
            waits = [c for c, on in (("plan", bool(state.plans)),
                                     ("answer", any(st == "needs owner" for st in (state.tasks or {}).values()))) if on]
            for cls in waits:
                n = self.rows_needed(cls)
                if n:
                    line = LINE_ROWS.format(n=n, cls=cls)
                    m = self.silent_rows(cls)
                    self.out(line[:-1] + f" ({m} silent rows are not counted)." if m else line)
        except Exception:  # noqa: BLE001
            pass

    def _retry_tail(self) -> str:
        """G-0681b (e2e33: `The retry waits for the owner` in a run with no user): in shadow mode the kept work goes to a gap row, no person is
        waited for. Elsewhere the sentence is as it was."""
        try:
            from umwayi import panelbackup
            if panelbackup.shadow_on(self.root):
                return "The retry waits for its gap row (shadow mode, no user)."
        except Exception:  # noqa: BLE001  closed: the old sentence
            pass
        return "The retry waits for the owner."

    def clear_task(self, goal, task) -> bool:
        """After the acting panel answers a task with a retry: clear what the last try left, so the next start does not
        stop as leftover (seen with a real helper, 2026-12-12). The worktree is removed only when it is clean, with
        `git worktree remove` and no force flag. The task branch is deleted only with `git branch -d`, which git refuses
        for a branch that holds a commit of its own. So no work is ever lost: what cannot be cleared stays, one line
        says so, and the task then waits for the owner as before. True when nothing is left."""
        try:
            from umwayi import goalgit as gg
            path = gg.worktree_path(gg.real_root(self.root), goal, task)
            branch = gg.task_branch(goal, task)
            if os.path.lexists(path):
                status = self.git(str(path), "status", "--porcelain")
                if status.returncode != 0 or status.stdout.strip() or \
                        self.git(str(self.root), "worktree", "remove", str(path)).returncode != 0:
                    self.out(f"Project {self.p.id}: the worktree of goal {goal} task {task} has changes and was kept. "
                             + self._retry_tail())  # G-0681b
                    return False
            if self.git(str(self.root), "rev-parse", "--verify", "--quiet", f"refs/heads/{branch}").returncode == 0 and \
                    self.git(str(self.root), "branch", "-d", branch).returncode != 0:
                self.out(f"Project {self.p.id}: the branch of goal {goal} task {task} holds a commit and was kept. "
                             + self._retry_tail())  # G-0681b
                return False
            return True
        except Exception:  # noqa: BLE001
            self.out(f"Project {self.p.id}: what goal {goal} task {task} left could not be cleared.")
            return False

    def retire_stale_plan(self, goal, row) -> bool:
        """Q-1990 (e2e61, e2e62, e2e63: G-M0220, G-M0223, G-M0225, G-M0226 waited three runs): a plan whose vote row says both judges refused it,
        or that they split, and that no one answered (`match` is None), still waits in the goal state. The vote that stops a refused plan ran
        in an earlier run, where its stop failed (a goal log the strict reader refused), so `already_voted` passed the plan over for ever and it
        held a ready slot. The goal is stopped once per slice with the same `stop_refused_plan`, which then names the reason. True when the
        goal was stopped (the plan is no longer waiting); False leaves the plan as it was."""
        if row.get("word") == "judges_split" and row.get("panel") != "owner":
            return False  # a split that is still being rechecked is not stale: only one that went to the owner and was never answered is
        done = self.__dict__.setdefault("_stale_tried", set())
        if goal in done:
            return False
        done.add(goal)
        word = row.get("word")
        if not self.stop_refused_plan(goal, why=f"its plan was {WORD_OF_STALE[word]} in an earlier run and the stop never happened"):
            return False
        self.out(LINE_STALE_PLAN.format(goal=goal, word=word))
        return True

    def stop_refused_plan(self, goal, why=None) -> bool:
        """A plan both judges refuse, when the panel acts: the goal is stopped with umwayi's own `goal stop`. A plan that
        waits keeps the loop from planning anything else, so a refused one would end all new work. Its queue row stays
        open and `goal next` passes it over from then on: it waits for the owner. A stop only makes things safer."""
        try:
            if not self.goal_stop(str(self.root), goal):
                self.out(f"Project {self.p.id}: goal {goal} was not stopped: the stop was refused.")  # Q-1988: a silent False hid why a refused plan stayed
                return False
        except Exception as e:  # noqa: BLE001
            self.out(f"Project {self.p.id}: goal {goal} was not stopped: {type(e).__name__}: {str(e)[:120]}")  # Q-1988
            return False
        self.out(f"Project {self.p.id}: the panel refused the plan of goal {goal}, so the goal was stopped. Its queue row stays open."
                 if why is None else f"Project {self.p.id}: the panel stopped goal {goal} ({why}). Its queue row stays open.")
        try:
            logbook.append(self.root, logbook.Entry(
                shadow.log_today(self.root, self.today()), "umwayi deploy",
                f"Refused plan stop of project {self.p.id}: goal {goal} was stopped",
                "both judges of the panel refused its plan; it was stopped with umwayi goal stop" if why is None
                else f"the plan waited too long ({why}); it was stopped with umwayi goal stop",
                "Nothing else was changed by this entry."))
        except Exception:  # noqa: BLE001
            pass
        return True

    def seated(self, author) -> bool:
        """True when the author is one of the panel, or of the same helper as one of the panel (the guide and the builder
        share the Claude Code seat). The member of that helper sits out and the two others judge."""
        return shadow.seat_of(self.root, author, self.judge_names()) is not None

    def panel_ok(self) -> bool:
        """True when the project's panel is one agent each of Claude Code, Muse Code and OpenCode in the root's agents.yaml.
        Otherwise one line says so and the panel does nothing: three agents of one helper are no panel."""
        word = shadow.panel_problem(self.root, self.p.panel)
        if word:
            self.out(f"Project {self.p.id}: the panel does nothing ({word}). {shadow.PANEL_TEXT}")
        return word is None

    def _merge_asked(self) -> dict:
        try:
            d = json.loads((self.home / MERGE_ASKED).read_text(encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _checks_said(self) -> dict:
        """Q-0478: the heads the loop already said wait for their checks, {number: head}. Read only."""
        try:
            d = json.loads((self.home / MERGE_CHECKS_SAID).read_text(encoding="utf-8"))
            return {k: v for k, v in d.items() if isinstance(v, str)} if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _merge_waits(self) -> dict:
        try:
            d = json.loads((self.home / MERGE_WAITS).read_text(encoding="utf-8"))
            return {k: v for k, v in d.items() if isinstance(v, dict) and isinstance(v.get("head"), str)
                    and isinstance(v.get("at"), (int, float))} if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def _ask_counts(self) -> dict:
        """Q-0506: pull request -> {"day", "count"} of judging asks today. Read only; other days fall away."""
        try:
            d = json.loads((self.home / MERGE_ASK_COUNTS).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        today, out = self.today(), {}
        if isinstance(d, dict):
            for k, v in d.items():
                if isinstance(v, dict) and v.get("day") == today and isinstance(v.get("count"), int) \
                        and v["count"] > 0:
                    out[str(k)] = {"day": today, "count": v["count"]}
        return out

    def _ask_capped(self, number) -> bool:
        """Q-0506: True when the merge lane already asked about this pull request MAX_MERGE_ASKS_PER_DAY times today."""
        return self._ask_counts().get(str(number), {}).get("count", 0) >= testmode.ceiling(MAX_MERGE_ASKS_PER_DAY, self.environ)

    def _note_ask(self, number) -> None:
        """Q-0506: count one judging ask of this pull request today. A write that fails is said by `_write_json`."""
        counts = self._ask_counts()
        key = str(number)
        counts[key] = {"day": self.today(), "count": counts.get(key, {}).get("count", 0) + 1}
        self._write_json(MERGE_ASK_COUNTS, counts)

    def fix_wanted(self) -> dict:
        try:
            d = json.loads((self.home / FIX_WANTED).read_text(encoding="utf-8"))
            return {k: v for k, v in d.items() if isinstance(v, dict) and all(isinstance(v.get(f), str) for f in ("goal", "task", "head"))} \
                if isinstance(d, dict) else {}
        except (OSError, ValueError):
            return {}

    def start_wanted_fix(self, start=None, head_of=None, goal_start=None) -> int:
        """The fix try after two rejects that could not start when the judges voted, because a task was being built and
        a fix try needs the root to itself. It is asked to start again here, with no new vote, while the pull request
        still has the head that was rejected and its task is still in review. After MAX_FIX_STARTS it is left to the
        owner and said. Returns how many started. Q-0506: one pull request that cannot even be looked at is left for
        the next pass with its type named, and the others are still tried. Muse try 6, step 18: a goal pull request
        starts its fix try on the goal branch; the owning task is read back from its reject event."""
        wanted, done = self.fix_wanted(), 0
        if not wanted:
            return 0
        from deploy import panelstep
        state = rootstate.read(self.root, self.today())
        head_of = head_of or panelstep._gh_head
        for number, w in sorted(wanted.items()):
            try:
                if w.get("goal_fix"):
                    from umwayi import goalcombine as _gc

                    tasks = _gc.goal_pull_tasks(str(self.root), w["goal"], int(number))
                    owner = _gc.reject_owner(str(self.root), w["goal"], tasks, int(number), w["head"]) if tasks \
                        else w["task"]
                    still = bool(tasks) and (state.tasks or {}).get((w["goal"], owner), "in review") == "in review" \
                        and head_of(str(self.root), int(number)) == w["head"]
                else:
                    owner = None
                    still = (state.tasks or {}).get((w["goal"], w["task"]), "in review") == "in review" \
                        and head_of(str(self.root), int(number)) == w["head"]
            except Exception as e:  # noqa: BLE001
                self.out(f"Project {self.p.id}: the panel's work on pull request #{number} met "
                         f"{type(e).__name__}. It is left for the next pass.")
                continue
            if not still:
                wanted.pop(number)
                continue
            if w.get("goal_fix"):
                if goal_start is not None:
                    left = goal_start(str(self.root), w["goal"], owner, w["head"], self.out, number=int(number))
                else:
                    from umwayi import goalcombine as _gc

                    left = _gc.start_goal_fix(str(self.root), w["goal"], owner, w["head"], when=self.today(),
                                              number=int(number))
            else:
                left = (start or panelstep.fix_after_reject)(str(self.root), w["goal"], w["task"], w["head"], self.out)
            if left not in ("not_started", panelstep.BLOCKED):
                self.out(f"Project {self.p.id}: the fix try of goal {w['goal']} task {owner or w['task']} after the reject of pull "
                         f"request #{number} ended as {left}.")
                wanted.pop(number)
                done += 1
                continue
            w["tries"] = int(w.get("tries", 0)) + 1
            if w["tries"] >= MAX_FIX_STARTS:
                self.out(f"Project {self.p.id}: the fix try after the reject of pull request #{number} could not start or "
                         f"did not get through {MAX_FIX_STARTS} times. It is left to the owner.")
                wanted.pop(number)
        self._write_json(FIX_WANTED, wanted)
        return done

    def _write_json(self, name: str, data: dict) -> bool:
        """Scan 14 (Q-0380): through a temporary file and a rename, so a kill in the middle leaves the old file whole.
        Written in place, a cut file read as empty: an open veto window was lost and a refused head was voted on again.
        Q-0506: a failed write is said with its reason instead of passing silently. True when written."""
        try:
            fsutil.atomic_write(self.home / name, json.dumps(data).encode("utf-8"))
        except OSError as e:
            self.out(f"Project {self.p.id}: the {name} file could not be written ({e}). What it should have kept "
                     "holds only for this run.")
            return False
        return True

    def panel_work(self) -> bool:
        """The owner, 2026-12-12: the loop does not sit out a slice waiting for something only the panel does. True when
        the panel has something to do right now that it has not done yet: a pull request in review whose checks have
        ended and that is not judged, or (with `panel_merges`) that the merge step has not been asked about at this
        head; a plan that waits and has no vote; a task that needs the owner and has no vote. `once` then ends the loop
        after the work in hand, the steps after the slice run, and the next slice starts. Each thing counts once: a
        vote is a shadow row, and a refused merge is remembered with its head (`merge_judged`), so this never spins.
        Read only. A failure here is False: the slice goes on as before. G-0468: `self._work_kind` says what it was, "pull" (a pull
        request) or "plan" (a plan or an answer that can unblock a goal task); queue rows and votes taken again never count."""
        self._work_kind, self._work_pr, self._work_done = None, None, False
        try:
            if len(getattr(self.p, "panel", ())) < shadow.panel.MIN_PANEL or not self.panel_ok():
                return False
            from deploy import panelstep
            from umwayi import goalstate as gs
            if getattr(self.p, "panel_merges", False) and mergewatch.read(self.home):
                self._work_kind, self._work_pr, self._work_done = "pull", mergewatch.read(self.home)[0]["pr"], True
                return True  # G-0717x: the watcher found a green pull request with two accepts: the merge step runs now
            rows = shadow.read_rows(self.home / SHADOW_FILE)
            seen, voted = {r.get("pr") for r in rows}, {r.get("id") for r in rows}
            state = rootstate.read(self.root, self.today())
            asked, waits = self._merge_asked(), self._merge_waits()
            capped = self._ask_counts()  # Q-0506: read once per pass, not once per pull request
            heads: dict = {}

            def head_of(number):
                # Q-0506: the head of a pull request is read once per pull request and pass, not at every use
                if number not in heads:
                    heads[number] = panelstep._gh_head(str(self.root), number)
                return heads[number]

            for (goal, task), number in sorted(self.loop_pulls(state).items(), key=lambda kv: kv[1]):
                if task is None:
                    # muse try 6, step 18: the goal's pull request counts as the loop's own work to do
                    from umwayi import goalcombine as _gc

                    goal_tasks = _gc.goal_pull_tasks(str(self.root), goal, number)
                    if not goal_tasks or all((state.tasks or {}).get((goal, t), "in review")
                                             not in ("in review", "needs owner", "failed") for t in goal_tasks) \
                            or not self.author_ok(_gc.panel_goal_builder(str(self.root), goal, goal_tasks)):
                        continue
                elif (state.tasks or {}).get((goal, task), "in review") not in ("in review", "needs owner",
                                                                                "failed") \
                        or not self.author_ok(gs.builder_of(self.root, goal, task)):
                    continue
                running = self.pr_batch().ci_running(str(self.root), number)
                if running is True and shadow.kept_says(self.home / shadow.VOTES, number,
                                                        head_of(number)) is None:
                    seen_head = getattr(self, "_passed_over", {}).get(number, False)
                    if seen_head is not False and seen_head == head_of(number):
                        continue  # G-0501: the panel read it once this slice (passed over); the interrupt waits for finished checks
                    self._work_kind, self._work_pr, self._work_done = "pull", number, False
                    return True  # to be read while its checks run
                if running is not False:
                    continue
                if number not in seen:
                    self._work_kind, self._work_pr, self._work_done = "pull", number, True
                    return True
                if getattr(self.p, "panel_merges", False):
                    head = head_of(number)
                    wait = waits.get(str(number))
                    if wait is not None and wait["head"] == head:
                        if self.now() >= wait["at"]:
                            self._work_kind, self._work_pr, self._work_done = "pull", number, True
                            return True  # the veto window has passed: the merge is to be finished
                        continue         # inside the window: nothing to do yet, the slice goes on
                    if not self.refused_here(number, head, asked) \
                            and capped.get(str(number), {}).get("count", 0) < testmode.ceiling(MAX_MERGE_ASKS_PER_DAY, self.environ):
                        self._work_kind, self._work_pr, self._work_done = "pull", number, True
                        return True
            for goal in state.plans or ():
                if f"plan:{goal}" not in voted and self.author_ok(self.plan_author(goal)[0]):
                    self._work_kind = "plan"
                    return True
            for (goal, task), st in (state.tasks or {}).items():
                if st == "needs owner" and f"answer:{goal}:{task}" not in voted \
                        and self.answer_builder_ok(gs.builder_of(self.root, goal, task)):
                    self._work_kind = "plan"
                    return True
        except Exception:  # noqa: BLE001
            return False
        return False

    def queued_tasks(self) -> frozenset:
        """G-0556: the (goal, task) pairs in the state `queued`. Read only; unreadable gives no pair."""
        try:
            found = frozenset(k for k, v in (rootstate.read(self.root, self.today()).tasks or {}).items() if v == "queued")
        except Exception:  # noqa: BLE001
            return frozenset()
        return self.without_spent(found)

    def without_spent(self, pairs) -> frozenset:
        """G-0666a: a queued task with nothing left of its task budget (open mode) cannot start, so it is no new work for a restart and no work
        for the loop to wait on. The panel's yes gives it a new budget and it counts again. Read only; unreadable keeps the pair."""
        try:
            from umwayi import goalrun
            return frozenset(k for k in pairs if not goalrun.task_budget_spent(self.root, k[0], k[1]))
        except Exception:  # noqa: BLE001
            return frozenset(pairs)

    def build_waits(self) -> bool:
        """G-0468: True when a goal task is queued, that is, a builder has something to start. Read only; unreadable is False."""
        try:
            tasks = rootstate.read(self.root, self.today()).tasks or {}
        except Exception:  # noqa: BLE001
            return False
        if "queued" not in tasks.values():
            return False
        return bool(self.without_spent(k for k, v in tasks.items() if v == "queued"))  # G-0666a: a task with no budget left starts nothing

    def loop_interrupted(self, ran_s) -> bool:
        """G-0468: whether the panel ends the loop now. A pull request whose checks ended: always. A plan or an answer that waits: only
        once the loop ran LOOP_MIN_SHARE of the slice, or when no task waits to be built (nothing to starve)."""
        self._work_pr, self._work_done = None, False
        self._work_kind = "pull"  # a stand in for `panel_work` that sets no kind is a pull request
        if not self.panel_work():
            return False
        if self._work_kind != "plan":
            return True
        return ran_s >= LOOP_MIN_SHARE * self.slice_s or not self.build_waits()

    def queue_turn(self) -> bool:
        """G-0468: queue decisions run in their reserved share at the end of the slice. A slice whose loop the panel ended early skips them,
        up to QUEUE_AGE_SLICES times in a row; then they run with their own share of the reserve, counted from now."""
        start, length = getattr(self, "_reserve_start", None), getattr(self, "_reserve_s", 0)
        if getattr(self, "_slice_why", None) != "panel_work" or start is None or not length or self.mono() >= start:
            self._queue_skips = 0
            return True
        skips = getattr(self, "_queue_skips", 0) + 1
        if skips > QUEUE_AGE_SLICES:
            self._queue_skips = 0
            self._step_until = self.mono() + QUEUE_AGED_SHARE * length
            return True
        self._queue_skips = skips
        self.out(LINE_QUEUE_LATER.format(n=skips, m=QUEUE_AGE_SLICES))
        return False

    @contextlib.contextmanager
    def off_vote_clock(self):
        """G-0717x (E44-31, e2e44: the vote time ran out at 2471 s while 579 s of it was a wait for CI): the seconds spent inside the block are
        not charged to the panel's vote time. The clock is moved on by what the block took; the slice deadline and the step share still hold."""
        begun = self.mono()
        try:
            yield
        finally:
            t0 = getattr(self, "_vote_t0", None)
            if t0 is not None:
                self._vote_t0 = t0 + max(0.0, self.mono() - begun)

    def wait_for_checks(self, number, running=None) -> bool:
        """G-0717x: the wait is not vote time: the vote clock is moved on by the seconds waited (`off_vote_clock`)."""
        begun = self.mono()
        try:
            return Driver._wait_for_checks(self, number, running)
        finally:
            t0 = getattr(self, "_vote_t0", None)
            if t0 is not None:
                self._vote_t0 = t0 + max(0.0, self.mono() - begun)

    def ci_watch(self, number, check) -> CiWatch:
        """N-07: the one watch of a pull request. It polls in a side thread when the clock is the real one; with a fake clock the wait loop
        polls it (`step`). A watch that ended is kept until the wait or `own_ci_done` reads it."""
        watches = self.__dict__.setdefault("_ci_watches", {})
        watch = watches.get(number)
        if watch is not None and watch.ended.is_set():
            watch = None  # a watch that ended is old: the checks run again (a new head), so a new watch
        if watch is None:
            watch = watches[number] = CiWatch(check, self.root, number, sleep=self.sleep, mono=self.mono)
            if getattr(self, "_ci_threaded", self.mono is time.monotonic):
                watch.start()
        return watch

    def close_ci_watches(self) -> None:
        for watch in list(self.__dict__.get("_ci_watches", {}).values()):
            watch.stop()
        self.__dict__.get("_ci_watches", {}).clear()

    def _ci_other_work_can_start(self, number) -> bool:
        """N-07 (Q-1898): True when something other than the pull request in hand could be done now: an answer or a plan waits, or another
        pull request has no vote row. While False, waiting for the checks costs no other work, so the cap does not end the wait."""
        return self._something_waits() or bool(self.open_pull_numbers() - {f"pr:{number}"})

    def _wait_for_checks(self, number, running=None) -> bool:
        """G-0686c (R3-07, e2e34 lines 672-790): a pull request whose checks still run ended the slice open, and its merge waited a whole
        slice, with 589 s left. While the slice has time left (its deadline is known and more than CI_WAIT_MARGIN_S remain) the panel
        waits for the checks, as a merge queue waits for its required checks, and the caller goes on to the merge step when they end. One line
        says what is waited for and one line says how long it took. True when the checks still run at the end (or no deadline is known), so the
        caller passes the pull request over as before.

        N-07: the checks are polled by a `CiWatch` in a side thread (Q-1885). The wait itself looks every CI_LOOK_S: (1) in the review lane an
        answer or a plan that starts to wait ends the wait at once (Q-1874) and the watch goes on; (2) the checks that end end the wait
        (Q-1898); (3) CI_WAIT_MAX_S ends it only while other work can start. With no other work the wait goes on to the slice end less
        CI_WAIT_MARGIN_S, since a pull request left open then waits a whole slice."""
        stop = min((t for t in (getattr(self, "_slice_deadline", None), getattr(self, "_step_until", None)) if t is not None), default=None)
        if stop is None or self.mono() >= stop - CI_WAIT_MARGIN_S:
            return True
        lane = getattr(self, "_in_review_lane", False)
        if lane and self._something_waits():  # Q-1874 (e2e51: 616 s of waiting, 6 answers 24 minutes late)
            self.out(f"Project {self.p.id}: not waiting for the checks of pull request #{number} (pending): an answer or a plan waits for the panel. "
                     "It is read again when the checks end.")
            Driver.ci_watch(self, number, running or self.pr_batch().ci_running)  # the watch goes on beside the vote pass
            return True
        begun = self.mono()
        cap_s = self.ci_wait_cap()  # N-11: the cap follows the history of CI times (p90 of the last 10, never below CI_WAIT_MAX_S)
        self.out(f"Project {self.p.id}: waiting for the checks of pull request #{number} (pending); the panel merges it when they pass, "
                 f"at most {cap_s} s of waiting for the checks while other work can start, and with none up to the slice end "
                 f"less {CI_WAIT_MARGIN_S} s.")  # Q-1872: the cap, not the slice
        watch = Driver.ci_watch(self, number, running or self.pr_batch().ci_running)
        said = begun
        while self.mono() < stop - CI_WAIT_MARGIN_S:
            self.sleep(CI_LOOK_S)
            if not getattr(watch, "thread", None):
                watch.step()
            if watch.ended.is_set():
                self.__dict__.get("_ci_watches", {}).pop(number, None)
                self.out(f"Project {self.p.id}: the checks of pull request #{number} ended after {int(self.mono() - begun)} s.")
                if running is None:
                    self.note_ci(number)  # N-11: the CI time goes into the history the cap is read from
                return False
            if lane and self._something_waits():  # Q-1874: an answer or a plan arrived during the wait
                self.out(f"Project {self.p.id}: an answer or a plan arrived while the checks of pull request #{number} run ({int(self.mono() - begun)} s). "
                         "The panel serves it now; the pull request is read again when the checks end.")
                return True
            if self.mono() - begun >= cap_s and Driver._ci_other_work_can_start(self, number):
                self.out(f"Project {self.p.id}: the cap of {cap_s} s for the checks of pull request #{number} is reached and other work can start. "
                         "The pull request is passed over and read again when the checks end.")
                return True
            if self.mono() - said >= CI_SAY_S:  # Q-1830 (E49-24): a wait of minutes is not silent (e2e49 had 9 minutes with no line)
                said = self.mono()
                self.out(f"Project {self.p.id}: still waiting for the checks of pull request #{number}, {int(said - begun)} s so far, "
                         f"up to {int(max(0, stop - CI_WAIT_MARGIN_S - said))} s more.")
        if self.pr_draft(number):  # N29 (E56-12): a draft runs no check
            self.out(self.draft_line(number).split(" It is passed")[0] + f" ({int(self.mono() - begun)} s waited).")
        else:
            self.out(f"Project {self.p.id}: the checks of pull request #{number} still run after {int(self.mono() - begun)} s.")
        return True

    def pr_draft(self, number) -> bool:
        """N29 (E56-12): True when GitHub says the pull request is an open draft. False when not, or when it cannot be told."""
        try:
            return self.pr_batch().is_draft(str(self.root), number) is True
        except Exception:  # noqa: BLE001
            return False

    def draft_line(self, number) -> str:
        """N29 (E56-12, e2e56 #608): a draft runs no check, so `the checks still run` was false. It is passed over like a pull request in CI."""
        return (f"Project {self.p.id}: pull request #{number} is a draft, its checks are skipped until it is marked ready. It is passed over for now "
                "and looked at again after the next slice; other work goes on.")

    def checks_still_run(self, number, running=None) -> bool:
        """The owner, 2026-12-12: CI takes long, and it is watched in the background while other tasks are built. True
        while a check of the pull request still runs: the caller then passes the pull request over, spends no helper
        run on it and goes on to the next one. One line says so. It is looked at again after the next slice, and under
        `keep` every few minutes with nothing else to do. A pull request GitHub cannot be asked about is not held back
        here: the step after it reads it again and says what is wrong."""
        try:
            if (running or self.pr_batch().ci_running)(str(self.root), number) is True and self.wait_for_checks(number, running):
                self.out(self.draft_line(number) if self.pr_draft(number) else
                         f"Project {self.p.id}: the checks of pull request #{number} still run. It is passed over for now "
                         "and looked at again after the next slice; other work goes on."
                         + (" The panel merges it when the checks pass." if __import__("umwayi.panelbackup", fromlist=["x"]).shadow_on(self.root) else ""))  # G-0687c (R3-19)
                try:  # G-0501: the loop is not interrupted again for this head in this slice
                    from deploy import panelstep
                    self.__dict__.setdefault("_passed_over", {})[number] = panelstep._gh_head(str(self.root), number)
                except Exception:  # noqa: BLE001
                    self.__dict__.setdefault("_passed_over", {})[number] = None
                return True
        except Exception:  # noqa: BLE001
            pass
        return False

    def refused_here(self, number, head, asked, green=None, day_left=None) -> bool:
        """True when the merge step refused this pull request at this head and what it refused for still holds.

        Seen live on 2026-12-14 (pull request 402): the step refused a head for `ci_not_green` while a failed shard was
        being run again. The rerun passed at the same head, and the refusal was still remembered, so a green pull
        request with two accepts was never merged. A refusal for the checks (CHECK_WORDS) is now forgotten once GitHub
        says every check of the pull request ended well: one read of GitHub, no helper run, and the vote kept for the
        head is used again. Any other refusal stands until the head moves, as before. GitHub not answering is "still
        refused"."""
        if head is None or asked.get(str(number)) != head:
            return False
        if asked.get(f"{number}:why") not in CHECK_WORDS:
            if day_left is True and shadow.retry_due(self.home / shadow.VOTES, number, head, True):
                return False  # Q-0479: a silent vote with asks left is voted on again, not stood by
            return True
        try:
            return (green or shadow.ci_green_now)(str(self.root), number) is not True
        except Exception:  # noqa: BLE001
            return True

    def merge_judged(self, merge=None, running=None, finish=None, green=None) -> int:
        """For a project whose file says `panel_merges`: ask the panel's merge step for each open pull request that has a
        shadow row. The step itself decides, and merges only with 20 matching rows of the class, the owner's Yes rule for
        `goal_merge` and no veto; two rejects start one fix try. One pull request after a slice, because the veto window
        is waited for. A failure here never changes how the slice ended. Returns how many were asked.

        A pull request the step refused is remembered with the head it had (a small file of the home). It is not asked
        about again at that head: the same change would get the same answer, and each ask costs two helper runs, which
        under `keep` would be spent every few minutes. A new head (a fix, a merge of main) is asked about again. While
        a check of the head still runs and none has failed (Q-0478) the step waits instead: it asks no judge, nothing
        is recorded as refused, the wait is said once per head, and the next pull request is looked at in the same pass.

        The veto window is not slept through (the owner, 2026-12-12). When both judges accept and the owner's rule says
        Yes, the head and the time the window ends are written to a small file of the home, and slices go on. A later
        call, after that time, finishes the merge with no new vote (`panelstep.finish`): it reads the stop file, the
        checks and the head again. A pull request merged by hand meanwhile is seen at the next slice start.

        Q-0506: the head of a pull request is read once per pull request and pass; a pull request asked about
        MAX_MERGE_ASKS_PER_DAY times today is left until tomorrow, however its head moves; one pull request the step
        cannot even look at is said with its type and the next one is still looked at."""
        if not getattr(self.p, "panel_merges", False) or len(self.p.panel) < shadow.panel.MIN_PANEL or self.stop_asked() or not self.panel_ok():
            return 0  # H-06: a guard that ends the pass leaves the watcher's finding in its file
        prio = {e["pr"] for e in mergewatch.take(self.home)}  # G-0717x: the watcher's green pull requests with two accepts, once for each finding
        try:
            from deploy import panelstep
            from umwayi import goalstate as gs, panel
            heads: dict = {}

            def head_of(root, number):
                # Q-0506: the head of a pull request is read once per pull request and pass, not at every use
                if number not in heads:
                    heads[number] = panelstep._gh_head(str(root), number)
                return heads[number]

            self.start_wanted_fix(head_of=head_of)
            file = self.home / SHADOW_FILE
            seen = {r.get("pr") for r in shadow.read_rows(file)}
            state = rootstate.read(self.root, self.today())
            handled = 0  # H-06: the pull requests the step refused in this pass, with no judge ask spent
            self.__dict__["_closed_said"] = set()  # one line for each closed pull request and pass
            pulls = self.loop_pulls(state, say=True)  # H-06: a closed pull request is passed over, one line for each
            asked, waits = self._merge_asked(), self._merge_waits()
            if waits:  # Q-1906: an entry of a pull request that is merged or closed is dropped, so the file does not carry it across slices
                dead = slicehold.gone_windows(self, [(int(n), 0) for n in waits if str(n).isdigit()])
                if dead:
                    for n in dead:
                        waits.pop(str(n), None)
                    self._write_json(MERGE_WAITS, waits)
            for (goal, task), number in sorted(pulls.items(), key=lambda kv: (kv[1] not in prio, kv[1])):
                try:
                    if task is None:
                        # muse try 6, step 18: the goal's pull request is the loop's own, with no single task
                        from umwayi import goalcombine as _gc

                        goal_tasks = _gc.goal_pull_tasks(str(self.root), goal, number)
                        if not goal_tasks:
                            continue
                        builder = _gc.panel_goal_builder(str(self.root), goal, goal_tasks)
                        live = [(state.tasks or {}).get((goal, t), "in review") for t in goal_tasks]
                        if all(s not in ("in review", "needs owner", "failed") for s in live):
                            continue  # every combined task merged or stopped already: nothing to ask
                    else:
                        goal_tasks = None
                        builder = gs.builder_of(self.root, goal, task)
                        if (state.tasks or {}).get((goal, task), "in review") not in ("in review", "needs owner",
                                                                                      "failed"):
                            continue  # merged or stopped already: nothing to ask
                    if not self.author_ok(builder):
                        self.skip_say("pull", number, "author_unknown")
                        continue
                    sent_back = self.kept_not_accepted(number, head_of=head_of)  # read while the checks ran
                    if not sent_back and number not in prio and number not in seen:
                        continue
                    head = head_of(str(self.root), number)
                    day_left = not self.over_cap()  # Q-0479: a silent vote is asked again only while the budget lasts
                    retired = number in prio and asked.get(f"{number}:why") == "shadow_not_enough"  # G-0717x: that refusal no longer exists
                    if not retired and self.refused_here(number, head, asked, green, day_left=day_left):
                        continue  # refused at this very head: not asked again until the head or its checks change
                    if self._ask_capped(number):
                        self.out(f"Project {self.p.id}: pull request #{number} was asked about "
                                 f"{MAX_MERGE_ASKS_PER_DAY} times today. It is left until tomorrow.")
                        continue
                    if not sent_back and number not in prio and self.checks_still_run(number, running):
                        continue  # H-06: after the refusal and the cap, so a refused pull request costs no wait
                    kw = {} if self.post is None else {"post": self.post}
                    # Q-0478: said at this head: the step stays silent this pass.
                    said = self._checks_said()
                    quiet = head is not None and said.get(str(number)) == head
                    held: list = []

                    def _held_out(line, _held=held):
                        _held.append(str(line))

                    step_out = _held_out if quiet else self.out
                    wait = waits.pop(str(number), None)
                    spent = False
                    if wait is not None and head is not None and wait["head"] == head:
                        if self.now() < wait["at"]:
                            continue  # inside the veto window: no vote, no merge, other work goes on
                        with self.off_vote_clock():  # G-0717x: the merge step is not vote time
                            result = (finish or panelstep.finish)(str(self.root), number, head, out=step_out,
                                                                 environ=self.environ, **kw)
                    else:  # no window open at this head (an older window is dropped: the change is judged again)
                        jl = judgelog.JudgeLog(step_out, inner=shadow._code_run)  # G-0385: the merge step's judges are said too
                        with self.off_vote_clock():  # G-0717x: the merge step is not vote time
                            result = (merge or panelstep.merge)(str(self.root), number, builder, self.judge_names(),
                                                                goal, task, shadow_file=file, out=step_out,
                                                                environ=self.environ, start_fix=True,
                                                                needed=self.p.panel_after, defer=True, fix_waits=True,
                                                                votes_file=self.home / shadow.VOTES, day_left=day_left,
                                                                **kw, **({"run": jl.run} if merge is None else {}))
                        jl.summary(f"pull request #{number}")
                        spent = getattr(jl, "asks", 0) > 0  # H-06: a judge was asked in this pass
                        if not (isinstance(result, tuple) and result[1:2] == (panelstep.CLOSED,)):
                            self._note_ask(number)  # a judging ask counts toward the day's cap; a veto finish does not; a closed pull request asked nothing
                    word = result[0] if isinstance(result, tuple) and result else None
                    why = result[1] if isinstance(result, tuple) and len(result) > 1 else None
                    if why == panelstep.CLOSED:
                        self._write_json(MERGE_WAITS, waits)  # H-06: nothing else is remembered for a closed pull request
                        continue  # the next one is looked at in this pass
                    if why == panelstep.CHECKS_RUNNING and head is not None:
                        # the checks still run and none has failed: nothing was asked, so nothing is recorded.
                        # The wait was said once for this head; the next pull request is looked at in the same pass.
                        if not quiet:
                            said[str(number)] = head
                            self._write_json(MERGE_CHECKS_SAID, said)
                        self._write_json(MERGE_WAITS, waits)
                        continue
                    if quiet:
                        for line in held:
                            self.out(line)
                    if isinstance(why, str) and why.startswith(panelstep.FIX_WAITS) and head is not None:
                        wanted = self.fix_wanted()  # started later, with no new vote, when no task is being built
                        if task is None:
                            # the goal's pull request: the owning task is read back from its reject event
                            wanted[str(number)] = {"goal": goal, "task": goal_tasks[-1], "head": head, "tries": 0,
                                                   "goal_fix": "1"}
                        else:
                            wanted[str(number)] = {"goal": goal, "task": task, "head": head, "tries": 0}
                        self._write_json(FIX_WANTED, wanted)
                    if word == panelstep.WAITING and isinstance(result[1], str):
                        waits[str(number)] = {"head": result[1], "at": self.now() + panel.VETO_MINUTES * 60}
                    elif word == panelstep.MERGED:
                        asked.pop(str(number), None)
                        asked.pop(f"{number}:why", None)
                        if said.pop(str(number), None) is not None:
                            self._write_json(MERGE_CHECKS_SAID, said)
                    elif head is not None and why != panelstep.GATE_NOT_LOGGED:
                        # an entry the gate could not write is no refusal: the pull request is looked at again
                        asked[str(number)] = head
                        asked[f"{number}:why"] = why if isinstance(why, str) else ""
                    self._write_json(MERGE_WAITS, waits)
                    if word != panelstep.WAITING and (word == panelstep.MERGED or head is not None):
                        self._write_json(MERGE_ASKED, asked)
                    if word == panelstep.MERGED:
                        self.pr_batch().drop()  # audit of e50: the batch still said OPEN for the merged pull request for up to 5 s
                        self.release_after_merge(number)  # G-0721b: the task is recorded as merged, so its files are free at once
                        self.publish_after_merge(number)  # G-0721a: the next waiting task is published at once
                    if word == panelstep.REFUSED and not spent:
                        handled += 1
                        continue  # H-06: a refusal that cost no judge ask holds nothing back: the next pull request is looked at in this pass
                    return 1
                except Exception as e:  # noqa: BLE001
                    # Q-0506: the type and the pull request are said, never a traceback; the next one is still asked
                    self.out(f"Project {self.p.id}: the panel's work on pull request #{number} met "
                             f"{type(e).__name__}. The next pull request is looked at in this same pass.")
                    continue
            # Q-1870: a pass that only refused still looks at the outside pull requests; a fault there keeps `handled`
            try:
                outside = self.merge_outside(merge=merge, finish=finish, green=green, running=running)
            except Exception as e:  # noqa: BLE001
                self.out(f"Project {self.p.id}: the outside pull request step met {type(e).__name__}.")
                outside = 0
            return handled or outside
        except Exception:  # noqa: BLE001
            self.out(f"Project {self.p.id}: the panel's merge step could not be asked.")
        return 0

    # ---- G-0714d (E40-13): umwayi merges its own pull request

    def say_quiet_summary(self) -> None:
        """Q-1826 (E49-20): one line for the repeated lines that `_read` left out in the loop that just ended. Never raises."""
        try:
            quiet = self.__dict__.get("_quiet")
            text = quiet.summary() if quiet is not None else ""
            if text:
                self.out(text)
        except Exception:  # noqa: BLE001
            pass

    def pr_batch(self):
        """Q-1798 (Sweep-02): the one reader of the checks of every open pull request. One `gh pr list` answers all of them for a few seconds
        (`deploy/ghbatch.py`), so a poll of N pull requests is one call, not N."""
        got = self.__dict__.get("_pr_batch")
        if got is None:
            got = self.__dict__["_pr_batch"] = ghbatch.PrBatch(clock=self.mono)
        return got

    def own_numbers(self) -> list:
        """The open pull requests of the loop's own tasks and goals, oldest first. Read only; empty on any fault."""
        try:
            return sorted(set(self.loop_pulls(rootstate.read(self.root, self.today())).values()))
        except Exception:  # noqa: BLE001
            return []

    def own_ci_done(self) -> bool:
        """G-0714d (E40-13, e2e40: pull request 579 was passed over while its checks ran, the review lane never looked at it again, and the guide
        merged it 8 minutes after it turned green): True when a pull request that this pass passed over for its running checks has no running
        check now and no vote row. The review lane then ends its queue step and reads it first in the next round (`pull_waits_in_lane`). It looks
        at most every CI_POLL_S, and a number is reported once."""
        passed = getattr(self, "_passed_over", None) or {}
        if not passed:
            return False
        now = self.mono()
        if now - getattr(self, "_own_ci_look", -CI_POLL_S) < min(CI_POLL_S, CI_LOOK_S if self.__dict__.get("_ci_watches") else CI_POLL_S):
            return False
        self._own_ci_look = now
        try:
            seen = {r.get("pr") for r in shadow.read_rows(self.home / SHADOW_FILE)}
            for number in sorted(passed):
                if number in seen:
                    passed.pop(number, None)
                    continue
                watch = self.__dict__.get("_ci_watches", {}).get(number)
                ended = watch is not None and watch.ended.is_set()
                if watch is not None and not ended and watch.thread:
                    continue  # N-07: the side thread looks at GitHub; no second look here
                if ended or self.pr_batch().ci_running(str(self.root), number) is False:
                    self.__dict__.get("_ci_watches", {}).pop(number, None)
                    passed.pop(number, None)
                    self.out(f"Project {self.p.id}: the checks of pull request #{number} ended. The panel reads it now, before the next queue row.")
                    return True
        except Exception:  # noqa: BLE001
            return False
        return False

    def merge_watch(self, facts_of=None, head_of=None) -> list:
        """G-0717x (owner order 2026-12-27, e2e44: pull request 584 was green and accepted by both judges and nothing merged it): the merge
        watcher. It looks at each open pull request of the loop that has a vote kept at its head, and finds the ones that are green, mergeable
        and accepted at the head they have now (`mergewatch.pick`). With `panel_merges` it writes the file `.umwayi/merge-now.json` of the home,
        so `panel_work` and the next merge step run now, and says one line for each head. Without `panel_merges` it says once for each head that
        the owner decides. Reads GitHub only through the helpers of the driver. Returns what it found; never raises."""
        try:
            from deploy import panelstep
            from umwayi import panel
            if len(getattr(self.p, "panel", ())) < shadow.panel.MIN_PANEL or self.stop_asked():
                return []
            votes = self.home / shadow.VOTES
            voted = {r["pr"] for r in shadow._vote_rows(votes)}
            read = facts_of or self.pr_batch().own_pr_facts
            head_at = head_of or panelstep._gh_head
            waits = self._merge_waits()
            cands = []
            for number in self.own_numbers():
                if number not in voted:
                    continue  # no vote at all: no call to GitHub
                head = head_at(str(self.root), number)
                if head is None or shadow.kept_says(votes, number, head) != panel.MERGE:
                    continue
                word = shadow.own_pr_word(read(str(self.root), number))[0]
                wait = waits.get(str(number))
                cands.append({"pr": number, "head": head, "word": word, "kept": panel.MERGE,
                              "wait_at": wait["at"] if wait is not None and wait["head"] == head else None})
            found = mergewatch.pick(cands, self.now())
            said = self.__dict__.setdefault("_watch_said", set())
            on = getattr(self.p, "panel_merges", False) is True
            ended = {c["pr"] for c in cands if c["wait_at"] is not None}  # G-0721a: a window that has passed is a new finding at the same head
            fresh = [f for f in found if (f["pr"], f["head"], on, f["pr"] in ended) not in said]
            for f in fresh:
                said.add((f["pr"], f["head"], on, f["pr"] in ended))
                line = mergewatch.LINE_WINDOW if f["pr"] in ended else mergewatch.LINE_NOW
                self.out(line.format(n=f["pr"], head=f["head"]) if on else mergewatch.LINE_OFF.format(n=f["pr"]))
            again = self.__dict__.setdefault("_watch_again", set())
            stale = []  # H-06: a head still ready and unmerged one pass later (the file was taken, nothing merged it) is written once more
            if on:
                refused = self._merge_asked()
                for f in found:
                    key = (f["pr"], f["head"])
                    if f not in fresh and key not in again and refused.get(str(f["pr"])) != f["head"] and not mergewatch.read(self.home):
                        again.add(key)
                        stale.append(f)
            if on and (fresh or stale):
                mergewatch.write(self.home, fresh + stale, self.now())
            return found
        except Exception:  # noqa: BLE001  a watcher never stops a slice
            return []

    def merge_due(self) -> bool:
        """G-0721a (owner order 2026-12-28, e2e 48: the veto window of pull request 590 ended 04:28:47 and the merge ran 04:34:34, because no pass
        came between): True once for each veto window of an own pull request that has ended. The review lane then ends its queue step, and the next
        round starts with the merge (`merge_green_first`), a merge queue's way: the change lands when its wait is over. Read only; False on a fault."""
        try:
            done = self.__dict__.setdefault("_due_said", set())
            own = set(self.own_numbers())
            for number, wait in sorted(self._merge_waits().items()):
                key = (number, wait["head"], wait["at"])
                if number.isdigit() and int(number) in own and self.now() >= wait["at"] and key not in done:
                    done.add(key)
                    return True
        except Exception:  # noqa: BLE001
            return False
        return False

    def main_has(self, sha) -> bool:
        """G-0724a (E49-10): True when the root's local main holds the commit. False only when git answers that it does not (an unknown commit
        counts: it is not fetched yet). A root git cannot be read in answers True, so the record asks as before. Never raises."""
        try:
            if self.git(str(self.root), "rev-parse", "--git-dir").returncode != 0:
                return True
            return self.git(str(self.root), "merge-base", "--is-ancestor", str(sha), "main").returncode == 0
        except Exception:  # noqa: BLE001
            return True

    def _said_once(self, key) -> bool:
        """True the first time a key is seen in this slice (`once` clears the set)."""
        seen = self.__dict__.setdefault("_catch_said", set())
        if key in seen:
            return False
        seen.add(key)
        return True

    def catch_up_main(self, why, take=None) -> bool:
        """G-0724a (E49-10, E49-04): fetch origin and fast forward the root's local main, with the one function the loop uses
        (`goalsync.take_main`: the run lock, a clean root, `merge --ff-only`). A merge queue always works on the latest base
        (GitHub merge queue docs); the driver follows the merge the same way. Says `Loop: main was fast-forwarded to origin/main.` when
        main moved. When main cannot be updated it says why, once for each reason in a slice, and the caller retries at its next pass.
        True when main holds origin/main after the step. Never raises."""
        try:
            if take is None:
                from umwayi import goalsync
                take = goalsync.take_main
            taken = take(str(self.root))
            if taken.moved:
                self.out("Loop: " + taken.line)
                return True
            if taken.current:
                return True
            reason = taken.line.partition(": ")[2].rstrip(".") or taken.line.rstrip(".")
            if self._said_once(("catch_up", reason)):
                self.out(f"Loop: main could not be updated now ({reason}), so {why}. The next pass tries again.")
            return False
        except Exception:  # noqa: BLE001
            if self._said_once(("catch_up", "failed")):
                self.out(f"Loop: main could not be updated now (git or the run lock failed), so {why}. The next pass tries again.")
            return False

    def release_after_merge(self, number, record=None, view=None, busy=None, take=None) -> list:
        """G-0721b (owner order 2026-12-28, e2e 48: G-M0166 T-01 `waits: its files overlap goal G-M0154 task T-01` after pull request 590 had merged at 04:34:34,
        and no pass came to record the merge): right after the panel merges an own pull request, its task is recorded as merged (`record_merged`) and
        the files it held are free at once (`goalfiles.busy_files` counts a task in review as busy until the merge is recorded). A scheduler
        re-queues what a finished job blocked on that event (Slurm backfill pass on job completion, a Kubernetes queueing hint). Says one line naming
        the pull request and the goal/task whose files were released. Returns those (goal, task) pairs; never raises."""
        try:
            from umwayi import goalfiles
            held = lambda: {(g, t) for _f, g, t in (busy or goalfiles.busy_files)(str(self.root), "")}  # noqa: E731
            before = held()
            done = self.record_merged(view=view, record=record, only=number, take=take)
            freed = sorted(before - held()) if done else []
            if done:
                self.out(f"Loop: pull request #{number} merged and recorded; files released from " + (", ".join(f"goal {g} task {t}" for g, t in freed) or "no task")
                         + ", so goals that waited on them can start")
            return freed
        except Exception:  # noqa: BLE001
            return []

    def ready_at_slice_end(self, ready=None) -> int:
        """N29 (E56-12, Q-1926): after the loops ended, a draft pull request the run opened in the last pass is marked ready, once, so that CI
        starts (`goalloop.ready_at_end`: it waits for the skipped draft runs, asks the `goal_publish` rule, says one line). Never raises; the
        wait stops before the slice deadline. Returns how many were marked."""
        try:
            if self.stop_asked():
                return 0
            from umwayi import goalloop
            wait_s = goalloop.READY_END_WAIT_S
            reserve_s = getattr(self, "_reserve_s", 0)
            if isinstance(reserve_s, (int, float)) and reserve_s > 0:
                wait_s = min(wait_s, int(reserve_s * READY_RESERVE_SHARE))  # N30 (Q-1928): never the whole reserve
            left = self.deadline_left()
            if left is not None:
                wait_s = max(0, min(wait_s, left - CI_WAIT_MARGIN_S))
            if ready is not None:
                return ready(wait_s)
            from umwayi import goal as gl
            ctx = gl.make_ctx(self.root, out=self.out, err=self.out, now=int(self.now()))
            return goalloop.ready_at_end(ctx, sleep=self.sleep, mono=self.mono, wait_s=wait_s)
        except Exception:  # noqa: BLE001  the end steps of the slice still run
            return 0

    def publish_after_merge(self, number, publish=None) -> object:
        """G-0721a (owner order 2026-12-28, e2e 48: after the merge of 590 task T-01 of G-M0170 stayed in review for the 13 minutes left, because no
        build fit and the loop that publishes was over): right after a merge the oldest ready task that waited on the one open pull request rule
        is published at once, in this pass, with no build. One task, one pull request. Returns what `goalloop.publish_next` returned; never raises."""
        try:
            if publish is None:
                from umwayi import goal as gl, goalloop
                ctx = gl.make_ctx(self.root, out=self.out, err=self.out, now=int(self.now()))
                opened = goalloop.publish_next(ctx, number)
            else:
                opened = publish(number)
            if opened:
                self.ready_at_slice_end()  # N30 (Q-1927): the draft just opened here is marked ready by the same step, once, with the same cap
            return opened
        except Exception:  # noqa: BLE001
            return None

    def merge_green_first(self) -> int:
        """G-0717x: at the start of a panel step the watcher looks once; a green pull request with two accepts at its head is merged before any
        answer, plan or queue vote (a merge queue serves what is ready first). Returns how many were asked."""
        self.merge_watch()
        if not mergewatch.read(self.home) or getattr(self.p, "panel_merges", False) is not True:
            return 0
        self.__dict__.setdefault("_phase_s", {})
        return self._timed("pull requests", lambda: self.merge_judged())

    def own_pr_say(self, number, why) -> None:
        """One line why a pull request of the loop is not merged yet, said once for each reason."""
        said = self.__dict__.setdefault("_own_said", {})
        if said.get(number) != why:
            said[number] = why
            self.out(f"Project {self.p.id}: Own PR #{number} waits: {why}.")

    def own_pr_pass(self, wait_s=None, facts_of=None) -> int:
        """G-0714d (E40-13, the owner's order: umwayi merges its OWN pull request): the one `pull requests` pass at the end of the review lane and of
        the panel steps. For each pull request of the loop that is ready (open, not a draft, every check passed, merge state clean) the panel's
        judging and merge step run at once (`judge_new`, `merge_judged`). A pull request whose checks still run is waited for, a merge queue's
        way (GitHub merge queue, Zuul gate, Bors: the change merges when the required checks pass), polled every CI_POLL_S for at most `wait_s`
        (default OWN_PR_WAIT_S) and never past the slice deadline less CI_WAIT_MARGIN_S; what is still pending then is said and the next slice
        takes it. One line says why a pull request cannot merge now (`Own PR #N waits: CI pending N check(s)`, `...: the merge step said
        <word>`). Returns how many pull requests were asked about. Never raises."""
        if not getattr(self.p, "panel_merges", False) or self.stop_asked():
            return 0
        try:
            read = facts_of or self.pr_batch().own_pr_facts
            begun = self.mono()
            stop = begun + (max(OWN_PR_WAIT_S, self.ci_wait_cap()) if wait_s is None else wait_s)
            left = self.deadline_left()
            if left is not None:
                stop = min(stop, self.mono() + left - CI_WAIT_MARGIN_S)
            asked = 0
            for _round in range(MAX_REVIEW_ROUNDS):
                ready, waiting = [], {}
                for number in self.own_numbers():
                    word, why = shadow.own_pr_word(read(str(self.root), number))
                    if word == "ready":
                        ready.append(number)
                    elif word == "wait":
                        waiting[number] = why
                if ready:
                    for number in ready if facts_of is None else ():
                        self.note_ci(number)  # N-11: the history of CI times
                    self._passed_over = {}  # the checks ended: the panel reads each pull request again, not passes it over
                    judged = self.judge_new()
                    merged = self.merge_judged()
                    self.pr_batch().drop()  # Q-1798: a judge turn or a merge changed GitHub: the next read is fresh
                    asked += judged + merged
                    still = [n for n in ready if shadow.own_pr_word(read(str(self.root), n))[0] == "ready"]
                    if still and (judged or merged) and self.vote_before_deadline():
                        continue  # another pull request, or the next step of this one (a veto window, a vote), in the same pass
                    for number in still:
                        word = self._merge_asked().get(f"{number}:why") or ""
                        self.own_pr_say(number, f"the merge step said {word}" if word else "the vote is asked or waits for the veto window; the next pass finishes it")
                    break
                pending = {n: w for n, w in waiting.items() if w.startswith("CI pending") or w.startswith("it is still a draft")}
                if not pending or self.mono() + CI_POLL_S > stop or not self.vote_before_deadline():
                    for number, why in waiting.items():
                        self.own_pr_say(number, why)
                    break
                for number, why in pending.items():
                    self.own_pr_say(number, why)
                with self.off_vote_clock():  # G-0717x: a wait for CI is not vote time
                    self.sleep(CI_POLL_S)
            return asked
        except Exception:  # noqa: BLE001  the last pass of a slice never ends it badly
            self.out(f"Project {self.p.id}: the panel's pass over its own pull requests could not finish.")
            return 0

    def merge_outside(self, merge=None, finish=None, green=None, running=None, head_of=None) -> int:
        """Q-0463: with the owner's `merge_outside_prs` switch, one accepted outside pull request per pass through the
        same merge step, gate, veto window and rules as the loop's own. No fix try ever starts for one: the goal is
        `outside` and the task names the pull request. Without the switch nothing merges. Returns 1 when one was asked
        or finished, else 0."""
        if not getattr(self.p, "panel_merges", False) or len(self.p.panel) < shadow.panel.MIN_PANEL \
                or self.stop_asked() or not self.panel_ok() or not shadow.outside_merge_on(str(self.root)):
            return 0
        try:
            from deploy import panelstep
            from umwayi import panel
            file = self.home / SHADOW_FILE
            own = set(self.merge_pulls(rootstate.read(self.root, self.today())).values())
            latest = {}
            for r in shadow.read_rows(file):
                if r.get("outside") and isinstance(r.get("pr"), int):
                    latest[r["pr"]] = r
            asked, waits = self._merge_asked(), self._merge_waits()
            kw = {} if self.post is None else {"post": self.post}
            head_of = head_of or panelstep._gh_head
            for number in sorted(latest):
                try:
                    if number in own:
                        continue  # the loop's own lane asks about its own pull requests
                    if latest[number].get("panel") != panel.MERGE or not latest[number].get("would_merge"):
                        continue  # only an accepted outside vote may merge
                    head = head_of(str(self.root), number)
                    day_left = not self.over_cap()  # Q-0479: a silent vote is asked again only while the budget lasts
                    if self.refused_here(number, head, asked, green, day_left=day_left):
                        continue
                    if self._ask_capped(number):
                        self.out(f"Project {self.p.id}: pull request #{number} was asked about "
                                 f"{MAX_MERGE_ASKS_PER_DAY} times today. It is left until tomorrow.")
                        continue
                    if self.checks_still_run(number, running):
                        continue
                    wait = waits.pop(str(number), None)
                    if wait is not None and head is not None and wait["head"] == head:
                        if self.now() < wait["at"]:
                            continue  # inside the veto window: no vote, no merge, other work goes on
                        result = (finish or panelstep.finish)(str(self.root), number, head, out=self.out,
                                                             environ=self.environ, **kw)
                    else:  # no window open at this head (an older window is dropped: the change is judged again)
                        result = (merge or panelstep.merge)(str(self.root), number,
                                                           latest[number].get("builder") or shadow.OUTSIDE_BUILDER,
                                                           self.judge_names(), "outside", f"pr-{number}",
                                                           shadow_file=file, out=self.out, environ=self.environ,
                                                           start_fix=False, needed=self.p.panel_after, defer=True,
                                                           votes_file=self.home / shadow.VOTES, day_left=day_left,
                                                           draw=shadow.judges_for_outside, **kw)
                        self._note_ask(number)  # a judging ask counts toward the day's cap; a veto finish does not
                    word = result[0] if isinstance(result, tuple) and result else None
                    why = result[1] if isinstance(result, tuple) and len(result) > 1 else None
                    if word == panelstep.WAITING and isinstance(result[1], str):
                        waits[str(number)] = {"head": result[1], "at": self.now() + panel.VETO_MINUTES * 60}
                    elif word == panelstep.MERGED:
                        asked.pop(str(number), None)
                        asked.pop(f"{number}:why", None)
                    elif head is not None and why != panelstep.GATE_NOT_LOGGED:
                        asked[str(number)] = head
                        asked[f"{number}:why"] = why if isinstance(why, str) else ""
                    self._write_json(MERGE_WAITS, waits)
                    if word != panelstep.WAITING and (word == panelstep.MERGED or head is not None):
                        self._write_json(MERGE_ASKED, asked)
                    return 1
                except Exception as e:  # noqa: BLE001
                    # Q-0506: the type and the pull request are said, never a traceback; the next one is still asked
                    self.out(f"Project {self.p.id}: the panel's work on pull request #{number} met "
                             f"{type(e).__name__}. The next pull request is looked at in this same pass.")
                    continue
        except Exception:  # noqa: BLE001
            self.out(f"Project {self.p.id}: the panel's merge step could not be asked about an outside pull request.")
        return 0

    def waiting_pulls(self, state, number_of=None) -> dict:
        """Q-0446: (goal, task) -> the number of its own pull request, for each task that needs the owner and has one.
        The root state lists the pull requests of tasks in review only, so a task that went to the owner after its pull
        request was opened (the fix cap, an ask of a fix try) was never looked at again, even once the pull request was
        merged. Read only; a task whose number cannot be read is left out."""
        from umwayi import goalpr
        out = {}
        for (goal, task), st in sorted((state.tasks or {}).items()):
            if st != "needs owner":
                continue
            try:
                number = (number_of or goalpr.own_number)(self.root, goal, task)
            except Exception:  # noqa: BLE001
                number = None
            if isinstance(number, int) and not isinstance(number, bool) and number > 0:
                out[(goal, task)] = number
        return out

    def failed_pulls(self, state, number_of=None) -> dict:
        """Q-0582: (goal, task) -> the number of its own pull request, for each failed task that has one. A fix try
        that failed ends the task, and a later push can still turn its head green; the merge step looks at it like at
        any other head. Read only; a task whose number cannot be read is left out."""
        from umwayi import goalpr
        out = {}
        for (goal, task), st in sorted((state.tasks or {}).items()):
            if st != "failed":
                continue
            try:
                number = (number_of or goalpr.own_number)(self.root, goal, task)
            except Exception:  # noqa: BLE001
                number = None
            if isinstance(number, int) and not isinstance(number, bool) and number > 0:
                out[(goal, task)] = number
        return out

    def merge_pulls(self, state, number_of=None) -> dict:
        """Q-0582: every open pull request of a task of the root, whatever the state of the task: the pull requests of
        tasks in review, then the own pull request of each task that needs the owner or failed. A task behind one of
        these is no reason to pass its green head over. Read only."""
        pulls = dict(state.pulls or {})
        pulls.update(self.waiting_pulls(state, number_of))
        pulls.update(self.failed_pulls(state, number_of))
        return pulls

    def live_pulls(self, state, number_of=None, say=False) -> dict:
        """H-06 (e2e50: CLOSED draft #595 of a task that needs the owner sat first in the list and held back green #597 for 40 minutes):
        `merge_pulls` without the pull requests GitHub says are CLOSED or MERGED. Judging, waiting and ordering read this list; `record_merged`
        and `merge_outside` read `merge_pulls`, so a merged pull request is still recorded and a closed own one never looks outside. When GitHub
        cannot be asked the pull request stays (fail open). With `say`, one line for each closed pull request, once for each pass. Read only."""
        pulls = self.merge_pulls(state, number_of)
        gone: dict = {}
        try:
            batch = self.pr_batch()
            for number in sorted(set(pulls.values())):
                got = batch.state(str(self.root), number)
                if got in ("CLOSED", "MERGED"):
                    gone[number] = got
        except Exception:  # noqa: BLE001  GitHub cannot be asked: nothing is dropped
            return pulls
        if say:
            said = self.__dict__.setdefault("_closed_said", set())
            from deploy import panelstep
            owners = {v: k for k, v in pulls.items()}
            for number, got in sorted(gone.items()):
                if got == "CLOSED" and number not in said and self._said_once(("closed", number)):  # Note 7: also once for each slice, not each pass
                    said.add(number)
                    gt = owners.get(number)
                    if gt and panelstep.reason_of(str(self.root), *gt) == "pr_closed":  # N-40: its task is not waiting for the loop; the panel step handles it
                        self.out(f"Panel: pull request #{number} is closed, so it is passed over; goal {gt[0]} task {gt[1]} is handled as a closed pull request.")
                        continue
                    self.out(f"Panel: pull request #{number} is closed, so it is passed over; its task waits for the loop.")
        return {k: v for k, v in pulls.items() if v not in gone}

    def loop_pulls(self, state, number_of=None, say=False) -> dict:
        """Muse try 6, step 18: the loop's own pull requests with a goal pull request as the loop's own everywhere.
        A combined goal whose tasks share one number is one entry with no single task, `{(goal, None): number}`;
        every other pull request stays `(goal, task)`. H-06: a pull request that is not open on GitHub is left out (`live_pulls`). Read only."""
        from umwayi import goalcombine as _gc

        return _gc.loop_goal_pulls(str(self.root), self.live_pulls(state, number_of, say))

    def record_merged(self, view=None, record=None, number_of=None, only=None, take=None) -> int:
        """At every slice start, after the root took the main of origin (Q-0238, the owner, 2026-12-12): each task in
        review whose pull request GitHub says is merged is recorded as merged, with the merge commit. `goal merged` itself
        asks the owner's rules (`panel_merged`) and refuses a commit that is not on the local main; with no Yes rule the
        task waits for the owner as before. G-0721b: `only` names one pull request number; the others are not looked at. A failure here never stops the
        slice. After a merge by the panel (`only` is set) the one pull request is looked at even when the slice end was asked: the end
        ask came 12 s before #590 merged in e2e48 and the files stayed held. Returns how many were recorded."""
        if only is None and self.stop_asked():
            return 0
        done = 0
        try:
            from deploy import panelstep
            state = rootstate.read(self.root, self.today())
            pulls = dict(state.pulls or {})
            pulls.update(self.waiting_pulls(state, number_of))
            pulls.update(self.failed_pulls(state, number_of))
            for (goal, task), number in sorted(pulls.items(), key=lambda kv: kv[1]):
                if only is not None and str(number) != str(only):
                    continue
                if (state.tasks or {}).get((goal, task)) not in ("in review", "needs owner", "failed"):
                    continue
                sha = (view or panelstep.merge_commit)(str(self.root), number)
                if not sha:
                    continue
                if not self.main_has(sha) and not self.catch_up_main(f"pull request #{number} (goal {goal} task {task}) is recorded as merged later", take=take):
                    continue  # G-0724a (E49-10): `goal merged` refuses a commit that is not on the local main; the line said why, the next pass retries
                if (record or panelstep.record_merged)(str(self.root), goal, task, sha, self.out):
                    self.out(f"Project {self.p.id}: pull request #{number} is merged on GitHub; goal {goal} task {task} is recorded as merged.")
                    done += 1
                elif self._said_once(("unrecorded", number, sha)):  # G-0724a: said once for a merge in a slice; the watcher looks again each minute
                    self.out(f"Project {self.p.id}: pull request #{number} is merged on GitHub, but goal {goal} task {task} could not be "
                             "recorded as merged (no Yes rule for panel_merged, or the commit is not on the local main). "
                             + (panelstep.WAIT_SHADOW if _shadow_on(self.root) else panelstep.WAIT_OWNER))  # G-0713e (E39-43)
        except Exception:  # noqa: BLE001
            self.out(f"Project {self.p.id}: merged pull requests could not be looked for.")
        return done

    def watch_merged(self, view=None, record=None, take=None) -> int:
        """G-0724a (E49-08): every minute of a slice each task in review whose pull request GitHub says is merged is recorded, whoever merged
        it (a person merged 592 and 593 in e2e49 and the record came 28 minutes later, at the next slice start, after the task was built
        again). The same record path as after a panel merge (`record_merged`), so a main behind the merge commit is fast forwarded first.
        Returns how many were recorded. Never raises."""
        try:
            if getattr(self.p, "panel_merges", False) is not True:
                return 0
            done = self.record_merged(view=view, record=record, take=take)
            if done:
                self.out(f"Loop: {done} merged pull request{'s' if done != 1 else ''} recorded in this pass, so the files are free.")
            return done
        except Exception:  # noqa: BLE001
            return 0

    def kept_not_accepted(self, number, head_of=None) -> bool:
        """True when a vote is kept for this pull request at the head it has now and it is not two accepts. Such a pull
        request does not wait for its checks: green or red, it goes back. No call to GitHub with no kept vote at all."""
        try:
            file = self.home / shadow.VOTES
            if not any(r["pr"] == number for r in shadow._vote_rows(file)):
                return False
            from deploy import panelstep
            head = (head_of or panelstep._gh_head)(str(self.root), number)
            return shadow.kept_says(file, number, head) in (shadow.panel.FIX, shadow.panel.OWNER)
        except Exception:  # noqa: BLE001
            return False

    def vote_early(self, early=None, running=None) -> int:
        """The owner, 2026-12-13 ("a lot of unneeded waiting"): the judges read the diff, not CI, so they need not wait
        for it. Each pull request in review whose checks still run, and that has no vote kept at its head, is read now
        (`shadow.judge_early`), at most MAX_JUDGED in one call. The vote is kept: when the checks have ended the shadow
        step and the merge step read it and ask no judge again. Two accepts change nothing here, since a merge still
        needs the checks green at the same head. A vote that is not two accepts is acted on by the merge step in this
        same pass (`kept_not_accepted`), so a fix try starts some twenty minutes sooner and CI is not waited for on a
        head that is about to be replaced. Returns how many were read."""
        why = self._vote_skipped()
        if why is not None:
            if why and self._something_waits():  # G-0383 (Q-1113): a skip is said once, and only when something waits
                self.out(LINE_NO_VOTE.format(project=self.p.id, why=why))
            return 0
        done = 0
        day_left = not self.over_cap()  # Q-0479: a silent vote is read again only while the day's budget lasts
        try:
            from umwayi import goalstate as gs
            from umwayi import goalcombine as _gc
            state = rootstate.read(self.root, self.today())
            pulls = self.loop_pulls(state)  # every open pull request of a task, whatever its state (Q-0582)
            for (goal, task), number in sorted((pulls or {}).items(), key=lambda kv: kv[1]):
                if done >= MAX_JUDGED:
                    continue
                if task is None:
                    # muse try 6, step 18: the goal's pull request is read early once, with all tasks' files
                    goal_tasks = _gc.goal_pull_tasks(str(self.root), goal, number)
                    if not goal_tasks:
                        continue
                    builder = _gc.panel_goal_builder(str(self.root), goal, goal_tasks)
                    scope = _gc.combined_scope_files(str(self.root), goal, goal_tasks)
                else:
                    goal_tasks, builder = None, gs.builder_of(self.root, goal, task)
                    scope = None
                if not self.author_ok(builder):
                    self.skip_say("pull", number, "author_unknown")
                    continue
                if (running or self.pr_batch().ci_running)(str(self.root), number) is not True:
                    continue  # the checks have ended (or cannot be read): the usual steps take it
                if early is None:
                    read = shadow.judge_early(str(self.root), number, builder, self.judge_names(),
                                              self.home / shadow.VOTES, out=self.out, day_left=day_left,
                                              plan_files=scope)
                else:
                    read = early(str(self.root), number, builder, self.judge_names(),
                                 self.home / shadow.VOTES, out=self.out)
                if read is not None:
                    done += 1
        except Exception:  # noqa: BLE001  an early read is a saving of time: it never ends a slice badly
            self.out(f"Project {self.p.id}: a pull request could not be read while its checks run.")
        return done

    def judge_outside(self, judge=None, open_prs=None, who=None, running=None, head_of=None, seen=None,
                      day_left=None) -> int:
        """Q-0463: the panel votes on one open pull request that is not of a task (at most one per call, after the
        loop's own in `judge_new`). A vote with two accepts is only a `would merge` line in the shadow file: nothing
        is merged here, ever. A body line `Owner stop: yes` is not read (owner order 2026-12-27: no owner stop pull requests in shadow mode).
        Within the day budget of the judges (`over_cap` ends it). Returns 1 when one pull request was handled."""
        if len(getattr(self.p, "panel", ())) < shadow.panel.MIN_PANEL or self.stop_asked() or self.over_cap() \
                or not self.panel_ok():
            return 0
        if day_left is None:
            day_left = not self.over_cap()  # Q-0479: a silent vote is read again only while the budget lasts
        try:
            from deploy import panelstep
            file = self.home / SHADOW_FILE
            own = set(self.merge_pulls(rootstate.read(self.root, self.today())).values())
            if seen is None:
                seen = {r.get("pr") for r in shadow.read_rows(file)}
            numbers = [n for n in (open_prs or shadow.open_prs)(str(self.root)) if n not in own and n not in seen]
            kw = {} if self.post is None else {"post": self.post}
            for number in numbers:
                if self.checks_still_run(number, running):
                    continue
                head = (head_of or panelstep._gh_head)(str(self.root), number)
                if judge is None:
                    row = shadow.judge_outside(str(self.root), number, self.judge_names(), file, out=self.out,
                                               environ=self.environ, votes_file=self.home / shadow.VOTES,
                                               day_left=day_left, **kw)
                else:
                    row = judge(str(self.root), number, self.judge_names(), file, out=self.out,
                                environ=self.environ, votes_file=self.home / shadow.VOTES, **kw)
                if row is None:
                    continue  # unreadable: no judge ran, the next outside pull request is looked at
                return 1
        except Exception:  # noqa: BLE001  shadow mode is a measurement: it never ends a slice badly
            self.out(f"Project {self.p.id}: an outside pull request could not be judged.")
            return 0
        return 0

    def judge_new(self, judge=None, running=None) -> int:
        """Shadow mode by itself: when the project names a panel, each pull request that umwayi opened and that has no row
        yet is judged by the two agents that did not build it, at most MAX_JUDGED after a slice. Nothing is merged, and a
        failure here never changes how the slice ended. Returns how many were judged."""
        why = self._vote_skipped()
        if why is not None:
            if why and self._something_waits():  # G-0383 (Q-1113): a skip is said once, and only when something waits
                self.out(LINE_NO_VOTE.format(project=self.p.id, why=why))
            return 0
        done = 0
        day_left = not self.over_cap()  # Q-0479: a silent vote is read again only while the day's budget lasts
        try:
            from umwayi import goalstate as gs
            file = self.home / SHADOW_FILE
            seen = {r.get("pr") for r in shadow.read_rows(file)}
            pulls = self.live_pulls(rootstate.read(self.root, self.today()))  # H-06: a pull request that is not open is not judged
            batch = []
            for (goal, task), number in sorted(pulls.items(), key=lambda kv: kv[1]):
                if number in seen or done >= MAX_JUDGED or self.checks_still_run(number, running):
                    continue
                if not self.vote_time_ok():  # G-0453
                    break
                builder = gs.builder_of(self.root, goal, task)
                if not self.author_ok(builder):
                    self.out(f"Project {self.p.id}: pull request #{number} was built by an agent whose helper has no seat "
                             "in the panel. Not judged.")
                    self.skip_say("pull", number, "author_unknown")
                    continue
                batch.append((number, builder))
                done += 1
            kw = {} if self.post is None else {"post": self.post}
            names = self.judge_names()

            def one(number, builder, out):  # Q-1799 (Sweep-03): a pull request is judged by this job, beside the next one
                if judge is None:
                    shadow.judge(str(self.root), number, builder, names, file, out=out,
                                 environ=self.environ, votes_file=self.home / shadow.VOTES, day_left=day_left, **kw)
                else:
                    judge(str(self.root), number, builder, names, file, out=out,
                          environ=self.environ, votes_file=self.home / shadow.VOTES, **kw)
            faults = []
            ran = votepool.run([(lambda o, n=n, b=b: one(n, b, o)) for n, b in batch], votepool.workers(self.environ), self.out,
                               ok=self.vote_time_ok, faults=faults)
            done = sum(1 for r in ran if r is not votepool.SKIPPED and r is not votepool.FAULT)
            if faults:
                raise faults[0]  # the catch below says the one line, as for a fault in the serial loop
            if done < MAX_JUDGED:  # Q-0463: the loop's own first, then at most one outside pull request per pass
                done += self.judge_outside(judge=judge, running=running, seen=seen, day_left=day_left)
        except Exception:  # noqa: BLE001  shadow mode is a measurement: it never ends a slice badly
            self.out(f"Project {self.p.id}: shadow mode could not judge a pull request.")
        return done

    def slice(self, until=None) -> Result:
        """`until` (G-0496): the loop's deadline of a loop started again in the same slice; the slice's own end and reserve stay."""
        start = self.mono()
        total_s = self.slice_s
        if until is None:  # G-0711a (E38-42, e2e38: boot took 360 s, the kill came 231 s into the panel): the slice is what is left of slice_s after the boot
            total_s = effective_slice_s(self.slice_s, getattr(self, "_born", None), start)
            self._born = None  # only the first slice of this process counts the boot
        loop_s = total_s if total_s < RESERVE_MIN_SLICE_S else int(total_s * (1 - VOTE_RESERVE))  # G-0453c
        deadline = start + loop_s if until is None else until
        if until is not None:
            loop_s = int(until - start)
        drain_at = deadline - drain_window(loop_s)
        if until is None:
            self._reserve_start, self._reserve_s = deadline, total_s - loop_s
        released = budget.release_dead_reserves(self.root, self.today())  # G-0716p (E42-19): open reservations of a dead run are not part of the day
        if released:
            self.out(released)
        spent = rootstate.spent_today_uu(self.root, self.today())
        if (spent is not None and spent >= self.p.daily_cap_uu
                and (budget.open_mode(self.root, self.today()) or testmode.on(self.environ))):  # step 19: the cap is lifted, said once per slice
            meter = self.cap_meter()  # E2E 31 (F6, B14): measured and declared apart; open mode judges measured plus in flight work
            under = bool(meter) and budget.open_mode(self.root, self.today()) and meter["metered"] < self.p.daily_cap_uu
            head = (budget.cap_split_words(meter, self.p.daily_cap_uu, "open" if budget.open_mode(self.root, self.today()) else None) + (", under the cap" if under else ", at or over its cap")
                    if meter else f"spent {spent} UU, at or over its cap of {self.p.daily_cap_uu} UU for today")
            line = (f"Project {self.p.id} {head}, "
                    + ("but test mode is on, so the slice starts." if not budget.open_mode(self.root, self.today()) else
                       "but the budget mode is open (limits.mode is open in units.yaml), so the slice starts."))
            if under:
                line = f"Project {self.p.id} {head}, so the slice starts."
            try:
                if not under:  # a spend under the metered cap lifts nothing, so no pass is logged
                    logbook.append(self.root, budget.open_pass_entry(self.today(), line))
            except UmwayiError:
                self.out(f"Project {self.p.id}: the open-mode pass could not be logged, but the slice starts.")
            self.out(line)
            words = rootstate.spent_breakdown(self.root, self.today())
            if words:
                self.out(f"Project {self.p.id} spent, in parts: {words}.")
        if spent is None or (spent >= self.p.daily_cap_uu and not (budget.open_mode(self.root, self.today()) or testmode.on(self.environ))):
            projects_file = str(getattr(self, "projects_file", None) or pj.FILE)
            if spent is None:
                self.out(f"Ask me first: project {self.p.id}: the ledger cannot be read{self.ledger_words()}, so nothing more starts. "
                         f"The cap is {self.p.daily_cap_uu} UU (daily_cap_uu in {projects_file}).")
                return Result(3, LEDGER_UNREADABLE, None, 0)  # G-0716w (E43-04): its own end word, so the panel line and the log do not say the cap was reached
            self.out(f"Ask me first: project {self.p.id} spent {spent} UU, at or over its cap of "
                     f"{self.p.daily_cap_uu} UU for today (daily_cap_uu in {projects_file}). "
                     "Every run recorded in the ledger of the project root counts toward the spent figure. "
                     "Nothing more starts.")
            return Result(3, "daily_cap", None, 0)
        self.tail.clear()
        if until is None:
            self._slice_deadline = start + total_s  # G-0453b: the vote steps after the loops stop at the end of the slice
        shadow.DEADLINE = self._slice_deadline if self.mono is time.monotonic else None  # a judge turn in flight is capped by it
        self.reset_vote_clock()  # G-0453: the vote time of the steps after this slice starts when they start
        self.purge_panel_backups()
        self.watch_main(until)
        code, why, restarts = self.once(deadline, drain_at)
        if why == "cut":
            self.out(f"No: project {self.p.id}: the loop did not end in time and was stopped. A task that was running is "
                     "found lost by the next start and goes on from its kept work.")
            return Result(2, "cut", code, restarts)
        if why is not None:
            return Result(code, why, code, restarts)
        if code == 0:
            return Result(0, "loop_ended", code, restarts)
        return Result(3 if code == 3 else 2, "loop_asked" if code == 3 else "loop_failed", code, restarts)

    def watch_main(self, until) -> None:
        """G-0682d: once per slice, read the CI of `main` and queue one gap row for a red main (`umwayi/mainwatch.py`). Never stops a slice."""
        try:
            from umwayi import goalpush, mainwatch
            gh, repo = goalpush._gh_path(), goalpush.origin_repo(self.root)
            if until is None and gh and repo:
                mainwatch.watch(self.root, repo, gh, self.today(), say=self.out)
        except Exception:  # noqa: BLE001  housekeeping never changes a slice
            pass

    def _backup_is_old(self, bid) -> bool:
        """G-0686e: True when the id `YYYYMMDD-HHMMSS-...` of a panel backup names a time before this slice began (the id is the local time of the
        backup, as `panelbackup` writes it). An id or a slice start that cannot be read is not old."""
        try:
            made = datetime.datetime.strptime(str(bid)[:15], "%Y%m%d-%H%M%S").timestamp()
            began = getattr(self, "_slice_from", None)
            return began is not None and made < began
        except (ValueError, OSError, OverflowError):
            return False

    def purge_panel_backups(self) -> None:
        """G-0631: once per slice, delete the panel's backups older than 30 days, inside `.umwayi/panel-backups` only. It never stops a slice."""
        try:
            from umwayi import panelbackup
            older = 0
            for bid in panelbackup.seal_changed(self.root):  # G-0646: the state after the change, recorded at the pull
                if self._backup_is_old(bid):  # G-0686e (R1-10): a backup of an earlier slice is counted, not named
                    older += 1
                    continue
                self.out(f"Project {self.p.id}: panel backup {bid} was sealed (the change is in the files now).")
            if older:
                self.out(f"Project {self.p.id}: {older} panel backup(s) made in earlier slices were sealed (the change is in the files now).")
            gone = panelbackup.purge(self.root, datetime.datetime.now())
            if gone:
                self.out(f"Project {self.p.id}: {gone} panel backup(s) older than {panelbackup.KEEP_DAYS} days were deleted.")
        except Exception:  # noqa: BLE001  housekeeping never changes a slice
            pass

    def credit_notes(self) -> list:
        """The weekly notice of an old Muse credit reading, and the notice that the credits ended. They inform only."""
        try:
            from umwayi import credits, muse
            reading = credits.read(self.root).get(muse.PROVIDER)
            age = None if reading is None else credits.age_days(reading, self.today())
            return notify.credit_notes(self.p.id, self.today(), muse.PROVIDER, age, muse.no_credits_day(self.root))
        except Exception:  # noqa: BLE001  a notice never changes a slice
            return []

    def tell(self, before) -> None:
        try:
            after = rootstate.read(self.root, self.today())
            kw = {} if self.post is None else {"post": self.post}
            if not notify.has_topic(self.environ):
                self.out(f"Project {self.p.id}: no topic is set ({notify.TOPIC_ENV}), so each message is printed here and none is sent.")
                kw["show"] = lambda line: self.out(f"Project {self.p.id}: message: {line}")
            kw["extra"] = self.credit_notes()
            sent, failed = notify.tell(self.p.id, self.today(), before, after, self.p.daily_cap_uu,
                                       self.home / STATE_FILE, self.environ,
                                       open_mode=budget.open_mode(self.root, self.today()), **kw)
            self.out(f"Project {self.p.id}: {sent} message(s) sent, {failed} not sent.")
        except Exception:  # noqa: BLE001  telling the owner never changes how the slice ended
            self.out(f"Project {self.p.id}: the owner could not be told.")


def _fault_is_fixed(e) -> bool:
    """G-0668 (B12): True for a PanelError, a fixed umwayi sentence that a second try in the same slice would repeat. Other faults may pass."""
    from umwayi import panel
    return isinstance(e, panel.PanelError)


def _fault_words(e) -> str:
    """G-0666b (e2e 31: `could not vote` six times with no cause): `fault CLASS`, and for a PanelError also the first 80 characters of its
    text. Its messages are fixed umwayi sentences (`umwayi/panel.py`, `deploy/shadow.py`), never a path, a secret or an agent's output. Any
    other class says its name only."""
    from umwayi import panel
    if isinstance(e, panel.PanelError):
        return f"fault {type(e).__name__}: {str(e)[:80]}"
    return f"fault {type(e).__name__}"


def _end_lines_handler(driver, exit_fn=os._exit):
    """G-0711a (E38-42), G-0716q (E42-51): the handler of a stop signal. It says the slice end lines once (`Slice spent`, the run table, `Top 3 cost`, `Own
    PR`, the `Pool:` line) and then ends the program: exit 2 for a TERM signal as before, 128 plus the signal for an interrupt (130 for SIGINT, the shell
    convention). A second signal says nothing twice (`say_end_lines` is once). `exit_fn` is a parameter so a test can send the signal to the function."""
    def handler(signum, _frame):
        try:
            driver.say_end_lines()
        finally:
            exit_fn(2 if signum == signal.SIGTERM else 128 + int(signum))
    return handler


def _end_lines_on_sigterm(driver) -> dict:
    """G-0711a (E38-42, e2e38: the kill came before the end lines) and G-0716q (E42-51, e2e 42: a stop from the Modal CLI is an interrupt, and all end
    lines were lost): a TERM or an INT signal says the end lines once, then ends the program. Not set where signals cannot be set."""
    handler = _end_lines_handler(driver)
    before = {}
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            before[sig] = signal.signal(sig, handler)
        except (ValueError, OSError):
            pass
    return before


def _restore_signals(before) -> None:
    """The handlers that stood before `_end_lines_on_sigterm`: put back when the run returns, so a program that calls `main` in its own process (a test) keeps its own interrupt."""
    for sig, old in (before or {}).items():
        try:
            signal.signal(sig, old if old is not None else signal.SIG_DFL)
        except (ValueError, OSError):
            pass


BOOT_NOISE_S = 30  # G-0711d: a boot shorter than this is not taken off the slice (the container margin is 600 s)


def effective_slice_s(slice_s, born, start) -> int:
    """G-0711a (E38-42): the container kills the driver `slice_s` + MARGIN_S after the process began, not after the slice began. The boot
    (sign in, seed, warm up) is subtracted, so the slice end comes before the kill. Never below the smallest slice."""
    boot = max(0, int(start - born)) if born is not None else 0
    boot = boot if boot >= BOOT_NOISE_S else 0  # G-0711d: a few seconds between the build of the Driver and its first slice are noise (a slow test, a busy host), not a boot: the figures of the lines stay the same from run to run
    return max(MIN_SLICE_S, int(slice_s) - boot) if slice_s >= MIN_SLICE_S else int(slice_s)


class _Args(argparse.ArgumentParser):
    def error(self, message):  # one usage line by `main`, not argparse's own text
        raise SystemExit(64)


def main(argv=None, out=_print, **kw) -> int:
    ap = _Args(prog="python3 -m deploy.driver", add_help=False)
    ap.add_argument("command", choices=("run", "keep", "stop", "go", "review", "finish", "unfinish"))
    ap.add_argument("project")
    ap.add_argument("--home")
    ap.add_argument("--slice-seconds", type=int, default=SLICE_S)
    ap.add_argument("--projects", default=str(pj.FILE))
    ap.add_argument("--slices", type=int, default=1)
    ap.add_argument("--pause-seconds", type=int, default=KEEP_PAUSE_S)
    ap.add_argument("--deadline", type=float, default=None)  # G-0711a (E38-43): the wall clock epoch of the slice end, given to the review lane
    try:
        a = ap.parse_args(sys.argv[1:] if argv is None else list(argv))
    except SystemExit:
        out("usage: python3 -m deploy.driver run|keep|stop|go|finish|unfinish PROJECT [--home DIR] [--slice-seconds N] [--projects FILE] "
            "[--slices N] [--pause-seconds N]")
        return 64
    if not MIN_KEEP_PAUSE_S <= a.pause_seconds <= MAX_KEEP_PAUSE_S:
        out(f"usage: --pause-seconds is a whole number from {MIN_KEEP_PAUSE_S} to {MAX_KEEP_PAUSE_S}")
        return 64
    if not 1 <= a.slices <= MAX_SLICES:
        out(f"usage: --slices is a whole number from 1 to {MAX_SLICES}")
        return 64
    if not MIN_SLICE_S <= a.slice_seconds <= MAX_SLICE_S:
        out(f"usage: --slice-seconds is a whole number from {MIN_SLICE_S} to {MAX_SLICE_S}")
        return 64
    try:
        project = pj.find(pj.load(a.projects), a.project)
    except pj.ProjectsError as e:
        out(f"No: {e}.")
        return 64
    home = Path(a.home or project.home)
    if a.command in ("stop", "go"):
        flag = home / STOP_FLAG
        try:
            if a.command == "stop":
                home.mkdir(parents=True, exist_ok=True)
                flag.touch()
                out(f"Project {project.id}: the stop flag is set. A running loop ends after the work in hand; none starts.")
            else:
                flag.unlink(missing_ok=True)
                out(f"Project {project.id}: the stop flag is gone. The next slice starts the loop.")
        except OSError:
            out(f"No: the stop flag of project {project.id} could not be changed.")
            return 2
        return 0
    if a.command in ("finish", "unfinish"):  # G-0723a
        flag = home / FINISH_FLAG
        try:
            if a.command == "finish":
                home.mkdir(parents=True, exist_ok=True)
                flag.touch()
                out(f"Project {project.id}: the finish flag is set. No new work is taken in; the pipeline runs to its end and is merged.")
            else:
                flag.unlink(missing_ok=True)
                (home / FINISH_STATE).unlink(missing_ok=True)
                out(f"Project {project.id}: the finish flag is gone. New work is taken in again.")
        except OSError:
            out(f"No: the finish flag of project {project.id} could not be changed.")
            return 2
        return 0
    driver = Driver(project, home, a.slice_seconds, out, **kw)
    driver.projects_file = a.projects
    if a.command == "review":  # the review lane: the panel's steps once, in a program of their own (see `review_argv`)
        shadow.BESIDE = getattr(project, "lanes", False) is True
        if a.deadline is not None:  # G-0711a (E38-43): the lane stops by the slice end of the loop that started it
            driver.set_deadline_epoch(a.deadline)
        driver.review_steps()
        return 0
    if a.command == "keep":
        return driver.keep(a.pause_seconds).exit
    before = _end_lines_on_sigterm(driver) if a.command == "run" else {}
    try:
        return (driver.run() if a.slices == 1 else driver.run_many(a.slices)).exit
    finally:
        _restore_signals(before)


if __name__ == "__main__":
    sys.exit(main())
