"""Builds one pull request for a whole goal by merging its task branches in task order into a goal branch, when the owner's rules ask for it.

One goal pull request for a combined goal (muse try 6, step 18, Q-0604).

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

Point 4 (the recheck on the combined tip): after `combine_branches` made the
goal branch and before the pull request is opened, the goal's tester runs
every acceptance check of every combined task once more on the combined tip,
in a worktree of the goal branch, through the same tester start a task uses
(`goalrun._Run.tester_run`: the same prompt builder, the same cap step and
the same `check_result` events, marked with `"combined": True`). The spend of
each run is booked to the task that owns it, within that task's budget rules
as they are. A check that passed alone and fails combined starts a fix try of
the owning task's builder on the goal branch (`_CombinedFix`, the fix
machinery that exists: `goalrun._FixRun` with the branch overridden, never a
rewrite), with a fix prompt that says the check passed on the task's own
branch and fails on the combined tip. It counts toward that task's fix cap
of 3; after the fix the checks of all tasks run again; at the cap the goal
asks the owner with one line naming the task and the check. The guide reads
the combined result once for the goal, through the same check prompt a task's
guide check uses, recorded per task and marked as the combined run.

Point 6 (one vote, one merge): the panel finds a goal pull request by its
goal branch `umwayi/g-NNNN` (with no single task) and votes once on it, with
the plan files of all the goal's combined tasks as the scope. Two accepts go
through the same merge step, gate, veto window and rules as a task pull
request. A reject sends a fix try to the task whose plan holds the file the
reject names (else the last task's builder), on the goal branch; after the
fix the point-4 checks run again and the new head is voted on. A merge
records every combined task merged in one pass, with the one number; a task
left out of the combine keeps its own state.
"""

from __future__ import annotations

import os
import re

from umwayi import goalpush
from umwayi import goalrun as gr
from umwayi.errors import UmwayiError

PR_MODE_KEY = "pr_mode"
TASK, GOAL = "task", "goal"
PR_MODES = (TASK, GOAL)
# every fixed git command the combine may run (all through `goalgit.run_git`): the test pins that nothing else runs.
# `goal_worktree` makes the worktree of the goal branch that the recheck and the fix run in; its removal reuses the
# existing `worktree_remove` entry.
COMBINE_NAMES = frozenset(("goal_worktree", "goal_tip", "goal_main_commit", "worktree_remove", "goal_exists",
                           "goal_create", "branch_tip", "merge_base", "combine_tree", "changed_names",
                           "merge_commit", "goal_move", "origin_main_tip", "restack_move"))
# the event mark of the combined-tip run: the verdicts read as the tester's (and the guide's) verdicts do, with
# `"combined": True` beside them
COMBINED = "combined"

AUTONOMY_NAME = "autonomy.yaml"
AUTONOMY_MAX_BYTES = 64 * 1024
_PR_PER_GOAL = re.compile(r"(?m)^[ \t]*pr_per_goal:[ \t]*true[ \t]*(?:#.*)?$")
_PR_PER_GOAL_OFF = re.compile(r"(?m)^[ \t]*pr_per_goal:[ \t]*false[ \t]*(?:#.*)?$")
DEFAULT_ON_FILE = "main-goal.md"  # G-0682d: a project with a main goal combines each goal into one pull request unless it says false


def branch(goal: str) -> str:
    """`umwayi/g-NNNN`, the one branch of a combined goal. Pure."""
    if not (isinstance(goal, str) and goalpush._GOAL.fullmatch(goal)):
        raise ValueError("bad goal id")
    return f"umwayi/{goal.lower()}"


def is_combined(g) -> bool:
    """True when the goal record says this goal combines into one pull request."""
    return isinstance(g, dict) and g.get(PR_MODE_KEY) == GOAL


def pr_per_goal(root) -> bool:
    """Whether new goals of this project combine into one pull request.

    An explicit `pr_per_goal: true` or `pr_per_goal: false` in the owner's autonomy.yaml always wins. With no setting
    (a missing or unreadable file, or a file without the key) a project that holds a `main-goal.md` combines by
    default (G-0682d: goals form pull requests), and any other root stays per task. Read only."""
    try:
        with open(os.path.join(str(root), AUTONOMY_NAME), "rb") as f:
            data = f.read(AUTONOMY_MAX_BYTES + 1)
    except OSError:
        data = b""
    text = ""
    if len(data) <= AUTONOMY_MAX_BYTES:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            text = ""
    if _PR_PER_GOAL.search(text) is not None:
        return True
    if _PR_PER_GOAL_OFF.search(text) is not None:
        return False
    return os.path.isfile(os.path.join(str(root), DEFAULT_ON_FILE))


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


