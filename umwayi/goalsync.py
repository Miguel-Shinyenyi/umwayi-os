"""G-0084 T-01: before the goal loop starts a task, bring the root's `main` up to `origin/main`, or do nothing and say why.

`take_main(root)` does these steps, in this order. The first one that fails ends it, and the answer says why:

  1. the kill switch is off;
  2. no goal run is going: the run lock is taken, and held until the end;
  3. the root is on `main`, has no changed or untracked file, and has `refs/remotes/origin/main`;
  4. `git fetch origin` of `main` only, into `origin/main`;
  5. the kill switch, the branch and the clean tree are looked at again, because a fetch takes time;
  6. `git merge --ff-only` of `origin/main`.

It is the one place umwayi fetches or merges in the owner's working copy. Both lists are fixed, with no shell, and run
through the runner of `umwayi/goalgit.py` (a clean environment, no hooks, a time limit). The fetch alone gets `HOME`
and the `gh` credential helper, as the push of `goal publish` does. git's own words are dropped, so each answer is a
fixed sentence.
"""

from __future__ import annotations

from dataclasses import dataclass

from umwayi import goalgit as gg, goalpush, goalrun as gr, goalstate as gs, kill
from umwayi.errors import UmwayiError

_PREFIX = ("git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "gc.auto=0",
           "-c", "maintenance.auto=false", "-c", "merge.autostash=false", "-C")
_HEAD = ("symbolic-ref", "--quiet", "HEAD")
# One refspec with no plus, and an empty refmap, so the repo's config adds no other ref to the update.
_FETCH = ("fetch", "--no-tags", "--no-prune", "--recurse-submodules=no", "--refmap=", "origin",
          "refs/heads/main:refs/remotes/origin/main")
# An ignored file of the owner is never written over.
_TAKE = ("merge", "--ff-only", "--no-overwrite-ignore", "refs/remotes/origin/main")


@dataclass(frozen=True)
class Taken:
    moved: bool
    line: str  # what happened to main, or why nothing did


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
        return _kept("it already holds every commit of origin/main")
    return Taken(True, "main was fast-forwarded to origin/main.")


def take_main(root) -> Taken:
    """Fast-forward the root's clean `main` to a freshly fetched `origin/main`, or change nothing. It raises for no git
    or lock problem: the answer says why."""
    why = _switched_off(root)
    if why:
        return _kept(why)
    try:
        with gr.run_lock(root):
            return _take(root)
    except gs.GoalLockBusy:
        return _kept("a goal run is going")
    except (UmwayiError, OSError):
        return _kept("git or the run lock could not be used")
