"""Goal publish, step 2 (docs/goal-publish-design.md, option 1): push the branch of one task that is in review. It opens no
pull request. `merge_open` (G-0081) is the goal loop's way to bring a conflicting pull request up to date with main.

`push(root, goal, task, repo, when=...)` pushes `umwayi/g-NNNN-t-NN` to `origin`, and only that. In this order:

  1. the kill switch is off (checked again just before the push);
  2. the ids and the repo are in their fixed shapes, and the branch is built from the ids, never taken from the caller;
  3. the logbook says the task is `in review` with this branch, its goal is not stopped, and the local branch is still at
     the tip that was reviewed;
  4. `origin` has one push URL and it is the repo that the rules are asked about;
  5. `goalpublish.decide` says yes;
  6. (G-0043 T-02) when the task branch does not hold `origin/main`, the repo's merge tool (`python -m tools.merge_main`)
     runs in the task's worktree first (a missing worktree folder is made again first with `git worktree add` on the task
     branch, `umwayi/goalworktree.py`), between two logbook entries, if that worktree holds tools/merge_main.py. An exit
     of 3 (a conflict) goes to `umwayi/goalconflict.py` (G-0069 T-02): when both sides only add lines it keeps both, runs
     the task's own check and commits the merge. Any other exit than 0, and a conflict it does not resolve, stops here: no
     push. After it, the branch must still hold the reviewed tip and now hold `origin/main`, and the push sends the
     branch's new tip;
  7. a logbook entry is written (no entry, no push), the push runs, and a second entry is written.

The merge tool is started by `umwayi/goalrun.py` (`_merge_main`, through its one `_spawn`): the fixed argument list
`MERGE_ARGV`, no shell, in the worktree. Its output is dropped.

The push is a fixed argument list with no shell. It has no force option, and its one refspec is the reviewed commit and the
task branch, so no `+` and no `main` can be in it. git runs through the one runner of `umwayi/goalgit.py`: a clean
environment, no hooks, a time limit, and its error output is dropped. Entries and results hold ids, counts and fixed words,
never git output or helper text.
"""
from __future__ import annotations

import os
import re
import shutil

from umwayi import goalconflict, goalgit as gg, goalpacket as gp, goalpublish, goalstate as gs, goalworktree, kill, logbook
from umwayi.errors import UmwayiError

ASK_FIRST = 3  # the merge tool's exit code for a conflict a command cannot judge (tools/merge_main.py)
SOURCE = "umwayi goal publish"  # not "umwayi goal": those entries have the strict shapes of goalstate
PUSHED = "pushed"
_GOAL = re.compile(r"G-[0-9]{4,6}")
_TASK = re.compile(r"T-[0-9]{2}")
_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}")
_BRANCH = re.compile(r"umwayi/g-[0-9]{4,6}-t-[0-9]{2}")
_TIP = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_GITHUB = ("https://github.com/", "git@github.com:", "ssh://git@github.com/")

# `-c` words beat the repo's own config: no hooks, and `origin` is never a mirror (a mirror push is a forced push of
# every ref). The options stop the config from adding tags or submodules to the push.
_PREFIX = ("git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "remote.origin.mirror=false",
           "-C")
_URLS = ("remote", "get-url", "--push", "--all", "origin")
_PUSH = ("push", "--no-follow-tags", "--recurse-submodules=no", "origin")
# Sign-in for a real push (docs/goal-publish-design.md): git runs with no global config, so the push names its one credential helper
# itself. The first `-c credential.helper=` clears any helper the repo's own config names; the second is the owner's `gh`, which hands the
# token to git directly. umwayi never reads, copies or logs it. The path goes to a shell (git runs a `!` helper through one), so only an
# absolute path of plain characters is used; anything else gives no helper, and a push to GitHub then fails as before.
_GH_PATH = re.compile(r"/[A-Za-z0-9._/-]{1,200}")


def credential_args(gh) -> tuple:
    """The `-c` words of the push's one credential helper, or () when `gh` is not an absolute path of plain characters. Pure."""
    if not (isinstance(gh, str) and _GH_PATH.fullmatch(gh) and "/../" not in gh + "/"):
        return ()
    return ("-c", "credential.helper=", "-c", f"credential.helper=!{gh} auth git-credential")