def combine_branches(root, goal: str, tasks, main_tip: str, run=None, after_merge=None, resume=False):
    """Cut `umwayi/g-NNNN` at `main_tip` and merge each task branch into it in
    task order. Returns ("ok", tip) or ("conflict", task, files) or
    ("error", word, ()). Nothing is checked out: merge-tree writes the result
    tree, commit-tree makes each merge commit from its two parents, and
    update-ref moves only the goal branch. Never a rebase, never a force
    update: the branch is created only when it is absent, and every later
    move checks the tip it started from, so the task branches stay as they
    are. `run` is (name, **params) -> (code, text); the real one is the fixed
    runner `goalgit.run_git`, the only place this module's git runs.

    G-0569 (the gate, `umwayi/goalgate.py`): `after_merge(task, tip, tree)` runs after each task merge and
    returns None to go on or a cause word to stop; the goal branch then moves back to the tip before that task
    and ("gate", task, cause, kept_tip) comes back. `resume` goes on from a goal branch that already exists
    (the tasks before a stop), skipping every task whose branch tip it already holds."""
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
    tip = main_tip
    if _git("goal_exists", root, run, GOALBRANCH=name)[0] == 0:
        if not resume:
            return "error", "exists", ()
        have = _git("goal_tip", root, run, GOALBRANCH=name)[1].strip().split()
        if not have or not goalpush._TIP.fullmatch(have[0]):
            return "error", "exists", ()
        tip = have[0]
    elif _git("goal_create", root, run, GOALBRANCH=name, TIP=main_tip)[0] != 0:
        return "error", "exists", ()
    for task, tb in zip(tasks, branches):
        tb_tip = _git("branch_tip", root, run, BRANCH=tb)[1].strip().split()
        if not tb_tip or not goalpush._TIP.fullmatch(tb_tip[0]):
            return "error", "missing", ()
        base = _git("merge_base", root, run, SHA=tip, TIP=tb_tip[0])[1].strip().split()
        if not base or not goalpush._TIP.fullmatch(base[0]):
            return "error", "base", ()
        if resume and base[0] == tb_tip[0]:
            continue  # the goal branch already holds this task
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
        before, tip = tip, commit[0]
        if after_merge is not None:
            cause = after_merge(task, tip, tree[0])
            if cause:
                if _git("goal_move", root, run, GOALBRANCH=name, TIP=before, SHA=tip)[0] != 0:
                    return "error", "moved", ()
                return "gate", task, cause, before
    return "ok", tip, ()


def combine_text(root, goal: str, tasks) -> tuple:
    """(title, body) of the one goal pull request: one story per task, each
    naming the builder and tester of THAT task's own runs (step 17), the union
    of the checks, and the spend per task and in total. Pure apart from reads.
    The project's own files name the pull request (umwayi/anyproject.py);
    this repository's own files keep today's text byte for byte."""
    from umwayi import anyproject, goalpr, goalstate as gs

    g = gs.read_goal(root, goal)
    title = str(g.get("text") or goal)[:120]
    try:
        mark = anyproject.brand(root)
    except Exception:  # noqa: BLE001  any doubt keeps today's text for this repository
        mark = {"name": "umwayi-os", "header": None}
    say = anyproject.say
    parts, total, checks = [], 0, []
    for task in tasks:
        t = gs.read_task(root, goal, task)
        _t, body = goalpr.pr_text(goal, task, t, g, (), 0, story=goalpr.builder_story(root, goal, task),
                                  project=mark["name"], header=mark["header"],
                                  status_umwayi=goalpr.status_by_umwayi(root, goal, task),
                                  story_fallback=goalpr.story_fallback_used(root, goal, task),  # G-0697a (Q-1394 half two)
                                  source_note=goalpr.source_note_used(root, goal, task))
        parts.append(f"# {goal} {task}\n\n{body}")
        total += int(t.get("spent_uu") or 0)
        for c in (t.get("packet") or {}).get("checks", ()):
            c = goalpr._last_line(c)  # G-0483: one check is its last line here too, as in a task's own pull request
            if c not in checks:
                checks.append(c)
    head = [say(mark["name"], f"umwayi-os built this goal itself, as {len(tasks)} tasks combined into one pull request."),
            "", f"Tasks: {', '.join(tasks)}. Spend in total: {total} UU.",
            "", "Checks (the union of the tasks' checks):",
            *["", *[f"- Check {i}: {c}" for i, c in enumerate(checks, 1)]],
            "", say(mark["name"], "Owner stop: yes. umwayi-os opened this pull request itself. Note for the guide: only the story check in CI reads the Owner stop line; no merge step reads it, and the merge follows the panel rules in docs/panel.md.")]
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


def publish(root, goal: str, repo: str, *, when: str, main_tip=None, run=None, gh_run=None, env=None,
            run_tester=None, run_guide=None, start_fix=None, push=None, say=None, gate=True):
    """Publish the combined goal as its ONE pull request. (word, number or
    None, the tasks on it). Nothing was pushed: `kill`, `name`, the reason of
    `ready_to_combine` (`single`, `waiting`, `open`, `overlap`, `owner`,
    `unreadable`, `nothing`), `origin`, `no`, `ask`, `unlogged`, `exists`,
    `bad_main`, `missing`, `base`, `commit`, `moved`. The merge ran: `conflict`, whose second and third
    are the task that failed and its conflicting files (the goal branch holds
    the earlier tasks; sort it by hand). After the combine and before the push
    the point-4 recheck runs every acceptance check once more on the combined
    tip: a failing check starts a fix try on the goal branch, and at the fix
    cap the goal asks the owner (`ask`, with the one line said already). The
    push ran: `failed`, `unrecorded`. After a push: `pushed` (with the number
    when a pull request is open), `gh`, `open_failed`. Never a rebase, never a
    force push; the task branches are merged, never pushed.

    `run_tester`, `run_guide` and `start_fix` replace the tester, the guide and
    the fix machinery (the tests' fake helpers); `push` replaces the push;
    `say` says the owner line. `gate` False combines without the G-0569 gate (the point-4 tests)."""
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
    from umwayi import goalgate  # G-0569: the serialized gate; plain combine when the goal is not combined

    from umwayi import goalrun  # G-0568: the one writer of the goal branch; the recheck below takes it again in a fix try, so it is not held across it

    try:
        with goalrun.goal_branch_lock(root, goal):
            pending = goalgate.restack(root, goal, tasks, run=run, when=when, say=say) if gate else ("ok", [])  # G-0569: tasks whose base moved
            if pending[0] == "conflict":
                return "gate", None, (pending[1],)
            word = goalgate.combine(root, goal, tasks, main_tip, run=run, when=when, env=env, say=say, run_tester=run_tester,
                                    gate=gate)
    except goalrun.gs.GoalLockBusy:  # a fix try on the goal branch is writing it: the next pass tries again
        return "busy", None, tasks
    if word[0] != "ok":
        if word[0] == "gate":
            return "gate", word[1], (word[2],)
        if word[0] == "conflict":
            return "conflict", word[1], word[2]
        return word[1], None, tasks
    tip = word[1]
    loop = recheck_loop(root, goal, tasks, tip, when=when, env=env, run=run, run_tester=run_tester,
                        run_guide=run_guide, start_fix=start_fix, push=push, say=say)
    if loop[0] == "cap":
        return "ask", None, tasks
    if loop[0] == "error":
        return loop[1], None, tasks
    tip = loop[1]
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


