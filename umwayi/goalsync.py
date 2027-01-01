"""G-0084 T-01: before the goal loop starts a task, bring the root's `main` up to `origin/main`, or do nothing and say why.

`take_main(root)` does these steps, in this order. The first one that fails ends it, and the answer says why:

  1. the kill switch is off;
  2. no goal run is going: the run lock is taken, and held until the end; and no run outside the goal locks
     is going either (`helper_run_going`: the run lock of `umwayi/runlock.py`, taken shared, so only a run that
     holds it alone is seen);
  3. the root is on `main`, has no changed or untracked file, and has `refs/remotes/origin/main`;
  4. `git fetch origin` of `main` only, into `origin/main`;
  5. the kill switch, the branch and the clean tree are looked at again, because a fetch takes time;
  6. `git merge --ff-only` of `origin/main`.

It is the one place umwayi fetches or merges in the owner's working copy. Both lists are fixed, with no shell, and run
through the runner of `umwayi/goalgit.py` (a clean environment, no hooks, a time limit). The fetch alone gets `HOME`
and the `gh` credential helper, as the push of `goal publish` does. git's own words are dropped, so each answer is a
fixed sentence.

`take_main_idle(root)` (G-0135) is the same update for a loop that waits. It also needs that no publish and no repair is
going: it holds `.umwayi/goal.publish.lock` alone and `goal.repair.lock`. Every `goal publish` holds the publish lock
shared (`publishing`), so publishes do not hold up each other.
"""

from __future__ import annotations

import contextlib
import dataclasses
import os
import time
from pathlib import Path

from umwayi import goalgit as gg, goalpush, goalrun as gr, goalstate as gs, kill, runlock
from umwayi.errors import UmwayiError

try:
    import fcntl
except ImportError:  # for example on Windows
    fcntl = None

PUBLISH_LOCK_REL = ".umwayi/goal.publish.lock"

_PREFIX = ("git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "gc.auto=0",
           "-c", "maintenance.auto=false", "-c", "merge.autostash=false", "-C")
_HEAD = ("symbolic-ref", "--quiet", "HEAD")
# One refspec with no plus, and an empty refmap, so the repo's config adds no other ref to the update.
_FETCH = ("fetch", "--no-tags", "--no-prune", "--recurse-submodules=no", "--refmap=", "origin",
          "refs/heads/main:refs/remotes/origin/main")
# An ignored file of the owner is never written over.
_TAKE = ("merge", "--ff-only", "--no-overwrite-ignore", "refs/remotes/origin/main")


@dataclasses.dataclass(frozen=True)
class Taken:
    moved: bool
    line: str  # what happened to main, or why nothing did
    current: bool = False  # main already holds origin/main as just fetched
    busy: bool = False  # nothing was tried because another run holds a lock: it clears by itself


PLANNING_BUSY = "a planning run is going"  # Q-1991: the loop reads this cause to leave the plan wish


def _kept(why: str) -> Taken:
    return Taken(False, f"main was not updated: {why}.")


def _git(argv: list, home: bool = False) -> tuple:
    """The one way this module starts git for its own lists. `home` only for the fetch."""
    return gg._spawn(argv, home=home)


def _not_ready(root, directory: str):
    """None when the root is on a clean `main`, else why it is not."""
    code, out = _git([*_PREFIX, directory, *_HEAD])
    if code != 0 or out != b"refs/heads/main\n":
        return "the root is not on the branch main"
    status = gg.run_git("status", root, at_root=True)
    if not status.ok:
        return "git could not say whether the root is clean"
    if status.out:
        return "the root has a changed or untracked file"
    return None


def _switched_off(root):
    return "the kill switch is on or cannot be read" if kill.stopped(kill.state(root)) else None


