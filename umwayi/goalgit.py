"""Goal orchestration (W9.6b): the git commands umwayi runs, the worktree of a task, and the path checks.

This is the only place git is started for a goal. It holds the whole list of the 18 argument lists (design.md "The git
commands"), `run_git`, the pure `worktree_path`, `check_path` (the one check that `agent run --workdir` and
`agent check --workdir` also use), the `leftover`, `dirty` and `stale` checks, the cap of eight worktrees and the
lifecycle: make, verify, remove an unused one, remove after merged, and the plan's.

Rules this module keeps (requirements W9.R8.1 and W9.R8.9 to W9.R8.16):

* Argument lists only, never a shell, no network. Every list begins with the same words (`-c core.hooksPath=/dev/null`,
  `-c core.fsmonitor=false`, `-C DIR`) and runs with a clean environment (`GIT_CONFIG_GLOBAL=/dev/null` and the rest).
* Three writes exist in `COMMANDS`: `worktree add -b`, `worktree add --detach` and `worktree remove`. Each appears
  once. A fourth, `worktree add PATH BRANCH` of an existing task branch (`make_fix`), is the one entry of
  `FIX_COMMANDS`. `PUBLISH_COMMANDS` holds two reads of `goal publish` and no write. Two more reads, the tip of
  `origin/main` and the fork point of a task branch from `main`, are the two entries of `MAIN_COMMANDS`. The rename
  of a refused task branch to a kept name (`rename_kept`: `kept_create`, then `kept_drop_old`) and the read that finds
  the first free kept name are the entries of `KEPT_COMMANDS`. No list holds push, merge, rebase, pull, fetch, reset,
  clean, checkout, switch, branch, tag, stash, commit, prune, lock, move, repair, --force or -f, except the one list of
  `PRUNE_COMMANDS` (G-0520: `worktree prune`, run by `prune_missing` only). There is no force
  flag anywhere. The rename drops the old name only while it still points at the recorded tip, and only after the
  kept name was made at that tip (the old value of zeros refuses a kept name that is already there); a drop that
  fails removes the kept name again only while it still points at the same tip (`kept_undo`). Every commit stays
  reachable from some ref at every step: a kept branch is never counted as a leftover, and never pushed.
* A name or a path that enters a list matches a fixed pattern first. A path comes only from `worktree_path` and passes
  `check_path`. Nothing here reads a name from text.
* Nothing here changes the owner's working copy: no list touches HEAD, the index or a file of the root, and the
  reads of a worktree run with `GIT_OPTIONAL_LOCKS=0`.

Standard library only (`goalstate` is imported inside the one function that reads task files).
"""

from __future__ import annotations

import os
import posixpath
import re
import select
import signal
import stat
import subprocess
import time
from dataclasses import dataclass

from umwayi import anyproject
from umwayi import goalpacket as gp
from umwayi.errors import UmwayiError, UsageError

GIT_TIMEOUT = 20.0  # seconds, for every list
OUTPUT_CAP = 1_000_000  # bytes of output, for every list
MAX_WORKTREES = 8  # the cap on disk use (KNOWN-LIMITS 229)
MAX_PATH = 4096
SUFFIX = "-worktrees"
ROOT_MODE = 0o700

_GOAL = re.compile(r"G-[A-Z]?[0-9]{4,}")
_TASK = re.compile(r"T-[0-9]{2}")
_NAME = re.compile(r"g-[a-z]?[0-9]{4,}-(?:t-[0-9]{2}|plan)")
_BRANCH = re.compile(r"umwayi/g-[a-z]?[0-9]{4,}-t-[0-9]{2}")
_SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")

# What a refusal says. Fixed sentences: they never hold a path or text of an answer, and never a branch, except
# the branch-only leftover below, which names the one branch left. Every other leftover keeps the old words.
SENTENCES = {
    "stale": "main is behind origin/main: update main, then answer",
    "leftover": "a worktree, branch or folder of this task is left over, or the worktree root is full: remove it "
                "with git worktree remove, then answer",
    "no_branch": "the task branch does not exist: check the task, then answer",
    "dirty": "the worktree is not clean, or its tip moved: look at it, then answer",
    "config": "the worktree could not be made or checked: check the repo and the worktree root, then answer",
}
# G-0687b (e2e34 fixes): the same reasons in shadow mode, where no person reads the line and nobody answers. The panel and the sweep clear
# each one; the words name no command for a person. `SENTENCES` stays for a run with an owner.
SHADOW_SENTENCES = {
    "stale": "main is behind the remote main: the next start brings main up first, nothing is asked of you",
    "leftover": "a worktree, branch or folder of this task is left over, or the worktree root is full: the sweep and the panel clear it, "
                "nothing is asked of you",
    "no_branch": "the task branch does not exist: the panel checks the task, nothing is asked of you",
    "dirty": "the worktree is not clean, or its tip moved: the panel looks at it, nothing is asked of you",
    "config": "the worktree could not be made or checked: the panel checks the repo and the worktree root, nothing is asked of you",
}
PATH_SENTENCE = ("agent: --workdir takes only a worktree that umwayi made under its worktree root. "
                 "Nothing was started.")


class GitError(UmwayiError):
    """git could not be run or gave more than the cap. Treated as `config` by the callers."""


class Refused(UmwayiError):
    """A start or a step that stops with `needs owner`. `reason` is stale, leftover, dirty or config; `found` lists
    what is left over, as (kind, text) pairs, for the queue row."""

    def __init__(self, reason: str, found=()):
        found = tuple(found)
        if reason == "leftover" and len(found) == 1 and found[0][0] == "task-branch":
            # Muse try 6, fix 2: only a branch is left, so the line names the branch and says what to do with a
            # branch (`git branch -d`, which refuses a branch that holds unmerged work), not with a worktree. A
            # worktree, a folder, or anything more keeps the old words above.
            super().__init__(f"the branch {found[0][1]} of this task is left over: remove it with "
                             f"git branch -d {found[0][1]}, then answer")
        else:
            super().__init__(SENTENCES[reason])
        self.reason = reason
        self.found = found

    def panel_text(self) -> str:
        """G-0687b: the words of this refusal for a run with no person (shadow mode). A branch-only leftover keeps its branch name."""
        if self.reason == "leftover" and len(self.found) == 1 and self.found[0][0] == "task-branch":
            return f"the branch {self.found[0][1]} of this task is left over: the sweep and the panel clear it, nothing is asked of you"
        return SHADOW_SENTENCES[self.reason]


class PathRefused(UsageError):
    """`--workdir` or a worktree path was refused. Exit 64 at the command line. The message never echoes the path.
    `reason` is `path` (not a worktree umwayi made) or `config` (the worktree root is a link, a file or too wide)."""

    def __init__(self, reason: str = "path"):
        super().__init__(PATH_SENTENCE)
        self.reason = reason


# ------------------------------------------------------------------------------------------------ the list

