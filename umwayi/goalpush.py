"""Goal publish, step 2 (docs/goal-publish-design.md, option 1): push the branch of one task that is in review. It opens no
pull request. `merge_open` (G-0081) is the goal loop's way to bring a conflicting pull request up to date with main.

`push(root, goal, task, repo, when=...)` pushes `umwayi/g-NNNN-t-NN` to `origin`, and only that. In this order:

  1. the kill switch is off (checked again just before the push);
  2. the ids and the repo are in their fixed shapes, and the branch is built from the ids, never taken from the caller;
  3. the logbook says the task is `in review` with this branch, its goal is not stopped, and the local branch is at the
     tip that was reviewed, or past it only by commits of the pull request number step (G-0093), merges of origin/main
     with nothing added by hand and the merge tool's generated files commit on such a merge (G-0129, `_past_reviewed`).
     Below, "the branch tip" is that tip of the local branch;
  4. `origin` has one push URL and it is the repo that the rules are asked about;
  5. `goalpublish.decide` says yes;
  6. (G-0043 T-02) when the task branch does not hold `origin/main`, the repo's merge tool (`python -m tools.merge_main`)
     runs in the task's worktree first (a missing worktree folder is made again first with `git worktree add` on the task
     branch, `umwayi/goalworktree.py`), between two logbook entries, if that worktree holds tools/merge_main.py. An exit
     of 3 (a conflict) goes to `umwayi/goalconflict.py` (G-0069 T-02): when both sides only add lines it keeps both, runs
     the task's own check and commits the merge. Any other exit than 0, and a conflict it does not resolve, stops here: no
     push. After it, the branch must still hold the branch tip and now hold `origin/main`, and the push sends the
     branch's new tip;
  7. (G-0087) when step 6 merged, or the branch already holds a merge of main past the reviewed tip (G-0129), each test
     file under tests/ that the approved packet lists runs once in the worktree, between two logbook entries (a file that the conflict check of step 6 already ran is not run again). The kill
     switch is looked at before and after each one. A failure stops here: no push, and the task is `failed` with one
     more failed fix try and the failing test ids for the fix loop (`needs owner`, `fix_cap`, when it is the last);
  8. a logbook entry is written (no entry, no push), the push runs, and a second entry is written.

The merge tool is started by `umwayi/goalrun.py` (`_merge_main`, through its one `_spawn`): the fixed argument list
`MERGE_ARGV` (the root's own copy of the tool, Q-0542), no shell, with the worktree as its folder. Its output is dropped.
A test file is started by `goalrun._run_test`, the same way; only test ids are kept from its output.

The push is a fixed argument list with no shell. It has no force option, and its one refspec is one commit (the reviewed
tip, the branch tip or the merge on it) and the task branch, so no `+` and no `main` can be in it. git runs through the one runner of `umwayi/goalgit.py`: a clean
environment, no hooks, a time limit, and its error output is dropped. Entries and results hold ids, counts and fixed words,
never git output or helper text.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import time

from umwayi import anyproject, fsutil, goalconflict, goaldocs, goalfix, goalgit as gg, goallog, goalpacket as gp
from umwayi import goalpublish
from umwayi import goalstate as gs, goalworktree, kill, logbook, taskqueue
from umwayi.errors import UmwayiError

ASK_FIRST = 3  # the merge tool's exit code for a conflict a command cannot judge (tools/merge_main.py)
REGEN_MESSAGE = "regenerate generated files after merging main\n"  # REGEN_COMMIT of tools/merge_main.py
REGEN_MODES = ("100644", "100755", "000000")  # a plain file, or a removed one: never a link or a submodule
TOOL_FAILED = 2  # the merge tool's exit code for a failed run, with the tree put back as it was
TEST_OK = (0, 5)  # unittest's exit codes for "passed" and "no tests ran" (Python 3.12 and later)
_MODULE = re.compile(r"tests(?:\.[A-Za-z_][A-Za-z0-9_]{0,99}){1,10}")
SOURCE = "umwayi goal publish"  # not "umwayi goal": those entries have the strict shapes of goalstate
PUSHED = "pushed"
_GOAL = re.compile(r"G-[A-Z]?[0-9]{4,6}")
_TASK = re.compile(r"T-[0-9]{2}")
_REPO = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}")
_BRANCH = re.compile(r"umwayi/g-[a-z]?[0-9]{4,6}-t-[0-9]{2}")
_TIP = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
def _tool_on(root, name) -> bool:
    """True when the project at root uses the named repo tool. Any
    doubt reads as true: today's behaviour, which uses the tool when
    the worktree holds it."""
    try:
        return anyproject.tool_enabled(root, name)
    except Exception:  # noqa: BLE001  any doubt uses the tool
        return True


def _own_empty(root, goal, task) -> bool:
    """True when the project at root wants no own files for the task.
    Any doubt reads as false: today's behaviour, which requires the
    two docs parts."""
    try:
        return len(anyproject.own_files_for(root, goal, task)) == 0
    except Exception:  # noqa: BLE001  any doubt keeps today's two
        return False


_PART_REL = re.compile(r"docs-parts/known-limits/[A-Za-z0-9][A-Za-z0-9._-]{0,100}\.md")  # one file of the limits folder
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


def _branch_re(prefix="umwayi/"):
    """The task branch pattern for a prefix. Pure."""
    return re.compile(re.escape(prefix) + r"g-[a-z]?[0-9]{4,6}-t-[0-9]{2}")


def push_argv(directory: str, tip: str, branch: str, gh=None, remote="origin", prefix="umwayi/") -> list:
    """The argument list of the push. Pure. A tip or a branch outside its shape is a ValueError. With `gh`, the push names the one
    credential helper of `credential_args`. With a remote, the push goes there instead of `origin`; with a prefix, the
    branch is checked against that prefix instead."""
    if not (isinstance(directory, str) and directory.startswith("/")):
        raise ValueError("bad directory")
    if not (isinstance(tip, str) and _TIP.fullmatch(tip)):
        raise ValueError("bad tip")
    if not (isinstance(branch, str) and _branch_re(prefix).fullmatch(branch)):
        raise ValueError("bad branch")
    if not (isinstance(remote, str) and anyproject.valid_remote(remote)):
        raise ValueError("bad remote")
    if not anyproject.valid_branch_prefix(prefix):
        raise ValueError("bad prefix")
    return [_PREFIX[0], *credential_args(gh), *_PREFIX[1:], directory, "push", "--no-follow-tags",
            "--recurse-submodules=no", remote, f"{tip}:refs/heads/{branch}"]


def _git(argv: list, home: bool = False) -> tuple:
    """The one way this module starts git. A test replaces it to see every argument list. `home` only for the push."""
    return gg._spawn(argv, home=home)


MERGE_OUTPUT_LINES = 12
MERGE_OUTPUT_CHARS = 200


def _clear_output() -> None:
    from umwayi import goalrun
    goalrun.clear_tool_output()


def merge_output_lines() -> list:
    """G-0441 (Q-1204, Q-1212): the last MERGE_OUTPUT_LINES lines of the last tool output, each scrubbed (tokens, Bearer words, home paths,
    emails: `sessionfacts._scrub`) and cut to MERGE_OUTPUT_CHARS. For the private why file only. Nothing readable gives none."""
    try:
        from umwayi import goalrun, sessionfacts
        text = goalrun.last_tool_output().decode("utf-8", "replace")
        home = os.path.expanduser("~")
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()][-MERGE_OUTPUT_LINES:]
        return [sessionfacts._scrub(ln, home, os.environ.get("USER", ""))[:MERGE_OUTPUT_CHARS] for ln in lines]
    except Exception:  # noqa: BLE001  a record about a failure never causes one
        return []


def _keep_output(root, when, goal, task, code) -> None:
    """After a merge tool exit 2 or 3: `How it ended: merge tool exit N` and the scrubbed output lines into the owner's why file (0600)."""
    try:
        from umwayi import goalwhy
        lines = merge_output_lines()
        if lines:
            goalwhy.write(root, goal, task, when, [f"How it ended: {merge_class_of(code)}"] + [f"Merge tool output: {x}" for x in lines])
    except Exception:  # noqa: BLE001
        pass