def _take(root) -> Taken:
    directory = gg.real_root(root)
    why = _not_ready(root, directory)
    if why:
        return _kept(why)
    if not gg.run_git("has_origin_main", root).ok:
        return _kept("the root has no origin/main")
    helper = goalpush.credential_args(goalpush._gh_path())
    if _git([_PREFIX[0], *helper, *_PREFIX[1:], directory, *_FETCH], home=True)[0] != 0:
        return _kept("git refused the fetch of origin, or it failed")
    why = _switched_off(root) or _not_ready(root, directory)
    if why:
        return _kept(why)
    before = gg.read_base(root)
    if _git([*_PREFIX, directory, *_TAKE])[0] != 0:
        return _kept("git refused the fast-forward to origin/main (has main diverged from it?)")
    if gg.read_base(root) == before:
        return dataclasses.replace(_kept("it already holds every commit of origin/main"), current=True)
    return Taken(True, "main was fast-forwarded to origin/main.")


def helper_run_going(root) -> bool:
    """True when a run outside the goal locks is going in the root (Q-0505). Every helper run holds the run lock of
    `umwayi/runlock.py` for its whole run: supervised goal helpers take it shared, and everything else (a plain agent
    run, a chat, a job, a workflow) takes it alone. A shared take here succeeds beside goal helpers, which the goal
    locks already see, and fails only beside a run those locks miss. A lock that cannot be read is not a run: the
    goal locks still refuse what they see."""
    if not os.path.lexists(Path(root) / runlock.LOCK_REL):
        return False
    try:
        with runlock.held(root, shared=True):
            return False
    except runlock.RunLockBusy:
        return True
    except Exception:  # noqa: BLE001  proceed as before when the lock cannot be read
        return False


FETCH_LINE = "main could not be updated now, so the remote main was fetched alone; the start sees how far main is behind."


REFRESH_MIN_S = 300  # G-0688b: one fetch per task and per the remote main head in this many seconds (a slice); a fetch can take 20 s on a busy start pass
_FETCHED: dict = {}  # (real root, task) -> (the remote main head after the last fetch, monotonic time of that fetch)


def _head_of(result) -> str:
    """The head sha a `has_origin_main` read printed, or '' for any doubt."""
    out = getattr(result, "out", b"")
    text = out.decode("ascii", "replace") if isinstance(out, bytes) else ""
    return text.strip() if getattr(result, "ok", False) else ""


def refresh_origin(root, task=None, clock=time.monotonic) -> bool:
    """G-0687b (R2-26, e2e34): `take_main` does nothing while a goal run holds the lock, so a task could start on an older main than the
    remote had, and `stale` was judged from an old `the remote main`. This is the read-only part: the one fetch of `take_main`
    (`the remote main ref` only), with no merge, no change to `main`, the index or any work tree, and no lock (a fetch moves
    one remote-tracking ref). The kill switch is respected. True when git ran the fetch; False for any doubt. It never raises.
    G-0688b: with a `task`, the same task is not fetched again while `the remote main` still holds the head of its last fetch and fewer
    than REFRESH_MIN_S seconds (by `clock`) have passed: the answer is True with no git fetch (the ref is as current as that fetch)."""
    try:
        if _switched_off(root):
            return False
        have = gg.run_git("has_origin_main", root)
        if not have.ok:
            return False
        directory = gg.real_root(root)
        key = (directory, task)
        before = _head_of(have)
        last = _FETCHED.get(key) if task else None
        if last and before and last[0] == before and 0 <= clock() - last[1] < REFRESH_MIN_S:
            return True
        helper = goalpush.credential_args(goalpush._gh_path())
        done = _git([_PREFIX[0], *helper, *_PREFIX[1:], directory, *_FETCH], home=True)[0] == 0
        if done and task:
            after = gg.run_git("has_origin_main", root)
            try:
                behind = gg.stale(root)
            except (UmwayiError, gg.Refused, OSError):
                behind = False
            if behind:  # G-0694e (S1-12): only a main that is behind keeps the skip (that task does not start, so no fetch is needed again); a current main is fetched again
                _FETCHED[key] = (_head_of(after), clock())
            else:
                _FETCHED.pop(key, None)
        return done
    except (UmwayiError, OSError, gg.GitError, ValueError):
        return False