def push_argv(directory: str, tip: str, branch: str, gh=None) -> list:
    """The argument list of the push. Pure. A tip or a branch outside its shape is a ValueError. With `gh`, the push names the one
    credential helper of `credential_args`."""
    if not (isinstance(directory, str) and directory.startswith("/")):
        raise ValueError("bad directory")
    if not (isinstance(tip, str) and _TIP.fullmatch(tip)):
        raise ValueError("bad tip")
    if not (isinstance(branch, str) and _BRANCH.fullmatch(branch)):
        raise ValueError("bad branch")
    return [_PREFIX[0], *credential_args(gh), *_PREFIX[1:], directory, *_PUSH, f"{tip}:refs/heads/{branch}"]


def _git(argv: list, home: bool = False) -> tuple:
    """The one way this module starts git. A test replaces it to see every argument list. `home` only for the push."""
    return gg._spawn(argv, home=home)


def _merge_tool(worktree: str, environ: dict):
    """The one way this module starts the merge tool: goalrun's `_merge_main` (fixed argument list, no shell). Returns its
    exit code, or None when it could not start or ran too long. A test replaces it."""
    from umwayi import goalrun  # late: only a branch behind origin/main needs it
    return goalrun._merge_main(worktree, environ)


def _has_merge_tool(worktree: str) -> bool:
    from umwayi import goalrun
    return goalrun.has_merge_tool(worktree)


def _merge_first(root, when: str, goal: str, task: str, branch: str, tip: str) -> tuple:
    """Step 6. Returns (word, tip to push). Word None: go on and push that tip. Otherwise a refusal word and nothing was
    pushed: `kill`, `worktree` (the task's worktree is missing, not clean or not at the reviewed tip), `unlogged`,
    `merge_failed` (the tool did not exit 0), `merge_moved` (after it the branch lost the tip or still lacks origin/main),
    and `conflict`, `conflict_no_check`, `conflict_check` (goalconflict, after the tool exited 3)."""
    try:
        if not gg.branch_behind_origin(root, branch):
            return None, tip
        path = gg.worktree_path(gg.real_root(root), goal, task)
        word = goalworktree.ensure(root, goal, task)  # a missing folder is made again with `git worktree add` (G-0069)
        if word is not None:
            return word, tip
        gg.verify_tree(root, path)
        if gg.dirty(root, goal, task, tip=tip) is not None:
            return "worktree", tip
    except (gg.GitError, gg.Refused, gg.PathRefused):
        return "worktree", tip
    if not _has_merge_tool(path):
        return None, tip  # a repo without the tool pushes as before (as goalrun does)
    word, _code = _run_merge(root, when, goal, task, path, tip)
    if word is not None:
        return word, tip
    new = _merged_tip(root, branch, tip)
    return ("merge_moved", tip) if new is None else (None, new)


def _run_merge(root, when: str, goal: str, task: str, path: str, tip: str) -> tuple:
    """Run the merge tool in the task's worktree, between two entries, and resolve a conflict where both sides only add
    lines. Returns (word, the tool's exit code). Word None: the tool, or goalconflict, finished the merge."""
    if not _log(root, when, goal, task, "merge tool starts", "Merge tool runs to start: 1.", "No push has run yet."):
        return "unlogged", None
    ran, code = 0, None
    try:
        if not kill.stopped(kill.state(root)):
            ran = 1
            code = _merge_tool(path, _tool_environ())
    finally:
        recorded = _log(root, when, goal, task, "merge tool ended",
                        f"Merge tool runs: {ran}. Exit 0: {1 if code == 0 else 0}.", "No push has run yet.")
    if not ran:
        return "kill", code
    if not recorded:
        return "unlogged", code
    if code == ASK_FIRST:  # a conflict, perhaps one where both sides only add lines (G-0069 T-02)
        return goalconflict.resolve(root, goal, task, path, tip,
                                    lambda what, counts: _log(root, when, goal, task, what, counts,
                                                              "No push has run yet.")), code
    return (None if code == 0 else "merge_failed"), code