def _merge_tool(worktree: str, environ: dict):
    """The one way this module starts the merge tool: goalrun's `_merge_main` (fixed argument list, no shell). Returns its
    exit code, or None when it could not start or ran too long. A test replaces it."""
    from umwayi import goalrun  # late: only a branch behind origin/main needs it
    return goalrun._merge_main(worktree, environ)


def _has_merge_tool(worktree: str) -> bool:
    from umwayi import goalrun
    return goalrun.has_merge_tool(worktree)


def _generated_paths(root, sha: str) -> list:
    """Every path and `writes` entry of the list of generated files in the commit `sha`. ValueError, KeyError or
    TypeError for a list of another shape."""
    found = []
    for entry in json.loads(gg.generated_list(root, sha).decode("utf-8"))["files"]:
        writes = entry.get("writes", []) if isinstance(entry, dict) else None
        if not isinstance(writes, list):
            raise ValueError("bad list")
        found += [entry["path"], *writes]
    return found


def _is_regen_commit(root, sha: str, merge: str) -> bool:
    """True when the commit `sha` on the merge commit `merge` changes only files that the list of `merge` covers (as
    `covered` of tools/merge_main.py does)."""
    changed = gg.commit_changes(root, sha)
    paths = _generated_paths(root, merge)
    return bool(changed) and all(mode in REGEN_MODES and any(name == p or name.startswith(p + "/") for p in paths)
                                 for mode, name in changed)


def _past_reviewed(root, branch: str, reviewed: str, head: str):
    """Judge the commits that took `head` past the reviewed tip, along first parents. Each must be one of:

    * a commit of the number step (`number_pr`, G-0093): one parent, the supervisor as author and committer, the number
      step's whole message for this branch, and only the task's status part or the status log, as plain files;
    * a merge of main (G-0129): two parents, the second on origin/main, and the tree git's own merge of them gives;
    * the merge tool's generated files commit (G-0129): directly on such a merge, its whole message, and only files
      that the list of generated files covers.

    Returns None for anything else (any doubt is None), else True when a merge of main is among them. Reads only."""
    from umwayi import goalcommit
    try:
        aname, aemail = anyproject.commit_author(root)
    except Exception:  # noqa: BLE001  any doubt keeps today's pair
        aname, aemail = goalcommit.AUTHOR, "umwayi-os@invalid"
    pairs = {(goalcommit.AUTHOR, "umwayi-os@invalid") * 2, (aname, aemail) * 2}
    alt = "|".join(sorted({re.escape(goalcommit.AUTHOR), re.escape(aname)}))
    message = re.compile(r"(?:" + alt + r"): the number [1-9][0-9]{0,6}"
                         + re.escape(f" of the pull request of {branch}\n"))
    allowed = {goalcommit.number_part(branch), goalcommit.STATUS_LOG}
    try:
        commits = gg.past_tip(root, reviewed, head)
        if not 0 < len(commits) <= gg.MAX_PAST_TIP:
            return None
        below, merged, on_merge = reviewed, False, False  # walk up from the reviewed tip: it must end at the head
        for sha, parents, *author, text in reversed(commits):
            if not parents or parents[0] != below:
                return None
            if len(parents) == 2:
                if not (gg.on_origin_main(root, parents[1]) and gg.is_plain_merge(root, sha, *parents)):
                    return None
                merged, on_merge = True, True
            elif len(parents) == 1 and on_merge and text == REGEN_MESSAGE:
                if not _is_regen_commit(root, sha, below):
                    return None
                on_merge = False
            elif len(parents) == 1 and tuple(author) in pairs and message.fullmatch(text):
                changed = gg.commit_changes(root, sha)
                if not changed or any(mode != "100644" or path not in allowed for mode, path in changed):
                    return None
                on_merge = False
            else:
                return None
            below = sha
    except (gg.GitError, gg.Refused, ValueError, KeyError, TypeError):
        return None
    return merged if below == head else None


