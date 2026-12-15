"""One goal pull request for a combined goal (muse try 6, step 18, Q-0604).

A goal is combined only when the owner's autonomy.yaml holds
`pr_per_goal: true` and the approval covers two or more tasks: its record
says `pr: goal` (the `pr_mode` key of goal.json, written by the checked
writer at approval). Absent or false, every goal is published one pull
request per task, exactly as before this step, and its record holds no
`pr_mode` key. A goal with one task, and every goal approved before, goes on
exactly as today (`pr: task`, the default when the key is missing).

How a combined goal runs:
  * Fan out: tasks whose plan files share nothing run side by side, each in
    its own worktree on its own task branch, in the lanes the loop already
    has. Tasks that share a file run in their order, the later one stacked on
    the earlier, as today (`ordered_after`). A task that reaches `in review`
    is NOT published: it waits for its goal. No new state: it stays
    `in review`, and the publish paths skip combined goals.
  * Combine: when every task of the goal is in review, dropped, or given up
    by the system with no file in common with the rest, a goal branch
    `umwayi/g-NNNN` is cut from the tip of `origin/main`, and each task
    branch is merged into it in task order. Never a rebase, never a force
    push; the task branches stay as they are and are never pushed.
  * One pull request: the goal branch is published as ONE pull request,
    `G-NNNN: <title>`, one story per task, each naming the helper that built
    and tested THAT task. Every task keeps its own publish record and every
    one of them carries the same number (the logbook record, as in goal
    mode: writing the status-part files would need a commit on the task
    branches, which stay unpushed, or a new commit on the goal branch).

Open points (said plainly, not built): the combined-tip recheck and its fix
try (point 4), and the panel's single vote and merge (point 6). The panel
still votes task pull requests as today; a combined goal's pull request waits
for the owner until the panel path lands.
"""

from __future__ import annotations

import os
import re

from umwayi import goalpush
from umwayi.errors import UmwayiError

PR_MODE_KEY = "pr_mode"
TASK, GOAL = "task", "goal"
PR_MODES = (TASK, GOAL)
# every fixed git command the combine may run (all through `goalgit.run_git`): the test pins that nothing else runs
COMBINE_NAMES = frozenset(("goal_exists", "goal_create", "branch_tip", "merge_base", "combine_tree", "changed_names",
                           "merge_commit", "goal_move", "origin_main_tip"))

AUTONOMY_NAME = "autonomy.yaml"
AUTONOMY_MAX_BYTES = 64 * 1024
_PR_PER_GOAL = re.compile(r"(?m)^[ \t]*pr_per_goal:[ \t]*true[ \t]*(?:#.*)?$")


def branch(goal: str) -> str:
    """`umwayi/g-NNNN`, the one branch of a combined goal. Pure."""
    if not (isinstance(goal, str) and goalpush._GOAL.fullmatch(goal)):
        raise ValueError("bad goal id")
    return f"umwayi/{goal.lower()}"


def is_combined(g) -> bool:
    """True when the goal record says this goal combines into one pull request."""
    return isinstance(g, dict) and g.get(PR_MODE_KEY) == GOAL


def pr_per_goal(root) -> bool:
    """True when the owner's autonomy.yaml holds `pr_per_goal: true`. Read only:
    a missing, unreadable or out-of-shape file means False (per task stays)."""
    try:
        with open(os.path.join(str(root), AUTONOMY_NAME), "rb") as f:
            data = f.read(AUTONOMY_MAX_BYTES + 1)
    except OSError:
        return False
    if len(data) > AUTONOMY_MAX_BYTES:
        return False
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return _PR_PER_GOAL.search(text) is not None


def want_combined(kept_count: int, root) -> bool:
    """A fresh approval with this many kept tasks combines only when the owner
    turned combining on. Pure apart from the read-only switch."""
    return kept_count >= 2 and pr_per_goal(root)


