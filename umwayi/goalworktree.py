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
import shutil

from umwayi import anyproject
from umwayi import fsutil, goalgit as gg, goalstate as gs, kill, logbook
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


PRUNE_LINE = "Worktree: the missing folder of task %s of goal %s was unregistered (one prune), the branch is kept."
PRUNE_OTHERS = ("Worktree: the folder of task %s of goal %s is missing, but another registered folder is missing too, so "
                "nothing was pruned. The owner runs git worktree prune.")


def prune_once(root, goal: str, task: str, when=None):
    """G-0520 (owner yes, 2026-12-23): the one `git worktree prune` of a task's own missing folder, for the loop's leftover step
    and the fix try's precheck alike. At most once per task (the memo `T-NN.prune-once.json` beside the task file, written just
    before the prune), never with the kill switch on, and only when `goalgit.prune_missing` finds it the one missing record. Returns
    (pruned, line): `line` is the fixed sentence to say (`PRUNE_LINE` after a prune, `PRUNE_OTHERS` when another record blocks
    it), else ''. One logbook line follows a prune. Never raises."""
    try:
        memo = gs.goal_dir(root, goal) / f"{gs._task_id(task)}.prune-once.json"
        if kill.stopped(kill.state(root)) or memo.exists():
            return False, ""

        def mark():
            try:
                fsutil.atomic_write(memo, b'{"pruned": true}\n', 0o600)
                return True
            except (UmwayiError, OSError):
                return False

        res = gg.prune_missing(root, goal, task, before=mark)
    except (UmwayiError, gg.GitError, gg.Refused, gg.PathRefused, ValueError, OSError):
        return False, ""
    if res.why == "others":
        return False, PRUNE_OTHERS % (task, goal)
    if not res.pruned:
        return False, ""
    try:
        logbook.append(root, logbook.Entry(when, "umwayi goal loop", "pruned %s %s missing_worktree" % (goal, task),
                                           "none", "nothing"))
    except Exception:  # noqa: BLE001 the entry is visibility only
        pass
    return True, PRUNE_LINE % (task, goal)


# G-0523 (e2e 15 and 16, G-M0044 T-01): a try that failed and left changes in its tree (an out of scope file, a stray file, work that
# was never committed) left the next fix try at `worktree_not_clean` for good. The way out keeps every change and loses none: the
# changes of tracked files are saved as a patch, the untracked files are copied, both beside the task file, and only then is the folder
# of the tree removed and unregistered, so the fix try makes it again from the kept commit. Nothing is saved, nothing is removed.
OUTSIDE_TRIES = 5            # patch sets kept per task: T-NN.outside.patch, T-NN.outside-2.patch, ...
OUTSIDE_MAX_FILES = 200
OUTSIDE_MAX_FILE = 1_000_000
OUTSIDE_MAX_TOTAL = 5_000_000


def outside_name(task: str, n: int = 1) -> str:
    """`T-01.outside.patch` for the first set, `T-01.outside-2.patch` for the next."""
    return f"{task}.outside.patch" if n == 1 else f"{task}.outside-{n}.patch"


def _outside_free(base, task):
    for n in range(1, OUTSIDE_TRIES + 1):
        name = outside_name(task, n)
        if not os.path.lexists(base / name):
            return n, name
    return None, ""


def _saved_same(base, task, diff, copies):
    """G-0702a (E36-10): the name of an earlier saved set of this task that holds exactly this diff and exactly these untracked files
    (same paths, same bytes), or ''. The same dirty state again is no new evidence, so no new patch is made for it."""
    for n in range(1, OUTSIDE_TRIES + 1):
        name = outside_name(task, n)
        try:
            if not os.path.isfile(base / name) or (base / name).read_bytes() != diff:
                continue
            folder = base / name[:-len(".patch")]
            have = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()) if folder.is_dir() else []
            if have != sorted(rel for _s, rel, _z in copies):
                continue
            for src, rel, _z in copies:
                with open(src, "rb") as f:
                    if folder.joinpath(*rel.split("/")).read_bytes() != f.read():
                        break
            else:
                return name
        except OSError:
            continue
    return ""