def _merge_first(root, when: str, goal: str, task: str, branch: str, tip: str, reviewed: str, merged: bool) -> tuple:
    """Steps 6 and 7. `tip` is the branch tip and `reviewed` the tip the logbook holds. `merged`: the branch already
    holds a merge of main past the reviewed tip, so the tests run also when the merge tool does not. Returns (word, tip
    to push). Word None: go on and push that tip. Otherwise a refusal word and
    nothing was pushed: `kill`, `worktree` (the task's worktree is missing, not clean or not at the branch tip),
    `unlogged`, `merge_failed` (the tool did not exit 0), `merge_moved` (after it the branch lost the tip or still lacks
    origin/main), `conflict`, `conflict_no_check`, `conflict_check` (goalconflict, after the tool exited 3),
    `tests_record` (the packet cannot be read after a finished merge, which stays on the local branch), and
    `tests_failed`, `tests_capped`, `tests_unrecorded` (the task's tests failed after the merge)."""
    try:
        behind = gg.branch_behind_origin(root, branch)
        if not behind and not merged:
            return _quick_first(root, when, goal, task, branch, tip, reviewed)
        path = gg.worktree_path(gg.real_root(root), goal, task)
        word = goalworktree.ensure(root, goal, task)  # a missing folder is made again with `git worktree add` (G-0069)
        if word is not None:
            return word, tip
        gg.verify_tree(root, path)
        if gg.dirty(root, goal, task, tip=tip) is not None:
            return "worktree", tip
    except (gg.GitError, gg.Refused, gg.PathRefused):
        return "worktree", tip
    new, code = tip, None
    if behind and _has_merge_tool(path) and _tool_on(root, "merge_main"):
        word, code = _run_merge(root, when, goal, task, path, tip)
        if word is not None:
            return word, tip
        new = _merged_tip(root, branch, tip)
        if new is None:
            return "merge_moved", tip
    elif not merged:
        return None, tip  # a repo without the tool pushes as before (as goalrun does)
    listed = _listed_files(root, goal, task)  # asked after the merge, so a conflict gets its own answer first
    if listed is None:
        return "tests_record", tip
    ran = set()  # a conflict check has run its modules on the merged tree already
    if code == ASK_FIRST:
        ran = {name for argv in goalconflict.task_checks(root, goal, task) for name in argv[4:]}
    modules = [m for m in test_modules(path, listed) if m not in ran]
    modules += [m for m in quick_modules(path) if m not in ran and m not in modules]  # what CI's quick job would run
    word, names = _run_tests(root, when, goal, task, path, modules)
    if word == "tests_failed":
        word = _fail_task(root, when, goal, task, branch, reviewed, new, names)
    return (word, tip) if word is not None else (None, new)


QUICK_TOOL = os.path.join("tools", "ci_plan.py")  # the repo's own CI plan, relative to the task's worktree
QUICK_NEEDS = (QUICK_TOOL, os.path.join("tools", "ci_map.json"), os.path.join("tools", "ci_shards.json"))
QUICK_MAX = 60  # more names than this are not run: the list is an early answer, not a second suite
_QUICK_LINE = re.compile(r"quick_modules=((?:[A-Za-z0-9_.]+)(?: [A-Za-z0-9_.]+)*)?")


def _has_quick_tool(worktree: str) -> bool:
    """True when the task's worktree holds the CI plan tool and its two data files as regular files."""
    import stat
    try:
        return all(stat.S_ISREG(os.lstat(os.path.join(str(worktree), name)).st_mode) for name in QUICK_NEEDS)
    except (OSError, TypeError, ValueError):
        return False


def _default_line() -> str:
    """Today's remote line: the remote and base no project file names. Pure."""
    return "%s/%s" % (anyproject.DEFAULT_REMOTE, anyproject.DEFAULT_BRANCH)


def _default_line_ref() -> str:
    """Today's remote tracking line, qualified for a ref: `refs/remotes/` and the default line. Pure."""
    return "refs/remotes/" + _default_line()


def _quick_base(worktree: str) -> str:
    """The `--base` the CI plan tool compares the worktree against: the project's own `remote/base`, or the default
    line on any doubt (then the tool answers nothing usable and the quick list stays empty). Reads only."""
    try:
        code, out = _git([*_PREFIX, worktree, "rev-parse", "--git-common-dir"])
        if code != 0:
            return _default_line()
        common = out.decode("utf-8", "replace").strip().split("\n")[0]
        here = common if os.path.isabs(common) else os.path.join(worktree, common)
        root = os.path.dirname(os.path.realpath(here))
        return "%s/%s" % (anyproject.remote(root), anyproject.default_branch(root))
    except (OSError, ValueError, UnicodeError, UmwayiError):
        return _default_line()


def _quick_tool(worktree: str, environ: dict, out: str):
    """The one way this module starts the CI plan tool (fixed argument list, no shell): it writes the plan for the
    branch against the project's own line to the file `out`. Returns its exit code, or None. A test replaces it."""
    import sys
    from umwayi import goalrun
    return goalrun._run_tool((sys.executable, "-B", "-m", "tools.ci_plan", "--event", "pull_request", "--base",
                              _quick_base(worktree), "--github-output", out), worktree, environ)


def nearby_plan(worktree: str):
    """G-0714a: the CI plan for the branch (the dict `tools/ci_plan.py` prints as `plan=`, written through its `--github-output` file), asked from the
    repo's own tool as `quick_modules` does. None when the repo has no such tool or the tool fails: the caller then treats it as FULL SUITE."""
    import tempfile
    from umwayi import nearby
    if not _has_quick_tool(worktree):
        return None
    try:
        with tempfile.TemporaryDirectory(prefix="umwayi-nearby-") as folder:
            out = os.path.join(folder, "plan")
            if _quick_tool(worktree, _tool_environ(), out) != 0:
                return None
            with open(out, encoding="utf-8") as f:
                return nearby.parse_plan(f.read(2_000_000))
    except (OSError, UnicodeDecodeError, ValueError):
        return None