def ordered_after(root, goal: str, task: str):
    """The latest earlier kept task whose plan files overlap this one's, or
    None when no earlier task shares a file with it. Reads only."""
    from umwayi import goalrun, goalstate as gs

    mine = goalrun.plan_files(root, goal, task)
    if mine is None:
        return None
    found = None
    for earlier in gs.list_tasks(root, goal):
        if earlier >= task:
            break
        try:
            t = gs.read_task(root, goal, earlier)
        except UmwayiError:
            return None
        if t["dropped"]:
            continue
        theirs = goalrun.plan_files(root, goal, earlier)
        if theirs is None:
            return None
        if mine & theirs:
            found = earlier
    return found


def side_by_side(root, goal: str, first: str, second: str) -> bool:
    """True when two tasks share no plan file and may run side by side.
    Unreadable plans mean False (closed, as the loop's other gates)."""
    from umwayi import goalrun

    a, b = goalrun.plan_files(root, goal, first), goalrun.plan_files(root, goal, second)
    if a is None or b is None:
        return False
    return not (a & b)


def ready_to_combine(root, goal: str):
    """(True, tasks) when the goal may combine: every kept task is in review,
    merged, dropped from the count, or given up by the system with no plan
    file in common with the rest, and at least one task is in review. Else
    (False, reason-word). Reads only; a task the owner stopped always holds."""
    from umwayi import goalrun, goalstate as gs

    try:
        ids = gs.list_tasks(root, goal)
        tasks = {i: gs.read_task(root, goal, i) for i in ids}
    except UmwayiError:
        return False, "unreadable"
    kept = [(i, tasks[i]) for i in ids if not tasks[i]["dropped"]]
    if len(kept) < 2:
        return False, "single"
    if any(t["state"] in ("queued", "running", "needs owner") for _i, t in kept):
        return False, "waiting"
    for i, t in kept:
        if t["state"] in ("in review", "merged"):
            continue
        if (t["state"], t["reason"]) == ("stopped", "owner"):
            return False, "owner"
        if not goalrun.system_given_up(root, goal, t):
            return False, "open"
        mine = goalrun.plan_files(root, goal, i)
        if mine is None:
            return False, "unreadable"
        for j, u in kept:
            if j == i or u["dropped"]:
                continue
            theirs = goalrun.plan_files(root, goal, j)
            if theirs is None:
                return False, "unreadable"
            if mine & theirs:
                return False, "overlap"
    if not any(t["state"] == "in review" for _i, t in kept):
        return False, "nothing"
    return True, [i for i, t in kept if t["state"] == "in review"]


def _git(name: str, root, run, **params) -> tuple:
    """One fixed git command through the one runner (`goalgit.run_git`), or the test's fake. Returns (code, text)."""
    if run is not None:
        return run(name, **params)
    from umwayi import goalgit as gg

    try:
        r = gg.run_git(name, root, **params)
    except (gg.GitError, gg.Refused, gg.PathRefused, ValueError):
        return 1, ""
    return r.code, r.text()


