"""The supervisor's commit of a confined builder's work (Q-r4, owner 2026-12-08, option A).

Under enforced mode a builder with `confine: true` runs under Seatbelt or Landlock and may only READ the root's `.git` (umwayi/confine.py,
`git_reads`), so it cannot commit. After it exits, the supervisor commits what it left in the task's worktree, before the scope check
reads that commit as it reads a builder's own. A file outside the packet is still refused by the scope check after the commit.

Like `umwayi/goalpush.py`, this module builds its own fixed argument lists and starts git only through `goalgit._spawn` (the one runner:
no shell, a clean environment, a time limit). `goalgit`'s own list keeps only its three worktree writes. No hooks,
no signing, a fixed author and message, never a push.
"""
from __future__ import annotations

import os
import re

from umwayi import goalgit as gg

_BRANCH = re.compile(r"umwayi/g-[0-9]{4,6}-t-[0-9]{2}")
_PREFIX = ("git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "commit.gpgSign=false",
           "-c", "user.name=umwayi-os supervisor", "-c", "user.email=umwayi-os@invalid", "-C")
_STAGE = ("add", "--all", "--", ".")
AUTHOR = "umwayi-os supervisor"


def message(branch: str) -> str:
    return f"umwayi-os supervisor: the builder's work on {branch}, committed under enforced mode"


def argvs(directory: str, branch: str) -> tuple:
    """(stage, commit) argument lists. Pure. A directory that is not absolute or a branch outside its shape is a ValueError."""
    if not (isinstance(directory, str) and directory.startswith("/") and "\x00" not in directory and "\n" not in directory):
        raise ValueError("bad directory")
    if not (isinstance(branch, str) and _BRANCH.fullmatch(branch)):
        raise ValueError("bad branch")
    stage = [*_PREFIX, directory, *_STAGE]
    commit = [*_PREFIX, directory, "commit", "--no-verify", "--quiet", "--message", message(branch)]
    return stage, commit


def _git(argv: list) -> tuple:
    """The one way this module starts git. A test replaces it to see every argument list."""
    return gg._spawn(argv)


def commit_worktree(root, worktree: str, branch: str) -> bool:
    """Stage everything in the task's worktree and commit it. True when both ran with exit 0. The worktree must pass goalgit's
    `check_path` (a worktree umwayi made under its worktree root)."""
    directory = gg.check_path(root, worktree)
    stage, commit = argvs(directory, branch)
    try:
        if _git(stage)[0] != 0:
            return False
        return _git(commit)[0] == 0
    except gg.GitError:
        return False


def number_part(branch: str) -> str:
    """The one path a number commit may hold: the task's status part. `umwayi/g-0002-t-01` gives `docs-parts/status-log/G-0002-T-01.md`."""
    if not (isinstance(branch, str) and _BRANCH.fullmatch(branch)):
        raise ValueError("bad branch")
    return "docs-parts/status-log/" + branch.split("/", 1)[1].upper() + ".md"


STATUS_LOG = "docs/status-log.md"  # the number tool rebuilds this generated file from the parts


def number_argvs(directory: str, branch: str, number: int) -> tuple:
    """(stage, check, commit, status) for the commit that holds a pull request number. Pure. The stage names the status part and the status log it is rebuilt into, and nothing else."""
    if not (isinstance(number, int) and not isinstance(number, bool) and 0 < number < 10_000_000):
        raise ValueError("bad number")
    if not (isinstance(directory, str) and directory.startswith("/") and "\x00" not in directory and "\n" not in directory):
        raise ValueError("bad directory")
    pre = [*_PREFIX, directory]
    return ([*pre, "add", "--all", "--", number_part(branch), STATUS_LOG], [*pre, "diff", "--cached", "--quiet"],
            [*pre, "commit", "--no-verify", "--quiet", "--message", f"{AUTHOR}: the number {number} of the pull request of {branch}"],
            [*pre, "status", "--porcelain", "--untracked-files=all"])


def commit_number(root, worktree: str, branch: str, number: int):
    """After a pull request opened: stage the task's status part in its worktree (it was clean before the number tool ran) and commit it.
    True when a commit was made, None when nothing changed (the part already holds the number), False when git failed, and "path"
    when the tool changed anything but that one file: then nothing is committed and the stage is undone."""
    directory = gg.check_path(root, worktree)
    stage, check, commit, status = number_argvs(directory, branch, number)
    try:
        present = [x for x in (number_part(branch), STATUS_LOG) if os.path.exists(os.path.join(directory, x))]  # a path that is not there is nothing to stage
        if present and _git([*stage[:-2], *present])[0] != 0:
            return False
        code = _git(check)[0]
        code_s, out = _git(status)
        if code_s != 0:
            return False
        part = number_part(branch)
        others = [ln for ln in out.decode("utf-8", "replace").splitlines() if ln[3:].strip() not in (part, STATUS_LOG)]
        if others:
            _git([*_PREFIX, directory, "reset", "--quiet"])
            return "path"
        if code == 0:
            return None
        if code != 1:
            return False
        return _git(commit)[0] == 0
    except gg.GitError:
        return False