def _merged_tip(root, branch: str, tip: str):
    """The new tip of the task branch when it still holds `tip` and now holds origin/main, else None."""
    try:
        head = gg.run_git("branch_exists", root, BRANCH=branch)
        new = head.text()
        if not head.ok or not _TIP.fullmatch(new) or not gg.branch_has_tip(root, branch, tip) \
                or gg.branch_behind_origin(root, branch):
            return None
    except (gg.GitError, gg.Refused):
        return None
    return new


def _pr_number_tool(worktree: str, environ: dict, number: int):
    """The one way this module starts the PR number tool: goalrun's `_pr_number` (fixed argument list, no shell). A test replaces it."""
    from umwayi import goalrun
    return goalrun._pr_number(worktree, environ, number)


def _has_pr_number_tool(worktree: str) -> bool:
    from umwayi import goalrun
    return goalrun.has_pr_number_tool(worktree)


def _tool_environ() -> dict:
    from umwayi import goalrun  # late: the same fixed list for the merge tool and the number tool
    return goalrun.tool_environ()


def _gh_path():
    """The absolute path of `gh`, or None. It is only named in the push's credential helper; this module never starts it."""
    found = shutil.which("gh")
    return os.path.realpath(found) if found else None


def origin_repo(root):
    """`owner/name` when `origin` of the root has exactly one push URL and it is a GitHub repo, else None. Reads only. Auto publish
    (umwayi/goal.py) uses it to name the repo it asks the rules about; a bare repo on this computer, as in the tests, gives None."""
    try:
        code, out = _git([*_PREFIX, gg.real_root(root), *_URLS])
        lines = out.decode("utf-8").split("\n") if code == 0 else []
    except (gg.GitError, UnicodeDecodeError, UmwayiError):
        return None
    if len(lines) != 2 or lines[1]:
        return None
    for host in _GITHUB:
        if lines[0].startswith(host):
            repo = lines[0][len(host):]
            repo = repo[:-4] if repo.endswith(".git") else repo
            return repo if _REPO.fullmatch(repo) and not repo.endswith(".git") else None
    return None


def _origin_is(directory: str, repo: str) -> bool:
    """True if `origin` has exactly one push URL (after git's own rewrites) and it names `repo`: a GitHub URL, or a bare
    repo on this computer whose path ends in `owner/name.git`."""
    code, out = _git([*_PREFIX, directory, *_URLS])
    if code != 0:
        return False
    try:
        lines = out.decode("utf-8").split("\n")
    except UnicodeDecodeError:
        return False
    if len(lines) != 2 or lines[1]:
        return False
    url = lines[0]
    if url.startswith("/"):
        return url.endswith(f"/{repo}.git")
    return any(url in (host + repo, host + repo + ".git") for host in _GITHUB)


def _in_review(root, goal: str, task: str, branch: str) -> str | None:
    """The reviewed tip if the logbook says this task is in review on `branch` and its goal is not stopped, else None."""
    view = gs.view(root).get(goal)
    if view is None or view.stopped:
        return None
    t = view.tasks.get(task)
    if t is None or t.state != "in review" or t.branch != branch:
        return None
    return t.tip if isinstance(t.tip, str) and _TIP.fullmatch(t.tip) else None


def _log(root, when: str, goal: str, task: str, what: str, counts: str, not_done: str) -> bool:
    """One entry of ids and counts. False if it could not be written."""
    try:
        logbook.append(root, logbook.Entry(when, SOURCE, f"Goal {goal} task {task}: {what}", counts, not_done))
    except (UmwayiError, OSError):
        return False
    return True