# DIR is "root" (the umwayi root, a git work tree) or "tree" (the worktree of a task). {BRANCH}, {BASE}, {TIP}, {SHA}
# and {PATH} are filled after their pattern (or check_path) passed; every other word is a literal.
COMMANDS = {
    "is_repo": ("root", ("rev-parse", "--is-inside-work-tree"), False),
    "has_main": ("root", ("rev-parse", "--verify", "--quiet", "refs/heads/main"), False),
    "base": ("root", ("rev-parse", "refs/heads/main"), False),
    "has_origin_main": ("root", ("rev-parse", "--verify", "--quiet", "refs/remotes/origin/main"), False),
    "behind_origin": ("root", ("rev-list", "--count", "refs/heads/main..refs/remotes/origin/main"), False),
    "branch_exists": ("root", ("rev-parse", "--verify", "--quiet", "refs/heads/{BRANCH}"), False),
    "worktree_list": ("root", ("worktree", "list", "--porcelain", "-z"), False),
    "worktree_add": ("root", ("worktree", "add", "-b", "{BRANCH}", "{PATH}", "{BASE}"), True),
    "worktree_add_detached": ("root", ("worktree", "add", "--detach", "{PATH}", "{BASE}"), True),
    "worktree_remove": ("root", ("worktree", "remove", "{PATH}"), True),
    "toplevel": ("tree", ("rev-parse", "--show-toplevel"), False),
    "common_dir": ("tree", ("rev-parse", "--git-common-dir"), False),
    "head": ("tree", ("rev-parse", "HEAD"), False),
    "status": ("tree", ("status", "--porcelain=v1", "-z", "--untracked-files=all"), False),
    "count_ahead": ("tree", ("rev-list", "--count", "{BASE}..HEAD"), False),
    "changed": ("tree", ("diff", "--name-status", "-z", "--no-ext-diff", "--no-renames", "{BASE}", "HEAD"), False),
    "is_ancestor": ("root", ("merge-base", "--is-ancestor", "{TIP}", "refs/heads/main"), False),
    "commit_exists": ("root", ("cat-file", "-e", "{SHA}^{commit}"), False),
}
WRITES = tuple(name for name, (_, _, writes) in COMMANDS.items() if writes)
# The fix try's one write (G-0033 T-02, docs/goal-fix-loop-design.md part 2): a worktree of an existing task branch,
# checked out at its tip. No -b (it never makes a branch) and no --detach (it is never at main or a bare commit). It is
# kept apart from COMMANDS, the design.md list of 18, so that list stays word for word. `run_git` runs both.
FIX_COMMANDS = {
    "worktree_add_existing": ("root", ("worktree", "add", "{PATH}", "{BRANCH}"), True),
}
# The reads of `goal publish`. G-0043 T-02: does the task branch hold origin/main, and does it still hold the
# reviewed tip after the merge tool ran. G-0093 T-01: the commits after the reviewed tip (id, parents, author,
# committer, whole message) and the files one of them changed, with no replace ref and no hidden submodule. Reads only.
# Kept apart from COMMANDS for the same reason as FIX_COMMANDS. `past_tip` follows first parents only, so a merge of main
# is one commit of the branch and the commits it brings from main are not listed.
MAX_PAST_TIP = 20  # more commits than this after the reviewed tip are never accepted
PUBLISH_COMMANDS = {
    "past_tip": ("root", ("--no-replace-objects", "log", "--first-parent", "--no-show-signature", "--encoding=UTF-8",
                          f"--max-count={MAX_PAST_TIP + 1}", "--format=%H%x00%P%x00%an%x00%ae%x00%cn%x00%ce%x00%B%x00",
                          "{TIP}..{SHA}"), False),
    "commit_changes": ("root", ("--no-replace-objects", "diff-tree", "-r", "-z", "--no-renames", "--no-commit-id",
                                "--ignore-submodules=none", "{SHA}"), False),
    "branch_has_origin_main": ("root", ("merge-base", "--is-ancestor", "refs/remotes/origin/main", "refs/heads/{BRANCH}"),
                               False),
    "branch_has_tip": ("root", ("merge-base", "--is-ancestor", "{TIP}", "refs/heads/{BRANCH}"), False),
}
# Two more reads, kept apart from COMMANDS for the same reason as FIX_COMMANDS. The tip of `refs/remotes/origin/main`
# as of the last fetch (muse try 6, step 8: the loop fetches before it compares, as the merge itself does) and the
# fork point of a task branch from the local `main` (muse try 6, step 17: a pull request counts its files from its
# base branch, not from the older base the task started from). Reads only.
MAIN_COMMANDS = {
    "origin_main_tip": ("root", ("rev-parse", "--verify", "refs/remotes/origin/main"), False),
    "fork_point": ("root", ("merge-base", "refs/heads/main", "refs/heads/{BRANCH}"), False),
}
# The read of `merge_commit`: every commit reachable from the local `main`, newest first, with its full hash and subject.
# Reads only; it moves no ref and touches no index or work tree. Kept apart from COMMANDS for the same reason as
# FIX_COMMANDS.
MERGE_COMMIT_COMMANDS = {
    "main_subjects": ("root", ("--no-replace-objects", "log", "--no-show-signature", "--encoding=UTF-8",
                               "--format=%H%x00%s", "refs/heads/main", "--"), False),
}
# G-0129 T-01: the reads that judge a merge of main and a generated files commit after the reviewed tip. Is a commit on
# origin/main, the tree of a commit, the tree git's own merge of two commits gives (`merge-tree` may add loose objects; it
# moves no ref and touches no index or work tree) and the list of generated files as a commit holds it.
GENERATED_LIST = "tools/generated_files.json"
STOPPED_COMMANDS = {
    "on_origin_main": ("root", ("--no-replace-objects", "merge-base", "--is-ancestor", "{SHA}",
                                "refs/remotes/origin/main"), False),
    "tree_of": ("root", ("--no-replace-objects", "rev-parse", "--verify", "--quiet", "{SHA}^{tree}"), False),
    "merge_tree": ("root", ("--no-replace-objects", "merge-tree", "--write-tree", "--no-messages", "{TIP}", "{SHA}"),
                   False),
    "generated_list": ("root", ("--no-replace-objects", "cat-file", "blob", "{SHA}:" + GENERATED_LIST), False),
}
# The one read of a resumed stale task (G-0091): the builder's own diff, up to its recorded commit and not up to the head,
# which may hold a merge of main by now. Kept apart from COMMANDS for the same reason as FIX_COMMANDS.
RESUME_COMMANDS = {
    "changed_between": ("root", ("diff", "--name-status", "-z", "--no-ext-diff", "--no-renames", "{BASE}", "{TIP}"), False),
}
# The one read of a fix try that follows the reject word tests_missing: the whole diff of the try's branch, with no
# context lines, so the lines it added to and took out of each test file can be told apart. Kept apart from COMMANDS for
# the same reason as FIX_COMMANDS. Reads only.
FIX_TEST_COMMANDS = {
    "fix_diff": ("tree", ("diff", "--unified=0", "--no-ext-diff", "--no-renames", "--no-color", "--no-textconv",
                          "{BASE}", "HEAD"), False),
    # G-0523: the changes of tracked files in a tree that is not clean, as a patch that `git apply` takes (binary files too),
    # saved before the tree is made again. Reads only. Untracked files are not in it; the caller copies them.
    "dirty_diff": ("tree", ("diff", "--binary", "--no-ext-diff", "--no-renames", "--no-color", "--no-textconv", "HEAD"), False),
}
# The writes and reads of a goal combine (muse try 6, step 18): cut the goal branch at the tip of main and merge each
# task branch into it in task order, all without checking anything out. merge-tree writes the result tree (it moves no
# ref and touches no index or work tree), commit-tree makes the merge commit from the two parents with the fixed
# message, and update-ref moves only the goal branch, creating it only when it is absent (the old value of zeros
# refuses a branch that is already there) and otherwise only when it still holds the tip the merge started from:
# never a rebase, never a force push. {GOALBRANCH} is umwayi/g-NNNN, from the goal id only; {GOAL} and {TASK} name
# the merge commit, from the ids only. The recheck (point 4) and the fix (points 4 and 6) run in a worktree of the
# goal branch at the plan path (`goal_worktree`, like the fix try's own write but on the goal branch); it is removed
# with the existing `worktree_remove` when the recheck is done. Kept apart from COMMANDS for the same reason as
# FIX_COMMANDS.
COMBINE_COMMANDS = {
    "goal_worktree": ("root", ("worktree", "add", "{PATH}", "{GOALBRANCH}"), True),
    "goal_tip": ("root", ("rev-parse", "--verify", "refs/heads/{GOALBRANCH}"), False),
    "goal_main_commit": ("root", ("commit-tree", "{SHA}", "-p", "{TIP}", "-p", "{BASE}",
                                  "-m", "Merge origin/main into {GOALBRANCH}"), True),
    "goal_exists": ("root", ("rev-parse", "--verify", "--quiet", "refs/heads/{GOALBRANCH}"), False),
    "goal_create": ("root", ("update-ref", "refs/heads/{GOALBRANCH}", "{TIP}",
                             "0000000000000000000000000000000000000000"), True),
    "branch_tip": ("root", ("rev-parse", "--verify", "refs/heads/{BRANCH}"), False),
    "merge_base": ("root", ("merge-base", "{SHA}", "{TIP}"), False),
    "combine_tree": ("root", ("--no-replace-objects", "merge-tree", "--write-tree", "--no-messages",
                            "--merge-base", "{BASE}", "{SHA}", "{TIP}"), False),
    "changed_names": ("root", ("diff", "--name-only", "--no-renames", "{BASE}", "{TIP}"), False),
    "merge_commit": ("root", ("commit-tree", "{SHA}", "-p", "{TIP}", "-p", "{BASE}",
                              "-m", "Combine {GOAL} {TASK}"), True),
    "goal_move": ("root", ("update-ref", "refs/heads/{GOALBRANCH}", "{TIP}", "{SHA}"), True),
    # G-0569: the restack of a pending in-review task branch onto the tip it now stacks on; moves only while the branch
    # still holds the tip the merge started from, never forced
    "restack_move": ("root", ("update-ref", "refs/heads/{BRANCH}", "{TIP}", "{SHA}"), True),
}
# The rename of a refused task branch (muse try 6, fix 2, Q-0639, Q-0640, repair: Q-0642): on the start of a task
# the owner answered yes whose branch sits at its recorded base while main does not hold that base (refused work),
# the task's own branch is moved to the first free kept name `umwayi/kept/<goal>-<task>-<N>`, so the task builds again
# from the start on a fresh branch from main. `kept_create` makes the kept name at the tip only when no ref of that
# name exists (the old value of zeros, as `goal_create` passes it); `kept_drop_old` removes the old name only while
# it still points at the same tip (as `goal_move` passes its old tip); `kept_undo` removes the kept name again only
# while it still points at the same tip, when the drop fails. `kept_free` reads whether a kept name is taken, and
# reads the kept tip back after the create. Every commit stays reachable from some ref at every step. A kept branch
# is never counted as a leftover of a task (no check here matches the `umwayi/kept/` prefix), never pushed. Kept
# apart from COMMANDS for the same reason as FIX_COMMANDS.
KEPT_COMMANDS = {
    "kept_free": ("root", ("rev-parse", "--verify", "--quiet", "refs/heads/{KEPT}"), False),
    "kept_create": ("root", ("update-ref", "refs/heads/{KEPT}", "{TIP}",
                             "0000000000000000000000000000000000000000"), True),
    "kept_drop_old": ("root", ("update-ref", "-d", "refs/heads/{BRANCH}", "{TIP}"), True),
    "kept_undo": ("root", ("update-ref", "-d", "refs/heads/{KEPT}", "{TIP}"), True),
}
# G-0520 (owner yes, 2026-12-23): the one prune. `git worktree prune` has no path option, so it drops every record whose folder is
# gone. `prune_missing` runs it only when the task's own record is the ONLY one whose folder is gone, the folder is absent, the
# record is not locked and the kill switch is off; the caller allows it once per task. It deletes no branch and no folder. This is
# the only list that holds the word `prune`, and no other module starts it. Kept apart from COMMANDS for the same reason as FIX_COMMANDS.
PRUNE_COMMANDS = {
    "worktree_prune": ("root", ("worktree", "prune"), True),
}
# G-0708 (CI of PR 575): the one read of a plain file in a commit, for `files_on_main` (moved here from goal.py, which may not start a program).
FILE_COMMANDS = {
    "file_in_commit": ("root", ("cat-file", "-e", "{SHA}:{FILE}"), False),
    # N-43 (audit 5, B1): the blob of a plain file in a commit, and on the tip of a task branch. Two reads; equal blobs mean equal content.
    "blob_in_commit": ("root", ("rev-parse", "--verify", "--quiet", "{SHA}:{FILE}"), False),
    "blob_on_branch": ("root", ("rev-parse", "--verify", "--quiet", "refs/heads/{BRANCH}:{FILE}"), False),
    # N44 (R2): where a task branch left main, to tell a branch that changed its files from one that never touched them.
    "merge_base_branch": ("root", ("merge-base", "{SHA}", "refs/heads/{BRANCH}"), False),
    # n55 (N2): the merge commits between a branch tip and main (`M P1 P2 ...` a line each), to find the commit that merged the tip with a merge commit.
    "merge_parents": ("root", ("rev-list", "--parents", "--merges", "--ancestry-path", "{TIP}..{SHA}"), False),
}
_FILE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./+@=,-]{0,199}")
_PREFIX = ("git", "-c","core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-C")
_GOALBRANCH = re.compile(r"umwayi/g-[a-z]?[0-9]{4,6}")
_KEPT = re.compile(r"umwayi/kept/g-[a-z]?[0-9]{4,}-t-[0-9]{2}-[1-9][0-9]*")
_PATTERNS = {"BRANCH": _BRANCH, "BASE": _SHA, "TIP": _SHA, "SHA": _SHA, "GOALBRANCH": _GOALBRANCH,
             "GOAL": _GOAL, "TASK": _TASK, "KEPT": _KEPT, "FILE": _FILE}