def combine_branches(root, goal: str, tasks, main_tip: str, run=None):
    """Cut `umwayi/g-NNNN` at `main_tip` and merge each task branch into it in
    task order. Returns ("ok", tip) or ("conflict", task, files) or
    ("error", word, ()). Nothing is checked out: merge-tree writes the result
    tree, commit-tree makes each merge commit from its two parents, and
    update-ref moves only the goal branch. Never a rebase, never a force
    update: the branch is created only when it is absent, and every later
    move checks the tip it started from, so the task branches stay as they
    are. `run` is (name, **params) -> (code, text); the real one is the fixed
    runner `goalgit.run_git`, the only place this module's git runs."""
    from umwayi import goalpacket as gp

    if not (isinstance(main_tip, str) and goalpush._TIP.fullmatch(main_tip)):
        return "error", "bad_main", ()
    try:
        name = branch(goal)
    except ValueError:
        return "error", "bad_goal", ()
    branches = []
    for task in tasks:
        try:
            branches.append(gp.branch_name(goal, task))
        except ValueError:
            return "error", "bad_task", ()
    if _git("goal_exists", root, run, GOALBRANCH=name)[0] == 0:
        return "error", "exists", ()
    if _git("goal_create", root, run, GOALBRANCH=name, TIP=main_tip)[0] != 0:
        return "error", "exists", ()
    tip = main_tip
    for task, tb in zip(tasks, branches):
        tb_tip = _git("branch_tip", root, run, BRANCH=tb)[1].strip().split()
        if not tb_tip or not goalpush._TIP.fullmatch(tb_tip[0]):
            return "error", "missing", ()
        base = _git("merge_base", root, run, SHA=tip, TIP=tb_tip[0])[1].strip().split()
        if not base or not goalpush._TIP.fullmatch(base[0]):
            return "error", "base", ()
        code, tree = _git("combine_tree", root, run, BASE=base[0], SHA=tip, TIP=tb_tip[0])
        tree = tree.strip().split()
        if code != 0 or not tree or not goalpush._TIP.fullmatch(tree[0]):
            _code, ours = _git("changed_names", root, run, BASE=base[0], TIP=tip)
            _code, theirs = _git("changed_names", root, run, BASE=base[0], TIP=tb_tip[0])
            # the files both sides changed since the base: the conflict candidates, in order
            files = sorted(set(ours.split()) & set(theirs.split()))
            return "conflict", task, tuple(files)
        code, commit = _git("merge_commit", root, run, SHA=tree[0], TIP=tip, BASE=tb_tip[0],
                            GOAL=goal, TASK=task)
        commit = commit.strip().split()
        if code != 0 or not commit or not goalpush._TIP.fullmatch(commit[0]):
            return "error", "commit", ()
        if _git("goal_move", root, run, GOALBRANCH=name, TIP=commit[0], SHA=tip)[0] != 0:
            return "error", "moved", ()
        tip = commit[0]
    return "ok", tip, ()


def combine_text(root, goal: str, tasks) -> tuple:
    """(title, body) of the one goal pull request: one story per task, each
    naming the builder and tester of THAT task's own runs (step 17), the union
    of the checks, and the spend per task and in total. Pure apart from reads."""
    from umwayi import goalpr, goalstate as gs

    g = gs.read_goal(root, goal)
    title = str(g.get("text") or goal)[:120]
    parts, total, checks = [], 0, []
    for task in tasks:
        t = gs.read_task(root, goal, task)
        _t, body = goalpr.pr_text(goal, task, t, g, (), 0, story=goalpr.builder_story(root, goal, task))
        parts.append(f"# {goal} {task}\n\n{body}")
        total += int(t.get("spent_uu") or 0)
        for c in (t.get("packet") or {}).get("checks", ()):
            if c not in checks:
                checks.append(c)
    head = [f"umwayi-os built this goal itself, as {len(tasks)} tasks combined into one pull request.",
            "", f"Tasks: {', '.join(tasks)}. Spend in total: {total} UU.",
            "", "Checks (the union of the tasks' checks):",
            *["", *[f"- Check {i}: {c}" for i, c in enumerate(checks, 1)]],
            "", "Owner stop: yes. umwayi-os opened this pull request itself. The owner merges it, or the panel under "
            "the owner's rule for merges; the goal loop never does."]
    return f"{goal}: {title}"[:200], "\n".join(head) + "\n\n" + "\n\n".join(parts)


def describe_conflict(goal: str, tasks, task: str, files) -> str:
    """The one line that asks the owner when the combine stops on a real
    conflict: it names the two tasks and the file. Pure."""
    try:
        prev = tasks[tasks.index(task) - 1] if task in tasks else None
    except (ValueError, IndexError, AttributeError):
        prev = None
    other = prev if prev is not None else "(the goal branch)"
    name = next(iter(files), "(no file listed)")
    return (f"Goal {goal} cannot combine: merging {task} into the goal branch conflicts in {name} "
            f"with {other}; sort it by hand, the loop tries nothing more on its own.")