def push(root, goal: str, task: str, repo: str, *, when: str) -> str:
    """Push the branch of one task in review. Returns one fixed word. Only `pushed` means a push that git reported as done
    and that both entries record.

    Nothing was pushed: `kill`, `name`, `state`, `moved`, `origin`, `no`, `ask`, `unlogged`, `worktree`,
    `merge_failed`, `merge_moved`, `conflict`, `conflict_no_check`, `conflict_check`.
    The push ran: `failed` (git did not report success), `unrecorded` (the entry after it could not be written, whatever
    git said)."""
    switch = kill.state(root)
    if kill.stopped(switch):
        # the result is `kill` whether or not this entry can be written
        _log(root, when, "(not read)", "(not read)", "push refused by the kill switch", "Pushes run: 0.",
             "Nothing was pushed.")
        return "kill"
    if not (isinstance(goal, str) and _GOAL.fullmatch(goal) and isinstance(task, str) and _TASK.fullmatch(task)
            and isinstance(repo, str) and _REPO.fullmatch(repo)):
        return "name"
    branch = gp.branch_name(goal, task)
    try:
        action = goalpublish.action(goal, task, repo, branch)
    except goalpublish.PublishRefused:
        return "name"
    try:
        tip = _in_review(root, goal, task, branch)
    except UmwayiError:
        return "state"  # a logbook that cannot be trusted says nothing is in review
    if tip is None:
        return "state"
    directory = gg.real_root(root)
    try:
        head = gg.run_git("branch_exists", root, BRANCH=branch)
        if not head.ok or head.text() != tip:
            return "moved"
        if not _origin_is(directory, repo):
            return "origin"
    except gg.GitError:
        return "origin"
    argv = push_argv(directory, tip, branch, gh=_gh_path())
    answer = goalpublish.decide(root, action, when, kill_state=switch)
    if answer != "yes":
        return answer if answer in ("no", "unlogged") else "ask"
    refused, pushed_tip = _merge_first(root, when, goal, task, branch, tip)
    if refused is not None:
        return refused
    if pushed_tip != tip:
        argv = push_argv(directory, pushed_tip, branch, gh=_gh_path())
    return _push_logged(root, when, goal, task, argv)


def _push_logged(root, when: str, goal: str, task: str, argv: list) -> str:
    """Run the one push between its two entries: `pushed`, `failed`, `kill`, `unlogged` or `unrecorded`."""
    if not _log(root, when, goal, task, "push attempt starts", "Branches to push: 1.", "No push has run yet."):
        return "unlogged"
    ran, done, stopped = 0, 0, False
    try:
        stopped = kill.stopped(kill.state(root))
        if not stopped:
            ran = 1
            try:
                done = 1 if _git(argv, home=True)[0] == 0 else 0
            except gg.GitError:
                done = 0
    finally:
        # also written when the push is cut off by an unexpected error
        recorded = _log(root, when, goal, task, "push attempt ended",
                        f"Pushes run: {ran}. Branches confirmed pushed: {done}.",
                        "No pull request was opened and nothing was merged.")
    if stopped:
        return "kill"
    if not recorded:
        return "unrecorded"
    return PUSHED if done else "failed"


def fetch_argv(directory: str, gh=None) -> list:
    """The argument list that brings `origin/main` up to date, and no other ref. Pure. No plus: it only moves forward."""
    if not (isinstance(directory, str) and directory.startswith("/")):
        raise ValueError("bad directory")
    return [_PREFIX[0], *credential_args(gh), *_PREFIX[1:], directory, "fetch", "--no-tags", "--recurse-submodules=no",
            "origin", "refs/heads/main:refs/remotes/origin/main"]