# -------------------------------------------------------------------------------- point 4: the combined-tip recheck

# The tester and guide runs below keep no budget rule of their own: they run
# through `_CombinedTester`, a `goalrun._Run`, so its step budget
# (`open_pass_cap`, which reads the one switch `budget.limited`) caps them.
# In open mode a combined-tip run is never refused for a counted budget and
# starts with the per-run cap; with the mode absent the task budget rules hold.


def task_checks(root, goal: str, task: str) -> tuple:
    """The acceptance checks of one combined task, in order. Reads only."""
    from umwayi import goalstate as gs

    t = gs.read_task(root, goal, task)
    checks = (t.get("packet") or {}).get("checks") or ()
    return tuple(c for c in checks if isinstance(c, str) and c)


def combined_worktree_path(root, goal: str) -> str:
    """The path of the worktree the combined-tip runs use: the goal's plan
    path, on the goal branch. Pure."""
    from umwayi import goalgit as gg

    return gg.worktree_path(gg.real_root(root), goal, None)


def ensure_combined_worktree(root, goal: str, run=None):
    """Make the worktree of the goal branch at the plan path for the recheck
    and the fix. (True, path), or (False, "") when git refuses. Reuses the one
    runner (`goalgit.run_git`), like the combine itself."""
    name = branch(goal)
    path = combined_worktree_path(root, goal)
    code, _text = _git("goal_worktree", root, run, PATH=path, GOALBRANCH=name)
    if code != 0:
        return False, ""
    return True, path


def release_combined_worktree(root, goal: str, run=None) -> bool:
    """Remove the worktree the recheck used. True unless git refuses."""
    path = combined_worktree_path(root, goal)
    code, _text = _git("worktree_remove", root, run, PATH=path)
    return code == 0


def _book_spend(root, goal: str, task: str, uu: int) -> bool:
    """Book the spend of a combined-tip run to the task that owns it. False
    when the record cannot be written."""
    from umwayi import goalstate as gs

    try:
        uu = int(uu)
    except (TypeError, ValueError):
        return False
    if uu <= 0:
        return True
    try:
        with gs.lock(root):
            t = gs.read_task(root, goal, task)
            gs.write_task(root, goal, task, dict(t, spent_uu=int(t.get("spent_uu") or 0) + uu))
    except Exception:  # noqa: BLE001  closed: an unwritable record stops the recheck
        return False
    return True


class _CombinedTester(gr._Run):
    """One tester (or guide) run on the combined tip: the same start, cap and
    record as a task's own run (`tester_run` / `check_ask` are not rewritten).
    The branch is the goal branch, never the task branch; the verdicts are
    recorded per task as the tester's verdicts are today, marked as the
    combined run (`"combined": True`). A task in review or failed may be
    rechecked: a failed fix try leaves a failed task behind, and the loop
    still runs the checks again."""
    ENDS_AT_TASK_CAP = False  # G-0597: the goal's combined tip runs after every task spent its budget and must still run

    def __init__(self, env, goal, task, tip, worktree):
        super().__init__(env, goal, task)
        self.branch = branch(goal)
        self.tip = tip
        self.base = tip
        self.worktree = worktree

    def record_event(self, kind, data):
        if kind in ("check_result", "guide_check") and isinstance(data, dict):
            data = dict(data, **{COMBINED: True})
        return super().record_event(kind, data)

    def step_state(self, role):
        from umwayi import goalstate as gs

        t = gs.read_task(self.root, self.goal, self.task)
        self.t = t
        if t["state"] not in ("in review", "failed") or self.g["stopped"] or not self.g["approved"]:
            raise gr._Done(gr.Outcome(2, t["state"], t.get("reason", ""), "state"))


def _default_tester(env, root, goal, task, tip, worktree):
    """Run the task's tester on the combined tip: (verdicts, spent UU, done).
    `verdicts` are (n, verdict, evidence) in the task's check order; `done`
    is None when the run ended, else the `_Done` outcome word. Reuses the
    task's tester start, cap and record through `_CombinedTester`."""
    run = _CombinedTester(env, goal, task, tip, worktree)
    try:
        run.tester_run()
    except gr._Done as done:
        outcome = done.outcome
    else:
        outcome = None
    verdicts = list(run.verdicts) if run.verdicts else []
    uu = int(run.spent.get("tester", 0) or 0)
    if not _book_spend(root, goal, task, uu):
        return verdicts, uu, "unlogged"
    if outcome is not None:
        return verdicts, uu, outcome.word or "tester_failed"
    return verdicts, uu, None


def _default_guide(env, root, goal, tasks, per, union_verdicts, tip, worktree, nfiles):
    """The guide reads the combined result once for the goal: (verdict, spent
    UU, done). The prompt is the same check prompt a task's guide check uses,
    over the union of the tasks' checks; the verdict is recorded on every
    combined task, marked as the combined run. `done` is None when the check
    answered, else the outcome word. The spend is booked to the last task."""
    from umwayi import goalstate as gs
    from umwayi import goallog

    last = tasks[-1]
    run = _CombinedTester(env, goal, last, tip, worktree)
    packet = dict(run.packet.to_dict())
    packet["checks"] = [c for task in tasks for c in per[task][0]]
    run.packet = gr.gp.packet_from_dict(packet)
    try:
        value = run.check_ask(list(union_verdicts))
    except gr._Done as done:
        return None, 0, done.outcome.word or "guide_failed"
    verdict, _reason, why, numbers = value
    per_task = _split_numbers(tasks, per, numbers)
    for task in tasks:
        data = {"verdict": verdict, "why": why, "checks": per_task[task], COMBINED: True}
        try:
            with gs.lock(root):
                goallog.Writer(gs.events_path(root, goal, task), env.clock).open().append("guide_check", data)
        except Exception:  # noqa: BLE001  closed: an unwritable record stops the recheck
            return None, 0, "unlogged"
    uu = int(run.spent.get("check", 0) or 0)
    if not _book_spend(root, goal, last, uu):
        return None, uu, "unlogged"
    return verdict, uu, None


