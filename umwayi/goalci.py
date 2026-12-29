"""G-0077: the goal loop reads the CI of its one open published pull request.

`step(ctx, say, held)` does at most one thing per call:

  1. it finds the one open pull request that umwayi opened (the logbook says so) for a task in review. With no such task
     nothing is asked of GitHub; with none or more than one such pull request open nothing is read;
     (G-0090) when the head of that pull request is behind the task branch because a fix try passed, it runs
     `goal publish` for the task (`goal.publish`, only to that open pull request), once for that tip; (Q-0533) when
     the local branch is behind the pull request because of a push from outside, it fast-forwards the local branch to
     it, never when they diverged;
  2. it reads that pull request's head and the workflow runs of that exact commit. A run that is still going, runs that
     passed, or an answer that cannot be read change nothing;
  3. the first time a test shard failed for that commit, it asks GitHub to rerun the failed jobs, once. This is the only
     call here that is not a read. It is behind the `goal_publish` rule, as the reopen of a pull request is;
  4. a rerun that passes is noted as a flake;
  5. a rerun with a failed shard again starts one fix try on the task's own branch (`goalrun.run_fix_try`), with the
     names of the failing tests in its Failure line. With `repair_s` (the goal loop, G-0114) the try is cut off after
     that many seconds, or after `REPAIR_BUILDER_S` seconds when it starts a builder (muse try 5, step 8),
     says one line, and a try that does not pass leaves the task in review.

A head of the pull request on which the loop tried a main merge gets nothing here: one repair try per head.

(G-0149) `start_block(ctx)` only reads. It tells the goal loop that the pull request conflicts with main or has a failed CI
run on its head, so no new task may start.

(G-0133) Every early return that stops work on a pull request says one line with its cause, once for each cause and head
(`once`, with the memory `said` that the loop keeps beside `held`). With no published pull request in review nothing is said.

(G-0102) While `goal.repair.lock` is held, no fix try starts and no passed fix try is published; a later pass tries again.
(G-0116) The publish of a passed fix try takes `goal.repair.lock`, and the run lock when that is free. When a run holds the
run lock, it goes on only while a task other than the published one is running, so that builder is in another worktree.

What was done is kept as `ci` events in the task's event log, so a later pass and a restarted loop do not do it again.
From the run log only names that match the fixed shape of a test id are kept, never other text. Nothing here merges a
pull request, opens one or marks one ready. The one push is that of `goal publish`, under the `goal_publish` rule, and the
rerun is the one other write to GitHub.
"""

from __future__ import annotations

import contextlib
import dataclasses
import json
import re
import shutil
import time
from pathlib import Path

from umwayi import fsutil, ghwhy, goal as gl, goalfix, goalgit as gg, goallog, goalpacket as gp, goalpr, goalpublish, goalpush
from umwayi import goalrun as gr, goalstate as gs, kill, logbook
from umwayi.errors import UmwayiError

SOURCE = "umwayi goal ci"  # not "umwayi goal": those entries have the strict shapes of goalstate
MAX_LOG_BYTES = 8 * 1024 * 1024
_FAILED = ("failure", "timed_out", "startup_failure")  # G-0149: the conclusions of a run that hold back new tasks
_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}")
_SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_SHARD = re.compile(r"test \([0-9]+\.[0-9]+, shard [0-9]+/[0-9]+\)")
_STAMP = re.compile(r"^﻿?[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]+Z ?")
_RULE = "=" * 70  # the line unittest prints above each failure
_HEADER = re.compile(r"(?:FAIL|ERROR): (test[A-Za-z0-9_]{0,99}|setUpClass|tearDownClass|setUpModule|tearDownModule) "
                     r"\((tests(?:\.[A-Za-z_][A-Za-z0-9_]{0,99}){1,8})\)(?: [\[(<].*)?")


# ----------------------------------------------------------------------------------------------- GitHub


def _id(v):
    return isinstance(v, int) and not isinstance(v, bool) and 0 < v < 2 ** 53


def _argv(gh, repo, *words):
    """`gh WORDS --repo REPO`. Pure. A gh path or a repo outside its shape is a ValueError."""
    if not (isinstance(gh, str) and gh.startswith("/")):
        raise ValueError("bad gh")
    if not (isinstance(repo, str) and _REPO.fullmatch(repo)):
        raise ValueError("bad repo")
    return [gh, *words, "--repo", repo]


def head_argv(gh, repo, number):
    """Reads the state and the head of one pull request."""
    if not _id(number):
        raise ValueError("bad number")
    return _argv(gh, repo, "pr", "view", str(number), "--json", "state,headRefName,headRefOid")


def runs_argv(gh, repo, sha):
    """Reads the workflow runs of one commit."""
    if not (isinstance(sha, str) and _SHA.fullmatch(sha)):
        raise ValueError("bad commit")
    return _argv(gh, repo, "run", "list", "--commit", sha, "--limit", "30", "--json",
                 "databaseId,headSha,status,conclusion,attempt,workflowName")


def runs_api_argv(gh, repo, sha):
    """G-0593: the same runs through the REST endpoint, for a gh that does not know `run list --commit` (the image installs gh
    from apt; the flag is newer than the oldest apt gh). Needs the Actions: read permission, as `run list` does."""
    if not (isinstance(gh, str) and gh.startswith("/")):
        raise ValueError("bad gh")
    if not (isinstance(repo, str) and _REPO.fullmatch(repo) and isinstance(sha, str) and _SHA.fullmatch(sha)):
        raise ValueError("bad repo or commit")
    return [gh, "api", f"repos/{repo}/actions/runs?head_sha={sha}&per_page=30"]


def _api_rows(d):
    """The rows of `read_runs_why` from a REST answer ({"workflow_runs": [...]}), or None when it is not that shape."""
    rows = d.get("workflow_runs") if isinstance(d, dict) else None
    if not isinstance(rows, list):
        return None
    return [{"databaseId": r.get("id"), "headSha": r.get("head_sha"), "status": r.get("status"), "conclusion": r.get("conclusion"),
             "attempt": r.get("run_attempt"), "workflowName": r.get("name")} if isinstance(r, dict) else r for r in rows]


def jobs_argv(gh, repo, run):
    """Reads the jobs of one workflow run (its latest attempt)."""
    if not _id(run):
        raise ValueError("bad run")
    return _argv(gh, repo, "run", "view", str(run), "--json", "jobs")


def log_argv(gh, repo, job):
    """Reads the log of the failed steps of one job."""
    if not _id(job):
        raise ValueError("bad job")
    return _argv(gh, repo, "run", "view", "--job", str(job), "--log-failed")


def rerun_argv(gh, repo, run):
    """The one call that is not a read: rerun the failed jobs of one workflow run."""
    if not _id(run):
        raise ValueError("bad run")
    return _argv(gh, repo, "run", "rerun", str(run), "--failed")


def _ask(argv):
    """The output of one gh call as bytes, or None when it failed."""
    code, out = goalpr._gh(argv)
    return out if code == 0 else None


