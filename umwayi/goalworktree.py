"""Goal publish: make the task's worktree again when its folder is gone (G-0069 T-01).

`ensure(root, goal, task)` is called by `umwayi/goalpush.py` just before it needs the worktree of a task (the merge tool
step). It does one of three things:

  * the worktree folder is there: nothing happens and no git write runs (the caller then checks that it is clean and at the
    reviewed tip, as before);
  * the folder is missing: `git worktree add PATH BRANCH` runs once, through `goalgit.make_fix`, on the recorded task branch
    `umwayi/g-NNNN-t-NN`. The branch and the path are built from the ids, never taken from the caller;
  * the kill switch is on: no git write runs and the word is `kill`.

Any other problem (git refused, a leftover registration of the missing folder, a worktree root that is wrong) is the word
`worktree`. No force option and no prune is used. Returns None when the caller may go on. Entries and results hold fixed
words only.

The pull request number step (`goalpush.number_pr`, G-0088) calls `ensure` too, and `remove(root, goal, task)` takes away
the worktree it made: no force, only when the tree is clean at the tip of the task branch, and the branch is kept.
"""
from __future__ import annotations

import os

from umwayi import goalgit as gg, kill


def ensure(root, goal: str, task: str):
    """None if the task's worktree folder is there or was made again; `kill` if the switch is on and it is missing;
    `worktree` if it could not be made again. It never changes a folder that is there."""
    try:
        branch = gg.task_branch(goal, task)
        path = gg.worktree_path(gg.real_root(root), goal, task)
    except ValueError:
        return "worktree"
    if os.path.lexists(path):
        return None  # left alone: the caller checks that it is right
    if kill.stopped(kill.state(root)):
        return "kill"
    try:
        gg.make_fix(root, branch)
    except (gg.GitError, gg.Refused, gg.PathRefused, ValueError):
        return "worktree"
    return None


def remove(root, goal: str, task: str) -> bool:
    """Remove the task's worktree if it is clean at the tip of the task branch: `git worktree remove`, no force, the branch
    stays. False if it was left where it is. The caller asks this only for a worktree it made itself."""
    try:
        head = gg.run_git("branch_exists", root, BRANCH=gg.task_branch(goal, task))
        return gg.remove_unused(root, goal, task, head.text()).removed
    except (gg.GitError, ValueError):
        return False