def _split_numbers(tasks, union_checks, numbers):
    """Map union check numbers back to each task's own numbers. Pure."""
    nums = [n for n in numbers if isinstance(n, int) and not isinstance(n, bool)]
    out, at = {}, 0
    for task in tasks:
        count = union_checks[task][1] if isinstance(union_checks, dict) else 0
        part = [n - at for n in nums if at < n <= at + count]
        out[task] = part
        at += count
    return out


def _union_checks(root, goal, tasks):
    """{task: (checks, count)} plus the flat union list, in task order. Reads only."""
    per, flat = {}, []
    for task in tasks:
        checks = task_checks(root, goal, task)
        per[task] = (checks, len(checks))
        flat.extend(checks)
    return per, flat


def recheck(root, goal: str, tasks, tip: str, *, when: str, env=None, run=None, run_tester=None,
            run_guide=None, worktree=None):
    """Run every acceptance check of every combined task once more on the
    combined tip, in a worktree of the goal branch, then have the guide read
    the combined result once for the goal. ("ok", verdicts) when all pass;
    ("fail", task, check, verdicts) for the first check that fails; ("error",
    word) when git, a run or a record refuses. The spend is booked to the task
    that owns each check, within that task's budget rules as they are.

    `run_tester(task, checks, tip, branch, worktree)` defaults to the task's
    own tester start (`_CombinedTester.tester_run`); `run_guide(tasks, checks,
    verdicts, tip, branch, worktree)` defaults to the task's own guide check.
    No second tester runner is written: the defaults reuse them."""
    if env is None and (run_tester is None or run_guide is None):
        from umwayi import goal as gl

        env = gl.make_ctx(root).env()
    if worktree is None:
        ok, worktree = ensure_combined_worktree(root, goal, run=run)
        if not ok:
            return "error", "worktree"
    name = branch(goal)
    tester = run_tester or (lambda task, checks, tip, branch, worktree:
                            _default_tester(env, root, goal, task, tip, worktree))
    guide = run_guide or (lambda tasks, checks, verdicts, tip, branch, worktree:
                          _default_guide(env, root, goal, tasks, per, verdicts, tip, worktree,
                                         len(combined_scope_files(root, goal, tasks))))
    per, union = _union_checks(root, goal, tasks)
    verdicts, at = {}, 0
    for task in tasks:
        checks = per[task][0]
        if not checks:
            continue
        got = tester(task, list(checks), tip, name, worktree)
        if not (isinstance(got, tuple) and len(got) == 3):
            return "error", "tester_failed"
        task_verdicts, _uu, done = got
        by_n = {n: v for n, v, _e in task_verdicts if isinstance(n, int)}
        for pos, _check in enumerate(checks, 1):
            verdicts[at + pos] = (task, pos, by_n.get(pos, "unclear"))
        failed = next((n for n, v, _e in task_verdicts if v != "pass"), None)
        if failed is None and done:
            return "fail", task, "(unparsed)", verdicts
        if failed is not None:
            return "fail", task, checks[failed - 1] if 1 <= failed <= len(checks) else "(unparsed)", verdicts
        at += len(checks)
    if not verdicts:
        return "error", "no_checks"
    ordered = [(n, verdicts[n][2], "") for n in sorted(verdicts)]
    got = guide(tasks, list(union), ordered, tip, name, worktree)
    if not (isinstance(got, tuple) and len(got) == 3):
        return "error", "guide_failed"
    verdict, _uu, done = got
    if done:
        return "error", done
    if verdict != "accept":
        return "fail", tasks[-1], f"guide:{verdict}", verdicts
    return "ok", verdicts


def combined_fix_why(goal: str, task: str, check: str, tip: str, others) -> str:
    """The fixed sentence of a combined-tip fix try: the check passed on the
    task's own branch and fails on the combined tip. Names the check and the
    other tasks combined. Pure."""
    rest = ", ".join(others) if others else "no other task"
    return (f"Check {check} of task {task} passed on the task's own branch and fails on the combined tip "
            f"{tip[:12]} of goal {goal} (combined with {rest}). Fix it on the goal branch with a new commit.")


def combined_cap_line(goal: str, task: str, check: str) -> str:
    """The one line that asks the owner when the fix cap is reached: it names
    the task and the check. Pure."""
    from umwayi import goalfix as gf

    return (f"Goal {goal} task {task}: {gf.MAX_TRIES} fix tries failed for check {check} on the combined tip, "
            "so umwayi tries no more on its own.")


def ask_owner(root, goal: str, task: str, check: str, when: str) -> bool:
    """Ask the owner with the one line that names the task and the check. True
    when the row was written (or was already open)."""
    from umwayi import taskqueue

    title = f"Goal {goal} task {task} needs you (combined fix cap for check {check})."
    try:
        taskqueue.add_once(root, "decision", title,
                           f"Check {check} passed on the task's own branch and fails on the combined tip. "
                           "Read the task and the goal branch, then decide. Answering this queue item starts nothing.",
                           when)
    except Exception:  # noqa: BLE001  closed: an unwritable row is said by the caller
        return False
    return True