def take_main(root) -> Taken:
    """Fast-forward the root's clean `main` to a freshly fetched `origin/main`, or change nothing. It raises for no git
    or lock problem: the answer says why."""
    why = _switched_off(root)
    if why:
        return _kept(why)
    if helper_run_going(root):  # Q-0505: a run the goal locks miss moves no watched file under the helper
        return dataclasses.replace(_kept("another umwayi run holds the run lock"), busy=True)
    try:
        with gr.run_lock(root):
            try:
                with gr.plan_lock(root):  # G-0256 (L-02): no planning helper reads the root while main moves under it
                    gr.unwant_plan(root)  # Q-1991: the update has the plan lock, so the planning start need not wait any more
                    return _take(root)
            except gs.GoalLockBusy:
                return dataclasses.replace(_kept(PLANNING_BUSY), busy=True)
    except gs.GoalLockBusy:
        return dataclasses.replace(_kept("a goal run is going"), busy=True)
    except (UmwayiError, OSError):
        return _kept("git or the run lock could not be used")


@contextlib.contextmanager
def _publish_lock(root, alone: bool):
    """A flock on `.umwayi/goal.publish.lock`. `alone`: exclusive, and `GoalLockBusy` at once while a publish holds it.
    Otherwise shared, and it waits for an idle update that is going (git's time limit bounds that)."""
    if fcntl is None:
        raise gs.GoalError("file locking is not available here")
    gs._real_dir(Path(root) / ".umwayi", True)
    flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    fd = os.open(Path(root) / PUBLISH_LOCK_REL, flags, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB if alone else fcntl.LOCK_SH)
        except BlockingIOError:
            raise gs.GoalLockBusy("a publish is going") from None
        yield
    finally:
        os.close(fd)  # closing releases the lock


@contextlib.contextmanager
def publishing(root):
    """Held for the whole of one publish, so the idle update does not move `main` under it. A lock that cannot be used
    does not stop the publish: the idle update needs the same folder and then does nothing."""
    with contextlib.ExitStack() as locks:
        try:
            locks.enter_context(_publish_lock(root, alone=False))
        except (UmwayiError, OSError):
            pass
        yield


@contextlib.contextmanager
def publish_claim(root, goal, task):
    """G-0686c (R3-06, e2e34 lines 642-648): one claim per task for publishing. Two loops of a slice both saw the task in review and
    both pushed and opened a pull request. The claim is an exclusive flock of `.umwayi/goal.publish.<goal>.<task>.lock`, taken without
    waiting (as the lock file of a daemon: the second starter finds it held and goes). Yields True when this caller holds it, False
    when another publish of the same task is going. A claim that cannot be made yields True: it never stops a publish."""
    if fcntl is None:
        yield True
        return
    fd = None
    try:
        gs._real_dir(Path(root) / ".umwayi", True)
        flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
        fd = os.open(Path(root) / ".umwayi" / f"goal.publish.{goal}.{task}.lock", flags, 0o600)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        os.close(fd)
        yield False
        return
    except (UmwayiError, OSError):
        if fd is not None:
            os.close(fd)
        yield True
        return
    try:
        yield True
    finally:
        os.close(fd)  # closing releases the claim


def take_main_idle(root):
    """`take_main` for a loop that waits: also nothing while a publish or a repair is going. None when the root has no
    `origin/main`, so there is nothing to follow. It raises for no git or lock problem."""
    try:
        if not gg.run_git("has_origin_main", root).ok:
            return None
        with _publish_lock(root, alone=True), gr.repair_lock(root):
            return take_main(root)
    except gs.GoalLockBusy as e:  # G-0635: name the lock that is held, not both: a CI wait holds neither
        return _kept("a repair is going" if "repair" in str(e) else "a publish is going")
    except (UmwayiError, OSError):
        return _kept("git or a lock could not be used")
