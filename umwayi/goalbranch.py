"""Goal pull request mode (G-0256, task T-00 of the plan): one branch and one draft pull request for a whole goal, each
task one more commit on it.

Off by default. The owner turns it on for a root with `"goal_pr": "goal"` in `umwayi.json`. The task branches, their
worktrees, the scope check, the tester and the guide's check stay as they are: tasks of a goal are stacked (G-0037), so
the branch of the latest task in review already holds the commits of every earlier one. Publishing a goal is then one
push of that tip to `umwayi/g-NNNN` and, the first time, one draft pull request.

`publish` does, in this order and stopping at the first that fails: the kill switch; the names; the goal's tasks in
review, read from the tamper checked logbook view; the straight line (each earlier reviewed tip is an ancestor of the
latest one, and the latest task branch is at its reviewed tip, or the goal is not published and the word says why);
`origin` is the repo; the `goal_publish` rule, asked about the goal branch; the push, with no force, so a rewritten
history is refused by git itself; the one draft pull request, opened only when the goal branch has none open; a
publish record for each task that is now on the pull request, with its number; and, only when every task of the goal
is in review or merged, the pull request is marked ready, once. It never merges.

When the owner merges the pull request, every task's tip is an ancestor of `main`, so each is observed as merged by the
rule that was already there.

Not in this mode yet (docs/goals.md says so): the conflict step, the repair try and the CI fix try work on a task's own
pull request. For a goal's pull request the loop says that it waits.
"""
from __future__ import annotations

import os
import re
import shutil
import tempfile

from umwayi import anyproject, config, goalgit as gg, goalpacket as gp, goalpr, goalpublish, goalpush, goalstate as gs, kill, logbook
from umwayi.errors import UmwayiError

TASK, GOAL = "task", "goal"
_BRANCH = re.compile(r"umwayi/g-[a-z]?[0-9]{4,6}")
PUSHED, READY_WHAT = "pushed", "goal pull request marked ready"


def mode(root) -> str:
    """`goal` when umwayi.json says so, else `task`. A config that cannot be read is `task`: the old way."""
    try:
        return GOAL if config.load_config(root).goal_pr == GOAL else TASK
    except UmwayiError:
        return TASK


def branch(goal: str) -> str:
    if not (isinstance(goal, str) and goalpush._GOAL.fullmatch(goal)):
        raise ValueError("bad goal id")
    return f"umwayi/{goal.lower()}"


def push_argv(directory: str, tip: str, name: str, gh=None) -> list:
    """The push of one tip to the goal branch. Pure. No force word: git refuses a push that is not a fast-forward."""
    if not (isinstance(directory, str) and directory.startswith("/")) or not (isinstance(tip, str) and goalpush._TIP.fullmatch(tip)):
        raise ValueError("bad directory or tip")
    if not (isinstance(name, str) and _BRANCH.fullmatch(name)):
        raise ValueError("bad branch")
    return [goalpush._PREFIX[0], *goalpush.credential_args(gh), *goalpush._PREFIX[1:], directory, *goalpush._PUSH,
            f"{tip}:refs/heads/{name}"]


def reviewed(root, goal: str):
    """([(task, reviewed tip)] of the tasks in review in order, every kept task's state) from the logbook view, or None
    when the goal is stopped or cannot be read."""
    view = gs.view(root).get(goal)
    if view is None or view.stopped:
        return None
    line, states = [], {}
    for task, tv in sorted(view.tasks.items()):
        states[task] = tv.state
        if tv.state == "in review":
            if tv.branch != gp.branch_name(goal, task) or not (isinstance(tv.tip, str) and goalpush._TIP.fullmatch(tv.tip)):
                return None
            line.append((task, tv.tip))
    return line, states


def _is_ancestor(directory: str, old: str, new: str) -> bool:
    return goalpush._git([*goalpush._PREFIX, directory, "merge-base", "--is-ancestor", old, new])[0] == 0


def _open_numbers(gh: str, repo: str, name: str):
    code, out = goalpr._gh([gh, "pr", "list", "--repo", repo, "--state", "open", "--head", name, "--json",
                            "number,headRefName,isCrossRepository", "--limit", "5"])
    if code != 0:
        return None
    try:
        import json
        data = json.loads(out.decode("utf-8"))
        return sorted(d["number"] for d in data if d.get("headRefName") == name and d.get("isCrossRepository") is False
                      and isinstance(d.get("number"), int))
    except (ValueError, KeyError, TypeError, UnicodeDecodeError):
        return None


def pr_text(root, goal: str, tasks) -> tuple:
    """(title, body) of the goal's pull request: every task with its own text, the story first, in task order. Built from
    the same fixed words, ids, counts and packet sentences as a task's pull request (`goalpr.pr_text`), and, like it,
    with the builder's own story of each task when the builder wrote a usable one (`goalpr.builder_story`). No video
    script here: one clip is the story of one task's pull request."""
    g = gs.read_goal(root, goal)
    parts, first = [], None
    for task in tasks:
        title, body = goalpr.pr_text(goal, task, gs.read_task(root, goal, task), g, (), 0,
                                     story=goalpr.builder_story(root, goal, task),
                                     status_umwayi=goalpr.status_by_umwayi(root, goal, task),
                                     story_fallback=goalpr.story_fallback_used(root, goal, task),  # G-0697a (Q-1394 half two)
                                     source_note=goalpr.source_note_used(root, goal, task))
        first = first or title
        parts.append(f"# {goal} {task}\n\n{body}")
    title = f"Goal {goal}: {len(tasks)} task(s), each one commit" if len(tasks) != 1 else (first or f"Goal {goal}")
    return title[:200], "\n\n".join(parts)