def _names(root=None):
    """(remote, base) for the project at root: its umwayi.json entries, or today's values with no root. A present but
    unreadable file, or a value outside its shape, raises ValueError with the fixed line."""
    if root is None:
        return anyproject.DEFAULT_REMOTE, anyproject.DEFAULT_BRANCH
    return anyproject.remote(root), anyproject.default_branch(root)


def _prefix(root=None):
    """The task branch prefix for the project at root: its umwayi.json entry, or today's value with no root. A present
    but unreadable file, or a value outside its shape, raises ValueError with the fixed line."""
    if root is None:
        return anyproject.DEFAULT_BRANCH_PREFIX
    return anyproject.branch_prefix(root)


def _substitute(words, remote: str, base: str) -> tuple:
    """The command words for a remote or base outside today's values: `origin` and `main` take the project's own
    names. Pure. Today's values read back unchanged."""
    out = []
    for w in words:
        w = w.replace("refs/remotes/origin/main", "refs/remotes/" + remote + "/" + base)
        w = w.replace("refs/heads/main", "refs/heads/" + base)
        w = w.replace("origin/main", remote + "/" + base)
        out.append(w)
    return tuple(out)


def _branch_re(prefix="umwayi/"):
    """The task branch pattern for a prefix. Pure."""
    return re.compile(re.escape(prefix) + r"g-[a-z]?[0-9]{4,}-t-[0-9]{2}")


def _goalbranch_re(prefix="umwayi/"):
    """The goal branch pattern for a prefix. Pure."""
    return re.compile(re.escape(prefix) + r"g-[a-z]?[0-9]{4,6}")


def _kept_re(prefix="umwayi/"):
    """The kept branch pattern for a prefix. Pure."""
    return re.compile(re.escape(prefix) + r"kept/g-[a-z]?[0-9]{4,}-t-[0-9]{2}-[1-9][0-9]*")


def _fix_branch_re(prefix="umwayi/"):
    """The task branch pattern with its groups, for a prefix. Pure."""
    return re.compile(re.escape(prefix) + r"g-([a-z]?[0-9]{4,})-t-([0-9]{2})")


def _patterns_for(root=None) -> dict:
    """The parameter patterns: today's statics with no root or a default prefix, else the project's own prefix."""
    if root is None:
        return _PATTERNS
    prefix = _prefix(root)
    if prefix == anyproject.DEFAULT_BRANCH_PREFIX:
        return _PATTERNS
    return {"BRANCH": _branch_re(prefix), "BASE": _SHA, "TIP": _SHA, "SHA": _SHA,
            "GOALBRANCH": _goalbranch_re(prefix), "GOAL": _GOAL, "TASK": _TASK, "KEPT": _kept_re(prefix), "FILE": _FILE}


def git_env(environ=None) -> dict:
    """The environment of every list: the program path and nothing else of the caller's, plus the fixed words."""
    environ = os.environ if environ is None else environ
    return {"PATH": environ.get("PATH", "/usr/bin:/bin"), "LC_ALL": "C", "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0",
            "GIT_ATTR_NOSYSTEM": "1"}


_TOKEN_NAMES = ("GH_TOKEN", "GITHUB_TOKEN")


def spawn_env(home: bool = False, environ=None) -> dict:
    """`git_env`, plus `HOME` when `home` is True. Only the push of `goal publish` asks for it, so that the one credential helper
    it names (`gh auth git-credential`) finds the owner's own `gh` config. No other name of the caller's environment is added."""
    environ = os.environ if environ is None else environ
    env = git_env(environ)
    if home and environ.get("HOME", "").startswith("/"):
        env["HOME"] = environ["HOME"]
    if home:
        # G-0350: on Modal the owner's sign-in is the GH_TOKEN of the Secret `umwayi-github`, not a `gh` config file. The
        # credential helper (`gh auth git-credential`) reads it from the environment of git, so the push and the fetch
        # that use `home` pass the two names `gh` reads, and nothing else. A value is passed as it is, never read or logged.
        for name in _TOKEN_NAMES:
            value = environ.get(name)
            if isinstance(value, str) and value and "\n" not in value and "\x00" not in value:
                env[name] = value
        if any(name in env for name in _TOKEN_NAMES):
            # G-0338 point 2: a hook could read the token, so git gets no hooks folder whatever the argument list says: the
            # same setting as the `-c core.hooksPath=/dev/null` of `_PREFIX`, now also in the environment of git itself.
            env.update({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "core.hooksPath", "GIT_CONFIG_VALUE_0": "/dev/null"})
    return env


def _command(name: str, root=None) -> tuple:
    """The entry of `COMMANDS`, `FIX_COMMANDS`, `PUBLISH_COMMANDS`, `MAIN_COMMANDS`, `MERGE_COMMIT_COMMANDS`,
    `STOPPED_COMMANDS`, `RESUME_COMMANDS`, `FIX_TEST_COMMANDS`, `COMBINE_COMMANDS` or `KEPT_COMMANDS` for `name`.
    ValueError for any other name. With a root, the words name the project's own remote and base; with no root, or a
    default config, they are today's words."""
    entry = None
    if isinstance(name, str):
        if name in COMMANDS:
            entry = COMMANDS[name]
        elif name in FIX_COMMANDS:
            entry = FIX_COMMANDS[name]
        elif name in PUBLISH_COMMANDS:
            entry = PUBLISH_COMMANDS[name]
        elif name in MAIN_COMMANDS:
            entry = MAIN_COMMANDS[name]
        elif name in MERGE_COMMIT_COMMANDS:
            entry = MERGE_COMMIT_COMMANDS[name]
        elif name in STOPPED_COMMANDS:
            entry = STOPPED_COMMANDS[name]
        elif name in RESUME_COMMANDS:
            entry = RESUME_COMMANDS[name]
        elif name in FIX_TEST_COMMANDS:
            entry = FIX_TEST_COMMANDS[name]
        elif name in COMBINE_COMMANDS:
            entry = COMBINE_COMMANDS[name]
        elif name in KEPT_COMMANDS:
            entry = KEPT_COMMANDS[name]
        elif name in PRUNE_COMMANDS:
            entry = PRUNE_COMMANDS[name]
        elif name in FILE_COMMANDS:
            entry = FILE_COMMANDS[name]
    if entry is None:
        raise ValueError("unknown git command")
    if root is None:
        return entry
    remote, base = _names(root)
    if (remote, base) == (anyproject.DEFAULT_REMOTE, anyproject.DEFAULT_BRANCH):
        return entry
    kind, words, writes = entry
    return kind, _substitute(words, remote, base), writes


def argv_for(name: str, directory: str, _root=None, **params) -> list:
    """The argument list of one command. Pure when `_root` is left out. A parameter that does not match its pattern is
    a ValueError, and so is a missing, extra or unknown one. `PATH` must be given as a string; `run_git` checks it with
    `check_path` first. With `_root`, the words and the branch patterns are the project's own."""
    words = _command(name, _root)[1]
    patterns = _patterns_for(_root)
    if not isinstance(directory, str) or not directory.startswith("/") or "\x00" in directory:
        raise ValueError("bad directory")
    wanted = {m for w in words for m in re.findall(r"\{([A-Z]+)\}", w)}
    if set(params) != wanted:
        raise ValueError("wrong parameters")
    out = []
    for w in words:
        for key in wanted:
            if "{" + key + "}" in w:
                value = params[key]
                if key == "PATH":
                    ok = isinstance(value, str) and value.startswith("/") and "\x00" not in value \
                        and "\n" not in value and 0 < len(value) <= MAX_PATH
                else:
                    ok = isinstance(value, str) and patterns[key].fullmatch(value) is not None
                if not ok:
                    raise ValueError("bad " + key)
                w = w.replace("{" + key + "}", value)
        out.append(w)
    return [*_PREFIX, directory, *out]