class _CombinedFix(gr._FixRun):
    """One fix try of a combined task on the goal branch: the fix machinery
    that exists (`_FixRun`), with the branch overridden to the goal branch. A
    new commit lands on the goal branch, never a rewrite; the task branches
    stay as they are. It counts toward that task's fix cap of 3, read from the
    task's own fix try events."""

    def __init__(self, env, goal, task, goal_tip, why=None, check=None, fix_budget_uu=None):
        super().__init__(env, goal, task, fix_budget_uu)
        self.task_branch = self.branch
        self.goal_branch = branch(goal)
        self.branch = self.goal_branch
        self.goal_tip = goal_tip
        self.combined_check = check
        if why:
            self.fix["why"] = why

    def step_worktree_preconditions(self):
        """The worktree of the goal branch at the plan path: the existing one
        when it is still on the goal tip and clean, else a new one with the
        fix write shape on the goal branch."""
        from umwayi import goalgit as gg

        path = combined_worktree_path(self.root, self.goal)
        if os.path.lexists(path):
            try:
                dirty = gr.GIT.status(self.root, path)
                head = gr.GIT.head(self.root, path)
            except (gg.Refused, UmwayiError, ValueError, OSError):
                self.finish("worktree_not_made")
            if not dirty and head == self.goal_tip and gg.on_branch(self.root, path, self.goal_branch):
                self.worktree, self.base, self.made_here = path, head, False
                if self.ci_head and (self.base != self.ci_head or not self.holds_reviewed_tip()):
                    self.finish("worktree_leftover")
                return
            self.finish("worktree_leftover")
        try:
            added = gg.run_git("goal_worktree", self.root, PATH=path, GOALBRANCH=self.goal_branch)
        except (gg.GitError, UmwayiError, ValueError):
            self.finish("worktree_not_made")
        if not added.ok:
            self.finish("worktree_not_made")
        try:
            head = gr.GIT.head(self.root, path)
        except (gg.Refused, UmwayiError, ValueError, OSError):
            self.finish("worktree_not_made")
        if head != self.goal_tip:
            self.finish("worktree_not_made")
        self.worktree, self.base, self.made_here = path, head, True

    def drop_made_tree(self):
        from umwayi import goalgit as gg

        if self.made_here and not getattr(self, "builder_started", False) and self.worktree is not None:
            try:
                gg.run_git("worktree_remove", self.root, PATH=self.worktree)
            except Exception:  # noqa: BLE001  closed: a leftover worktree is refused, not removed by force
                pass
            self.worktree = None

    def move(self, new, reason, **kw):
        """A revert goes back to the task's own branch at its reviewed tip;
        a passed try stays on the goal branch at its new tip."""
        if kw.get("branch") == self.goal_branch and kw.get("tip") == self.reviewed:
            kw = dict(kw, branch=self.task_branch)
        return super().move(new, reason, **kw)

    def queue_gap(self, gap, cause=""):
        """The cap row also names the combined check, so the one line that
        asks the owner names the task and the check."""
        if gap == "fix_cap" and self.combined_check:
            cause = f"check {self.combined_check} passed alone and fails on the combined tip"
        return super().queue_gap(gap, cause)


def run_combined_fix(env, goal, task, goal_tip, why=None, check=None, fix_budget_uu=None):
    """Run one fix try of a combined task on the goal branch and return
    (word, tip): `passed` with the new tip, `failed` with the word, `cap`
    when the cap is reached, `refused` when the try could not start. Uses the
    fix machinery that exists; raises nothing."""
    from umwayi import goalstate as gs

    try:
        run = _CombinedFix(env, goal, task, goal_tip, why, check, fix_budget_uu)
    except gr._Done as done:
        word = done.outcome.word if done.outcome else "state"
        if word == "fix_cap":
            return "cap", None
        return "refused", word
    except gs.GoalError:
        return "refused", "state"
    with gr._Signals(env):
        try:
            outcome = run.go_fix()
        except gr._Done as done:
            outcome = done.outcome
        except gs.RecordFailed:
            env.out(gr.RECORD_FAILED)
            return "refused", "record"
    if outcome is not None and outcome.exit == 0:
        try:
            tip = run.tip
        except AttributeError:
            tip = None
        return "passed", tip
    if run.capped:
        return "cap", None
    word = outcome.word if outcome is not None and outcome.word else "failed"
    return "failed", word


def start_combined_fix(root, goal: str, task: str, check: str, tip: str, others, *, when: str, env=None,
                       run=None, run_fix=None, push=None, number=None, say=None):
    """Start a fix try of the task that owns the failing check, by that task's
    builder, on the goal branch: ("passed", new tip), ("failed", word),
    ("cap", None) or ("refused", word). The fix prompt says the check passed
    on the task's own branch and fails on the combined tip, and names the
    check and the other tasks combined. It counts toward that task's fix cap
    of 3. A passed fix is pushed to the goal branch, so the pull request (when
    open) moves to the new head. `run_fix(env, goal, task, tip, branch, why)`
    replaces the real fix machinery (the tests' fake helpers); `push(argv)`
    replaces the real push."""
    from umwayi import goalfix as gf

    if run_fix is not None:
        got = run_fix(env, goal, task, tip, branch(goal),
                      combined_fix_why(goal, task, check, tip, others))
        if isinstance(got, tuple) and got:
            return got
        return "refused", "fix_failed"
    if env is None:
        from umwayi import goal as gl

        env = gl.make_ctx(root).env()
    try:
        events = _task_events(root, goal, task)
    except (UmwayiError, OSError):
        return "refused", "unreadable"
    if gf.failed_tries(events) >= gf.MAX_TRIES:
        return "cap", None
    why = combined_fix_why(goal, task, check, tip, others)
    word, new_tip = run_combined_fix(env, goal, task, tip, why, check)
    if word == "passed" and isinstance(new_tip, str) and new_tip:
        if not push_goal(root, goal, new_tip, task, when=when, run=run, push=push):
            return "failed", "push_failed"
        if isinstance(number, int) and not isinstance(number, bool) and number > 0:
            mark_fix_published(root, goal, task, number, new_tip, env.clock)
    return word, new_tip