def quick_modules(worktree: str) -> list:
    """Q-0437, Q-0438, Q-0415 (2026-12-14): the test modules the `quick` job of CI would run for this branch, asked from
    the repo's own `tools/ci_plan.py`, so umwayi fails a task on them before the pull request does. Pull requests 399
    and 402 were opened red on tests this list names. A commit queue runs its fast checks before it takes an entry.
    [] when the repo has no such tool, when the tool fails, or when its answer is not a list of test module names:
    then the push goes on as before. Each name must be a test file that is in the worktree."""
    import tempfile
    if not _has_quick_tool(worktree):
        return []
    try:
        with tempfile.TemporaryDirectory(prefix="umwayi-quick-") as folder:
            out = os.path.join(folder, "plan")
            if _quick_tool(worktree, _tool_environ(), out) != 0:
                return []
            with open(out, encoding="utf-8") as f:
                lines = f.read(200_000).split("\n")
    except (OSError, UnicodeDecodeError, ValueError):
        return []
    found = []
    for line in lines:
        m = _QUICK_LINE.fullmatch(line)
        if m is None:
            continue
        for module in (m.group(1) or "").split(" "):
            if (_MODULE.fullmatch(module) and module.startswith("tests.") and module not in found
                    and os.path.isfile(os.path.join(worktree, *module.split(".")) + ".py")):
                found.append(module)
    return found if len(found) <= QUICK_MAX else []


def _quick_first(root, when: str, goal: str, task: str, branch: str, tip: str, reviewed: str) -> tuple:
    """The quick list for a branch that needs no merge of main. (None, tip): go on and push. Only a root that holds the
    CI plan tool itself looks further, so a repo without it does nothing new. The task's worktree is made again when it
    is missing, as for a merge. A worktree that cannot be made, is not clean or is not at the branch tip runs nothing
    and the push goes on as before: the list is run on what will be pushed, or not at all."""
    try:
        base = gg.real_root(root)
        if not _has_quick_tool(base):
            return None, tip
        path = gg.worktree_path(base, goal, task)
        if goalworktree.ensure(root, goal, task) is not None or gg.dirty(root, goal, task, tip=tip) is not None:
            return None, tip
    except (gg.GitError, gg.Refused, gg.PathRefused, OSError, ValueError):
        return None, tip
    word, names = _run_tests(root, when, goal, task, path, quick_modules(path))
    if word == "tests_failed":
        word = _fail_task(root, when, goal, task, branch, reviewed, tip, names)
    return word, tip


def _listed_files(root, goal: str, task: str):
    """The `files` of the approved packet. Empty when there is no task file; None when it cannot be read or its hash does
    not fit, so nothing is known about the tests."""
    try:
        if not os.path.lexists(gs.goal_dir(root, goal) / f"{task}.json"):
            return ()
        t = gs.read_task(root, goal, task)
        packet = gp.packet_from_dict(t["packet"])
    except (UmwayiError, ValueError):
        return None
    return packet.files if packet.sha256() == t["sha256"] else None


def test_modules(worktree: str, files) -> list:
    """The module names of the test files (`test*.py`, as unittest finds them) that `files` lists under tests/ and that
    are in the worktree, each once. A name that ends with / is a folder and stands for every test file in it."""
    found = []
    for entry in files:
        parts = [p for p in entry.split("/") if p not in ("", ".")]
        if not parts or parts[0] != "tests" or ".." in parts:
            continue
        top = os.path.join(worktree, *parts)
        if entry.endswith("/"):
            paths = sorted(os.path.join(folder, name) for folder, _dirs, names in os.walk(top) for name in names)
        else:
            paths = [top]
        for path in paths:
            name = os.path.basename(path)
            if not (name.startswith("test") and name.endswith(".py") and os.path.isfile(path)):
                continue
            module = os.path.relpath(path, worktree)[:-3].replace(os.sep, ".")
            if _MODULE.fullmatch(module) and module not in found:
                found.append(module)
    return found


def _test_tool(module: str, worktree: str, environ: dict) -> tuple:
    """The one way this module starts a test file: goalrun's `_run_test`. A test replaces it."""
    from umwayi import goalrun
    return goalrun._run_test(module, worktree, environ)


def _failed_ids(module: str, output: bytes) -> list:
    """The ids of the failing tests of one module, from unittest's failure headers only. The module itself when none is
    named (an import error, a crash, a time limit)."""
    from umwayi import goalci  # late: goalci imports this module
    return [n for n in goalci.test_names(output) if n.startswith(module + ".")] or [module]


def _run_tests(root, when: str, goal: str, task: str, path: str, modules: list) -> tuple:
    """Run each module once. Returns (word, failing ids). Word None: all passed. Else `kill`, `unlogged` or
    `tests_failed`."""
    if not modules:
        return None, []
    if kill.stopped(kill.state(root)):
        return "kill", []
    if not _log(root, when, goal, task, "task tests start", f"Test files to run: {len(modules)}.", "No push has run yet."):
        return "unlogged", []
    runs, failed, names, stopped = 0, 0, [], False
    try:
        for module in modules:
            stopped = kill.stopped(kill.state(root))
            if stopped:
                break
            runs += 1
            code, output = _test_tool(module, path, _tool_environ())
            if code not in TEST_OK:
                failed += 1
                names += [n for n in _failed_ids(module, output) if n not in names]
        stopped = stopped or kill.stopped(kill.state(root))
    finally:
        recorded = _log(root, when, goal, task, "task tests ended", f"Test files run: {runs}. Failed: {failed}.",
                        "No push has run yet.")
    if stopped:
        return "kill", []
    if not recorded:
        return "unlogged", []
    return ("tests_failed", names[:goallog.MAX_CI_NAMES]) if failed else (None, [])