def merge_open(root, goal: str, task: str, repo: str, head: str, *, when: str) -> str:
    """G-0081: merge main into the branch of a published pull request that GitHub says conflicts, test it and push it.
    `head` is the head of the pull request. The branch may be ahead of the reviewed tip (the pull request number
    commit), but it must be exactly `head`, so the merge is the only thing the push adds. In this order: the kill
    switch, the task in review, the branch, `origin`, the `goal_publish` rule, the task's own unittest checks exist, a
    fetch of origin/main, the worktree, the merge tool, the checks, the push (no force).

    Returns one fixed word. `pushed`: merged, checked and pushed. Nothing was pushed: `kill`, `name`, `state`, `moved`
    (the branch is not `head`), `origin`, `no`, `ask`, `unlogged`, `fetch`, `unchanged` (the branch already holds
    origin/main), and the words of `taskqueue.CONFLICT_WHY`. `unrecorded`: the push ran and its entry was not written.
    Only `conflict_check` after a clean run of the merge tool leaves a local merge commit; every other refusal leaves
    the branch at `head`."""
    switch = kill.state(root)
    if kill.stopped(switch):
        return "kill"
    if not (isinstance(goal, str) and _GOAL.fullmatch(goal) and isinstance(task, str) and _TASK.fullmatch(task)
            and isinstance(repo, str) and _REPO.fullmatch(repo) and isinstance(head, str) and _TIP.fullmatch(head)):
        return "name"
    branch = gp.branch_name(goal, task)
    directory = gg.real_root(root)
    try:
        action = goalpublish.action(goal, task, repo, branch)
        tip = _in_review(root, goal, task, branch)
        if tip is None:
            return "state"
        local = gg.run_git("branch_exists", root, BRANCH=branch)
        if not local.ok or local.text() != head or not gg.branch_has_tip(root, branch, tip):
            return "moved"
        if not _origin_is(directory, repo):
            return "origin"
    except goalpublish.PublishRefused:
        return "name"
    except UmwayiError:
        return "state"
    answer = goalpublish.decide(root, action, when, kill_state=switch)
    if answer != "yes":
        return answer if answer in ("no", "unlogged") else "ask"
    if not goalconflict.task_checks(root, goal, task):
        return "conflict_no_check"  # asked before the merge, so the branch does not move
    try:
        if kill.stopped(kill.state(root)):
            return "kill"
        if _git(fetch_argv(directory, gh=_gh_path()), home=True)[0] != 0:
            return "fetch"
        if not gg.branch_behind_origin(root, branch):
            return "unchanged"
        path = gg.worktree_path(directory, goal, task)
        word = goalworktree.ensure(root, goal, task)
        if word is not None:
            return word
        gg.verify_tree(root, path)
        if gg.dirty(root, goal, task, tip=head) is not None:
            return "worktree"
    except (gg.GitError, gg.Refused, gg.PathRefused):
        return "worktree"
    if not _has_merge_tool(path):
        return "no_tool"
    word, code = _run_merge(root, when, goal, task, path, head)
    if word is not None:
        return word
    new = _merged_tip(root, branch, head)
    if new is None:
        return "merge_moved"
    if code == 0:  # goalconflict has run the checks itself; a merge the tool made alone is checked here
        word = _check_merge(root, when, goal, task, path, new)
        if word is not None:
            return word
    return _push_logged(root, when, goal, task, push_argv(directory, new, branch, gh=_gh_path()))


def _check_merge(root, when: str, goal: str, task: str, path: str, new: str):
    """Run the task's own checks on the merge commit `new`. None when each exits 0 and leaves the tree as it was."""
    checks = goalconflict.task_checks(root, goal, task)
    if not checks:
        return "conflict_no_check"
    if not _log(root, when, goal, task, "task check starts", f"Check runs to start: {len(checks)}.", "No push has run yet."):
        return "unlogged"
    runs, word = 0, "conflict_check"
    try:
        for argv in checks:
            if kill.stopped(kill.state(root)):
                word = "kill"
                break
            runs += 1
            if goalconflict._run_check(argv, path) != 0 or gg.dirty(root, goal, task, tip=new) is not None:
                break
        else:
            word = None
    except (gg.GitError, gg.Refused, gg.PathRefused):
        word = "conflict_check"
    finally:
        recorded = _log(root, when, goal, task, "task check ended",
                        f"Check runs: {runs}. All passed: {1 if word is None else 0}.", "No push has run yet.")
    return "unlogged" if word is None and not recorded else word