def set_aside(root, goal: str, task: str) -> str:
    """Save what the task's tree holds that its branch does not, then make the tree ready to be made again. Returns the patch file
    name (beside the task file; untracked files are in the folder of the same name without `.patch`), or '' when anything cannot
    be saved whole or removed: then nothing was removed and the tree stays as it is. Never with the kill switch on."""
    try:
        if kill.stopped(kill.state(root)):
            return ""
        wt = gg.worktree_path(gg.real_root(root), goal, task)
        gg.check_path(root, wt, must_exist=True)
        if gg.own_head(root, goal, task, wt) is None:
            return ""  # G-0684c: another branch is checked out, or the head holds a commit the task branch lacks: a patch would lose it
        st = gg.run_git("status", root, worktree=wt)
        diff = gg.run_git("dirty_diff", root, worktree=wt)
        if not st.ok or st.cut or not diff.ok or diff.cut:
            return ""
        entries = gg.status_entries(st.out)
        base = gs.goal_dir(root, goal)
        n, name = _outside_free(base, task)
        if not entries:
            return ""
        untracked = [p for code, p in entries if code == "??"]
        folder = base / name[:-len(".patch")]
        total, copies = len(diff.out), []
        for rel in untracked:
            parts = rel.split("/")
            if ".." in parts or rel.startswith("/") or not rel:
                return ""
            src = os.path.join(wt, *parts)
            info = os.lstat(src)
            if not (os.path.isfile(src) and not os.path.islink(src)) or info.st_size > OUTSIDE_MAX_FILE:
                return ""
            total += info.st_size
            copies.append((src, rel, info.st_size))
        if len(copies) > OUTSIDE_MAX_FILES or total > OUTSIDE_MAX_TOTAL:
            return ""
        same = _saved_same(base, task, diff.out, copies)
        if n is None and not same:
            return ""  # five distinct sets are kept: the next one is not saved
        if same:  # G-0702a: the same dirty state is already kept; make the tree again and name that patch
            shutil.rmtree(wt)
            try:
                gg.prune_missing(root, goal, task)
            except (UmwayiError, gg.GitError, gg.Refused, gg.PathRefused, ValueError, OSError):
                pass
            return same
        for src, rel, size in copies:
            dest = folder.joinpath(*rel.split("/"))
            dest.parent.mkdir(parents=True, exist_ok=True)
            with open(src, "rb") as f:
                data = f.read(OUTSIDE_MAX_FILE + 1)
            if len(data) != size:
                return ""
            fsutil.atomic_write(dest, data, 0o600)
            if dest.read_bytes() != data:  # G-0684c: read back, same bytes, not only the same size
                return ""
        fsutil.atomic_write(base / name, diff.out, 0o600)
        if (base / name).read_bytes() != diff.out:
            return ""
        shutil.rmtree(wt)  # the changes are saved and checked above
        try:
            gg.prune_missing(root, goal, task)  # a prune that does not run is the fix try's own `_prune_missing_folder`
        except (UmwayiError, gg.GitError, gg.Refused, gg.PathRefused, ValueError, OSError):
            pass
        return name
    except (UmwayiError, gg.GitError, gg.Refused, gg.PathRefused, ValueError, OSError):
        return ""


def wip_commit(root, goal: str, task: str, branch: str, allowed) -> list:
    """G-0706e (E36-10b, Q-1494, e2e36 `outside-2`, `outside-3`): a builder step that failed leaves its files in the task's tree. The files
    that `allowed(path)` accepts (the caller passes the scope check and the protected list, so no owner file and no file outside the task
    is ever named) are committed as ONE WIP commit of the supervisor identity of `goalcommit`, on the task branch, so the next try starts
    from a clean tree and no outside patch is made. Other dirty files stay as they are (the next try saves them as evidence, as before).
    Returns the committed paths, or [] when nothing was committed. Never with the kill switch on, never on another branch, never raises."""
    try:
        from umwayi import goalcommit  # late
        if kill.stopped(kill.state(root)):
            return []
        wt = gg.worktree_path(gg.real_root(root), goal, task)
        gg.check_path(root, wt, must_exist=True)
        if gg.own_head(root, goal, task, wt) is None:
            return []
        st = gg.run_git("status", root, worktree=wt)
        if not st.ok or st.cut:
            return []
        paths = [p for code, p in gg.status_entries(st.out)
                 if "U" not in code and code not in ("AA", "DD") and isinstance(p, str) and p.isprintable() and allowed(p)]
        if not paths or len(paths) > goalcommit.MAX_WIP_PATHS:
            return []
        return paths if goalcommit.commit_paths(root, wt, branch, paths) else []
    except (UmwayiError, gg.GitError, gg.Refused, gg.PathRefused, ValueError, OSError):
        return []