def _fail_task(root, when: str, goal: str, task: str, branch: str, tip: str, new: str, names: list) -> str:
    """Give the failure to the fix loop: one failed `fix_try` event, then `in review` to `failed` under the fix try mark,
    with the merged tip (the next try works on it) and the test ids as the state event's error. The last try of the cap
    goes to `needs owner` (`fix_cap`) instead, as a fix try does. Returns `tests_failed`, `tests_capped` or
    `tests_unrecorded`."""
    from umwayi import goalrun
    for attempt in range(goalrun.LOCK_TRIES):
        try:
            with gs.lock(root):
                return _record_failure(root, when, goal, task, branch, tip, new, names)
        except gs.GoalLockBusy:
            time.sleep(goalrun.LOCK_WAIT_S)
        except (UmwayiError, OSError, ValueError):
            break
    return "tests_unrecorded"


def _record_failure(root, when: str, goal: str, task: str, branch: str, tip: str, new: str, names: list) -> str:
    if _in_review(root, goal, task, branch) != tip or gs.read_task(root, goal, task)["state"] != "in review":
        return "tests_unrecorded"
    now = int(time.time())
    path = gs.events_path(root, goal, task)
    data = fsutil.read_regular(path, goallog.MAX_LOG + goallog.MAX_LINE + 1) if path.exists() else b""
    try_n = goalfix.try_count(goallog.read(data)[0])
    goallog.Writer(path, lambda: now).open().append(
        goalfix.FIX_TRY_KIND, {"try_n": try_n, "result": "failed", "cause": "check_failed"})
    capped = try_n >= goalfix.MAX_TRIES
    state, reason = gp.reason_for(goalfix.CAP_CAUSE if capped else "check_failed")
    advice = (f"Goal {goal} task {task}: {goalfix.MAX_TRIES} fix tries failed, so umwayi tries no more. Read the task and "
              "its branch, then decide. Answering this queue item starts nothing.") if capped else None
    gs.change_state(root, goal, task, state, reason, when=when, now=now, branch=branch, tip=new, fix_try=True,
                    facts=[("cause", {"word": goalfix.CAP_CAUSE if capped else "check_failed"})], not_done="nodiff",
                    error=goallog.publish_line(names), recommendation=advice)
    if not capped:
        return "tests_failed"
    try:
        taskqueue.add_gap(root, goal, task, goalfix.CAP_CAUSE, when)  # G-0053: the third failed try names its gap
    except (UmwayiError, OSError):
        pass  # the task has ended; the row is a reminder only
    return "tests_capped"


_MERGE_CLASS = ["not run"]  # G-0434: how the last merge tool run ended, one fixed phrase (never text of the tool)


def merge_class_of(code) -> str:
    """One fixed phrase for how the merge tool ended: `merge tool exit N`, or `could not start or timed out` when it gave
    no exit code at all (it did not start, ran too long, or the repair time limit was out)."""
    if isinstance(code, int) and not isinstance(code, bool) and 0 <= code <= 255:
        return f"merge tool exit {code}"
    return "could not start or timed out"


def merge_class() -> str:
    """How the last merge tool run of this process ended; `not run` when none ran."""
    return _MERGE_CLASS[0]


def _run_merge(root, when: str, goal: str, task: str, path: str, tip: str) -> tuple:
    """Run the merge tool in the task's worktree, between two entries, and resolve a conflict where both sides only add
    lines. Returns (word, the tool's exit code). Word None: the tool, or goalconflict, finished the merge."""
    if not _log(root, when, goal, task, "merge tool starts", "Merge tool runs to start: 1.", "No push has run yet."):
        return "unlogged", None
    ran, code = 0, None
    _MERGE_CLASS[0] = "not run"
    _clear_output()
    try:
        if not kill.stopped(kill.state(root)):
            ran = 1
            code = _merge_tool(path, _tool_environ())
            _MERGE_CLASS[0] = merge_class_of(code)
    finally:
        recorded = _log(root, when, goal, task, "merge tool ended",
                        f"Merge tool runs: {ran}. Exit 0: {1 if code == 0 else 0}.", "No push has run yet.")
    if not ran:
        return "kill", code
    if not recorded:
        return "unlogged", code
    if code in (2, 3):
        _keep_output(root, when, goal, task, code)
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
        remote = anyproject.remote(root)
        code, out = _git([*_PREFIX, gg.real_root(root), "remote", "get-url", "--push", "--all", remote])
        lines = out.decode("utf-8").split("\n") if code == 0 else []
    except (gg.GitError, UnicodeDecodeError, UmwayiError, ValueError):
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
    """True if the remote has exactly one push URL (after git's own rewrites) and it names `repo`: a GitHub URL, or a bare
    repo on this computer whose path ends in `owner/name.git`. The remote is the project's own, or `origin`. False on any
    doubt, including a project file that cannot be read."""
    try:
        remote = anyproject.remote(directory)
    except ValueError:
        return False
    code, out = _git([*_PREFIX, directory, "remote", "get-url", "--push", "--all", remote])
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
    `merge_failed`, `merge_moved`, `conflict`, `conflict_no_check`, `conflict_check`, `tests_record`, `tests_failed`,
    `tests_capped`, `tests_unrecorded`.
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
    branch = gg.task_branch(goal, task, anyproject.branch_prefix(root))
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
    remote = anyproject.remote(root)
    try:
        head = gg.run_git("branch_exists", root, BRANCH=branch)
        current = head.text()
        if not head.ok or not _TIP.fullmatch(current):
            return "moved"
        merged = False if current == tip else _past_reviewed(root, branch, tip, current)
        if merged is None:
            return "moved"
        if not _origin_is(directory, repo):
            return "origin"
    except gg.GitError:
        return "origin"
    argv = push_argv(directory, current, branch, gh=_gh_path(), remote=remote,
                     prefix=anyproject.branch_prefix(root))
    answer = goalpublish.decide(root, action, when, kill_state=switch)
    if answer != "yes":
        return answer if answer in ("no", "unlogged") else "ask"
    refused, pushed_tip = _merge_first(root, when, goal, task, branch, current, tip, merged)
    if refused is not None:
        return refused
    if pushed_tip != current:
        argv = push_argv(directory, pushed_tip, branch, gh=_gh_path(), remote=remote,
                         prefix=anyproject.branch_prefix(root))
    return _push_logged(root, when, goal, task, argv)