@dataclass(frozen=True)
class GitResult:
    code: int
    out: bytes
    cut: bool = False  # G-0488: a bounded read gave more than the cap; `out` holds the first part only

    @property
    def ok(self) -> bool:
        return self.code == 0

    def text(self) -> str:
        """The output as one line of text without its final newline, or "" if it is not text."""
        try:
            t = self.out.decode("utf-8")
        except UnicodeDecodeError:
            return ""
        return t[:-1] if t.endswith("\n") else t


def _spawn(argv: list, home: bool = False, bounded: bool = False) -> tuple:
    """Run one argument list: no shell, a clean environment (with `HOME` only when `home`), 20 seconds, 1 MB. Returns (code, output).
    More than the cap is a GitError, unless `bounded`: then git is stopped, the first 1 MB comes back with code 0 and the
    caller says it was cut (`_spawn_cut`)."""
    try:
        proc = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                env=spawn_env(home), cwd=os.sep, start_new_session=True)
    except OSError:
        raise GitError("git could not be started") from None
    buf = bytearray()
    deadline = time.monotonic() + GIT_TIMEOUT
    fd = proc.stdout.fileno()

    def kill():
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            proc.kill()
        proc.wait()

    try:
        while True:
            left = deadline - time.monotonic()
            if left <= 0:
                kill()
                raise GitError("git did not answer in time")
            ready, _, _ = select.select([fd], [], [], min(left, 0.5))
            if not ready:
                continue
            chunk = os.read(fd, 65536)
            if not chunk:
                break
            buf += chunk
            if len(buf) > OUTPUT_CAP:
                kill()
                if bounded:
                    return _CUT, bytes(buf[:OUTPUT_CAP])
                raise GitError("git gave more output than the cap")
        proc.wait(timeout=max(deadline - time.monotonic(), 0.1))
    except subprocess.TimeoutExpired:
        kill()
        raise GitError("git did not end in time") from None
    finally:
        proc.stdout.close()
    return proc.returncode, bytes(buf)


_CUT = -1000  # the code `_spawn` gives a bounded read that was cut at the cap

# G-0488: the reads whose answer may be longer than the cap on a real run (a tree full of untracked files, a diff that holds
# a merge of main). Each is cut at the cap and flagged (`GitResult.cut`); each caller says what a cut answer means.
BOUNDED_READS = ("status", "fix_diff", "dirty_diff")


def real_root(root) -> str:
    """The real path of the umwayi root (a link in the way is resolved here, once)."""
    return os.path.realpath(os.fspath(root))


def run_git(name: str, root, worktree: str | None = None, at_root: bool = False, **params) -> GitResult:
    """Run one command of the list. `root` is the umwayi root. A command about a tree needs `worktree`, which must pass
    `check_path` first (or `at_root=True`, to ask the root repo itself, as the path check does for the common dir).
    GitError if git cannot be run; a non-zero exit is a result, not an error."""
    kind, words, _ = _command(name, root)
    base = real_root(root)
    if kind == "tree" and not at_root:
        if worktree is None:
            raise ValueError("this command needs a worktree")
        directory = check_path(root, worktree)
    else:
        if worktree is not None or (at_root and kind != "tree"):
            raise ValueError("this command takes no worktree")
        directory = base
    if any("{PATH}" in w for w in words):
        if "PATH" not in params:
            raise ValueError("wrong parameters")
        params = dict(params, PATH=check_path(root, params["PATH"]))
    bounded = name in BOUNDED_READS
    try:
        argv = argv_for(name, directory, _root=root, **params)
        code, out = _spawn(argv, bounded=True) if bounded else _spawn(argv)  # G-0488: only a bounded read passes the word
    except GitError as e:
        if "more output than the cap" in str(e):  # G-0488: name the read, never its arguments or paths
            raise GitError(f"git read `{name}` gave more than {OUTPUT_CAP // 1000} KB of output, over the cap; "
                           "nothing was changed") from None
        raise
    if code == _CUT:  # whole records only: a status entry ends at a NUL, a diff line at a newline
        out = out[:out.rfind(b"\0" if name == "status" else b"\n") + 1]
        return GitResult(0, out, cut=True)
    return GitResult(code, out)


# ------------------------------------------------------------------------------------------------ names and paths


def _ids(goal, task=None) -> None:
    if not (isinstance(goal, str) and _GOAL.fullmatch(goal)):
        raise ValueError("bad goal id")
    if task is not None and not (isinstance(task, str) and _TASK.fullmatch(task)):
        raise ValueError("bad task id")


def worktree_name(goal: str, task: str | None = None) -> str:
    """`g-0007-t-02` for a task, `g-0007-plan` for the plan. Pure; only from ids that matched their patterns."""
    _ids(goal, task)
    return goal.lower() + ("-plan" if task is None else "-" + task.lower())


def task_branch(goal: str, task: str, prefix="umwayi/") -> str:
    """The task branch of one task: the prefix and the lowercased ids. The default prefix is today's `umwayi/`, so the
    default name is the one `goalpacket.branch_name` gives, byte for byte. Pure."""
    _ids(goal, task)
    if not anyproject.valid_branch_prefix(prefix):
        raise ValueError("bad prefix")
    if prefix == anyproject.DEFAULT_BRANCH_PREFIX:
        return gp.branch_name(goal, task)
    return f"{prefix}{goal.lower()}-{task.lower()}"


def kept_branch(goal: str, task: str, n: int) -> str:
    """`umwayi/kept/g-0007-t-02-N`, the kept name of a task branch. Pure; only from ids that matched their patterns
    and a kept number from 1. A kept branch is never a task branch: no check here matches the `umwayi/kept/` prefix."""
    _ids(goal, task)
    if not (isinstance(n, int) and not isinstance(n, bool) and n >= 1):
        raise ValueError("bad kept number")
    return f"umwayi/kept/{goal.lower()}-{task.lower()}-{n}"


def first_free_kept(root, goal: str, task: str) -> str:
    """The first free kept name of a task branch, N from 1. Reads only (`kept_free`); the rename below takes it."""
    _ids(goal, task)
    n = 1
    while True:
        name = kept_branch(goal, task, n)
        if not run_git("kept_free", root, KEPT=name).ok:
            return name
        n += 1


def rename_kept(root, branch: str, kept: str, tip: str) -> bool:
    """Move the task branch `branch` at `tip` to the kept name `kept`, with plumbing only (`kept_create`, then
    `kept_drop_old`). True only when the kept ref is at the tip and the old name is gone, so the task builds again
    from the start on a fresh branch from main. False when the create fails (nothing changed), when the read back
    does not show the kept ref at the tip, or when the drop fails (the old branch still stands; the kept ref is
    removed again only while it still points at the same tip). The branch must not be checked out in any worktree:
    that condition is already in `answered_orphan_point`, and it is checked once more here just before the first
    command. Every commit stays reachable from some ref at every step: the kept name is made before the old name is
    dropped. A kept branch is never listed as a leftover of a task, and never pushed by any function here."""
    try:
        for rec in listed(root):
            if rec.get("branch") == "refs/heads/" + branch:
                return False
    except (UmwayiError, ValueError, OSError):
        return False
    try:
        if not run_git("kept_create", root, KEPT=kept, TIP=tip).ok:
            return False
    except (UmwayiError, ValueError):
        return False
    try:
        back = run_git("kept_free", root, KEPT=kept)
    except (UmwayiError, ValueError):
        back = None
    if back is None or not back.ok or back.text() != tip:
        try:
            run_git("kept_undo", root, KEPT=kept, TIP=tip)
        except (UmwayiError, ValueError):
            pass
        return False
    try:
        dropped = run_git("kept_drop_old", root, BRANCH=branch, TIP=tip).ok
    except (UmwayiError, ValueError):
        dropped = False
    if not dropped:
        try:
            run_git("kept_undo", root, KEPT=kept, TIP=tip)
        except (UmwayiError, ValueError):
            pass
        return False
    try:
        kept_at = run_git("kept_free", root, KEPT=kept)
        old = run_git("branch_exists", root, BRANCH=branch)
    except (UmwayiError, ValueError):
        return False
    return kept_at.ok and kept_at.text() == tip and not old.ok


def worktree_root_of(root_real: str) -> str:
    """The fixed worktree root: the umwayi root's real path with `-worktrees` added. Pure."""
    if not (isinstance(root_real, str) and root_real.startswith("/") and posixpath.normpath(root_real) == root_real
            and root_real != "/" and "\x00" not in root_real):
        raise ValueError("the root must be a real absolute path")
    return root_real + SUFFIX


def worktree_path(root_real: str, goal: str, task: str | None = None) -> str:
    """The path of a task's worktree (or the plan's with no task). Pure: a function of the real path of the root and the
    ids, never of text. `check_path` then proves the answer."""
    return worktree_root_of(root_real) + "/" + worktree_name(goal, task)


def _inside(child: str, parent: str) -> bool:
    return child == parent or child.startswith(parent.rstrip("/") + "/")


def _lstat(path: str):
    try:
        return os.lstat(path)
    except OSError:
        return None


def check_worktree_root(root) -> str:
    """The fixed worktree root, if it exists and is right: a real folder (not a link), the owner's, mode 0700, outside
    the umwayi root. Returns its path. PathRefused (reason `config`) if it exists and is wrong, (reason `path`) if it
    is missing."""
    base = real_root(root)
    wt = worktree_root_of(base)
    st = _lstat(wt)
    if st is None:
        raise PathRefused("path")
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode) or st.st_uid != os.getuid() \
            or stat.S_IMODE(st.st_mode) != ROOT_MODE or _inside(wt, base) or _inside(base, wt):
        raise PathRefused("config")
    if os.path.realpath(wt) != wt:
        raise PathRefused("config")
    return wt