def publish(root, goal: str, repo: str, *, when: str, main_tip=None, run=None, gh_run=None):
    """Publish the combined goal as its ONE pull request. (word, number or
    None, the tasks on it). Nothing was pushed: `kill`, `name`, the reason of
    `ready_to_combine` (`single`, `waiting`, `open`, `overlap`, `owner`,
    `unreadable`, `nothing`), `origin`, `no`, `ask`, `unlogged`, `exists`,
    `bad_main`, `missing`, `base`, `commit`, `moved`. The merge ran: `conflict`, whose second and third
    are the task that failed and its conflicting files (the goal branch holds
    the earlier tasks; sort it by hand). The push ran: `failed`, `unrecorded`.
    After a push: `pushed` (with the number when a pull request is open),
    `gh`, `open_failed`. Never a rebase, never a force push; the task
    branches are merged, never pushed."""
    from umwayi import goalbranch, goalgit as gg, goalpr, goalpublish, kill

    switch = kill.state(root)
    if kill.stopped(switch):
        return "kill", None, ()
    try:
        name = branch(goal)
    except ValueError:
        return "name", None, ()
    if not (isinstance(repo, str) and goalpush._REPO.fullmatch(repo)):
        return "name", None, ()
    ok, info = ready_to_combine(root, goal)
    if not ok:
        return info, None, ()
    tasks = info
    try:
        directory = gg.real_root(root)
    except (UmwayiError, OSError, ValueError):
        return "origin", None, tasks
    if main_tip is None:
        code, out = _git("origin_main_tip", root, run)
        main_tip = out.strip().split()[0] if code == 0 and out.strip().split() else ""
    word = combine_branches(root, goal, tasks, main_tip, run=run)
    if word[0] != "ok":
        if word[0] == "conflict":
            return "conflict", word[1], word[2]
        return word[1], None, tasks
    tip = word[1]
    try:
        if not goalpush._origin_is(directory, repo):
            return "origin", None, tasks
    except (UmwayiError, OSError, ValueError):
        return "origin", None, tasks
    act = {"type": goalpublish.TYPE, "goal": goal, "task": tasks[-1], "repo": repo, "branch": name}
    answer = goalpublish.decide(root, act, when, kill_state=switch)
    if answer != "yes":
        return (answer if answer in ("no", "unlogged") else "ask"), None, tasks
    gh = goalpush._gh_path()
    try:
        argv = goalbranch.push_argv(directory, tip, name, gh=gh)
    except ValueError:
        return "error", None, tasks
    if goalpush._push_logged(root, when, goal, tasks[-1], argv) != goalpush.PUSHED:
        return "failed", None, tasks
    if gh_run is None:
        import shutil as _shutil

        which = _shutil.which("gh")
        if not which or not os.path.isabs(which) or not goalpr._origin_on_github(root, repo):
            return "gh", None, tasks
        gh_run = goalpr._gh
        gh = which
    numbers = goalbranch._open_numbers(gh, repo, name)
    if numbers is None or len(numbers) > 1:
        return "open_failed", None, tasks
    number = numbers[0] if numbers else None
    if number is None:
        try:
            title, body = combine_text(root, goal, tasks)
        except (UmwayiError, KeyError, TypeError, ValueError):
            return "open_failed", None, tasks
        if not goalpr._log(root, when, goal, tasks[-1], "draft pull request attempt starts",
                           "Pull requests to open: 1.", "None was opened yet."):
            return "unlogged", None, tasks
        import tempfile

        with tempfile.TemporaryDirectory(prefix="umwayi-pr-") as d:
            path = os.path.join(d, "body.md")
            with open(path, "w", encoding="utf-8") as f:
                f.write(body)
            code, out = gh_run(goalpr.create_argv(gh, repo, name, title, path))
        number = goalpr._number(out, repo) if code == 0 else None
        if number is None:
            goalpr._log(root, when, goal, tasks[-1], "draft pull request attempt ended",
                        "Pull requests asked for: 1. Opened as a draft: 0.",
                        "Nothing was merged and nothing was marked ready.")
            return "open_failed", None, tasks
    if not record_number(root, goal, tasks, number, when=when):
        return "unrecorded", number, tasks
    return "pushed", number, tasks


def record_number(root, goal: str, tasks, number: int, *, when: str) -> bool:
    """Every combined task carries the same `pr:` number: the publish record
    with that number for each task that has none yet. False when a write fails."""
    from umwayi import goalpr

    for task in tasks:
        if goalpr.own_number(root, goal, task) == number:
            continue
        if not goalpr._log(root, when, goal, task, "draft pull request attempt ended",
                           f"Pull requests asked for: 1. Opened as a draft: 1, number {number}.",
                           "This task is one commit of its goal's combined pull request. Nothing was merged."):
            return False
    return True