def _task_events(root, goal: str, task: str):
    """The task's event log, read fresh. Raises when it cannot be read."""
    from umwayi import fsutil, goalstate as gs, goallog

    path = gs.events_path(root, goal, task)
    if os.path.islink(path) or not os.path.lexists(path):
        return []
    return goallog.read(fsutil.read_regular(path, goallog.MAX_LOG + goallog.MAX_LINE + 1))[0]


def mark_fix_published(root, goal: str, task: str, number: int, tip: str, clock) -> bool:
    """Record that the passed fix on the goal branch was published at `tip`,
    so the CI lane does not publish it again. True when written."""
    from umwayi import goallog, goalstate as gs

    try:
        with gs.lock(root):
            goallog.Writer(gs.events_path(root, goal, task), clock).open().append(
                goallog.FIX_PUBLISH_KIND, {"pr": number, "tip": tip})
    except Exception:  # noqa: BLE001  closed: an unwritable record stops the loop's publish, not the fix
        return False
    return True


def recheck_loop(root, goal: str, tasks, tip: str, *, when: str, env=None, run=None, run_tester=None,
                 run_guide=None, start_fix=None, push=None, say=None):
    """Run the point-4 checks, fix what fails, and run the checks again:
    ("ok", tip) with the tip that passed, ("cap", task, check) when the fix
    cap is reached (the owner is asked with the one line), or ("error", word).
    The worktree of the goal branch is held for the whole loop and released
    at its end."""
    say = say or (lambda _line: None)
    ok, path = ensure_combined_worktree(root, goal, run=run)
    if not ok:
        return "error", "worktree"
    try:
        rounds = 0
        while True:
            rounds += 1
            if rounds > 3 * len(tasks) + 1:
                return "error", "unfixed"
            word = recheck(root, goal, tasks, tip, when=when, env=env, run=run, run_tester=run_tester,
                           run_guide=run_guide, worktree=path)
            if word[0] == "ok":
                return "ok", tip
            if word[0] == "error":
                return word
            _fail, task, check, _verdicts = word
            others = [t for t in tasks if t != task]
            fix = start_combined_fix(root, goal, task, check, tip, others, when=when, env=env, run=run,
                                     run_fix=start_fix, push=push, say=say)
            if not (isinstance(fix, tuple) and len(fix) == 2):
                return "error", "fix_failed"
            how, info = fix
            if how == "cap":
                line = combined_cap_line(goal, task, check)
                ask_owner(root, goal, task, check, when)
                say(line)
                return "cap", task, check
            if how == "passed" and isinstance(info, str) and info:
                tip = info
            elif how != "failed":
                return "error", info if isinstance(info, str) and info else how
    finally:
        release_combined_worktree(root, goal, run=run)


# --------------------------------------------------------------------------------- point 6: one vote, one merge

def goal_pull_number(root, goal: str):
    """The number of the goal's pull request: the one number every combined
    task carries, or None. A task left out of the combine (given up by the
    system) keeps its own state and carries no number. Reads only."""
    from umwayi import goalpr

    try:
        tasks = [t for t in ready_combined_tasks(root, goal)]
    except (UmwayiError, OSError):
        return None
    numbers = []
    for task in tasks:
        try:
            number = goalpr.own_number(root, goal, task)
        except (UmwayiError, OSError):
            return None
        if isinstance(number, int) and not isinstance(number, bool) and number > 0:
            numbers.append(number)
    if not numbers or any(n != numbers[0] for n in numbers):
        return None
    return numbers[0]


def ready_combined_tasks(root, goal: str):
    """The tasks of a combined goal that the one pull request covers: the
    in-review tasks of `ready_to_combine`, or, once published, every task
    that carries the goal's number. Reads only."""
    from umwayi import goalpr

    ok, info = ready_to_combine(root, goal)
    if ok:
        return list(info)
    seen = {}
    try:
        from umwayi import goalstate as gs

        for task in gs.list_tasks(root, goal):
            try:
                number = goalpr.own_number(root, goal, task)
            except (UmwayiError, OSError):
                continue
            if isinstance(number, int) and not isinstance(number, bool) and number > 0:
                seen.setdefault(number, []).append(task)
    except (UmwayiError, OSError):
        return []
    for number in sorted(seen):
        if len(seen[number]) >= 2:
            return list(seen[number])
    return []


def goal_pull_tasks(root, goal: str, number=None):
    """The combined tasks of the goal's pull request: every task that carries
    `number` (the goal's number when left out), in task order. Reads only."""
    from umwayi import goalpr, goalstate as gs

    if number is None:
        number = goal_pull_number(root, goal)
    if not isinstance(number, int) or isinstance(number, bool) or number <= 0:
        return []
    try:
        ids = gs.list_tasks(root, goal)
    except (UmwayiError, OSError):
        return []
    out = []
    for task in ids:
        try:
            own = goalpr.own_number(root, goal, task)
        except (UmwayiError, OSError):
            continue
        if own == number:
            out.append(task)
    return out


def combined_scope_files(root, goal: str, tasks) -> list:
    """The plan files of ALL the goal's combined tasks, in task order and
    without repeats: the scope of the panel's one vote. Reads only; an
    unreadable task lists nothing."""
    from umwayi import goalstate as gs

    out = []
    for task in tasks:
        try:
            files = (gs.read_task(root, goal, task).get("packet") or {}).get("files") or ()
        except (UmwayiError, OSError):
            continue
        for path in files:
            if isinstance(path, str) and path and path not in out:
                out.append(path)
    return out


def fix_owner_for_reject(root, goal: str, tasks, path) -> str:
    """The task a reject names: the task whose plan holds the file, else the
    last task's builder. A reject that names no task's file goes to the last
    task. Pure apart from reads."""
    from umwayi import goalstate as gs

    name = path.rsplit("/", 1)[-1] if isinstance(path, str) and path else ""
    for task in tasks:
        try:
            files = (gs.read_task(root, goal, task).get("packet") or {}).get("files") or ()
        except (UmwayiError, OSError):
            continue
        for listed in files:
            if not (isinstance(listed, str) and listed):
                continue
            if path == listed or (name and listed.rsplit("/", 1)[-1] == name):
                return task
    return tasks[-1]