def check_path(root, path, must_exist: bool = False) -> str:
    """Prove that `path` is a worktree path umwayi made (W9.R8.10, W9.R8.11), or raise PathRefused. Returns the path.

    The path must be the exact string `worktree_path` gives for some ids: a direct child of the fixed worktree root, a
    name in the pattern (lower case), no `..`, no trailing slash, no link on the way. The real path of the umwayi root
    is compared, so a root reached through a link is fine, but a path reached through a link is not. The worktree root
    must be a real folder, the owner's, mode 0700. If the path exists it is a real folder and not a link. This looks at
    the file system only; `verify_tree` adds the two git answers."""
    if not isinstance(path, str) or not path or len(path) > MAX_PATH or not path.isprintable() \
            or not path.startswith("/") or ".." in path.split("/"):
        raise PathRefused("path")
    base = real_root(root)
    if base == "/":
        raise PathRefused("path")
    wt = worktree_root_of(base)
    name = path[len(wt) + 1:] if path.startswith(wt + "/") else ""
    if not name or "/" in name or _NAME.fullmatch(name) is None:
        raise PathRefused("path")
    if path != wt + "/" + name or _inside(path, base) or _inside(base, path):
        raise PathRefused("path")
    check_worktree_root(root)  # a link, a file or a wide folder is `config`; a missing one is `path`
    st = _lstat(path)
    if st is None:
        if must_exist:
            raise PathRefused("path")
        return path
    if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode) or os.path.realpath(path) != path:
        raise PathRefused("path")
    return path


def _common(directory: str, answer: str) -> str:
    return os.path.realpath(answer if answer.startswith("/") else os.path.join(directory, answer))


def verify_tree(root, path) -> str:
    """`check_path` for an existing folder, plus the two git answers of W9.R8.10: `rev-parse --show-toplevel` is the path
    itself and `--git-common-dir` is the common dir of the root repo. PathRefused otherwise (also if git cannot be run)."""
    path = check_path(root, path, must_exist=True)
    try:
        top = run_git("toplevel", root, worktree=path)
        theirs = run_git("common_dir", root, worktree=path)
        mine = run_git("common_dir", root, at_root=True)
    except GitError:
        raise PathRefused("path") from None
    if not (top.ok and theirs.ok and mine.ok) or os.path.realpath(top.text()) != path \
            or _common(path, theirs.text()) != _common(real_root(root), mine.text()):
        raise PathRefused("path")
    return path


# ------------------------------------------------------------------------------------------------ reads


def is_repo(root) -> bool:
    r = run_git("is_repo", root)
    return r.ok and r.text() == "true"


def has_main(root) -> bool:
    return run_git("has_main", root).ok


def read_base(root) -> str:
    """BASE: the commit the local `main` points to now."""
    r = run_git("base", root)
    sha = r.text()
    if not r.ok or _SHA.fullmatch(sha) is None:
        raise Refused("config")
    return sha


def file_in_commit(root, sha: str, path: str) -> bool:
    """True when the plain file `path` is in commit `sha` (git alone). False for any doubt, a path outside the safe shape included."""
    if not isinstance(path, str) or ".." in path.split("/") or _FILE.fullmatch(path) is None:
        return False
    return run_git("file_in_commit", root, SHA=sha, FILE=path).ok


def _safe_file(path) -> bool:
    return isinstance(path, str) and ".." not in path.split("/") and _FILE.fullmatch(path) is not None


def same_on_branch_and_main(root, branch: str, sha: str, path: str) -> bool:
    """N-43 (audit 5, B1): True when plain file `path` has the same blob (the same content) in commit `sha` and on the tip of `branch`. A missing
    branch, a missing file on either side, an unsafe path or any git error is False. Git alone, reads only."""
    if not _safe_file(path):
        return False
    try:
        a = run_git("blob_in_commit", root, SHA=sha, FILE=path)
        b = run_git("blob_on_branch", root, BRANCH=branch, FILE=path)
    except (GitError, ValueError, Refused):
        return False
    return a.ok and b.ok and _SHA.fullmatch(a.text()) is not None and a.text() == b.text()


def _merged_into(root, branch: str, sha: str, tip: str):
    """n55 (N2): the first parent of the merge commit that merged `tip` into the history of `sha` (a merge commit, `gh pr merge --merge`), or None.
    The merge commits between `tip` and `sha` are listed (`rev-list --parents --merges --ancestry-path tip..sha`); the one that has `tip` as a parent
    other than its first is the merge, and its first parent is main as it was before. None when none is found (a fast forward leaves no such commit)."""
    r = run_git("merge_parents", root, TIP=tip, SHA=sha)
    if not r.ok or r.cut:
        return None
    for line in r.text().split("\n"):
        parts = line.split()
        if len(parts) >= 3 and all(_SHA.fullmatch(x) for x in parts) and tip in parts[2:]:
            return parts[1]
    return None


def branch_changed_file(root, branch: str, sha: str, path: str) -> bool:
    """N44 (R2, audit 6): True when the tip of `branch` holds plain file `path` with a different blob than at the merge base of `branch` and commit
    `sha` (the branch edited or added it). A branch that never touched the file, a file on neither side, a missing branch, an unsafe path or any git
    error is False. Equal blobs on main and on the branch prove nothing when the branch left the file alone. Git alone, reads only.

    n55 (N2): a pull request merged with a MERGE COMMIT leaves the tip of the branch an ancestor of main, so the merge base of the branch and main is
    the tip itself and the blobs are equal at once. Then the base is the first parent of the merge commit that has the tip as a parent
    (`_merged_into`): main as it was before the merge. The file counts as changed when the tip differs from the merge base of that commit and the tip.
    A tip that is an ancestor of `sha` and has no such merge commit (a fast forward) gives False: it is a gap row, never merged on a guess."""
    if not _safe_file(path):
        return False
    try:
        tip_sha = run_git("branch_tip", root, BRANCH=branch)
        if not tip_sha.ok or _SHA.fullmatch(tip_sha.text()) is None:
            return False
        mb = run_git("merge_base_branch", root, SHA=sha, BRANCH=branch)
        if not mb.ok or _SHA.fullmatch(mb.text()) is None:
            return False
        base = mb.text()
        if base == tip_sha.text():  # the tip is an ancestor of sha: merged by a merge commit, or by a fast forward
            before = _merged_into(root, branch, sha, tip_sha.text())
            if before is None:
                return False
            mb2 = run_git("merge_base_branch", root, SHA=before, BRANCH=branch)
            if not mb2.ok or _SHA.fullmatch(mb2.text()) is None:
                return False
            base = mb2.text()
        tip = run_git("blob_on_branch", root, BRANCH=branch, FILE=path)
        if not tip.ok or _SHA.fullmatch(tip.text()) is None:
            return False
        old = run_git("blob_in_commit", root, SHA=base, FILE=path)
    except (GitError, ValueError, Refused):
        return False
    return not old.ok or old.text() != tip.text()


def stale(root) -> bool:
    """True if `origin/main` exists and has commits that the local `main` lacks. umwayi never fetches."""
    if not run_git("has_origin_main", root).ok:
        return False
    r = run_git("behind_origin", root)
    if not r.ok or not r.text().isascii() or not r.text().isdigit():
        raise Refused("config")
    return int(r.text()) > 0


def merge_commit(root, number: int) -> str | None:
    """The one commit on the local `main` whose subject ends with `(#N)` for the pull request number `number`, or None
    when none or more than one matches. Reads only (the `main_subjects` log): main, every branch and every worktree
    stay as they were. ValueError when `number` is not a positive whole number."""
    if not (isinstance(number, int) and not isinstance(number, bool) and number > 0):
        raise ValueError("bad pull request number")
    try:
        r = run_git("main_subjects", root)
    except (GitError, ValueError):
        return None
    if not r.ok:
        return None
    try:
        text = r.out.decode("utf-8")
    except UnicodeDecodeError:
        return None
    suffix = f"(#{number})"
    found = []
    for line in text.split("\n"):
        if not line:
            continue
        sha, sep, subject = line.partition("\x00")
        if not sep or _SHA.fullmatch(sha) is None:
            return None
        if subject.endswith(suffix):
            found.append(sha)
            if len(found) > 1:
                return None
    return found[0] if len(found) == 1 else None


def _ancestor(name: str, root, **params) -> bool:
    """`merge-base --is-ancestor`: exit 0 is True, exit 1 is False, anything else is Refused `config`."""
    r = run_git(name, root, **params)
    if r.code not in (0, 1):
        raise Refused("config")
    return r.code == 0


def origin_main_tip(root):
    """The tip of `refs/remotes/origin/main` as of the last fetch, or None when it cannot be read. Reads only; umwayi
    never fetches here (muse try 6, step 8: the loop fetches before it compares, as the merge itself does)."""
    try:
        r = run_git("origin_main_tip", root)
    except (GitError, ValueError):
        return None
    sha = r.text()
    return sha if r.ok and _SHA.fullmatch(sha) is not None else None


def branch_behind_origin(root, branch: str) -> bool:
    """True when `refs/remotes/origin/main` exists and the task branch does not hold it (G-0043 T-02). A root with no
    `origin/main` is never behind. Reads only; umwayi never fetches here, so it is as fresh as the last fetch."""
    if not (isinstance(branch, str) and _branch_re(_prefix(root)).fullmatch(branch)):
        raise ValueError("bad BRANCH")
    if not run_git("has_origin_main", root).ok:
        return False
    return not _ancestor("branch_has_origin_main", root, BRANCH=branch)


