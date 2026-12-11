"""The supervisor's commit of a confined builder's work (Q-r4, owner 2026-12-08, option A).

Under enforced mode a builder with `confine: true` runs under Seatbelt or Landlock and may only READ the root's `.git` (umwayi/confine.py,
`git_reads`), so it cannot commit. After it exits, the supervisor commits what it left in the task's worktree, before the scope check
reads that commit as it reads a builder's own. A file outside the packet is still refused by the scope check after the commit.

Like `umwayi/goalpush.py`, this module builds its own fixed argument lists and starts git only through `goalgit._spawn` (the one runner:
no shell, a clean environment, a time limit). `goalgit`'s own list keeps only its three worktree writes. No hooks,
no signing, a fixed author and message, never a push.

It also holds the git steps of the merge by hand of a conflicting pull request (G-0127): start the merge, commit it after
the builder resolved it, or abort it.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass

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


# ----------------------------------------------------------------------------------------------- the merge by hand (G-0127)

# The supervisor starts the merge of origin/main and leaves its conflicts in the task's worktree, a builder edits the
# conflicted files, and the supervisor commits only when nothing but those files differs from git's own merge.
ORIGIN_MAIN = "refs/remotes/origin/main"
_MARKERS = (b"<<<<<<< ", b"||||||| ", b">>>>>>> ")
_FILE_MODES = ("100644", "100755")


@dataclass(frozen=True)
class Merge:
    """A merge that stopped with conflicts: the two parents, the conflicted paths and what git merged by itself."""
    head: str
    main: str
    conflicted: tuple
    merged: dict  # path -> (mode, blob) of every path that has no conflict


def _in(directory: str, *args) -> tuple:
    return _git([*_PREFIX[:-1], "-c", "rerere.enabled=false", "--literal-pathspecs", "-C", directory, *args])


def _read(directory: str, *args) -> bytes:
    code, out = _in(directory, *args)
    if code != 0:
        raise gg.GitError("git did not answer")
    return out


def _index(directory: str) -> tuple:
    """({path: (mode, blob)} of the merged entries, {path: {stage: (mode, blob)}} of the conflicted ones)."""
    merged, unmerged = {}, {}
    for record in _read(directory, "ls-files", "--stage", "-z").split(b"\0"):
        if record:
            info, _, raw = record.partition(b"\t")
            mode, blob, stage = info.decode("ascii").split(" ")
            path = raw.decode("utf-8")
            if stage == "0":
                merged[path] = (mode, blob)
            else:
                unmerged.setdefault(path, {})[stage] = (mode, blob)
    return merged, unmerged


def _merging(directory: str) -> bool:
    return _in(directory, "rev-parse", "--verify", "--quiet", "MERGE_HEAD")[0] == 0


def start_merge(root, worktree: str, head: str):
    """Merge origin/main into the clean worktree at `head` and leave the conflicts there. None when it did not stop with
    conflicts that a person can edit: every conflicted path must be a text file that both sides still hold."""
    try:
        directory = gg.check_path(root, worktree, must_exist=True)
        if _merging(directory) or _read(directory, "rev-parse", "HEAD").decode("ascii").strip() != head \
                or _read(directory, "status", "--porcelain", "--untracked-files=all"):
            return None
        main = _read(directory, "rev-parse", "--verify", ORIGIN_MAIN).decode("ascii").strip()
        _in(directory, "merge", "--no-commit", "--no-ff", main)
        merged, unmerged = _index(directory)
        if not unmerged or not _merging(directory):
            return None
        for stages in unmerged.values():
            if not {"2", "3"} <= set(stages) or any(mode not in _FILE_MODES for mode, _blob in stages.values()):
                return None
            if any(b"\0" in _read(directory, "cat-file", "blob", blob) for _mode, blob in stages.values()):
                return None
    except (gg.GitError, gg.PathRefused, ValueError, UnicodeDecodeError):
        return None
    return Merge(head, main, tuple(sorted(unmerged)), merged)


def _resolved(directory: str, merge: Merge):
    """None when the index and the work tree hold the merge with only the conflicted files edited by hand, else a word."""
    merged, unmerged = _index(directory)
    if unmerged:
        return "no_commit"
    for path in merge.conflicted:
        if path not in merged or merged[path][0] not in _FILE_MODES:
            return "no_commit"
        text = _read(directory, "cat-file", "blob", merged.pop(path)[1])
        if any(line.startswith(_MARKERS) for line in text.split(b"\n")):
            return "no_commit"
    if merged != merge.merged:
        return "file_outside_packet"
    if _in(directory, "diff", "--quiet")[0] != 0 or _read(directory, "ls-files", "--others", "--exclude-standard"):
        return "tree_not_clean"
    return None


def finish_merge(root, worktree: str, merge: Merge) -> tuple:
    """(commit, None) when the merge is committed on the branch with only the conflicted files edited, else (None, word):
    `no_commit` (not resolved), `file_outside_packet`, `tree_not_clean`. A builder that committed the merge itself is
    judged the same way."""
    try:
        directory = gg.check_path(root, worktree, must_exist=True)
        pending = _merging(directory)
        if pending:  # a file that is gone, a link or still holds a marker is refused below
            _read(directory, "add", "--", *merge.conflicted)
        word = _resolved(directory, merge)
        if word is not None:
            return None, word
        if pending:
            _read(directory, "commit", "--no-verify", "--no-edit", "--quiet")
        words = _read(directory, "rev-list", "--parents", "-n", "1", "HEAD").decode("ascii").split()
        if words[1:] != [merge.head, merge.main]:
            return None, "no_commit"
    except (gg.GitError, gg.PathRefused, ValueError):
        return None, "no_commit"
    return words[0], None


def abort_merge(root, worktree: str) -> None:
    """Undo a merge that is still in progress, so the branch and its files are as before. Nothing else is touched: with no
    merge in progress this does nothing."""
    try:
        directory = gg.check_path(root, worktree, must_exist=True)
        if _merging(directory):
            _in(directory, "restore", "--source=HEAD", "--staged", "--worktree", "--", ".")
            _in(directory, "merge", "--abort")
    except (gg.GitError, gg.PathRefused):
        pass  # it stays: the next start sees a worktree that is not clean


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
