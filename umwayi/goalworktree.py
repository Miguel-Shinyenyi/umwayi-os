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

`goal stop` calls `stop_cleanup(root, goal)`: the worktrees of a stopped goal that are clean at their branch tip are removed
the same way, and the paths of those that stay are returned so the command can name them.

The start of every goal run (`goalrun`) calls `sweep_stopped(root)`, which does the same for every stopped goal.
"""
from __future__ import annotations

import os

from umwayi import anyproject
from umwayi import goalgit as gg, goalstate as gs, kill
from umwayi.errors import UmwayiError


def ensure(root, goal: str, task: str):
    """None if the task's worktree folder is there or was made again; `kill` if the switch is on and it is missing;
    `worktree` if it could not be made again. It never changes a folder that is there."""
    try:
        branch = gg.task_branch(goal, task, anyproject.branch_prefix(root))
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
        head = gg.run_git("branch_exists", root, BRANCH=gg.task_branch(goal, task, anyproject.branch_prefix(root)))
        return gg.remove_unused(root, goal, task, head.text()).removed
    except (gg.GitError, ValueError):
        return False


def stop_cleanup(root, goal: str):
    """Remove the worktrees of a stopped goal that hold nothing their branch does not. Returns (removed, kept): the tasks
    whose worktree was removed, and the paths of the worktrees of this goal that are still there, the plan's included (the
    caller removes a clean plan worktree first). A goal that is not stopped is left alone: ([], []).

    A worktree is kept when it has a change, its head is not the tip of the task branch, its task is running or a
    supervisor holds it, git refused, or the kill switch is on (then no git write runs). No force; no branch is deleted."""
    if not gs.read_goal(root, goal)["stopped"]:
        return [], []
    base = gg.real_root(root)
    removed, kept = [], []
    for task in gs.list_tasks(root, goal):
        path = gg.worktree_path(base, goal, task)
        if not os.path.lexists(path):
            continue
        if _remove_stopped(root, goal, task):
            removed.append(task)
        else:
            kept.append(path)
    plan = gg.worktree_path(base, goal)
    if os.path.lexists(plan):
        kept.append(plan)
    return removed, kept


def sweep_stopped(root):
    """`stop_cleanup` for every stopped goal, with its clean plan worktree removed first: a goal can stop without
    `goal stop` (its budget, the kill switch, a denied plan). Returns (removed, kept): (goal, task or None for the plan)
    pairs removed, and the paths of the worktrees of stopped goals that are still there. A goal that cannot be read is
    skipped, so it never holds up the others."""
    removed, kept = [], []
    for goal in gs.list_goals(root):
        try:
            if not gs.read_goal(root, goal)["stopped"]:
                continue
            if not kill.stopped(kill.state(root)) and gg.remove_plan(root, goal).removed:
                removed.append((goal, None))
            gone, stayed = stop_cleanup(root, goal)
        except (UmwayiError, ValueError, OSError, KeyError):
            continue
        removed += [(goal, task) for task in gone]
        kept += stayed
    return removed, kept


def _remove_stopped(root, goal: str, task: str) -> bool:
    """True if the worktree of this task of a stopped goal was removed. Any doubt keeps it."""
    try:
        if kill.stopped(kill.state(root)) or not gs.task_free(root, goal, task) \
                or gs.read_task(root, goal, task)["state"] == "running":
            return False
        tip = gg.run_git("branch_exists", root, BRANCH=gg.task_branch(goal, task, anyproject.branch_prefix(root)))
        return tip.ok and gg.reclaim(root, goal, task, tip.text()).removed
    except (UmwayiError, ValueError, OSError):
        return False