def number_pr(root, goal: str, task: str, repo: str, number: int, *, when: str) -> str:
    """After a pull request opened for this task: write its number into the task's status part, commit it as the supervisor and push
    it as a fast-forward of the same branch, so no one has to run `tools.pr_number` by hand (owner, 2026-12-09). Returns one fixed word.
    `numbered`: committed and pushed. `nothing`: the repo has no such tool or the part already holds the number. Not done: `kill`,
    `name`, `state` (the task is not in review), `moved` (the branch lost the reviewed tip), `dirty` (the worktree has a change),
    `worktree` (it could not be made or used), `no`, `ask`, `unlogged`, `tool_failed`, `commit_failed`, `path`, `origin`,
    `failed`, `unrecorded`.

    A task in review usually has no worktree (G-0061 T-02). A missing one is made again with `goalworktree.ensure`, and the one
    made here is removed again at the end, if it is clean; a worktree that was already there stays (G-0088)."""
    switch = kill.state(root)
    if kill.stopped(switch):
        return "kill"
    if not (isinstance(goal, str) and _GOAL.fullmatch(goal) and isinstance(task, str) and _TASK.fullmatch(task)
            and isinstance(repo, str) and _REPO.fullmatch(repo) and isinstance(number, int) and not isinstance(number, bool)
            and 0 < number < 10_000_000):
        return "name"
    branch = gp.branch_name(goal, task)
    try:
        tip = _in_review(root, goal, task, branch)
        if tip is None:
            return "state"
        head = gg.run_git("branch_exists", root, BRANCH=branch)
        old = head.text()
        if not head.ok or not _TIP.fullmatch(old) or not gg.branch_has_tip(root, branch, tip):
            return "moved"
        path = gg.worktree_path(gg.real_root(root), goal, task)
    except (gg.GitError, gg.Refused, gg.PathRefused):
        return "worktree"
    except UmwayiError:
        return "state"
    made = not os.path.lexists(path)
    if made:
        word = goalworktree.ensure(root, goal, task)
        if word is not None:
            return word
    try:
        return _number_in(root, goal, task, repo, number, branch, path, old, switch, when)
    finally:
        if made:
            goalworktree.remove(root, goal, task)


def _number_in(root, goal: str, task: str, repo: str, number: int, branch: str, path: str, old: str, switch, when: str) -> str:
    """The part of `number_pr` that runs in the task's worktree at `path`, whose head must be the branch tip `old`."""
    try:
        gg.verify_tree(root, path)
        found = gg.dirty(root, goal, task, tip=old)
        if found is not None:
            return "dirty" if found == "uncommitted" else "worktree"
    except (gg.GitError, gg.Refused, gg.PathRefused):
        return "worktree"
    if not _has_pr_number_tool(path):
        return "nothing"
    if not _origin_is(gg.real_root(root), repo):
        return "origin"
    try:  # the new commit holds what the repo tool produced after the rule was answered, so the rule is asked again (guide, G-0214)
        action = goalpublish.action(goal, task, repo, branch)
    except goalpublish.PublishRefused:
        return "name"
    answer = goalpublish.decide(root, action, when, kill_state=switch)
    if answer != "yes":
        return answer if answer in ("no", "unlogged") else "ask"
    if not _log(root, when, goal, task, "number tool starts", f"Number tool runs to start: 1, number {number}.", "No push has run yet."):
        return "unlogged"
    ran, code = 0, None
    try:
        if not kill.stopped(kill.state(root)):
            ran = 1
            code = _pr_number_tool(path, _tool_environ(), number)
    finally:
        recorded = _log(root, when, goal, task, "number tool ended", f"Number tool runs: {ran}. Exit 0: {1 if code == 0 else 0}.",
                        "No push has run yet.")
    if not ran:
        return "kill"
    if not recorded:
        return "unlogged"
    if code != 0:
        return "tool_failed"
    from umwayi import goalcommit
    made = goalcommit.commit_number(root, path, branch, number)
    if made is None:
        return "nothing"
    if made == "path":
        return "path"
    if made is not True:
        return "commit_failed"
    try:
        head = gg.run_git("branch_exists", root, BRANCH=branch)
        new = head.text()
        if not head.ok or not _TIP.fullmatch(new) or new == old or not gg.branch_has_tip(root, branch, old):
            return "moved"
        argv = push_argv(gg.real_root(root), new, branch, gh=_gh_path())
    except (gg.GitError, gg.Refused):
        return "moved"
    if not _log(root, when, goal, task, "number push starts", "Branches to push: 1.", "No push has run yet."):
        return "unlogged"
    done, stopped = 0, False
    try:
        stopped = kill.stopped(kill.state(root))
        if not stopped:
            try:
                done = 1 if _git(argv, home=True)[0] == 0 else 0
            except gg.GitError:
                done = 0
    finally:
        recorded = _log(root, when, goal, task, "number push ended", f"Branches confirmed pushed: {done}.",
                        "No pull request was opened and nothing was merged.")
    if stopped:
        return "kill"
    if not recorded:
        return "unrecorded"
    return "numbered" if done else "failed"