def _push_logged(root, when: str, goal: str, task: str, argv: list) -> str:
    """Run the one push between its two entries: `pushed`, `failed`, `kill`, `unlogged` or `unrecorded`. Before it, the
    owner's blocklist (G-0256, umwayi/blocklist.py): `blocklist`, `blocklist_missing` or `blocklist_unread` push nothing."""
    from umwayi import blocklist
    tip = argv[-1].split(":", 1)[0] if argv else ""
    word, found = blocklist.refusal(gg.real_root(root), tip, lambda a: gg._spawn(a))
    if word is not None:
        _log(root, when, goal, task, "push refused by the blocklist check",
             f"Pushes run: 0. Entries of the blocklist found: {found}. Word: {word}.", "Nothing was pushed.")
        return word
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


def fetch_argv(directory: str, gh=None, remote="origin", base="main") -> list:
    """The argument list that brings `origin/main` up to date, and no other ref. Pure. No plus: it only moves forward.
    With a remote and a base, the fetch brings the project's own line up to date instead."""
    if not (isinstance(directory, str) and directory.startswith("/")):
        raise ValueError("bad directory")
    if not anyproject.valid_remote(remote):
        raise ValueError("bad remote")
    if not anyproject.valid_default_branch(base):
        raise ValueError("bad base")
    return [_PREFIX[0], *credential_args(gh), *_PREFIX[1:], directory, "fetch", "--no-tags", "--recurse-submodules=no",
            remote, f"refs/heads/{base}:refs/remotes/{remote}/{base}"]


def fetch_branch_argv(directory: str, branch: str, gh=None, remote="origin", prefix="umwayi/") -> list:
    """The argument list that brings origin's copy of one task branch up to date, and no other ref. Pure. No plus:
    it only moves forward, so a forced push from outside is never taken by the fetch itself. With a remote and a
    prefix, the fetch goes to the project's own remote and checks the branch against its prefix."""
    if not (isinstance(directory, str) and directory.startswith("/")):
        raise ValueError("bad directory")
    if not (isinstance(branch, str) and _branch_re(prefix).fullmatch(branch)):
        raise ValueError("bad branch")
    if not anyproject.valid_remote(remote):
        raise ValueError("bad remote")
    if not anyproject.valid_branch_prefix(prefix):
        raise ValueError("bad prefix")
    return [_PREFIX[0], *credential_args(gh), *_PREFIX[1:], directory, "fetch", "--no-tags", "--recurse-submodules=no",
            remote, f"refs/heads/{branch}:refs/remotes/{remote}/{branch}"]


def merge_open(root, goal: str, task: str, repo: str, head: str, *, when: str) -> str:
    """G-0081: merge main into the branch of a published pull request that GitHub says conflicts, test it and push it.
    `head` is the head of the pull request. The branch may be ahead of the reviewed tip (the pull request number
    commit), but it must be exactly `head`, so the merge is the only thing the push adds. In this order: the kill
    switch, the task in review, the branch, `origin`, the `goal_publish` rule, the task's own unittest checks exist, a
    fetch of origin/main, the worktree, the merge tool, the checks, the push (no force). When the merge tool fails and
    the number of the task's own known-limits part is taken, `_merge_renumbered` frees it and runs the tool once more.

    Returns one fixed word. `pushed`: merged, checked and pushed. Nothing was pushed: `kill`, `name`, `state`, `moved`
    (the branch is not `head`), `origin`, `no`, `ask`, `unlogged`, `fetch`, `unchanged` (the branch already holds
    origin/main), `timeout` (G-0114: too little of the repair time limit is left to push), and the words of
    `taskqueue.CONFLICT_WHY`. `unrecorded`: the push ran and its entry was not written.
    Only `timeout` and `conflict_check` after a clean run of the merge tool leave a local merge commit; every other
    refusal leaves the branch at `head`."""
    switch = kill.state(root)
    if kill.stopped(switch):
        return "kill"
    if not (isinstance(goal, str) and _GOAL.fullmatch(goal) and isinstance(task, str) and _TASK.fullmatch(task)
            and isinstance(repo, str) and _REPO.fullmatch(repo) and isinstance(head, str) and _TIP.fullmatch(head)):
        return "name"
    branch = gg.task_branch(goal, task, anyproject.branch_prefix(root))
    directory = gg.real_root(root)
    remote = anyproject.remote(root)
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
        if _git(fetch_argv(directory, gh=_gh_path(), remote=remote,
                           base=anyproject.default_branch(root)), home=True)[0] != 0:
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
    if not _has_merge_tool(path) or not _tool_on(root, "merge_main"):
        return "no_tool"
    word, code = _run_merge(root, when, goal, task, path, head)
    if word == "merge_failed" and code == TOOL_FAILED:  # the tool put the tree back
        word, code = _merge_renumbered(root, when, goal, task, branch, path, head)
    if word is not None:
        return word
    new = _merged_tip(root, branch, head)
    if new is None:
        return "merge_moved"
    if code == 0:  # goalconflict has run the checks itself; a merge the tool made alone is checked here
        word = _check_merge(root, when, goal, task, path, new)
        if word is not None:
            return word
    from umwayi import goalrun  # late, as above
    left = goalrun.time_left()
    if left is not None and left < gg.GIT_TIMEOUT:
        return "timeout"  # G-0114: a push may take that long, so none starts that could pass the limit
    return _push_logged(root, when, goal, task, push_argv(directory, new, branch, gh=_gh_path(), remote=remote,
                                                          prefix=anyproject.branch_prefix(root)))