def branch_has_tip(root, branch: str, tip: str) -> bool:
    """True when the task branch still holds `tip` (the merge tool only added commits on top of it). Reads only."""
    return _ancestor("branch_has_tip", root, BRANCH=branch, TIP=tip)


def fork_point(root, branch: str):
    """The fork point of the task branch and the local `main` (their merge base), or None when git cannot say.
    A pull request changes its branch against its base branch, not against the older base the task started from, so
    the file count of the pull request counts from here (muse try 6, step 17). Reads only."""
    if not (isinstance(branch, str) and _branch_re(_prefix(root)).fullmatch(branch)):
        return None
    try:
        r = run_git("fork_point", root, BRANCH=branch)
    except (GitError, ValueError):
        return None
    sha = r.text()
    return sha if r.ok and _SHA.fullmatch(sha) is not None else None


def past_tip(root, tip: str, head: str) -> list:
    """The commits that `head` holds and `tip` does not, along first parents, newest first, as (id, parents, author name, author email,
    committer name, committer email, message). At most MAX_PAST_TIP + 1 are read. Refused `config` when git does not
    answer in that shape."""
    r = run_git("past_tip", root, TIP=tip, SHA=head)
    try:
        fields = r.out.decode("utf-8").split("\x00")
    except UnicodeDecodeError:
        raise Refused("config") from None
    if not r.ok or len(fields) % 7 != 1:
        raise Refused("config")
    return [(fields[i].lstrip("\n"), tuple(fields[i + 1].split()), *fields[i + 2:i + 7])
            for i in range(0, len(fields) - 1, 7)]


def commit_changes(root, sha: str) -> list:
    """The files a commit with one parent changed, as (new mode, path). Refused `config` when git does not answer in
    that shape."""
    r = run_git("commit_changes", root, SHA=sha)
    try:
        fields = r.out.decode("utf-8").split("\x00")
    except UnicodeDecodeError:
        raise Refused("config") from None
    if not r.ok or len(fields) % 2 != 1:
        raise Refused("config")
    out = []
    for i in range(0, len(fields) - 1, 2):
        words = fields[i].split(" ")
        if len(words) != 5 or not words[0].startswith(":"):
            raise Refused("config")
        out.append((words[1], fields[i + 1]))
    return out


def on_origin_main(root, sha: str) -> bool:
    """True when `origin/main` holds the commit, as of the last fetch. Reads only."""
    return _ancestor("on_origin_main", root, SHA=sha)


def is_plain_merge(root, merge: str, first: str, second: str) -> bool:
    """True when the tree of `merge` is the tree git's own merge of its two parents gives with no conflict, so nobody
    added or resolved anything by hand."""
    made = run_git("merge_tree", root, TIP=first, SHA=second)
    held = run_git("tree_of", root, SHA=merge)
    return made.ok and held.ok and _SHA.fullmatch(held.text()) is not None and made.text() == held.text()


def generated_list(root, sha: str) -> bytes:
    """The bytes of the list of generated files in the commit `sha`. Refused `config` when it holds none."""
    r = run_git("generated_list", root, SHA=sha)
    if not r.ok:
        raise Refused("config")
    return r.out


def on_branch(root, path: str, branch: str) -> bool:
    """True when git lists `path` as one worktree that has `branch` checked out. Reads only."""
    recs = [rec for rec in listed(root) if rec["worktree"] == path or os.path.realpath(rec["worktree"]) == path]
    return len(recs) == 1 and recs[0].get("branch") == "refs/heads/" + branch


def on_other_branch(root, path: str, branch: str) -> bool:
    """G-0681a: True when git lists `path` with a branch checked out that is not `branch` (a detached head is not another branch). Reads only."""
    recs = [rec for rec in listed(root) if rec["worktree"] == path or os.path.realpath(rec["worktree"]) == path]
    return bool(recs) and recs[0].get("branch", "refs/heads/" + branch) != "refs/heads/" + branch


def listed(root) -> list:
    """The worktrees git lists for the root repo: a list of dicts with `worktree` (a path) and the other keys of
    `git worktree list --porcelain -z` that were present."""
    r = run_git("worktree_list", root)
    if not r.ok:
        raise Refused("config")
    try:
        fields = r.out.decode("utf-8").split("\x00")
    except UnicodeDecodeError:
        raise Refused("config") from None
    out, cur = [], {}
    for f in fields:
        if f == "":
            if cur:
                out.append(cur)
                cur = {}
            continue
        key, _, value = f.partition(" ")
        cur[key] = value
    if cur:
        out.append(cur)
    if any("worktree" not in rec for rec in out):
        raise Refused("config")
    return out


def _under(root, records) -> list:
    wt = worktree_root_of(real_root(root))
    return [rec["worktree"] for rec in records
            if posixpath.dirname(rec["worktree"]) == wt or posixpath.dirname(os.path.realpath(rec["worktree"])) == wt]


def worktrees(root) -> list:
    """The paths of the worktrees git lists under the fixed worktree root, sorted."""
    return sorted(_under(root, listed(root)))


# ------------------------------------------------------------------------------------------------ the checks


def _other_tasks_name(root, goal, task, path, branch) -> list:
    """Task files of every goal in the root that name this task's path or branch (W9.R8.14), apart from its own."""
    from umwayi import goalstate as gs
    found = []
    try:
        goals = gs.list_goals(root)
        for g in goals:
            for t in gs.list_tasks(root, g):
                try:
                    obj = gs.read_task(root, g, t)
                except UmwayiError:
                    found.append(("task-file", f"{g} {t}"))  # fails closed: a file that cannot be read is a doubt
                    continue
                if (g, t) == (goal, task):
                    continue
                if obj.get("branch") == branch or worktree_path(real_root(root), g, t) == path:
                    found.append(("task-file", f"{g} {t}"))
    except UmwayiError:
        found.append(("task-file", "state"))
    return found


def leftover(root, goal: str, task: str | None = None) -> list:
    """What is left over that stops a start (W9.R8.12, W9.R8.14), as (kind, text) pairs; empty if nothing.

    Kinds: `folder` (the path exists), `registration` (git lists the path or the branch), `task-branch` (the branch exists),
    `unlisted` (a folder or file in the worktree root that git does not list), `cap` (eight worktrees are there),
    `task-file` (another task's file names the same path or branch). Reads only."""
    _ids(goal, task)
    base = real_root(root)
    path = worktree_path(base, goal, task)
    wt = worktree_root_of(base)
    branch = None if task is None else task_branch(goal, task, _prefix(root))
    found = []
    if _lstat(path) is not None:
        found.append(("folder", path))
    recs = listed(root)
    here = {path}
    for rec in recs:
        p = rec["worktree"]
        if p in here or os.path.realpath(p) in here or (branch is not None and rec.get("branch") == "refs/heads/" + branch):
            found.append(("registration", p))
    if branch is not None and run_git("branch_exists", root, BRANCH=branch).ok:
        found.append(("task-branch", branch))
    names = set()
    if os.path.isdir(wt) and not os.path.islink(wt):
        try:
            names = set(os.listdir(wt))
        except OSError:
            found.append(("unlisted", wt))
    known = set()
    for p in _under(root, recs):
        known.add(posixpath.basename(p))
    for n in sorted(names - known):
        found.append(("unlisted", wt + "/" + n))
    if len(names | known) >= MAX_WORKTREES:
        found.append(("cap", str(len(names | known))))
    if task is not None:
        found += _other_tasks_name(root, goal, task, path, branch)
    return found


def worktree_count(root) -> int:
    """G-0681a: how many folders count toward `MAX_WORKTREES`: the folders in the worktree root plus the worktrees git lists under it,
    counted by name, as `leftover` counts them. Reads only."""
    wt = worktree_root_of(real_root(root))
    names = set()
    if os.path.isdir(wt) and not os.path.islink(wt):
        try:
            names = set(os.listdir(wt))
        except OSError:
            pass
    return len(names | {posixpath.basename(p) for p in _under(root, listed(root))})


def unlisted_folders(root) -> list:
    """G-0681a: the folders in the worktree root that git does not list and whose name is a task or plan name of umwayi
    (`g-NNNN-t-NN`, `g-NNNN-plan`). They hold no registered work, yet each counts toward the cap. Sorted full paths. Reads only."""
    wt = worktree_root_of(real_root(root))
    if not os.path.isdir(wt) or os.path.islink(wt):
        return []
    known = {posixpath.basename(p) for p in _under(root, listed(root))}
    try:
        names = os.listdir(wt)
    except OSError:
        return []
    return sorted(wt + "/" + n for n in names if n not in known and _NAME.fullmatch(n))


def park_unlisted(root, path: str) -> str:
    """G-0681a: move one unlisted folder (`unlisted_folders`) out of the worktree root into `<root>-kept/` under a free name. A
    rename on one filesystem: nothing is deleted and nothing is copied. Returns the new path, or '' when it was not moved."""
    wt = worktree_root_of(real_root(root))
    if posixpath.dirname(path) != wt or path not in unlisted_folders(root) or _lstat(path) is None:
        return ""
    kept = wt + "-kept"
    try:
        os.makedirs(kept, mode=ROOT_MODE, exist_ok=True)
        for n in range(1, 100):
            dest = f"{kept}/{posixpath.basename(path)}.{n}"
            if _lstat(dest) is None:
                os.rename(path, dest)
                return dest
    except OSError:
        return ""
    return ""


# G-0518: the files the loop's own runs leave in a worktree: a mark folder of umwayi and the caches of the test runs of the
# builder, the tester and the check. They are untracked, hold no work and are not a change that makes a tree "not clean". One list.
OWN_NOISE_DIRS = (".umwayi", "__pycache__", ".pytest_cache", ".mypy_cache", ".ruff_cache")
OWN_NOISE_SUFFIXES = (".pyc",)