def reject_file(lines) -> str:
    """The first file a reject names in its judges' lines, or "". Pure."""
    for entry in lines or ():
        if not isinstance(entry, dict):
            continue
        text = entry.get("line") if isinstance(entry.get("line"), str) else ""
        for token in text.split():
            word = token.strip(".,;:()[]\"'")
            if "/" in word and "." in word.rsplit("/", 1)[-1]:
                return word
    return ""


def panel_goal_builder(root, goal: str, tasks) -> str:
    """The nominal builder of a goal pull request (the panel draws its judges
    around one builder): the builder of the last combined task. Reads only."""
    from umwayi import goalstate as gs

    return gs.builder_of(root, goal, tasks[-1])


def start_goal_fix(root, goal: str, task: str, head: str, *, when: str, env=None, number=None, codes=(),
                   lines=(), run_fix=None, run=None, push=None, recheck=None, say=None):
    """A fix try after a reject of the goal's pull request: one fix try of
    the owning task on the goal branch (never the task branch, never a
    rewrite), through the fix machinery that exists. The fix counts toward
    that task's fix cap; a passed fix is pushed to the goal branch, and then
    the point-4 checks run again on the new head. Returns the state the try
    left, `not_started`, or `blocked` for a try that did not pass and left the
    task in review. `run_fix(env, goal, task, head, branch, prompt)` replaces
    the fix machinery with the machinery's own contract ("passed" with the new
    tip, "failed", "cap" or "refused"); `push(argv)` replaces the real push
    and `recheck(root, goal, tasks, tip, when, env, run, push)` the checks that
    run again (the tests' fake helpers)."""
    from umwayi import goallog, goalstate as gs

    codes = list(codes)
    lines = [dict(e) for e in lines] if goallog.panel_lines(list(lines)) else []
    if env is None:
        from umwayi import goal as gl

        made = gl.make_ctx(root, out=(lambda s: say(s)) if say is not None else (lambda s: None),
                           err=(lambda s: None))
        env, stamp = made.env(), made.now
        clock = lambda: stamp
    else:
        clock = env.clock
    try:
        if isinstance(number, int) and goallog.panel_codes(codes):
            with gs.lock(root):
                if gs.read_task(root, goal, task)["state"] == "in review":
                    data = {"pr": number, "head": head, "codes": codes, "rejects": 2}
                    if lines:
                        data["lines"] = lines
                    goallog.Writer(gs.events_path(root, goal, task), clock).open().append(
                        goallog.PANEL_KIND, data)
    except (UmwayiError, OSError, ValueError):
        return "not_started"
    branch_name = branch(goal)
    if run_fix is not None:
        got = run_fix(env, goal, task, head, branch_name,
                      f"Check the judges' reject of goal {goal} on the goal branch with a new commit.")
        if isinstance(got, tuple) and len(got) == 2 and got[0] in ("passed", "failed", "cap", "refused"):
            word, new_tip = got
        elif isinstance(got, tuple) and got:
            return got[0]
        else:
            return "not_started"
    else:
        word, new_tip = run_combined_fix(env, goal, task, head)
    if word == "passed":
        if not (isinstance(new_tip, str) and new_tip and push_goal(root, goal, new_tip, task, when=when, run=run,
                                                                   push=push)):
            if say is not None:
                say(f"Panel: the fix try of goal {goal} task {task} passed but was not pushed to the goal branch.")
            return "failed"
        if isinstance(number, int) and not isinstance(number, bool) and number > 0:
            mark_fix_published(root, goal, task, number, new_tip, env.clock)
        tasks_all = goal_pull_tasks(root, goal, number) if isinstance(number, int) else [task]
        loop = (recheck or recheck_loop)(root, goal, tasks_all or [task], new_tip, when=when, env=env, run=run,
                                         push=push)
        if loop[0] == "ok":
            return "in review"
        if loop[0] == "cap":
            return "needs owner"
        return "failed"
    if word == "cap":
        return "needs owner"
    if word == "refused":
        return "not_started"
    try:
        if gs.read_task(root, goal, task)["state"] == "in review":
            return "blocked"
    except (UmwayiError, OSError):
        pass
    return "failed"


def loop_goal_pulls(root, pulls):
    """Split the loop's pull requests into goal pull requests and task pull
    requests: {(goal, None): number} for a combined goal whose tasks share one
    number, else the (goal, task) entries as they are. Pure apart from reads;
    a goal that cannot be read stays per task."""
    goals = {}
    for (goal, task), number in (pulls or {}).items():
        goals.setdefault(goal, {})[task] = number
    from umwayi import goalstate as gs

    out = {}
    for goal in sorted(goals):
        numbers = list(goals[goal].values())
        try:
            combined = (len(numbers) >= 2 and len(set(numbers)) == 1 and is_combined(gs.read_goal(root, goal)))
        except (UmwayiError, OSError):
            combined = False
        if combined:
            out[(goal, None)] = numbers[0]
        else:
            for task, number in goals[goal].items():
                out[(goal, task)] = number
    return out


def reject_owner(root, goal: str, tasks, number: int, head: str):
    """The task that holds the panel reject of this pull request at this head:
    the one whose event log names them, else the last task. Reads only."""
    from umwayi import goallog

    for task in tasks:
        try:
            events = _task_events(root, goal, task)
        except (UmwayiError, OSError):
            continue
        for event in events:
            data = event.get("data") if isinstance(event, dict) else None
            if not (isinstance(event, dict) and event.get("kind") == goallog.PANEL_KIND
                    and isinstance(data, dict)):
                continue
            if data.get("pr") == number and data.get("head") == head:
                return task
    return tasks[-1]