def _own_number_taken(path: str, own: str, ref=None) -> bool:
    """True when the known-limits part `own` (a path in the worktree `path`) has a number that another part also has, in
    the worktree or on the default line. Reads only. With a ref, that line is read instead of the default line."""
    parts, _problems = goaldocs.parse_dir(path, "limits")
    number = next((p.number for p in parts if p.rel == own), None)
    if number is None:
        return False
    if any(p.number == number for p in parts if p.rel != own):
        return True
    return _number_on_main(path, number, own, ref or _default_line_ref())


def limit_number_clash(root, ref: str, paths) -> bool:
    """True when a known-limits part among `paths`, as it is at the commit `ref`, carries a number that another part on
    origin/main also carries. Reads only, in the root's own repository; False on any doubt (a ref or a part that cannot
    be read, no number).

    Seen live on 2026-12-14, five times in one day: two pull requests each took the next free number on their own
    branch (404 and 405 took 422; 407, 410 and 411 took 425). git sees no conflict, because each wrote its own file, so
    GitHub said MERGEABLE, each was green alone, and after both were merged the docs build of main was refused and
    every open pull request turned red. A commit queue tests an entry against the tip it will land on; this is the
    cheap form of that for the one clash that kept happening. The goal loop treats such a pull request as one that
    conflicts with main (`goalloop`), and the panel's merge step refuses it (`deploy/panelstep.py`), until main is
    merged into it, which gives the part the next free number."""
    if not (isinstance(ref, str) and _TIP.fullmatch(ref)):
        return False
    try:
        directory = gg.real_root(root)
        on_main = "refs/remotes/%s/%s" % (anyproject.remote(root), anyproject.default_branch(root))
        for rel in paths or ():
            if not (isinstance(rel, str) and rel.startswith(goaldocs.LIMITS_DIR + "/") and rel.endswith(".md")
                    and _PART_REL.fullmatch(rel)):
                continue
            code, data = _git([*_PREFIX, directory, "cat-file", "blob", f"{ref}:{rel}"])
            if code != 0:
                continue
            try:
                number = goaldocs.read_limits_part(os.path.basename(rel), data).number
            except goaldocs.PartError:
                continue
            if number is not None and _number_on_main(directory, number, rel, on_main):
                return True
    except (UmwayiError, OSError, ValueError):
        return False
    return False


def limits_parts_of(root, ref: str) -> list:
    """The known-limits parts that the commit `ref` holds and origin/main does not: the parts its pull request adds.
    Reads only; [] on any doubt."""
    if not (isinstance(ref, str) and _TIP.fullmatch(ref)):
        return []
    try:
        remote = anyproject.remote(root)
        base = anyproject.default_branch(root)
        code, out = _git([*_PREFIX, gg.real_root(root), "diff", "--name-only", "-z", "--diff-filter=A", "--no-renames",
                          f"refs/remotes/{remote}/{base}", ref, "--", goaldocs.LIMITS_DIR])
    except (UmwayiError, OSError, ValueError):
        return []
    if code != 0:
        return []
    return [rel for rel in out.decode("utf-8", "replace").split("\0") if _PART_REL.fullmatch(rel)]


def _number_on_main(path: str, number: int, own: str, ref=None) -> bool:
    """True when a known-limits part on the default line other than `own` has `number` in its header. Reads only.
    With a ref, that line is read instead of the default line."""
    ref = ref or _default_line_ref()
    code, out = _git([*_PREFIX, path, "grep", "-l", "-z", "-e", f"^number: {number}$", ref, "--",
                      goaldocs.LIMITS_DIR])
    if code != 0:
        return False
    for found in out.split(b"\0"):
        ref, _, rel = found.decode("utf-8", "replace").partition(":")
        if not rel or rel == own:
            continue
        code, data = _git([*_PREFIX, path, "cat-file", "blob", f"{ref}:{rel}"])
        try:  # only the header counts: the same words in a body take no number
            if code == 0 and goaldocs.read_limits_part(os.path.basename(rel), data).number == number:
                return True
        except goaldocs.PartError:
            pass
    return False


def _commit_without_number(path: str, own: str, branch: str) -> bool:
    """Take the number line out of the header of the part `own` and commit that one file as the supervisor."""
    from umwayi import goalcommit
    full = os.path.join(path, own)
    if os.path.realpath(full) != full:
        return False
    header, blank, body = fsutil.read_regular(full, goaldocs.MAX_PART_BYTES + 1).partition(b"\n\n")
    header = b"\n".join(line for line in header.split(b"\n") if not line.startswith(b"number: "))
    with open(full, "wb") as f:
        f.write(header + blank + body)
    message = f"{goalcommit.AUTHOR}: a new number for the known-limits part of {branch}"
    return _git([*goalcommit._PREFIX, path, "commit", "--no-verify", "--quiet", "--message", message, "--", own])[0] == 0


def _move_back(path: str, head: str) -> None:
    """Put the task's worktree, clean before the renumbering, and its branch back at `head`. `reset --keep`, no force."""
    for words in (("restore", "--worktree", "--", "."), ("merge", "--abort"),
                  ("restore", "--source=HEAD", "--staged", "--worktree", "--", "."), ("reset", "--quiet", "--keep", head)):
        try:
            _git([*_PREFIX, path, *words])
        except gg.GitError:
            pass