def _json(argv):
    out = _ask(argv)
    try:
        return None if out is None else json.loads(out.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None


def read_head(gh, repo, number, branch):
    """The head commit of the pull request when it is open and its head is the task branch, else None."""
    d = _json(head_argv(gh, repo, number))
    if not (isinstance(d, dict) and d.get("state") == "OPEN" and d.get("headRefName") == branch):
        return None
    sha = d.get("headRefOid")
    return sha if isinstance(sha, str) and _SHA.fullmatch(sha) else None


def read_runs(gh, repo, sha):
    """The newest run of each workflow of the commit, newest first, without skipped runs (a draft pull request leaves
    those), or None when the answer cannot be read. `read_runs_why` says why in one word."""
    global RUNS_WHY
    runs, RUNS_WHY = read_runs_why(gh, repo, sha)
    return runs


RUNS_LINE = ""  # G-0593: the redacted last line of gh's stderr for the last `read_runs` that failed ("" otherwise)
RUNS_WHY = ""  # G-0508: the word of the last `read_runs` ("" when it read them); a caller clears it before it asks


def runs_word():
    """The word for a `read_runs` that gave None, "unknown" when none was kept."""
    return ghwhy.kept_word(RUNS_WHY, ghwhy.UNKNOWN)


def runs_said():
    """`; gh said: LAST LINE` for the log line of a `read_runs` that failed, "" when gh said nothing."""
    return f"; gh said: {RUNS_LINE}" if RUNS_LINE else ""


def read_runs_why(gh, repo, sha):
    """G-0508: (runs, word). `runs` as `read_runs`; `word` is "" when they were read, else one fixed word: bad_call (gh or
    commit outside its shape), the word of the failed call (timeout, no_gh, permission, auth, rate_limit, not_found, field,
    network, gh_error), not_json, not_list, or bad_row. Seen live on Modal (2026-12-22, 2026-12-23): the loop said only that
    the runs could not be read while the panel read the same pull request."""
    try:
        argv = runs_argv(gh, repo, sha)
    except ValueError:
        return None, ghwhy.BAD_CALL
    global RUNS_LINE
    goalpr.LAST_WHY = ""
    RUNS_LINE = ""
    out = _ask(argv)
    api = False
    if out is None and goalpr.LAST_WHY in (ghwhy.FLAG, ghwhy.FIELD):  # G-0593: an old gh; the REST endpoint gives the same rows
        first = goalpr.LAST_LINE
        out, api = _ask(runs_api_argv(gh, repo, sha)), True
        if out is None:
            RUNS_LINE = first or goalpr.LAST_LINE
    if out is None:
        RUNS_LINE = RUNS_LINE or goalpr.LAST_LINE
        return None, ghwhy.kept_word(goalpr.LAST_WHY, ghwhy.GH_ERROR)
    try:
        d = json.loads(out.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, RecursionError):
        return None, ghwhy.NOT_JSON
    if api:
        d = _api_rows(d)
    if not isinstance(d, list):
        return None, ghwhy.NOT_LIST
    for r in d:
        if not (isinstance(r, dict) and _id(r.get("databaseId")) and _id(r.get("attempt")) and r.get("headSha") == sha
                and isinstance(r.get("status"), str) and isinstance(r.get("workflowName"), str)):
            return None, ghwhy.BAD_ROW
    newest = {}
    for r in sorted(d, key=lambda r: r["databaseId"]):
        if r.get("conclusion") != "skipped":
            newest[r["workflowName"]] = r
    return sorted(newest.values(), key=lambda r: -r["databaseId"]), ""


CUT_OFF = ("cancelled", "timed_out")


def cut_off_jobs(gh, repo, run):
    """The ids of the jobs of one run that were cut off (cancelled or timed out), of any name, or None when the answer
    cannot be read. Seen live on 2026-12-14 (pull request 414): the `node` job was cancelled after 15 minutes, `result`
    went red because of it, no test had failed, and a rerun passed. The step called it a failure outside the test
    shards and left it to the owner."""
    d = _json(jobs_argv(gh, repo, run))
    jobs = d.get("jobs") if isinstance(d, dict) else None
    if not isinstance(jobs, list) or not all(isinstance(j, dict) and isinstance(j.get("name"), str)
                                             and _id(j.get("databaseId")) for j in jobs):
        return None
    return [j["databaseId"] for j in jobs if j.get("conclusion") in CUT_OFF]


def failed_shards(gh, repo, run):
    """The ids of the failed test shard jobs of one run, or None when the answer cannot be read."""
    d = _json(jobs_argv(gh, repo, run))
    jobs = d.get("jobs") if isinstance(d, dict) else None
    if not isinstance(jobs, list) or not all(isinstance(j, dict) and isinstance(j.get("name"), str)
                                             and _id(j.get("databaseId")) for j in jobs):
        return None
    return [j["databaseId"] for j in jobs if j.get("conclusion") == "failure" and _SHARD.fullmatch(j["name"])]


def test_names(log):
    """The ids of the failing tests in a job log, each once, in order, at most `goallog.MAX_CI_NAMES`. Only the header
    line that unittest prints under its line of `=` counts, and only its test id is kept."""
    out, above = [], ""
    for line in log[-MAX_LOG_BYTES:].decode("utf-8", "replace").split("\n"):
        text = _STAMP.sub("", line.split("\t", 2)[-1].rstrip("\r"))
        m = _HEADER.fullmatch(text) if above == _RULE else None
        above = text
        if m:
            name, where = m.group(1), m.group(2)
            full = where if where.endswith("." + name) else f"{where}.{name}"
            if goallog.ci_name(full) and full not in out and len(out) < goallog.MAX_CI_NAMES:
                out.append(full)
    return out


# ----------------------------------------------------------------------------------------------- the records


def _cap_who(ctx) -> str:
    """G-0687b: the end of the cap line. With an owner the task needs the owner. In shadow mode nobody reads it: the task goes back to
    goal creation as a gap row (as `goal fix` does there, `LINE_CAP_SHADOW`) and the panel handles it."""
    if gl._shadow_run(ctx):
        return "this task builds no more by itself: the panel handles it as a gap row (cause fix_cap), nothing is asked of you."
    return "the task needs you (cause fix_cap)."


def _published(ctx):
    """[(goal, task, number, branch)] of the tasks in review, of goals that are not stopped, with a pull request that the
    logbook says umwayi opened. Reads the logbook only."""
    try:
        views = gs.view(ctx.root)
    except UmwayiError:
        return []
    out = []
    for goal in sorted(views):
        if views[goal].stopped:
            continue
        for task, tv in sorted(views[goal].tasks.items()):
            if tv.state != "in review" or tv.branch != gp.branch_name(goal, task):
                continue
            number = goalpr.own_number(ctx.root, goal, task)
            if number:
                out.append((goal, task, number, tv.branch))
    return out


def note_closed_without_merge(ctx, say, repo, mine, open_now):
    """Q-0646: the tasks of `mine` whose pull request is not open and GitHub says CLOSED (not merged) leave
    `in review`: a `pr_closed` event with the number only is recorded and the task needs the owner (reason
    `pr_closed`, under the fix try mark, which is the table's way from `in review` to `needs owner`). Says one
    line per task. Returns the entries still without a recorded close: the ones of another branch, the ones
    GitHub does not say CLOSED for, and the ones that could not be recorded. Reads GitHub through
    `goalpr.pr_state`, the same read family the main merge step uses."""
    left = []
    for goal, task, number, branch in mine:
        if branch != gp.branch_name(goal, task):
            left.append((goal, task, number, branch))
            continue
        if goalpr.pr_state(repo, number) != "CLOSED":
            left.append((goal, task, number, branch))
            continue
        try:
            with gs.lock(ctx.root):
                view = gs.view(ctx.root)
                tv = view.get(goal).tasks.get(task) if view.get(goal) is not None else None
                if tv is None or tv.state != "in review" or tv.branch != branch:
                    continue  # recorded, merged or stopped while GitHub was asked: nothing to do, and no stale line
                recorded = _close_recorded(ctx, goal, task, number)
                if recorded is None:
                    left.append((goal, task, number, branch))
                    continue
                if not recorded:
                    goallog.Writer(gs.events_path(ctx.root, goal, task), lambda: ctx.now).open().append(
                        goallog.PR_CLOSED_KIND, {"pr": number})
                gs.change_state(ctx.root, goal, task, "needs owner", "pr_closed", when=ctx.when, now=ctx.now,
                                fix_try=True, facts=[("cause", {"word": "pull_request_closed"})])  # N-40: the cause word, so the panel step reads it
        except (UmwayiError, OSError, ValueError):
            left.append((goal, task, number, branch))
            continue
        say(f"Loop: pull request #{number} was closed without being merged. Goal {goal} task {task} needs you "
            "(reason pr_closed).")
    return left


def _close_recorded(ctx, goal, task, number):
    """True when the close of `number` is already recorded since the task last entered `in review`: an earlier pass
    wrote the event and its state change then failed. None when the event log cannot be read. A close from before the
    task came back to review does not count."""
    events = _events(ctx, goal, task)
    if events is None:
        return None
    found = False
    for e in events:
        if e["kind"] == "state" and e["data"]["to"] == "in review":
            found = False
        elif e["kind"] == goallog.PR_CLOSED_KIND and e["data"]["pr"] == number:
            found = True
    return found


def _events(ctx, goal, task):
    """The events of the task, or None when the event log cannot be read."""
    path = gs.events_path(ctx.root, goal, task)
    try:
        data = fsutil.read_regular(path, goallog.MAX_LOG + goallog.MAX_LINE + 1) if path.exists() else b""
    except OSError:
        return None
    return goallog.read(data)[0]


def _done(ctx, goal, task, head):
    """The `ci` events of one head commit, or None when the event log cannot be read."""
    events = _events(ctx, goal, task)
    if events is None:
        return None
    return [e["data"] for e in events if e["kind"] == goallog.CI_KIND and e["data"]["head"] == head]


def _record(ctx, goal, task, step, pr, head, run, attempt, names=()):
    """One `ci` event, under the goal lock. A failed write raises, so nothing is done that is not recorded."""
    with gs.lock(ctx.root):
        goallog.Writer(gs.events_path(ctx.root, goal, task), lambda: ctx.now).open().append(
            goallog.CI_KIND, {"step": step, "pr": pr, "head": head, "run": run, "attempt": attempt, "names": list(names)})


def _log(ctx, goal, task, what, counts, not_done="Nothing was merged or pushed."):
    try:
        logbook.append(ctx.root, logbook.Entry(ctx.when, SOURCE, f"Goal {goal} task {task}: {what}", counts, not_done))
    except (UmwayiError, OSError):
        return False
    return True


_TASK_BRANCH = re.compile(r"umwayi/g-[a-z]?[0-9]{4,}-t-[0-9]{2}")
# Fixed words to start git where the branch is checked out: no hooks, no shell, the caller's environment only.
_LOCAL_GIT = ("git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false")


def _git_ok(argv, home=False):
    """(code, output) of one git call started like the push of `goal publish`, or (1, b"") when git could not start."""
    try:
        return goalpush._git(argv, home=home)
    except (UmwayiError, OSError):
        return 1, b""


def _ref_tip(directory, ref):
    """The commit a ref points to, or None. Reads only."""
    code, out = _git_ok([*goalpush._PREFIX, directory, "rev-parse", "--verify", "--quiet", ref])
    try:
        text = out.decode("ascii").strip()
    except (UnicodeDecodeError, ValueError):
        return None
    return text if code == 0 and _SHA.fullmatch(text) else None


def _checkout_of(directory, branch):
    """The worktree paths with `branch` checked out, or None when git could not answer. Reads only."""
    code, out = _git_ok([*goalpush._PREFIX, directory, "worktree", "list", "--porcelain"])
    if code != 0:
        return None
    try:
        text = out.decode("utf-8")
    except UnicodeDecodeError:
        return None
    here, paths = None, []
    for line in text.splitlines():
        if line.startswith("worktree "):
            here = line[len("worktree "):]
        elif line == "branch refs/heads/" + branch and here is not None:
            paths.append(here)
        elif not line.strip():
            here = None
    return paths


def _fast_forward(directory, branch, tip, remote):
    """Move the local task branch from `tip` to `remote`, or None. Only forward: in a worktree with the branch checked
    out and clean, a `merge --ff-only` there, so its files move too; with the branch checked out nowhere, an
    `update-ref` that names the old tip, so a move by another writer is refused. A dirty or busy worktree, a second
    checkout, or a move that git refuses takes nothing."""
    paths = _checkout_of(directory, branch)
    if paths is None:
        return None
    if len(paths) > 1:
        return None
    if not paths:
        if _git_ok([*goalpush._PREFIX, directory, "update-ref", f"refs/heads/{branch}", remote, tip])[0] != 0:
            return None
        return remote if _ref_tip(directory, f"refs/heads/{branch}") == remote else None
    only = paths[0]
    at = [*_LOCAL_GIT, "-C", only]
    code, out = _git_ok([*at, "status", "--porcelain=v1", "-z", "--untracked-files=all"])
    if code != 0 or out:
        return None
    if _git_ok([*at, "merge", "--ff-only", "--no-overwrite-ignore",
                f"refs/remotes/origin/{branch}"])[0] != 0:
        return None
    return remote if _ref_tip(directory, f"refs/heads/{branch}") == remote else None


def _adopt_remote_tip(root, branch, tip, head):
    """Fetch origin's copy of the task branch; when it is the head of the pull request and strictly ahead of the local
    tip, fast-forward the local branch to it. Returns the new local tip, or None when nothing was taken. It reads the
    remote and only moves the local branch forward; a branch that diverged is never taken. Seen live on 2026-12-14
    (Q-0533, pull request 420): a push from outside to the task's pull request left the local branch behind, and the
    loop only said the pull request does not have the tip."""
    if tip == head:
        return tip
    if not (isinstance(branch, str) and _TASK_BRANCH.fullmatch(branch) and isinstance(tip, str)
            and _SHA.fullmatch(tip) and isinstance(head, str) and _SHA.fullmatch(head)):
        return None
    try:
        directory = gg.real_root(root)
        argv = goalpush.fetch_branch_argv(directory, branch, goalpush._gh_path())
    except (ValueError, UmwayiError, OSError):
        return None
    if _git_ok(argv, home=True)[0] != 0:
        return None
    remote = _ref_tip(directory, f"refs/remotes/origin/{branch}")
    if remote != head or remote == tip:
        return None
    if _git_ok([*goalpush._PREFIX, directory, "merge-base", "--is-ancestor", tip, remote])[0] != 0:
        return None  # diverged (or unreadable): never take
    return _fast_forward(directory, branch, tip, remote)


# ----------------------------------------------------------------------------------------------- the start gate


_TURNS = {}


def _collapse_goal_pulls(ctx, mine):
    """One entry per combined goal pull request: (goal, last task, number, goal branch). The CI of a goal pull
    request is read once, on the goal branch; a fix try runs on the goal branch and is pushed there. Anything that
    cannot be read stays per task. Reads only."""
    from umwayi import goalcombine as _gc

    groups: dict = {}
    for goal, task, number, branch in mine:
        groups.setdefault((goal, number), []).append((task, branch))
    out = []
    for (goal, number), entries in sorted(groups.items(), key=lambda kv: kv[0][1]):
        try:
            combined = _gc.is_combined(gs.read_goal(ctx.root, goal)) and len(_gc.goal_pull_tasks(ctx.root, goal,
                                                                                                   number)) >= 2
        except (UmwayiError, OSError):
            combined = False
        if combined:
            tasks = _gc.goal_pull_tasks(ctx.root, goal, number)
            out.append((goal, tasks[-1], number, _gc.branch(goal)))
        else:
            out.extend([(goal, task, number, branch) for task, branch in entries])
    return out


def _is_goal_branch(ctx, goal, branch) -> bool:
    """True when `branch` is the goal branch of a combined goal. Reads only."""
    from umwayi import goalcombine as _gc

    try:
        return _gc.is_combined(gs.read_goal(ctx.root, goal)) and branch == _gc.branch(goal)
    except (UmwayiError, OSError, ValueError):
        return False


def one_of(root, kind, mine):
    """Q-0355: the repair steps look at one pull request in a pass. With more than one open (and `open_pull_requests`
    in umwayi.json allows that many) each pass takes the next one in turn, by number, so each is looked at; a
    scheduler gives each ready job its turn the same way. With the limit of 1, or more open than the limit, the list
    comes back as it is and the step says, as before, that it looks at none."""
    if len(mine) <= 1 or len(mine) > goalpr.open_limit(root):
        return mine
    key = (str(root), kind)
    _TURNS[key] = n = _TURNS.get(key, -1) + 1
    return [by_merge_order(root, mine)[n % len(mine)]]


def by_merge_order(root, mine):
    """Q-1373: the entries of `_published` in merge order (module order core up, then goal id, then number): `goalfiles.merge_order`. Before
    this the order was the pull request number alone, which is the order the pull requests were opened, not the order of the modules."""
    from umwayi import goalfiles  # late: goalfiles imports goalrun, and goalrun imports this module

    rank = {g: i for i, (g, _why) in enumerate(goalfiles.merge_order(root, {m[0] for m in mine}))}
    return sorted(mine, key=lambda m: (rank.get(m[0], len(rank)), m[2]))


def merge_notes(root, mine, why):
    """Q-1373: one fixed line per merge decision, said once per goal, pull request and place in the order, when pull requests of more than one
    goal are open. `why(cause, line)` says it. Reads only; never raises."""
    try:
        from umwayi import goalfiles  # late, as in by_merge_order

        order = goalfiles.merge_order(root, {m[0] for m in mine})
        if len(order) < 2:
            return
        number = {m[0]: m[2] for m in sorted(mine, key=lambda m: m[2])}
        first = None
        for goal, reason in order:
            why(f"merge_order_{goal}_{number[goal]}_{first}", goalfiles.merge_line(goal, number[goal], first, reason))
            first = first or goal
    except Exception:  # noqa: BLE001  a notice never stops the CI step
        return


class GateUnreadable(UmwayiError):
    """The start gate cannot decide: a published pull request waits but GitHub could not be read."""


def start_block(ctx):
    try:
        found = start_block_of(ctx)
    except GateUnreadable:
        return None
    return None if found is None else found[1:]


def start_block_of(ctx):
    """As `start_block`, with the goal of the pull request first: (goal, number, head, cause). Scan 1 (Q-0383): the loop
    of all goals holds back that goal only.

    G-0149: (goal, number, head, cause) when the one open published pull request holds back every new task, else None.
    It holds them back when it conflicts with main or a CI run of its head failed. Reads only. With no such pull
    request, or more than one, nothing is held back. When a published pull request waits but an answer of GitHub cannot
    be read, nothing is held back either and this raises `GateUnreadable`, so the one read of the gate is also the
    decision whether a start below is a fail open one."""
    mine = _published(ctx)  # the logbook only: with none, GitHub is asked nothing
    if not mine:
        return None
    repo = goalpush.origin_repo(ctx.root)
    gh = shutil.which("gh")
    if not repo or not gh or not gh.startswith("/"):
        raise GateUnreadable("origin or gh cannot be read")
    open_now = goalpr.open_numbers(repo)
    if open_now is None:
        raise GateUnreadable("the open pull requests could not be read")
    mine = [m for m in mine if m[2] in open_now]
    if not mine or len(mine) > max(1, goalpr.open_limit(ctx.root)):
        return None
    unreadable = False
    for goal, _task, number, branch in sorted(mine, key=lambda m: m[2]):  # Q-0355: the first that holds a start back
        if goalpr.panel_gave_to_owner(ctx.root, number):  # G-0639: the panel handed it to the owner; the owner is told once, the goal goes on
            continue
        answer, head = goalpr.merge_answer(repo, number, branch)
        if head is None:
            if answer == "unreadable":
                unreadable = True
            continue
        if answer == "conflicting":
            return goal, number, head, "conflicts with main"
        runs = read_runs(gh, repo, head)
        if runs is None:
            unreadable = True
            continue
        if any(r.get("conclusion") in _FAILED for r in runs):
            return goal, number, head, "has a failed CI run on its head"
    if unreadable:
        raise GateUnreadable("the merge answer or the CI runs could not be read")
    return None


# ----------------------------------------------------------------------------------------------- the step


def _killed(ctx):
    return kill.stopped(kill.state(ctx.root))


CI_FIRST_FILE, CI_FIRST_LOCK = ".ci-first.json", ".ci-first.lock"  # G-0702d
_CI_FIRST: dict = {}  # G-0686c (R3-07): (pull request, head) -> the monotonic time of the first look at its unfinished CI


def _shared_first_look(root, number, head):
    """G-0702d (E36-18, E36-33, e2e 36: `first looked at 416 s ago` and `251 s ago` in one second, then `0 s`, then `467 s`): the seconds since the
    FIRST look at the unfinished CI of this pull request head. One wall clock in one small file of the goals folder, read and claimed under one
    lock, so every loop process, and a process or slice that starts later, reads the same first look. None when the folder or the lock is
    unusable: the caller keeps its own process clock. Entries older than a day are dropped."""
    now = int(time.time())
    folder = Path(root) / ".umwayi" / "goals"
    try:
        if not folder.is_dir() or folder.is_symlink():
            return None
        path = folder / CI_FIRST_FILE
        with fsutil.file_lock(folder / CI_FIRST_LOCK, wait_s=3):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
            data = {k: v for k, v in (data.items() if isinstance(data, dict) else ())
                    if isinstance(v, (int, float)) and 0 <= now - v < 86400}
            key = f"{number}:{head}"
            first = data.setdefault(key, now)
            fsutil.atomic_write(path, json.dumps(data).encode("utf-8"))
    except Exception:  # noqa: BLE001  a clock that cannot be shared is the process clock
        return None
    return max(0, int(now - first))


CI_SAY_EVERY_S = 300  # G-0686c: the unfinished CI of one pull request is said again only after this many seconds

def once(say, said, cause, number, head, line):
    """Says `line` unless `said` already has this cause for this pull request and head."""
    key = (cause, number, head)
    if key not in said:
        said.add(key)
        say(line)


def numbers(mine):
    """`#7` or `#7, #8`: the pull request numbers of the entries of `_published`."""
    return ", ".join(f"#{n}" for n in sorted(m[2] for m in mine))


def step(ctx, say, held, repair_s=None, said=None):
    """One look at the CI. Returns True when a fix try or a publish ran, so the loop starts its next pass at once. `say`
    prints a line for the owner; `held` is a set the loop keeps, so a refused publish, rerun or fix try is not asked for
    again until the loop is started again. `said` is a set the loop keeps for `once`."""
    said = set() if said is None else said
    at = [None, None]  # the pull request and head being looked at, once known
    try:
        return _step(ctx, say, held, repair_s, said, at)
    except gs.GoalLockBusy:
        once(say, said, "ci_lock", *at, "CI waits: another umwayi goal command holds a goal lock.")
    except (goallog.LogWriteFailed, OSError):
        once(say, said, "ci_record", *at, "CI waits: a record could not be written or read, so nothing more was done.")
    return False


def _step(ctx, say, held, repair_s, said, at):
    if _killed(ctx):
        mine = _published(ctx)
        if mine:
            once(say, said, "ci_kill", numbers(mine), None,
                 f"CI waits: the kill switch is on or cannot be read, so nothing is done for pull request {numbers(mine)}.")
        return False
    try:
        repo = goalpush.origin_repo(ctx.root)
    except UmwayiError:
        repo = None
    mine = _published(ctx)
    if not mine:
        return False
    if not repo:
        once(say, said, "ci_origin", numbers(mine), None,
             f"CI waits: origin is not one GitHub repo that can be read, so pull request {numbers(mine)} is not looked at.")
        return False
    gh = shutil.which("gh")
    open_now = goalpr.open_numbers(repo)
    if not gh or not gh.startswith("/") or open_now is None:
        once(say, said, "ci_list", numbers(mine), None, f"CI waits: the open pull requests of {repo} could not be read.")
        return False
    published, mine = mine, [m for m in mine if m[2] in open_now]
    if not mine:
        once(say, said, "ci_not_open", numbers(published), None,
             f"CI waits: pull request {numbers(published)} of a task in review is not open on {repo}, so no CI is read.")
        return False
    mine = _collapse_goal_pulls(ctx, mine)
    merge_notes(ctx.root, mine, lambda cause, line: once(say, said, cause, numbers(mine), None, line))  # Q-1373
    mine = one_of(ctx.root, "ci", mine)
    if len(mine) != 1:
        once(say, said, "ci_two", numbers(mine), None,
             f"CI waits: more than one published pull request is open ({numbers(mine)}), so the CI of none is read.")
        return False
    goal, task, number, branch = mine[0]
    at[0] = number
    head = read_head(gh, repo, number, branch)
    if head is None:
        once(say, said, "ci_head", number, None, f"CI waits: the head of pull request #{number} could not be read.")
        return False
    at[1] = head

    def why(cause, line):
        once(say, said, cause, number, head, line)

    tip = gr.GIT.branch_tip(ctx.root, branch)
    # Seen live on 2026-12-14 (Q-0533, pull request 420): a push from outside to the task's pull request left the local
    # branch behind, and the step ended below with "does not have the tip". When the remote branch is strictly ahead
    # of the local one, it is taken here with a fast-forward, so the step reads on at the new tip. A branch that
    # diverged is never taken: the step ends as before.
    if tip != head and tip is not None:
        taken = _adopt_remote_tip(ctx.root, branch, tip, head)
        if taken is not None:
            tip = taken
            say(f"CI: pull request #{number} has the new tip of {branch} from outside, so the local branch was "
                "fast-forwarded to it.")
    merged_main = ("main", goal, task, head) in held or any(
        e["kind"] == goallog.MAIN_MERGE_KIND and e["data"]["head"] == head for e in _events(ctx, goal, task) or ())
    # Seen live on 2026-12-13 (pull request 394): a fix try passed on the task's branch after this head had its main
    # merge try, and its tip was never pushed, because the line below ended the step first. The pull request stayed in
    # conflict and held its goal. A passed fix try that waits to be published is a new head, not a second repair of
    # this one, so it is looked at first.
    unpassed = tip != head and gr.unpassed_repair(ctx.root, goal, task)
    waits = tip != head and not unpassed and _unpublished_fix(ctx, goal, task, branch, head, tip)  # read once
    if merged_main and not waits:
        # G-0114: this head had its one repair try, a main merge
        why("ci_after_merge", f"CI: pull request #{number} already had its one repair try for this head, a main merge, so its "
                              "CI is not read.")
        return False
    if tip != head:
        if unpassed:  # G-0114: what a failed try left on the branch is not published
            why("ci_tried", f"CI: the fix try of goal {goal} task {task} did not pass, so what it left on {branch} is not "
                            f"published to pull request #{number}.")
            return False
        others = [n for n in open_now if n != number]
        # Seen live on 2026-12-13: with two pull requests allowed, #397 was open beside #394 and this line refused the
        # publish of #394's passed fix try for ever. Another open pull request stops it only past the open limit.
        if waits and len(others) < goalpr.open_limit(ctx.root) and ("publish", goal, task, tip) not in held:
            return _publish_fix(ctx, say, held, said, repo, goal, task, number, branch, head, tip)
        why("ci_tip", f"CI waits: pull request #{number} does not have the tip of {branch}. Publish it with: umwayi goal "
                      f"publish {goal} {task} --repo {repo}")
        return False
    done = _done(ctx, goal, task, head)
    if done is None:
        why("ci_events", f"CI waits: the event log of goal {goal} task {task} cannot be read.")
        return False
    steps = [d["step"] for d in done]
    if "flake" in steps:
        why("ci_tried", f"CI: this head of pull request #{number} was already noted as a flake, so its CI is not read again.")
        return False
    if "no_names" in steps:
        why("ci_tried", f"CI: this head of pull request #{number} failed twice with no failing test name. That is for you.")
        return False
    # `unstarted` takes back the one `fix` before it: that try was refused before it began
    if steps.count("fix") > steps.count("unstarted"):
        why("ci_tried", f"CI: this head of pull request #{number} already had its one fix try, so no other starts.")
        return False
    rerun = next((d for d in done if d["step"] == "rerun"), None)
    refused = rerun is not None and any(d["step"] == "rerun_refused" for d in done)  # G-0639: GitHub took no rerun, none is running
    global RUNS_WHY
    RUNS_WHY = ""
    runs = read_runs(gh, repo, head)
    if runs is None:
        why("ci_runs", f"CI waits: the CI runs of pull request #{number} could not be read (reason {runs_word()}{runs_said()}).")
        return False
    if not runs:
        why("ci_no_run", f"CI waits: pull request #{number} has no CI run for its head, apart from skipped ones.")
        return False
    if any(r["status"] != "completed" for r in runs):
        # G-0686c (R3-07, e2e34 lines 672-675): the line came three times in 14 s with no check and no time. It names the runs
        # that are pending and the time since the first look, and is said again only each CI_SAY_EVERY_S, not at every pass.
        pending = sorted({str(r.get("workflowName") or "a workflow") for r in runs if r["status"] != "completed"})
        first = _CI_FIRST.setdefault((number, head), time.monotonic())
        gone = int(time.monotonic() - first)
        from umwayi import saidmemo
        shared = _shared_first_look(ctx.root, number, head)  # G-0702d (E36-18, E36-33): ONE first look for all processes, so two loops say the same age
        if shared is not None:
            gone = shared
        # G-0696a (S3-17, e2e35 lines 1581, 1582): two loop processes said it 5 s apart, each with its own first look
        if saidmemo.once(ctx.root, f"ci_going:{number}", f"{head}:{gone // CI_SAY_EVERY_S}", int(time.time())) is None:
            return False
        once(say, said, "ci_going", number, f"{head}:{gone // CI_SAY_EVERY_S}",
             f"CI waits: a CI run of pull request #{number} is not finished (pending: {', '.join(pending)}; first looked at "
             f"{gone} s ago). The panel merges it when the checks pass.")
        return False
    again = None  # the run of the rerun, once GitHub shows its new attempt
    if rerun is not None and not refused:
        again = next((r for r in runs if r["databaseId"] == rerun["run"]), None)
        if (again is not None and again["attempt"] <= rerun["attempt"]) or (
                again is None and runs[0]["databaseId"] < rerun["run"]):
            why("ci_rerun", f"CI waits: the rerun of pull request #{number} has no result yet.")
            return False
    failed = [r for r in runs if r.get("conclusion") == "failure"]
    if not failed:
        if rerun is not None and all(r.get("conclusion") == "success" for r in runs):
            seen = again or runs[0]
            _record(ctx, goal, task, "flake", number, head, seen["databaseId"], seen["attempt"])
            _log(ctx, goal, task, "CI flake noted", f"Failed test shards that passed on the rerun, pull request {number}.")
            why("ci_tried", f"CI: the rerun of pull request #{number} passed, so the failure was a flake. No fix try.")
        else:
            why("ci_no_failure", f"CI: no CI run of pull request #{number} failed, so nothing is rerun or fixed.")
        return False
    run, jobs = None, []
    for r in failed:
        jobs = failed_shards(gh, repo, r["databaseId"])
        if jobs is None:
            why("ci_jobs", f"CI waits: the jobs of pull request #{number} could not be read.")
            return False
        if jobs:
            run = r
            break
    if run is None:
        if rerun is None:  # a job that was cut off is not a failure of the work: its run is rerun once, as a shard's is
            for r in failed:
                if cut_off_jobs(gh, repo, r["databaseId"]):
                    _rerun(ctx, say, held, said, gh, repo, goal, task, number, branch, head, r,
                           what="a job of pull request #{number} was cut off (cancelled or timed out) and no shard")
                    return False
        why("ci_outside", f"CI: pull request #{number} failed outside the test shards. That is for you; nothing is rerun.")
        return False
    if rerun is None:
        if _rerun(ctx, say, held, said, gh, repo, goal, task, number, branch, head, run) is REFUSED:
            # G-0714c (E40-11: GitHub refused the rerun and the fix try waited a whole pass): no rerun runs, so the one fix try of the failed shard starts in this pass
            return _second_failure(ctx, say, held, said, gh, repo, goal, task, number, branch, head, run, jobs, repair_s)
        return False
    return _second_failure(ctx, say, held, said, gh, repo, goal, task, number, branch, head, run, jobs, repair_s)


def _unpublished_fix(ctx, goal, task, branch, head, tip):
    """True when `tip` is the reviewed tip of a passed fix try, it holds the head of the pull request (so the push is a
    fast-forward) and the loop has not published it before. Anything that cannot be read is False."""
    events = _events(ctx, goal, task)
    if events is None or goalfix.try_results(events)[-1:] != ["passed"]:
        return False
    if any(e["kind"] == goallog.FIX_PUBLISH_KIND and e["data"]["tip"] == tip for e in events):
        return False
    try:
        view = gs.view(ctx.root).get(goal)
        tv = view.tasks.get(task) if view is not None else None
        return tv is not None and tv.tip == tip and gg.branch_has_tip(ctx.root, branch, head)
    except (UmwayiError, gg.GitError, gg.Refused, ValueError):
        return False


def _publish_goal_fix(ctx, say, held, said, repo, goal, task, number, branch, head, tip):
    """G-0090 for a goal pull request: push the new tip of a passed fix try to the goal branch. Returns True when it
    ran. The number already lives in the logbook records, so nothing is restored into a status part."""
    from umwayi import goalloop  # late: goalloop imports this module
    from umwayi import goalcombine as _gc

    with goalloop._repair_locks(ctx, goal, task):
        if not _unpublished_fix(ctx, goal, task, branch, head, tip):  # another loop was there before the lock was ours
            once(say, said, "ci_taken", number, head,
                 f"CI: the fix for pull request #{number} changed before this loop could publish it, so nothing was pushed.")
            return False
        if _killed(ctx):
            say(f"CI waits: the kill switch is on or cannot be read, so the fix of goal {goal} was not pushed.")
            return False
        answer = goalpublish.decide(ctx.root, goalpublish.action(goal, task, repo, branch), ctx.when,
                                    kill_state=kill.state(ctx.root))
        if answer != "yes":
            held.add(("publish", goal, task, tip))
            say(f"CI waits: the goal_publish rule did not say Yes ({answer}), so the fix of goal {goal} was not "
                f"pushed. Publish it yourself.")
            return False
        with gs.lock(ctx.root):  # first: never a second publish of this tip
            goallog.Writer(gs.events_path(ctx.root, goal, task), lambda: ctx.now).open().append(
                goallog.FIX_PUBLISH_KIND, {"pr": number, "tip": tip})
    say(f"CI: a fix try of goal {goal} passed. Publishing it to pull request #{number}.")
    try:
        pushed = _gc.push_goal(ctx.root, goal, tip, task, when=ctx.when)
    except (UmwayiError, OSError):
        pushed = False
    if not pushed:
        say(f"CI: the fix of goal {goal} was not published. The loop does not try this tip again. Look at it yourself.")
    return True


def _publish_fix(ctx, say, held, said, repo, goal, task, number, branch, head, tip):
    """G-0090: run `goal publish` for the new tip of a passed fix try. Returns True when it ran."""
    from umwayi import goalloop  # late: goalloop imports this module

    if _is_goal_branch(ctx, goal, branch):
        return _publish_goal_fix(ctx, say, held, said, repo, goal, task, number, branch, head, tip)

    command = f"umwayi goal publish {goal} {task} --repo {repo}"
    # publish may merge main and run tests in the task's worktree, so it takes the locks of a main merge (G-0102, G-0116):
    # the repair lock, and the run lock too unless a run holds it while the builder works in another task's worktree
    with goalloop._repair_locks(ctx, goal, task):
        if not _unpublished_fix(ctx, goal, task, branch, head, tip):  # another loop was there before the lock was ours
            once(say, said, "ci_taken", number, head,
                 f"CI: the fix for pull request #{number} changed before this loop could publish it, so nothing was pushed.")
            return False
        if _killed(ctx):
            say(f"CI waits: the kill switch is on or cannot be read, so the fix of goal {goal} task {task} was not pushed.")
            return False
        # asked here first, so a refused tip is not marked as published; publish asks again
        answer = goalpublish.decide(ctx.root, goalpublish.action(goal, task, repo, branch), ctx.when,
                                    kill_state=kill.state(ctx.root))
        if answer != "yes":
            held.add(("publish", goal, task, tip))
            say(f"CI waits: the goal_publish rule did not say Yes ({answer}), so the fix of goal {goal} task {task} was "
                f"not pushed. Publish it with: {command}")
            return False
        with gr.waited_goal_lock(ctx.root, ctx.env().sleep):  # first: never a second publish of this tip
            goallog.Writer(gs.events_path(ctx.root, goal, task), lambda: ctx.now).open().append(
                goallog.FIX_PUBLISH_KIND, {"pr": number, "tip": tip})
        say(f"CI: a fix try of goal {goal} task {task} passed. Publishing it to pull request #{number}.")
        try:
            from umwayi import goalpush  # late: only a published fix restores its number
            goalpush.restore_fix_number(ctx.root, goal, task, number)
            code = gl.publish(ctx, goal, task, repo, own_only=True)
        except UmwayiError:
            code = gl.NO
    if code != gl.OK:
        say(f"CI: the fix of goal {goal} task {task} was not published. The loop does not try this tip again. When the "
            f"cause is fixed, run: {command}")
    return True


REFUSED = "refused"  # G-0714c: `_rerun` gives this when GitHub took no rerun and the refusal was recorded


def run_state_words(gh, repo, head, run):
    """G-0714c (E40-11: `run cannot be rerun; its workflow file may be broken` named no state): the state of `run` read again from GitHub in plain words: `in progress`,
    `cancelled`, `stale (a newer run N of the same workflow replaced it)`, or `completed with CONCLUSION (attempt N)`. Never raises."""
    try:
        now = read_runs(gh, repo, head)
        if now is None:
            return "its state could not be read"
        mine = next((r for r in now if r["databaseId"] == run["databaseId"]), None)
        if mine is None:
            newer = [r["databaseId"] for r in now if r["databaseId"] > run["databaseId"] and r.get("workflowName") == run.get("workflowName")]
            return f"stale (a newer run {newer[0]} of the same workflow replaced it)" if newer else "stale (it is not among the runs of this head any more)"
        if mine.get("status") != "completed":
            return f"in progress (status {mine.get('status')})"
        if mine.get("conclusion") == "cancelled":
            return "cancelled"
        return f"completed with {mine.get('conclusion') or 'no conclusion'} (attempt {mine['attempt']})"
    except Exception:  # noqa: BLE001
        return "its state could not be read"


def _rerun(ctx, say, held, said, gh, repo, goal, task, number, branch, head, run, what="a shard of pull request #{number}"):
    key = ("rerun", goal, task, head)
    if key in held:
        return  # the line with the cause was said when the key was added
    answer = goalpublish.decide(ctx.root, goalpublish.action(goal, task, repo, branch), ctx.when,
                                kill_state=kill.state(ctx.root))
    if answer != "yes":
        held.add(key)
        say(f"CI: {what.format(number=number)} failed, but the goal_publish rule did not say Yes ({answer}), so "
            "nothing was rerun.")
        return
    if not _log(ctx, goal, task, "CI rerun attempt starts", f"Runs to rerun: 1, pull request {number}."):
        once(say, said, "ci_logbook", number, head, "CI: the logbook could not be written, so nothing was rerun.")
        return
    _record(ctx, goal, task, "rerun", number, head, run["databaseId"], run["attempt"])  # first: never a second rerun
    ran, done = 0, 0
    try:
        if not _killed(ctx):
            ran = 1
            done = 1 if _ask(rerun_argv(gh, repo, run["databaseId"])) is not None else 0
    finally:
        _log(ctx, goal, task, "CI rerun attempt ended", f"Reruns asked for: {ran}. Accepted: {done}.")
    if done:
        say(f"CI: {what.format(number=number)} failed. Its failed jobs are rerun once.")
        return
    # G-0639: no rerun is running, so nothing may say "no result yet". The refusal is recorded; the next pass takes the next
    # step on its own (the one fix try of the failed shard), as a merge queue takes the next step when a retry is refused.
    if not ran:
        say(f"CI waits: the kill switch is on or cannot be read, so the rerun of pull request #{number} was not asked for.")
        return
    word = goalpr.LAST_WHY or ghwhy.GH_ERROR
    line = goalpr.LAST_LINE
    try:
        _record(ctx, goal, task, "rerun_refused", number, head, run["databaseId"], run["attempt"])
        nxt = "No rerun is running. The one fix try of the failed shard starts in this pass; nothing is asked of you."
        recorded = True
    except (UmwayiError, OSError):
        nxt, recorded = "It is not tried again.", False
    state = run_state_words(gh, repo, head, run)
    say(f"CI: GitHub did not accept the rerun of pull request #{number} (reason {word}{': ' + line if line else ''}); run {run['databaseId']} is {state}. {nxt}")
    return REFUSED if recorded else None


def _second_goal_failure(ctx, say, held, said, gh, repo, goal, task, number, branch, head, run, names,
                         repair_s):
    """The CI fix try of a goal pull request: the last combined task's builder fixes on the goal branch, the tip is
    pushed there, and the CI lane does not publish it again. Returns True when a try ran. The fix counts toward that
    task's fix cap of 3."""
    from umwayi import goalcombine as _gc

    key = ("fix", goal, task, head)
    if key in held:
        return False  # the line with the cause was said when the key was added

    def why(cause, line):
        once(say, said, cause, number, head, line)

    with gr.task_try_locks(ctx.root, goal, task), gr.goal_branch_lock(ctx.root, goal):  # G-0568: shared run lock, the task's lock, the one writer of the goal branch
        # G-0102: no try while a repair goes on. Looked at and let go, so a repair of another branch may run beside the try.
        # Busy raises before anything is recorded, so a later pass asks again.
        with gr.repair_lock(ctx.root):
            pass
        with gs.lock(ctx.root):
            gl._tamper_check(ctx)
            gl._housekeeping(ctx, holding=True, supervisor=True)
            t = gs.read_task(ctx.root, goal, task)
        stop = ("the kill switch is on or cannot be read" if _killed(ctx) else
                f"task {task} is no longer in review" if t["state"] != "in review" else
                f"goal {goal} is stopped" if gs.read_goal(ctx.root, goal)["stopped"] else None)
        if stop:
            why("ci_stop " + stop, f"CI: {stop}, so no fix try starts for pull request #{number}.")
            return False
        if not _log(ctx, goal, task, "CI fix try asked for", f"Failing test names: {len(names)}, pull request {number}."):
            why("ci_logbook", "CI: the logbook could not be written, so no fix try was started.")
            return False
        _record(ctx, goal, task, "fix", number, head, run["databaseId"], run["attempt"], names)
        env, limit = ctx.env(), contextlib.nullcontext()
        if repair_s is None:
            say(f"CI: pull request #{number} failed twice. A fix try of goal {goal} task {task} starts.")
        else:  # G-0114: a repair try says one line, at its end
            env, limit = dataclasses.replace(env, out=lambda text: None), gr.time_limit(repair_s)
        with limit:
            word, new_tip = _gc.run_combined_fix(env, goal, task, head)
            cut_s = gr.time_limit_seconds()  # step 8 (muse try 5): the limit that applied, longer with a builder
            if word == "passed" and isinstance(new_tip, str) and new_tip:
                if _gc.push_goal(ctx.root, goal, new_tip, task, when=ctx.when):
                    _gc.mark_fix_published(ctx.root, goal, task, number, new_tip, env.clock)
                else:
                    word, new_tip = "failed", "push_failed"
            started = gs.read_task(ctx.root, goal, task)["seq"] != t["seq"]
            if not started:
                held.add(key)
                _record(ctx, goal, task, "unstarted", number, head, run["databaseId"], run["attempt"])
    said.add(("ci_tried", number, head))  # each line below names how the try ended, so a later pass adds none
    if word == gr.REPAIR_CUT:
        say(f"CI: the fix try of goal {goal} task {task} was cut off after {cut_s or repair_s} seconds. This loop does "
            "not try it again. The task stays in review.")
        return started
    if not started:
        say(f"CI: no fix try of goal {goal} task {task} started ({word or 'refused'}). A restarted loop asks again.")
        return False
    if repair_s is not None and gr.unpassed_repair(ctx.root, goal, task):
        say(f"CI: the fix try of goal {goal} task {task} failed ({word or 'unknown'}). It is not tried again. The task "
            "stays in review.")
        return True
    if word == "cap":
        say(f"CI: the fix try of goal {goal} task {task} failed. The cap of {goalfix.MAX_TRIES} failed tries is "
            "reached, so " + _cap_who(ctx))
        return True
    say(f"CI: the fix try of goal {goal} task {task} ended as {word or 'unknown'}.")
    return True


def _had_fix(ctx, goal, task, head):
    steps = [d["step"] for d in _done(ctx, goal, task, head) or ()]
    return steps.count("fix") > steps.count("unstarted")


def panel_ci_failure(ctx, goal, task, number, head):
    """G-0720c (Q-1783, E47-02): the failed CI of `head` as one fix try needs it, read at the moment the panel starts that try.
    A merge queue or a CI bot gives a rejected change the failed checks together with the reviewers' words (GitHub merge queue:
    a failed required check removes the change from the queue; Zuul: the failure report names the failing jobs). Returns
    {"names", "run", "attempt"} when every run of the head is finished, a test shard failed and the log names failing tests, and
    this head has no CI fix try yet; else None. Reads only. Never raises."""
    try:
        gh = shutil.which("gh")
        repo = goalpush.origin_repo(ctx.root)
        if not gh or not gh.startswith("/") or not repo:
            return None
        runs = read_runs(gh, repo, head)
        if not runs or any(r["status"] != "completed" for r in runs):
            return None
        if _had_fix(ctx, goal, task, head):
            return None  # this head had its one CI fix try: the panel's try is told the judges' words only
        for r in [r for r in runs if r.get("conclusion") == "failure"]:
            jobs = failed_shards(gh, repo, r["databaseId"])
            names = []
            for job in jobs or ():
                log = _ask(log_argv(gh, repo, job))
                names += [n for n in test_names(log or b"") if n not in names]
            if names:
                return {"names": names[:goallog.MAX_CI_NAMES], "run": r["databaseId"], "attempt": r["attempt"]}
        return None
    except Exception:  # noqa: BLE001  a read for a packet never stops a fix try
        return None


def note_panel_fix(ctx, goal, task, number, head, found):
    """G-0720c: record the panel's fix try as the one CI fix try of `head` (a `ci` fix event with the failing test ids), so
    the packet carries them and `step` starts no second try for the same head. True when it was written."""
    try:
        if _had_fix(ctx, goal, task, head):
            return False
        _record(ctx, goal, task, "fix", number, head, found["run"], found["attempt"], found["names"])
        return True
    except (goallog.LogWriteFailed, OSError, UmwayiError, KeyError, ValueError):
        return False


def note_panel_unstarted(ctx, goal, task, number, head, found):
    """G-0720c: the panel's try did not start, so the CI step may use the one fix try of this head (as `_second_failure` does)."""
    try:
        _record(ctx, goal, task, "unstarted", number, head, found["run"], found["attempt"])
    except (goallog.LogWriteFailed, OSError, UmwayiError, KeyError, ValueError):
        pass


def _second_failure(ctx, say, held, said, gh, repo, goal, task, number, branch, head, run, jobs, repair_s):
    key = ("fix", goal, task, head)
    if key in held:
        return False  # the line with the cause was said when the key was added

    def why(cause, line):
        once(say, said, cause, number, head, line)

    from umwayi import goalloop  # late: goalloop imports this module
    if not goalloop.build_may_start(lambda line: once(say, said, "ci_nobuild", number, head, line), "fix try"):
        return False  # G-0514: no builder starts near the end of the slice; nothing is recorded, so the try is not used
    names = []
    for job in jobs:
        log = _ask(log_argv(gh, repo, job))
        if log is None:
            why("ci_log", f"CI waits: the run log of pull request #{number} could not be read.")
            return False
        names += [n for n in test_names(log) if n not in names]
    names = names[:goallog.MAX_CI_NAMES]
    if not names:
        _record(ctx, goal, task, "no_names", number, head, run["databaseId"], run["attempt"])
        _log(ctx, goal, task, "CI failed twice with no test name", f"Fix tries started: 0, pull request {number}.")
        why("ci_tried", f"CI: pull request #{number} failed twice and its log names no failing test. That is for you; no fix try.")
        return False
    if _is_goal_branch(ctx, goal, branch):
        # the goal's pull request: the fix try runs on the goal branch and is pushed there, never on a task branch
        return _second_goal_failure(ctx, say, held, said, gh, repo, goal, task, number, branch, head, run, names,
                                    repair_s)
    with gr.task_try_locks(ctx.root, goal, task):  # G-0568: as `goal fix --run`: the shared run lock and the task's own lock
        # G-0102: no try while a repair goes on. Looked at and let go, so a repair of another branch may run beside the try.
        # Busy raises before anything is recorded, so a later pass asks again.
        with gr.repair_lock(ctx.root):
            pass
        with gs.lock(ctx.root):
            gl._tamper_check(ctx)
            gl._housekeeping(ctx, holding=True, supervisor=True)
            t = gs.read_task(ctx.root, goal, task)
        stop = ("the kill switch is on or cannot be read" if _killed(ctx) else
                f"task {task} is no longer in review" if t["state"] != "in review" else
                f"goal {goal} is stopped" if gs.read_goal(ctx.root, goal)["stopped"] else None)
        if stop:
            why("ci_stop " + stop, f"CI: {stop}, so no fix try starts for pull request #{number}.")
            return False
        if not _log(ctx, goal, task, "CI fix try asked for", f"Failing test names: {len(names)}, pull request {number}."):
            why("ci_logbook", "CI: the logbook could not be written, so no fix try was started.")
            return False
        _record(ctx, goal, task, "fix", number, head, run["databaseId"], run["attempt"], names)
        env, limit = ctx.env(), contextlib.nullcontext()
        if repair_s is None:
            say(f"CI: pull request #{number} failed twice. A fix try of goal {goal} task {task} starts.")
        else:  # G-0114: a repair try says one line, at its end
            env, limit = dataclasses.replace(env, out=lambda text: None), gr.time_limit(repair_s)
        with limit:
            o = gr.run_fix_try(env, goal, task, ci_head=head)
            cut_s = gr.time_limit_seconds()  # step 8 (muse try 5): the limit that applied, longer with a builder
        started = gs.read_task(ctx.root, goal, task)["seq"] != t["seq"]
        if not started:
            held.add(key)
            _record(ctx, goal, task, "unstarted", number, head, run["databaseId"], run["attempt"])
    said.add(("ci_tried", number, head))  # each line below names how the try ended, so a later pass adds none
    if o.word == gr.REPAIR_CUT:
        say(f"CI: the fix try of goal {goal} task {task} was cut off after {cut_s or repair_s} seconds. This loop does "
            "not try it again. The task stays in review.")
        return started
    if not started:
        say(f"CI: no fix try of goal {goal} task {task} started ({o.word or 'refused'}). A restarted loop asks again.")
        return False
    if repair_s is not None and gr.unpassed_repair(ctx.root, goal, task):
        say(f"CI: the fix try of goal {goal} task {task} failed ({o.word or 'unknown'}). It is not tried again. The task "
            "stays in review.")
        return True
    if (o.state, o.reason) == ("needs owner", goalfix.CAP_CAUSE):
        own = goalfix.last_cause(gl._events(ctx, goal, task)[0])  # the try's own cause, not the cap that hides it
        if own:
            say(f"CI: the fix try of goal {goal} task {task} failed ({own}). The cap of {goalfix.MAX_TRIES} failed "
                "tries is reached, so " + _cap_who(ctx))
            return True
    say(f"CI: the fix try of goal {goal} task {task} ended as {o.state or 'unknown'} ({o.word or 'unknown'}).")
    return True


# ----------------------------------------------------------------------------------------------- shadow guard


_SHADOW_FUNC = re.compile(r"^\s*(?:async\s+def|def)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\(")
_SHADOW_CLASS = re.compile(r"^\s*class\s+([A-Za-z_][A-Za-z0-9_]*)\s*[\(:]")
_SHADOW_DIFF_MIN_REMOVED = 5


def shadow_test_names(text):
    """The test names defined in Python text, in order, each once.

    A test name is a function or method whose name starts with `test`, or a class whose name starts with `Test`.
    The match is by line, the same way the fix scope check reads removed defs. Anything that is not text reads as
    no names.
    """
    if not isinstance(text, str):
        return ()
    out, seen = [], set()
    for line in text.split("\n"):
        m = _SHADOW_FUNC.match(line)
        name = None
        if m:
            if m.group(1).startswith("test"):
                name = m.group(1)
        else:
            c = _SHADOW_CLASS.match(line)
            if c and c.group(1).startswith("Test"):
                name = c.group(1)
        if name is not None and name not in seen:
            seen.add(name)
            out.append(name)
    return tuple(out)


def shadow_is_test_path(path):
    """True when a relative path looks like a Python test file.

    A path under a `tests` or `test` folder with a `.py` name counts, as does a `.py` name that starts with
    `test_`, ends with `_test.py`, or is exactly `test.py`. Anything else reads as not a test file.
    """
    if not isinstance(path, str) or not path or path.startswith("/") or "\0" in path:
        return False
    parts = path.split("/")
    base = parts[-1]
    if not base.endswith(".py"):
        return False
    if any(seg in ("tests", "test") for seg in parts[:-1]):
        return True
    return base.startswith("test_") or base == "test.py" or base.endswith("_test.py")


def shadow_guard_file(old_text, new_text):
    """None when a new test file keeps every test name and most lines, else a reason.

    `old_text` is the old content and `new_text` the new content; None reads as empty (a deleted file). The guard
    fails first when any test name of the old text is missing from the new text, then when the new text keeps less
    than half the lines of the old text. Anything that is not text reads as pass, so only clear evidence fails.
    """
    old = "" if old_text is None else old_text
    new = "" if new_text is None else new_text
    if not isinstance(old, str) or not isinstance(new, str):
        return None
    want = shadow_test_names(old)
    have = set(shadow_test_names(new))
    for name in want:
        if name not in have:
            return f"dropped test {name}"
    old_count = len(old.splitlines())
    new_count = len(new.splitlines())
    if old_count and new_count * 2 < old_count:
        return "deleted most lines of test file"
    return None


def shadow_guard_diff(diff_text):
    """None when a unified diff keeps every test name and deletes no test file in bulk, else a reason.

    Only test paths count; a diff without file headers reads as one test file. A removed test def whose name never
    appears among the added defs fails. A test file with at least 5 removed lines and less than half as many added
    lines fails as bulk deletion, since the diff alone carries no total. Anything unreadable reads as pass.
    """
    if not isinstance(diff_text, str) or not diff_text:
        return None
    files, order = {}, []
    path, old_path, has_header = None, None, False

    def ensure(p):
        if p not in files:
            files[p] = {"added": [], "removed": [], "ac": 0, "rc": 0}
            order.append(p)
        return files[p]

    for line in diff_text.split("\n"):
        if line.startswith("diff --git "):
            path, old_path, has_header = None, None, True
            continue
        if line.startswith("--- "):
            has_header = True
            rest = line[4:].strip()
            if rest == "/dev/null":
                old_path = None
            elif rest.startswith("a/"):
                old_path = rest[2:]
            else:
                old_path = rest
            if old_path is not None and (not old_path or old_path.startswith('"')):
                old_path = ""
            continue
        if line.startswith("+++ "):
            has_header = True
            rest = line[4:].strip()
            if rest == "/dev/null":
                path = old_path
            elif rest.startswith("b/"):
                path = rest[2:]
            else:
                path = rest
            if path is not None and (not path or path.startswith('"')):
                path = ""
            if path is not None:
                ensure(path)
            continue
        if line.startswith("+") and not line.startswith("+++ "):
            if path is None and has_header:
                continue
            e = ensure(path)
            e["ac"] += 1
            e["added"].append(line[1:])
        elif line.startswith("-") and not line.startswith("--- "):
            if path is None and has_header:
                continue
            e = ensure(path)
            e["rc"] += 1
            e["removed"].append(line[1:])
    for p in order:
        if p is None:
            if has_header:
                continue
            label = ""
        elif not p:
            continue
        else:
            if not shadow_is_test_path(p):
                continue
            label = f"{p}: "
        e = files[p]
        removed_names = shadow_test_names("\n".join(e["removed"]))
        added_names = set(shadow_test_names("\n".join(e["added"])))
        for name in removed_names:
            if name not in added_names:
                return f"{label}dropped test {name}"
        if e["rc"] >= _SHADOW_DIFF_MIN_REMOVED and e["ac"] * 2 < e["rc"]:
            return f"{label}deleted most lines of test file"
    return None


def shadow_guard(old, new=None):
    """None when a change keeps every test name and most test lines, else a reason.

    Two shapes: `shadow_guard(old_text, new_text)` for one test file, and `shadow_guard(old_files, new_files)` for
    maps of path to text. With one argument the text reads as a unified diff. Use "" for a deleted file, not None:
    None as the second argument means the first argument is a diff. Only test paths count in maps and diffs; a bare
    pair of texts reads as one test file.
    """
    if new is None:
        if isinstance(old, str):
            return shadow_guard_diff(old)
        return None
    if isinstance(old, str) and isinstance(new, str):
        return shadow_guard_file(old, new)
    if isinstance(old, dict) and isinstance(new, dict):
        for p in sorted(old):
            if not shadow_is_test_path(p):
                continue
            prob = shadow_guard_file(old.get(p), new.get(p))
            if prob:
                return f"{p}: {prob}"
        return None
    return None