def merge_main(root, goal: str, main_tip: str, run=None):
    """Merge origin/main into the goal branch with plumbing only: ("ok", tip),
    ("conflict", files) when the merge tree stops, or ("error", word). Never a
    checkout, never a rewrite: the commit is new and the branch moves only from
    the tip it started from. The task branches stay as they are."""
    from umwayi import goalpush

    if not (isinstance(main_tip, str) and goalpush._TIP.fullmatch(main_tip)):
        return "error", "bad_main"
    try:
        name = branch(goal)
    except ValueError:
        return "error", "bad_goal"
    code, out = _git("goal_tip", root, run, GOALBRANCH=name)
    tip = out.strip().split()
    if code != 0 or not tip or not goalpush._TIP.fullmatch(tip[0]):
        return "error", "missing"
    tip = tip[0]
    code, out = _git("merge_base", root, run, SHA=tip, TIP=main_tip)
    base = out.strip().split()
    if code != 0 or not base or not goalpush._TIP.fullmatch(base[0]):
        return "error", "base"
    code, tree = _git("combine_tree", root, run, BASE=base[0], SHA=tip, TIP=main_tip)
    tree = tree.strip().split()
    if code != 0 or not tree or not goalpush._TIP.fullmatch(tree[0]):
        _code, ours = _git("changed_names", root, run, BASE=base[0], TIP=tip)
        _code, theirs = _git("changed_names", root, run, BASE=base[0], TIP=main_tip)
        return "conflict", tuple(sorted(set(ours.split()) & set(theirs.split())))
    code, commit = _git("goal_main_commit", root, run, SHA=tree[0], TIP=tip, BASE=main_tip,
                        GOALBRANCH=name)
    commit = commit.strip().split()
    if code != 0 or not commit or not goalpush._TIP.fullmatch(commit[0]):
        return "error", "commit"
    if _git("goal_move", root, run, GOALBRANCH=name, TIP=commit[0], SHA=tip)[0] != 0:
        return "error", "moved"
    return "ok", commit[0]


def push_goal(root, goal: str, tip: str, task: str, *, when: str, run=None, push=None):
    """Push the goal branch at `tip`: True when logged as pushed. `task` names
    the push record (the last combined task). `push(argv)` replaces the real
    push (the tests' fake GitHub). Never a force push."""
    from umwayi import goalbranch, goalgit as gg, goalpush

    if not (isinstance(tip, str) and goalpush._TIP.fullmatch(tip)):
        return False
    try:
        name = branch(goal)
        directory = gg.real_root(root)
    except (UmwayiError, OSError, ValueError):
        return False
    try:
        argv = goalbranch.push_argv(directory, tip, name, gh=goalpush._gh_path())
    except ValueError:
        return False
    if push is not None:
        try:
            return bool(push(argv))
        except Exception:  # noqa: BLE001  closed: a fake push that raises did not push
            return False
    try:
        return goalpush._push_logged(root, when, goal, task, argv) == goalpush.PUSHED
    except (UmwayiError, OSError, ValueError):
        return False


def mark_goal_ready(root, goal: str, number: int, repo: str, *, when: str, pr_view=None) -> str:
    """Mark the draft pull request of a combined goal ready, once, so CI
    starts: the task's `mark_ready` for the goal branch. One word, as there:
    `marked`, or `kill`, `name`, `state`, `local`, `tried`, `waits`, `no`,
    `ask`, `unlogged`, `gh`, `failed`, `unrecorded`. Never merges."""
    import shutil as _shutil

    from umwayi import goalpr, goalpublish, goalpush, goalstate as gs
    from umwayi import kill as _kill

    if _kill.stopped(_kill.state(root)):
        return "kill"
    if not (isinstance(goal, str) and goalpush._GOAL.fullmatch(goal)
            and isinstance(repo, str) and goalpush._REPO.fullmatch(repo)
            and isinstance(number, int) and not isinstance(number, bool) and number > 0):
        return "name"
    tasks = goal_pull_tasks(root, goal, number)
    if not tasks:
        return "state"
    task = tasks[-1]
    try:
        name = branch(goal)
        view = gs.view(root).get(goal)
    except (UmwayiError, OSError):
        return "state"
    tv = view.tasks.get(task) if view is not None and not view.stopped else None
    if tv is None or tv.state != "in review":
        return "state"
    if not goalpr._origin_on_github(root, repo):
        return "local"
    if goalpr.ready_tried(root, goal, task, number):
        return "tried"
    if not goalpr.idle_draft(repo, number, name, view=pr_view):
        return "waits"
    try:
        answer = goalpublish.decide(root, goalpublish.action(goal, task, repo, name), when,
                                    kill_state=_kill.state(root))
    except (UmwayiError, OSError):
        return "state"
    if answer != "yes":
        return answer if answer in ("no", "unlogged") else "ask"
    gh = _shutil.which("gh")
    if not gh or not os.path.isabs(gh):
        return "gh"
    try:
        with gs.lock(root):
            if goalpr.ready_tried(root, goal, task, number):
                return "tried"
            if not goalpr._log(root, when, goal, task, "pull request ready attempt starts",
                               f"Pull requests to mark ready: 1, number {number}.", "None was marked ready yet."):
                return "unlogged"
    except (UmwayiError, OSError):
        return "unlogged"
    try:
        ran = 0 if _kill.stopped(_kill.state(root)) else 1
        done = 1 if ran and goalpr._gh(goalpr.ready_argv(gh, repo, number))[0] == 0 else 0
    finally:
        recorded = goalpr._log(root, when, goal, task, "pull request ready attempt ended",
                               f"Pull requests asked to be marked ready: {ran}. Marked ready: {done}, number {number}.",
                               "Nothing was merged.")
    if not ran:
        return "kill"
    if not recorded:
        return "unrecorded"
    return "marked" if done else "failed"