def is_noise(path: str) -> bool:
    """True for a relative path of the loop's own files (`OWN_NOISE_DIRS` as a folder of the path, `OWN_NOISE_SUFFIXES` as its end)."""
    if not isinstance(path, str) or not path or path.startswith("/") or ".." in path.split("/"):
        return False
    return any(p in OWN_NOISE_DIRS for p in path.split("/")) or path.endswith(OWN_NOISE_SUFFIXES)


def noise_only(entries) -> list | None:
    """The paths of `entries` ((code, path) pairs) when there is at least one and every one is an untracked file of the
    loop's own (`is_noise`, code `??`). Anything else, a changed tracked file included, gives None."""
    paths = []
    for code, path in entries:
        if code != "??" or not is_noise(path):
            return None
        paths.append(path)
    return paths or None


def _in_nested_repo(root: str, full: str) -> bool:
    """G-0533: True when a folder between the worktree and `full` holds a `.git` of its own (a nested repository or a submodule): its files are not ours."""
    d = os.path.dirname(full)
    while d.startswith(root + os.sep):
        if os.path.lexists(os.path.join(d, ".git")):
            return True
        d = os.path.dirname(d)
    return False


def clear_noise(worktree: str, paths) -> bool:
    """Delete untracked files of the loop's own (`is_noise` paths) from a worktree, then the folders that are left with nothing in them. Only a
    file or a link goes, never a folder with content, and never a path outside the worktree or inside a nested repository. True when all are gone."""
    root = os.path.realpath(worktree)
    ok = True
    for rel in paths:
        full = os.path.join(root, *rel.split("/")) if is_noise(rel) else None
        if full is None or os.path.realpath(os.path.dirname(full)) != os.path.dirname(full) \
                or not full.startswith(root + os.sep) or _in_nested_repo(root, full):
            ok = False
            continue
        try:
            if os.path.lexists(full):
                os.unlink(full)
        except OSError:
            ok = False
            continue
        d = os.path.dirname(full)
        while d.startswith(root + os.sep):
            try:
                os.rmdir(d)  # only an empty folder goes
            except OSError:
                break
            d = os.path.dirname(d)
    return ok


def status_entries(out: bytes) -> list:
    """(code, path) of the output of `status --porcelain=v1 -z`. A rename or copy has a code that is not `??`, and its second path is skipped."""
    res, fields, i = [], out.split(b"\0"), 0
    while i < len(fields):
        e = fields[i]
        i += 1
        if len(e) < 4:
            continue
        code = e[:2].decode("ascii", "replace")
        res.append((code, e[3:].decode("utf-8", "replace")))
        if "R" in code or "C" in code:
            i += 1
    return res


SHOWN_PATHS = 5
SHOWN_PATH_CHARS = 80


def entry_kind(code: str) -> str:
    """The word for one status entry: untracked, deleted, staged (in the index) or modified."""
    if code == "??":
        return "untracked"
    if "D" in code:
        return "deleted"
    return "staged" if code[:1] not in (" ", "") else "modified"


def dirty_line(goal: str, task: str, entries) -> str:
    """G-0523: the one line that names what a tree that is not clean holds: how many entries, the first paths (at most
    `SHOWN_PATHS`, repo relative, each cut at `SHOWN_PATH_CHARS`, never a file's content) and the kinds present. Pure."""
    entries = list(entries)
    shown = ["".join(c if c.isprintable() else "?" for c in p)[:SHOWN_PATH_CHARS] for _c, p in entries[:SHOWN_PATHS]]
    kinds = []
    for code, _p in entries:
        k = entry_kind(code)
        if k not in kinds:
            kinds.append(k)
    return (f"Worktree of task {task} of goal {goal} is not clean: {len(entries)} entries, first paths: "
            f"{', '.join(shown)} (kind: {', '.join(kinds)})")


def clean_status(root, path: str, clear: bool = False) -> bool:
    """True when the worktree at `path` is clean or holds only untracked files of the loop's own (`noise_only`). With
    `clear` those files are deleted first (`clear_noise`), so `worktree remove` accepts the tree. Raises Refused('config')
    when git cannot say. False when anything else is there."""
    st = run_git("status", root, worktree=path)
    if not st.ok:
        raise Refused("config")
    if not st.out:
        return True
    paths = noise_only(status_entries(st.out))
    if paths is None:
        return False
    if not clear:
        return True
    if not clear_noise(path, paths):
        return False
    st = run_git("status", root, worktree=path)
    if not st.ok:
        raise Refused("config")
    return not st.out


def dirty(root, goal: str, task: str | None = None, tip: str | None = None) -> str | None:
    """None if the worktree is clean (and its tip is `tip`, when given); else `uncommitted`, `moved` or `missing`."""
    base = real_root(root)
    path = worktree_path(base, goal, task)
    try:
        check_path(root, path, must_exist=True)
    except PathRefused:
        return "missing"
    if not clean_status(root, path):
        return "uncommitted"
    if tip is not None:
        if _SHA.fullmatch(tip) is None:
            raise ValueError("bad TIP")
        head = run_git("head", root, worktree=path)
        if not head.ok or head.text() != tip:
            return "moved"
    return None


# ------------------------------------------------------------------------------------------------ the lifecycle


@dataclass(frozen=True)
class Made:
    path: str
    base: str
    branch: str | None  # None for the plan's worktree (detached)


def start_check(root, goal: str, task: str | None = None) -> str:
    """Steps 1 and 2 of making a worktree (design.md): the root is a git work tree with a local `main`, `main` is not
    behind `origin/main` (`stale`), nothing of this task is left over (`leftover`). Returns BASE. Reads only; the caller
    writes BASE in the start entry before `make`."""
    _ids(goal, task)
    try:
        if not is_repo(root) or not has_main(root):
            raise Refused("config")
        base = read_base(root)
        if stale(root):
            raise Refused("stale")
        found = leftover(root, goal, task)
    except GitError:
        raise Refused("config") from None
    if found:
        raise Refused("leftover", found)
    return base


def _ensure_root(root) -> str:
    base = real_root(root)
    wt = worktree_root_of(base)
    st = _lstat(wt)
    if st is None:
        parent = posixpath.dirname(base)
        pst = _lstat(parent)
        if pst is None or stat.S_ISLNK(pst.st_mode) or not stat.S_ISDIR(pst.st_mode) or pst.st_uid != os.getuid():
            raise Refused("config")
        try:
            os.mkdir(wt, ROOT_MODE)
        except OSError:
            raise Refused("config") from None
    try:
        return check_worktree_root(root)
    except PathRefused:
        raise Refused("config") from None


def _make(root, goal, task, base) -> Made:
    _ids(goal, task)
    if not (isinstance(base, str) and _SHA.fullmatch(base)):
        raise ValueError("bad BASE")
    try:
        found = leftover(root, goal, task)  # time has passed since start_check
        if found:
            raise Refused("leftover", found)
        _ensure_root(root)
        path = worktree_path(real_root(root), goal, task)
        if task is None:
            added = run_git("worktree_add_detached", root, PATH=path, BASE=base)
            branch = None
        else:
            branch = task_branch(goal, task, _prefix(root))
            added = run_git("worktree_add", root, BRANCH=branch, PATH=path, BASE=base)
        if not added.ok:
            raise Refused("config")  # nothing else is touched
        problem = _verify_new(root, path, base)
    except GitError:
        raise Refused("config") from None
    if problem:
        _undo(root, path)
        raise Refused("dirty")
    return Made(path, base, branch)


def _verify_new(root, path, base) -> bool:
    """True if the new worktree is wrong: not the right folder or repo, not at BASE, or not clean."""
    try:
        verify_tree(root, path)
    except PathRefused:
        return True
    head = run_git("head", root, worktree=path)
    st = run_git("status", root, worktree=path)
    return not (head.ok and head.text() == base and st.ok and not st.out)


def _undo(root, path) -> bool:
    """Remove a worktree that was just made, without force. False if git refused (it then stays, and is listed)."""
    try:
        return run_git("worktree_remove", root, PATH=path).ok
    except GitError:
        return False


def make(root, goal: str, task: str, base: str) -> Made:
    """Make the worktree of a task: `leftover` once more, the worktree root if it is missing (mode 0700), `worktree add
    -b BRANCH PATH BASE`, then verify: the toplevel is the path, the common dir is the root repo's, HEAD is BASE, the
    tree is clean. A failed add is `config` and nothing else is touched. A wrong new worktree is removed (no force) and
    is `dirty`. `base` is the one `start_check` returned and the caller recorded."""
    if task is None:
        raise ValueError("a task is needed; the plan's worktree is make_plan")
    return _make(root, goal, task, base)


def make_plan(root, goal: str, base: str) -> Made:
    """Make the plan's worktree: `worktree add --detach PATH BASE`, no branch (W9.R8.15)."""
    return _make(root, goal, None, base)


_FIX_BRANCH = re.compile(r"umwayi/g-([a-z]?[0-9]{4,})-t-([0-9]{2})")


def fix_ids(branch, prefix="umwayi/") -> tuple:
    """(goal, task) of a task branch `umwayi/g-NNNN-t-NN`. Pure; it starts no git. ValueError for any other name. With a
    prefix, the branch is checked against that prefix instead."""
    if not anyproject.valid_branch_prefix(prefix):
        raise ValueError("bad prefix")
    m = _fix_branch_re(prefix).fullmatch(branch) if isinstance(branch, str) else None
    if m is None:
        raise ValueError("bad task branch")
    goal, task = "G-" + m.group(1).upper(), "T-" + m.group(2)
    if task_branch(goal, task, prefix) != branch:
        raise ValueError("bad task branch")
    return goal, task