def _recorded(root, goal: str, task: str) -> bool:
    return goalpr.own_number(root, goal, task) is not None


def ready_done(root, goal: str, number: int) -> bool:
    want = f"Goal {goal} task "
    for e in logbook.read_checked(root):
        if e.source == goalpr.SOURCE and e.added.startswith(want) and e.added.endswith(f": {READY_WHAT}") \
                and f"number {number}." in e.checked:
            return True
    return False


def publish(root, goal: str, repo: str, *, when: str) -> tuple:
    """Publish the goal's reviewed work to its one pull request. (word, number or None, the tasks on it).

    Nothing was pushed: `kill`, `name`, `state`, `nothing` (no task in review), `not_straight` (an earlier reviewed tip is
    not inside the latest one), `moved` (the latest task branch is not at its reviewed tip), `origin`, `no`, `ask`,
    `unlogged`. The push ran: `failed`, `unrecorded`. After a push: `pushed` (with the number when a pull request is
    open), `gh` (no gh: pushed, no pull request), `open_failed`."""
    switch = kill.state(root)
    if kill.stopped(switch):
        return "kill", None, ()
    try:
        name = branch(goal)
    except ValueError:
        return "name", None, ()
    if not (isinstance(repo, str) and goalpush._REPO.fullmatch(repo)):
        return "name", None, ()
    try:
        got = reviewed(root, goal)
    except UmwayiError:
        return "state", None, ()
    if got is None:
        return "state", None, ()
    line, states = got
    if not line:
        return "nothing", None, ()
    tasks = tuple(task for task, _tip in line)
    latest, tip = line[-1]
    directory = gg.real_root(root)
    try:
        head = gg.run_git("branch_exists", root, BRANCH=gp.branch_name(goal, latest))
        if not head.ok or head.text() != tip:
            return "moved", None, tasks
        if not all(_is_ancestor(directory, old, tip) for _task, old in line[:-1]):
            return "not_straight", None, tasks
        if not goalpush._origin_is(directory, repo):
            return "origin", None, tasks
    except (gg.GitError, UmwayiError):
        return "origin", None, tasks
    act = {"type": goalpublish.TYPE, "goal": goal, "task": latest, "repo": repo, "branch": name}
    answer = goalpublish.decide(root, act, when, kill_state=switch)
    if answer != "yes":
        return (answer if answer in ("no", "unlogged") else "ask"), None, tasks
    gh = goalpush._gh_path()
    word = goalpush._push_logged(root, when, goal, latest, push_argv(directory, tip, name, gh=gh))
    if word != goalpush.PUSHED:
        return word, None, tasks
    which = shutil.which("gh")
    if not which or not os.path.isabs(which) or not goalpr._origin_on_github(root, repo):
        return "gh" if goalpr._origin_on_github(root, repo) else PUSHED, None, tasks
    numbers = _open_numbers(which, repo, name)
    if numbers is None or len(numbers) > 1:
        return "open_failed", None, tasks
    number = numbers[0] if numbers else None
    if number is None:
        try:
            title, body = pr_text(root, goal, tasks)
            body = goalpr.stop_first(body, goalpr.changed_paths(directory, tip, anyproject.default_branch(root)))  # G-0715f
        except (UmwayiError, KeyError, TypeError, ValueError):
            return "open_failed", None, tasks
        if not goalpr._log(root, when, goal, latest, "draft pull request attempt starts", "Pull requests to open: 1.",
                           "None was opened yet."):
            return "unlogged", None, tasks
        with tempfile.TemporaryDirectory(prefix="umwayi-pr-") as d:
            path = os.path.join(d, "body.md")
            with open(path, "w", encoding="utf-8") as f:
                f.write(body)
            code, out = goalpr._gh(goalpr.create_argv(which, repo, name, title, path))
        number = goalpr._number(out, repo) if code == 0 else None
        if number is None:
            goalpr._log(root, when, goal, latest, "draft pull request attempt ended",
                        "Pull requests asked for: 1. Opened as a draft: 0.", "Nothing was merged and nothing was marked ready.")
            return "open_failed", None, tasks
    for task in tasks:  # every task that is on the pull request now has its record, with the one number
        if not _recorded(root, goal, task):
            if not goalpr._log(root, when, goal, task, "draft pull request attempt ended",
                               f"Pull requests asked for: 1. Opened as a draft: 1, number {number}.",
                               "This task is one commit of its goal's pull request. Nothing was merged."):
                return "unrecorded", number, tasks
    done = all(s in ("in review", "merged") for s in states.values() if s != "dropped")
    if done and not ready_done(root, goal, number) and not kill.stopped(kill.state(root)):
        code, _out = goalpr._gh(goalpr.ready_argv(which, repo, number))
        if code == 0:
            goalpr._log(root, when, goal, latest, READY_WHAT, f"Pull requests marked ready: 1, number {number}.",
                        "Nothing was merged. Only the owner merges it.")
    return PUSHED, number, tasks
