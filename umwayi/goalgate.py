"""The serialized integration gate of a combined goal (G-0569, owner order 2026-12-24).

Copied from Zuul's dependent pipeline, GitHub's merge queue and Uber's SubmitQueue: changes that touch the same
files go through one line, each tested as if everything ahead of it had landed; a failure removes that change and
restarts only the changes that depend on it.

Here the line is the goal branch. When every task of a combined goal is in review, the task branches merge onto
the goal branch in plan order, and after EACH merge the goal's declared checks run in a worktree of the goal
branch (the same tester seam the combined-tip recheck of `goalcombine` uses; nothing new runs a check). By default
the checks of the merged task run; a goal whose text holds a line `gate: full` runs the checks of every task
merged so far. A check that passed on a tree that already passed (the same tree hash, the same checks) is not run
again: a small private json keeps those.

A merge conflict or a failed check at task N stops the gate there. The tasks before N stay merged on the goal
branch. N, and every later task whose plan files overlap N's (transitively, `goalcombine.side_by_side`), go back to
`queued` with the reason `gate_conflict` or `gate_failed`. A later task that shares no file with N keeps its branch
and its result. Disjoint files never replace the gate: a silent semantic conflict between disjoint files shows in
the check run after each merge.

`restack` brings a pending in-review task up to the tip of a task it depends on after that tip moved (field
`restack_wanted` of the task whose tip moved): a merge of the new tip into its branch, in plan order, through the
git seam of `goalgit`. The first conflict stops it and sends that task back to `queued` with the reason
`restack_conflict`, so the fix path rebuilds it.

The gate runs only for a goal whose record says `pr: goal`; any other goal combines as before.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path

from umwayi import goalcombine as gc
from umwayi import goalpush
from umwayi.errors import UmwayiError

CACHE_NAME = "gate-cache.json"
CACHE_MAX = 200
CACHE_MAX_BYTES = 64 * 1024
FULL = "full"
_GATE_LINE = re.compile(r"(?m)^[ \t]*gate:[ \t]*full[ \t]*$")
STOP_LINE = "Gate: goal {goal} stopped at task {task} ({cause}): tasks before it are kept"
CAUSES = ("gate_conflict", "gate_failed", "restack_conflict")


def stop_line(goal: str, task: str, cause: str) -> str:
    """The one fixed line the gate says when it stops. Pure."""
    return STOP_LINE.format(goal=goal, task=task, cause=cause)


def mode(g) -> str:
    """`full` when the goal text declares `gate: full`, else `task`. Pure."""
    text = g.get("text") if isinstance(g, dict) else None
    return FULL if isinstance(text, str) and _GATE_LINE.search(text) else "task"


def dependants(root, goal: str, tasks, first: str) -> list:
    """`first` and every later task of `tasks` that shares a plan file with it or with a task already in the list
    (transitively, in plan order). A task whose plan cannot be read counts as sharing. Tasks that share nothing are
    left out. Reads only."""
    out = [first]
    after = False
    for t in tasks:
        if t == first:
            after = True
            continue
        if not after:
            continue
        if any(not gc.side_by_side(root, goal, t, r) for r in out):
            out.append(t)
    return out


# ------------------------------------------------------------------------------------------ the tree cache

def _cache_path(root) -> Path:
    return Path(str(root)) / ".umwayi" / CACHE_NAME


def _key(goal: str, tree: str, per) -> str:
    h = hashlib.sha256()
    h.update(f"{goal}\n{tree}\n".encode("utf-8"))
    for task, checks in per:
        h.update(("\x00".join([task, *checks]) + "\n").encode("utf-8"))
    return h.hexdigest()


def _cache_read(root) -> list:
    from umwayi import fsutil

    try:
        data = json.loads(fsutil.read_regular(_cache_path(root), CACHE_MAX_BYTES).decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError, UmwayiError):
        return []
    if not isinstance(data, list):
        return []
    return [k for k in data if isinstance(k, str) and re.fullmatch(r"[0-9a-f]{64}", k)][-CACHE_MAX:]


def _cache_write(root, keys) -> bool:
    from umwayi import fsutil

    try:
        path = _cache_path(root)
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, json.dumps(keys[-CACHE_MAX:]).encode("utf-8"), mode=0o600)
    except (OSError, UmwayiError):
        return False
    return True


# ---------------------------------------------------------------------------------------------- the checks

def _passed(got) -> bool:
    """True when one tester answer, `(verdicts, uu, done)`, passes every check it ran. Closed on any doubt."""
    if not (isinstance(got, tuple) and len(got) == 3):
        return False
    verdicts, _uu, done = got
    if done or not verdicts:
        return False
    return all(v == "pass" for _n, v, _e in verdicts)


def check_after_merge(root, goal: str, tasks, upto: int, tip: str, tree: str, *, how: str, run=None, env=None,
                      run_tester=None):
    """Run the declared checks after the merge of tasks[upto]: those of that task, or of every task merged so far
    under `gate: full`. True when they pass or the same tree already passed these checks. The tester is the one
    `goalcombine.recheck` uses (`run_tester(task, checks, tip, branch, worktree)`). A task with no check passes."""
    which = list(tasks[: upto + 1]) if how == FULL else [tasks[upto]]
    per = [(t, gc.task_checks(root, goal, t)) for t in which]
    per = [(t, c) for t, c in per if c]
    if not per:
        return True
    key = _key(goal, tree, per)
    seen = _cache_read(root)
    if key in seen:
        return True
    if run_tester is None:
        from umwayi import goal as gl

        env = env or gl.make_ctx(root).env()
        run_tester = lambda task, checks, tip, branch, worktree: gc._default_tester(  # noqa: E731
            env, root, goal, task, tip, worktree)
    ok, path = gc.ensure_combined_worktree(root, goal, run=run)
    if not ok:
        return False
    try:
        for task, checks in per:
            if not _passed(run_tester(task, list(checks), tip, gc.branch(goal), path)):
                return False
    finally:
        gc.release_combined_worktree(root, goal, run=run)
    _cache_write(root, seen + [key])
    return True


# ------------------------------------------------------------------------------------------------ requeue

def requeue(root, goal: str, task: str, cause: str, *, when: str, now=None) -> bool:
    """Move one in-review task back to `queued` with the gate's reason. False when it is not in review or the
    record refuses. The checked writer of `goalstate` makes the move and its log entry."""
    from umwayi import goalstate as gs

    if cause not in CAUSES:
        return False
    try:
        if gs.read_task(root, goal, task)["state"] != "in review":
            return False
        gs.change_state(root, goal, task, "queued", cause, when=when, now=int(time.time() if now is None else now))
    except (UmwayiError, OSError, ValueError, KeyError):
        return False
    return True


def combine(root, goal: str, tasks, main_tip: str, *, run=None, when: str = "", env=None, say=None,
            run_tester=None, requeue_task=None, now=None, gate=True):
    """The gated combine. Same answers as `goalcombine.combine_branches` ("ok", tip, ()), ("error", word, ()), plus
    ("gate", task, cause, kept_tip) when the gate stopped. A conflict or a failed check at task N requeues N and the
    tasks that depend on it and says the fixed line. A goal that is not combined gets the plain combine."""
    from umwayi import goalstate as gs

    say = say or (lambda _line: None)
    try:
        g = gs.read_goal(root, goal)
    except UmwayiError:
        return "error", "unreadable", ()
    if not gate or not gc.is_combined(g):
        return gc.combine_branches(root, goal, tasks, main_tip, run=run)
    how = mode(g)
    tasks = list(tasks)
    requeue_task = requeue_task or (lambda t, cause: requeue(root, goal, t, cause, when=when, now=now))

    def after_merge(task, tip, tree):
        i = tasks.index(task)
        if check_after_merge(root, goal, tasks, i, tip, tree, how=how, run=run, env=env, run_tester=run_tester):
            return None
        return "gate_failed"

    stacked = restack(root, goal, tasks, run=run, when=when, say=say, requeue_task=requeue_task)
    if stacked[0] != "ok":
        return "gate", stacked[1], "restack_conflict", ""
    word = gc.combine_branches(root, goal, tasks, main_tip, run=run, after_merge=after_merge, resume=True)
    if word[0] == "conflict":
        word = ("gate", word[1], "gate_conflict", None)
    if word[0] != "gate":
        return word
    task, cause = word[1], word[2]
    kept = word[3]
    if kept is None:
        code, out = gc._git("goal_tip", root, run, GOALBRANCH=gc.branch(goal))
        kept = out.strip().split()[0] if code == 0 and out.strip().split() else ""
    for t in dependants(root, goal, tasks, task):
        requeue_task(t, cause)
    say(stop_line(goal, task, cause))
    return "gate", task, cause, kept


# ------------------------------------------------------------------------------------------------ restack

def _tip(root, task_branch: str, run):
    out = gc._git("branch_tip", root, run, BRANCH=task_branch)[1].strip().split()
    return out[0] if out and goalpush._TIP.fullmatch(out[0]) else None


def restack(root, goal: str, tasks, *, run=None, when: str = "", say=None, requeue_task=None, now=None):
    """Bring each pending in-review task that depends on a task whose tip moved up to that tip, in plan order. The
    moved task names its dependants in `restack_wanted`. A clean merge moves the dependant's branch (only while it
    still holds the tip the merge started from) and records its new tip; the first conflict sends that task, and the
    tasks that depend on it, to `queued` with `restack_conflict` and stops. Returns ("ok", moved ids) or
    ("conflict", task)."""
    from umwayi import goalpacket as gp
    from umwayi import goalstate as gs

    say = say or (lambda _line: None)
    tasks = list(tasks)
    requeue_task = requeue_task or (lambda t, cause: requeue(root, goal, t, cause, when=when, now=now))
    moved = []
    for f in tasks:
        try:
            ft = gs.read_task(root, goal, f)
        except UmwayiError:
            return "conflict", f
        wanted = ft.get("restack_wanted") or []
        if not wanted or ft["state"] != "in review":
            continue
        f_tip = _tip(root, gp.branch_name(goal, f), run)
        if f_tip is None:
            return "conflict", f
        deps = set(dependants(root, goal, tasks, f)[1:]) & set(wanted)
        for later in tasks:
            if later not in deps:
                continue
            lb = gp.branch_name(goal, later)
            l_tip = _tip(root, lb, run)
            if l_tip is None:
                return "conflict", later
            base = gc._git("merge_base", root, run, SHA=f_tip, TIP=l_tip)[1].strip().split()
            if not base or not goalpush._TIP.fullmatch(base[0]):
                return "conflict", later
            if base[0] == f_tip:
                continue  # already stacked on the new tip
            code, tree = gc._git("combine_tree", root, run, BASE=base[0], SHA=f_tip, TIP=l_tip)
            tree = tree.strip().split()
            if code != 0 or not tree or not goalpush._TIP.fullmatch(tree[0]):
                for t in dependants(root, goal, tasks, later):
                    requeue_task(t, "restack_conflict")
                say(stop_line(goal, later, "restack_conflict"))
                return "conflict", later
            code, commit = gc._git("merge_commit", root, run, SHA=tree[0], TIP=l_tip, BASE=f_tip, GOAL=goal, TASK=later)
            commit = commit.strip().split()
            if code != 0 or not commit or not goalpush._TIP.fullmatch(commit[0]):
                return "conflict", later
            if gc._git("restack_move", root, run, BRANCH=lb, TIP=commit[0], SHA=l_tip)[0] != 0:
                return "conflict", later
            try:
                lt = gs.read_task(root, goal, later)
                gs.write_task(root, goal, later, dict(lt, tip=commit[0]))
            except (UmwayiError, OSError, ValueError, KeyError):
                return "conflict", later
            moved.append(later)
        try:
            rest = dict(ft)
            rest.pop("restack_wanted", None)
            gs.write_task(root, goal, f, rest)
        except (UmwayiError, OSError, ValueError, KeyError):
            return "conflict", f
    return "ok", moved