def _branch_tip(root, branch: str) -> str:
    """The commit the existing task branch points to. Refused `no_branch` if it does not exist."""
    r = run_git("branch_exists", root, BRANCH=branch)
    if not r.ok:
        raise Refused("no_branch")
    sha = r.text()
    if _SHA.fullmatch(sha) is None:
        raise Refused("config")
    return sha


def _verify_fix(root, path, branch, tip) -> bool:
    """True if the new worktree is wrong: not the right folder or repo, not on the branch, not at its tip, not clean."""
    if _verify_new(root, path, tip):
        return True
    try:
        records = listed(root)
    except Refused:
        return True
    recs = [rec for rec in records if rec["worktree"] == path or os.path.realpath(rec["worktree"]) == path]
    return len(recs) != 1 or recs[0].get("branch") != "refs/heads/" + branch or "detached" in recs[0]


def make_fix(root, branch: str) -> Made:
    """Make the worktree of a fix try (docs/goal-fix-loop-design.md part 2): the task's own worktree path, checked out
    on the existing task branch at its tip, with `worktree add PATH BRANCH`. Never `main`, never a new branch.

    The name must be `umwayi/g-NNNN-t-NN` before any git starts (ValueError). The root must be a git work tree with a
    local `main` (`config`). The branch must exist (`no_branch`). Every `leftover` of the task stops it, apart from the
    branch itself, and the cap of eight worktrees still applies (`leftover`). A failed add is `config`. A wrong new
    worktree is removed (no force) and is `dirty`. `Made.base` is the tip of the branch the tree was checked out at."""
    goal, task = fix_ids(branch, _prefix(root))
    try:
        if not is_repo(root) or not has_main(root):
            raise Refused("config")
        tip = _branch_tip(root, branch)
        found = [f for f in leftover(root, goal, task) if f != ("task-branch", branch)]
        if found:
            raise Refused("leftover", found)
        _ensure_root(root)
        path = worktree_path(real_root(root), goal, task)
        added = run_git("worktree_add_existing", root, PATH=path, BRANCH=branch)
        if not added.ok:
            raise Refused("config")  # nothing else is touched
        problem = _verify_fix(root, path, branch, tip)
    except GitError:
        raise Refused("config") from None
    if problem:
        _undo(root, path)
        raise Refused("dirty")
    return Made(path, tip, branch)


@dataclass(frozen=True)
class Removal:
    removed: bool
    why: str  # removed, gone, not merged, not clean, not at base, git refused


def _remove_clean(root, goal, task, at: str | None) -> Removal:
    base = real_root(root)
    path = worktree_path(base, goal, task)
    try:
        check_path(root, path, must_exist=True)
    except PathRefused:
        return Removal(False, "gone" if _lstat(path) is None else "git refused")
    try:
        if not clean_status(root, path, clear=True):
            return Removal(False, "not clean")
        if at is not None:
            head = run_git("head", root, worktree=path)
            if not head.ok or head.text() != at:
                return Removal(False, "not at base")
        if not run_git("worktree_remove", root, PATH=path).ok:
            return Removal(False, "git refused")
    except (GitError, Refused):
        return Removal(False, "git refused")
    return Removal(True, "removed")


def remove_unused(root, goal: str, task: str | None, base: str) -> Removal:
    """Remove a worktree that was made and in which no builder ever started, at once: only if it is clean and at BASE
    (nothing is lost). `worktree remove` without force. The branch of a task stays (it points at BASE)."""
    _ids(goal, task)
    if not (isinstance(base, str) and _SHA.fullmatch(base)):
        raise ValueError("bad BASE")
    return _remove_clean(root, goal, task, base)


def remove_after_merged(root, goal: str, task: str) -> Removal:
    """Cleanup after the owner's merged (W9.R8.13). The task file must say `merged`, the tree must be clean, and git
    removes it without force. Any other state, a tree with a change, or a refusal by git leaves it where it is and says
    why. The branch is never deleted."""
    _ids(goal, task)
    from umwayi import goalstate as gs
    try:
        state = gs.read_task(root, goal, task)["state"]
    except UmwayiError:
        return Removal(False, "not merged")
    if state != "merged":
        return Removal(False, "not merged")
    return _remove_clean(root, goal, task, None)


def remove_after_ended(root, goal: str, task: str) -> Removal:
    """G-0061 T-02: remove the worktree of a task that ended clean: it is `in review` (the tree must be clean and its head
    must be the reviewed tip the task file records) or `merged` (the tree must be clean). Git removes it without force.
    A failed, stopped, queued, running or needs owner task, a tree with a change, a moved head, or a refusal by git leaves
    it where it is and says why. The branch is never deleted."""
    _ids(goal, task)
    from umwayi import goalstate as gs
    try:
        t = gs.read_task(root, goal, task)
    except UmwayiError:
        return Removal(False, "not merged")
    if t["state"] == "merged":
        return _remove_clean(root, goal, task, None)
    tip = t.get("tip") or ""
    if t["state"] != "in review" or _SHA.fullmatch(tip) is None:
        return Removal(False, "not merged")
    return _remove_clean(root, goal, task, tip)


def reclaim(root, goal: str, task: str, tip: str) -> Removal:
    """Scan 4 (Q-0370): give back the worktree of a task that is not being worked on, when it holds nothing the branch
    does not: the tree is clean and its head is the tip of the task's own branch. `worktree remove` without force. The
    branch stays, so a fix try makes the tree again from it. The caller says which tasks (`goalrun.reclaim_worktrees`)."""
    _ids(goal, task)
    if not (isinstance(tip, str) and _SHA.fullmatch(tip)):
        raise ValueError("bad tip")
    return _remove_clean(root, goal, task, tip)


def own_head(root, goal: str, task: str, path: str) -> str | None:
    """G-0684c: the head commit of the tree at `path` when the tree is the task's own, else None. Own means: no other branch is
    checked out (a detached head is not another branch) and the task branch holds the head, so no commit in the tree can be lost
    when the tree goes. Raises GitError or Refused when git cannot say. Reads only."""
    head = run_git("head", root, worktree=path)
    if not head.ok or not _SHA.fullmatch(head.text()):
        return None
    branch = task_branch(goal, task, _prefix(root))
    if on_other_branch(root, path, branch):
        return None
    if not run_git("branch_has_tip", root, BRANCH=branch, TIP=head.text()).ok:
        return None
    return head.text()


def remove_idle(root, goal: str, task: str) -> Removal:
    """G-0681a: give back the clean worktree of a task nobody works on when its head is already held by the task branch (the tree
    may be behind the tip, which `reclaim` refuses). Nothing the branch lacks can be lost. No force, the branch stays."""
    _ids(goal, task)
    path = worktree_path(real_root(root), goal, task)
    try:
        check_path(root, path, must_exist=True)
        head_sha = own_head(root, goal, task, path)  # a tree on another branch or a head the task branch lacks is not this task's own
        if head_sha is None:
            return Removal(False, "not at base")
    except PathRefused:
        return Removal(False, "gone" if _lstat(path) is None else "git refused")
    except (GitError, Refused):
        return Removal(False, "git refused")
    return _remove_clean(root, goal, task, head_sha)


def remove_plan(root, goal: str, base: str | None = None) -> Removal:
    """Remove the plan's worktree when the plan is approved, denied or discarded (W9.R8.15). Only if it is clean (and at
    BASE, when given): a plan whose tree changed stays as evidence."""
    _ids(goal)
    if base is not None and not (isinstance(base, str) and _SHA.fullmatch(base)):
        raise ValueError("bad BASE")
    return _remove_clean(root, goal, None, base)


@dataclass(frozen=True)
class Pruned:
    pruned: bool
    why: str  # pruned, present, not listed, locked, others, memo, git refused


def prune_missing(root, goal: str, task: str, before=None) -> Pruned:
    """G-0520: unregister the task's own worktree whose folder is gone, with one `git worktree prune`. It runs only when the
    path is the task's own under the worktree root, the folder is absent, git lists it and it is not locked, and NO other record
    git lists has a missing folder (plain prune would drop those too: `others`, and nothing runs). The branch is never touched.
    The caller checks the kill switch. `before()` runs just before the prune (the caller writes its once-per-task memo there);
    a False answer stops with `memo` and nothing runs. Afterwards the record must be gone and the branch must stay."""
    _ids(goal, task)
    base = real_root(root)
    path = worktree_path(base, goal, task)
    if _lstat(path) is not None:
        return Pruned(False, "present")
    recs = listed(root)
    own = [r for r in recs if r["worktree"] == path or os.path.realpath(r["worktree"]) == path]
    if not own:
        return Pruned(False, "not listed")
    if "locked" in own[0]:
        return Pruned(False, "locked")
    for rec in recs:
        if rec is not own[0] and (_lstat(rec["worktree"]) is None or "prunable" in rec):
            return Pruned(False, "others")
    branch = task_branch(goal, task, _prefix(root))
    had_branch = run_git("branch_exists", root, BRANCH=branch).ok
    if before is not None and not before():
        return Pruned(False, "memo")
    if not run_git("worktree_prune", root).ok:
        return Pruned(False, "git refused")
    if any(r["worktree"] == path for r in listed(root)):
        return Pruned(False, "git refused")
    if had_branch and not run_git("branch_exists", root, BRANCH=branch).ok:
        return Pruned(False, "git refused")  # cannot happen: prune never touches a branch
    return Pruned(True, "pruned")