def _merge_renumbered(root, when: str, goal: str, task: str, branch: str, path: str, head: str) -> tuple:
    """After the merge tool failed at `head`: when the number of the task's own known-limits part is taken, commit that
    part without its number and run the tool once more, whose docs build gives the next free one. No other part is
    written by this step. Returns (word, the tool's exit code), as `_run_merge`. A word means the branch is at `head`."""
    own = f"{goaldocs.LIMITS_DIR}/{goal}-{task}.md"
    failed = ("merge_failed", TOOL_FAILED)
    try:
        ref = "refs/remotes/%s/%s" % (anyproject.remote(root), anyproject.default_branch(root))
        if gg.dirty(root, goal, task, tip=head) is not None or not _own_number_taken(path, own, ref):
            return failed
    except (gg.GitError, gg.Refused, gg.PathRefused):
        return failed
    if kill.stopped(kill.state(root)):
        return "kill", TOOL_FAILED
    if not _log(root, when, goal, task, "limits part renumbering starts", "Parts to renumber: 1.", "No push has run yet."):
        return "unlogged", TOOL_FAILED
    merged = False
    try:
        if not _commit_without_number(path, own, branch):
            return failed
        base = gg.run_git("branch_exists", root, BRANCH=branch).text()
        word, code = _run_merge(root, when, goal, task, path, base)
        if word is None and _merged_tip(root, branch, base) is None:
            word = "merge_moved"
        merged = word is None
        return word, code
    except (gg.GitError, gg.Refused, OSError):
        return failed
    finally:
        if not merged:
            _move_back(path, head)


def push_resolved(root, goal: str, task: str, repo: str, head: str, new: str, *, when: str) -> str:
    """G-0127: check and push the merge `new` that a fix try resolved by hand on top of `head`, the head of the pull
    request. In this order: the kill switch, the goal, the branch, `origin`, the `goal_publish` rule, the task's own
    checks on the merge, the push (no force). Returns one fixed word, `pushed` or a refusal of `merge_open`. The caller
    holds the run lock and the task is running its fix try."""
    switch = kill.state(root)
    if kill.stopped(switch):
        return "kill"
    branch = gg.task_branch(goal, task, anyproject.branch_prefix(root))
    directory = gg.real_root(root)
    remote = anyproject.remote(root)
    try:
        action = goalpublish.action(goal, task, repo, branch)
        if gs.read_goal(root, goal)["stopped"]:
            return "state"
        local = gg.run_git("branch_exists", root, BRANCH=branch)
        if not local.ok or local.text() != new or not gg.branch_has_tip(root, branch, head):
            return "moved"
        if not _origin_is(directory, repo):
            return "origin"
        path = gg.worktree_path(directory, goal, task)
    except goalpublish.PublishRefused:
        return "name"
    except (gg.GitError, gg.Refused, gg.PathRefused):
        return "worktree"
    except UmwayiError:
        return "state"
    answer = goalpublish.decide(root, action, when, kill_state=switch)
    if answer != "yes":
        return answer if answer in ("no", "unlogged") else "ask"
    word = _check_merge(root, when, goal, task, path, new)
    if word is not None:
        return word
    from umwayi import goalrun  # late, as above
    left = goalrun.time_left()
    if left is not None and left < gg.GIT_TIMEOUT:
        return "timeout"
    return _push_logged(root, when, goal, task, push_argv(directory, new, branch, gh=_gh_path(), remote=remote,
                                                          prefix=anyproject.branch_prefix(root)))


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


def restore_fix_number(root, goal: str, task: str, number: int) -> bool:
    """Muse try 5 step 13 (2026-12-15, Q-0579): when a fix is pushed to an open pull request (fix_publish), the
    status part of the task must say the number of that pull request. A fix builder that wrote it back to `pr: none`
    is set to the number again the way `number_pr` wrote it when the pull request was opened: the repo's own number
    tool runs in the task's worktree and its commit holds the status part and the rebuilt status log. True when the
    part now holds the number (already or by this commit), False otherwise. Reads and writes only the task's worktree
    and branch; never pushes."""
    from umwayi import goalcommit  # late: only a published fix needs it
    try:
        if not (isinstance(number, int) and not isinstance(number, bool) and 0 < number < 10_000_000):
            return False
        branch = gg.task_branch(goal, task, anyproject.branch_prefix(root))
        path = gg.worktree_path(gg.real_root(root), goal, task)
    except (UmwayiError, ValueError, TypeError):
        return False
    if _own_empty(root, goal, task):
        return True  # a project with no own files: the number step does nothing and says so
    if not _tool_on(root, "pr_number"):
        return False
    made = not os.path.lexists(path)
    if made:
        try:
            if goalworktree.ensure(root, goal, task) is not None:
                return False
        except (gg.GitError, gg.Refused, gg.PathRefused, UmwayiError, OSError, ValueError):
            return False
    try:
        try:
            gg.verify_tree(root, path)
        except (gg.GitError, gg.Refused, gg.PathRefused, UmwayiError, OSError, ValueError):
            return False
        if not _has_pr_number_tool(path):
            return False
        try:
            old = gg.run_git("branch_exists", root, BRANCH=branch).text()
        except (gg.GitError, gg.Refused):
            return False
        try:
            if gg.dirty(root, goal, task, tip=old) is not None:
                return False
        except (gg.GitError, gg.Refused, gg.PathRefused):
            return False
        if _pr_number_tool(path, _tool_environ(), number) != 0:
            return False
        made_commit = goalcommit.commit_number(root, path, branch, number)
        if made_commit is None:
            return True
        return made_commit is True
    finally:
        if made:
            try:
                goalworktree.remove(root, goal, task)
            except (gg.GitError, gg.Refused, gg.PathRefused, UmwayiError, OSError):
                pass


def number_pr(root, goal: str, task: str, repo: str, number: int, *, when: str) -> str:
    """After a pull request opened for this task: write its number into the task's status part, commit it as the supervisor and push
    it as a fast-forward of the same branch, so no one has to run `tools.pr_number` by hand (owner, 2026-12-09). Returns one fixed word.
    `numbered`: committed and pushed. `nothing`: the repo has no such tool, the project wants no own files or turned
    the tool off, or the part already holds the number. Not done: `kill`,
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
    branch = gg.task_branch(goal, task, anyproject.branch_prefix(root))
    if _own_empty(root, goal, task):
        return "nothing"  # a project with no own files: the number step does nothing and says so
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
    if not _has_pr_number_tool(path) or not _tool_on(root, "pr_number"):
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
