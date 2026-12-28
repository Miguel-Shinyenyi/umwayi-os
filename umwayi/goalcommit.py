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
import stat
from dataclasses import dataclass

from umwayi import anyproject, goalgit as gg

_BRANCH = re.compile(r"umwayi/g-[a-z]?[0-9]{4,6}-t-[0-9]{2}")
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


MAX_WIP_PATHS = 200


def wip_message(branch: str) -> str:
    return f"umwayi-os supervisor: WIP of a failed builder step on {branch}"


def exit0_message(branch: str) -> str:
    return f"umwayi-os supervisor: the builder's work on {branch}, left uncommitted after an exit 0 run"


def wip_argvs(directory: str, branch: str, paths, exit0: bool = False) -> tuple:
    """G-0706e (E36-10b, Q-1494): (stage, commit) lists of the ONE WIP commit of a failed builder step: the named paths only, so a path that
    was staged by the builder but is not named stays out (`commit -- PATHS` is `--only`). Pure. A bad directory, branch or path is a ValueError."""
    stage, _commit = argvs(directory, branch)
    paths = list(paths)
    if not paths or len(paths) > MAX_WIP_PATHS or not all(safe_relative(p) and not p.startswith("-") for p in paths):
        raise ValueError("bad paths")
    lit = [*_PREFIX[:-1], "--literal-pathspecs", "-C", directory]
    return [*lit, "add", "--all", "--", *paths], [*lit, "commit", "--no-verify", "--quiet", "--message",
                                            exit0_message(branch) if exit0 else wip_message(branch), "--", *paths]


def commit_paths(root, worktree: str, branch: str, paths, exit0: bool = False) -> bool:
    """Stage exactly `paths` and commit them as the supervisor (the identity above). True when both ran with exit 0. Never a push."""
    directory = gg.check_path(root, worktree)
    stage, commit = wip_argvs(directory, branch, paths, exit0)
    try:
        return _git(stage)[0] == 0 and _git(commit)[0] == 0
    except gg.GitError:
        return False


def _git(argv: list) -> tuple:
    """The one way this module starts git. A test replaces it to see every argument list."""
    return gg._spawn(argv)


def commit_worktree(root, worktree: str, branch: str) -> bool:
    """Stage everything in the task's worktree and commit it. True when both ran with exit 0. The worktree must pass goalgit's
    `check_path` (a worktree umwayi made under its worktree root)."""
    directory = gg.check_path(root, worktree)
    stage, commit = argvs(directory, branch)
    tidy_noise(root, directory)  # G-0535: no file of the loop's own is staged
    try:
        if _git(stage)[0] != 0:
            return False
        return _git(commit)[0] == 0
    except gg.GitError:
        return False


# ----------------------------------------------------------------------------------------------- the loop's own files in a branch (G-0535)

# G-0535 (e2e 17, G-M0044 T-01): the task branch tracked `root/.umwayi/panel-seat-count` and `root/.umwayi/role-rotation.json` (main tracked
# them from a567667f to c5260785), and a later run changed them: "not clean ... (kind: modified)". The stage list above is `add --all -- .`,
# so it takes whatever is in the tree. `tidy_noise` runs before it: an untracked file of the loop's own (`goalgit.is_noise`) is deleted and a
# tracked one that was changed goes back to its state at HEAD (the `restore --worktree --source=SHA` list of G-0526). No new git list.
def _status(root, directory: str) -> list:
    st = gg.run_git("status", root, worktree=directory)
    if not st.ok or st.cut:
        raise gg.GitError("git did not answer")
    return gg.status_entries(st.out)


def _head(directory: str) -> str:
    sha = _read(directory, "rev-parse", "HEAD").decode("ascii").strip()
    if not _SHA.fullmatch(sha):
        raise ValueError("bad head")
    return sha


def tidy_noise(root, directory: str, generated: bool = False, own=()) -> bool:
    """Delete untracked files of the loop's own and restore tracked ones (changed in the work tree only) from HEAD. With `generated`, a
    changed tracked file the worktree's generated list names is restored too (the docs build writes it again). R2-08: `own` are the task's
    own status and limits parts (`docs-parts/status-log/G-T.md`); a tracked one that was only changed goes back to HEAD, and umwayi writes
    it again (`write_status_part`). True when something was done. Never raises: any doubt does nothing."""
    try:
        entries = _status(root, directory)
        untracked = [p for c, p in entries if c == "??" and gg.is_noise(p)]
        regen = set(generated_regen(directory) or {}) if generated else set()
        regen |= {p for p in own if isinstance(p, str)} if generated else set()
        changed = [p for c, p in entries if c == " M" and safe_relative(p) and (gg.is_noise(p) or p in regen)]
        done = False
        if changed:
            done = _git(restore_argv(directory, _head(directory), changed))[0] == 0
        if untracked and gg.clear_noise(directory, untracked):
            done = True
        return done
    except (gg.GitError, gg.PathRefused, gg.Refused, ValueError, OSError):
        return False


def tracked_noise(directory: str) -> list:
    """The tracked paths of the branch that are the loop's own files (`goalgit.is_noise`), sorted. Reads the index with the list `_index` uses."""
    merged, _unmerged = _index(directory)
    return sorted(p for p in merged if gg.is_noise(p) and safe_relative(p))


def _commit_all(directory: str, branch: str) -> bool:
    stage, commit = argvs(directory, branch)
    return _git(stage)[0] == 0 and _git(commit)[0] == 0


def drop_tracked_noise(root, worktree: str, branch: str) -> list:
    """The branch holds files of the loop's own (an earlier commit took them in). In a clean worktree at the branch tip they are deleted and
    ONE new commit on top records that: no rewrite, no reset, no force. Returns the paths that were taken out ([] when there were none, the
    tree was not clean or git refused; then the tree is put back to its head). Only `is_noise` paths are ever named."""
    try:
        directory = gg.check_path(root, worktree, must_exist=True)
        if _in(directory, "status", "--porcelain", "--untracked-files=all")[1].strip():
            return []
        paths = tracked_noise(directory)
        if not paths or len(paths) > MAX_REVERT_PATHS:
            return []
        if all(_drop_added(directory, p) for p in paths) and _commit_all(directory, branch):
            return paths
        _in(directory, "restore", "--source=HEAD", "--staged", "--worktree", "--", ".")
        return []
    except (gg.GitError, gg.PathRefused, ValueError):
        return []


def noise_line(goal: str, task: str, paths) -> str:
    """The one fixed line of the clean up (the first five paths, never a content)."""
    paths = list(paths)
    return (f"Goal {goal} task {task}: the branch held {len(paths)} files of umwayi's own ({', '.join(paths[:5])}). One new commit "
            "on the branch took them out again.")


# ----------------------------------------------------------------------------------------------- the revert of a scope failure (G-0526)

# G-0526 (Q-1237): a first build wrote a file outside its packet and the supervisor commit took it into the branch. The fix try starts from
# the kept branch and takes exactly those paths back to their state before the failed try with ONE new commit on top: no rewrite of history,
# no reset, no force. The one new argument list is `RESTORE` (`restore --source=SHA --worktree -- PATH...`, with `--literal-pathspecs`);
# a path the failed try added is deleted as a file, and the stage list and the commit list above are the ones that already exist.
RESTORE_FIXED = ("restore", "--worktree")
MAX_REVERT_PATHS = 200
_SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")


def safe_relative(path) -> bool:
    """True for a plain repo relative path: no leading slash, no `..`, no NUL, newline or backslash, nothing inside `.git`."""
    if not isinstance(path, str) or not path or len(path) > 4096 or path.startswith("/"):
        return False
    if any(c in path for c in ("\0", "\n", "\\")):
        return False
    parts = path.split("/")
    return all(p not in ("", ".", "..", ".git") for p in parts)


def restore_argv(directory: str, source: str, paths) -> list:
    """The one new argument list. Pure. A bad directory, source or path is a ValueError."""
    if not (isinstance(directory, str) and directory.startswith("/") and "\x00" not in directory and "\n" not in directory):
        raise ValueError("bad directory")
    if not (isinstance(source, str) and _SHA.fullmatch(source)):
        raise ValueError("bad source")
    paths = list(paths)
    if not paths or len(paths) > MAX_REVERT_PATHS or not all(safe_relative(p) for p in paths):
        raise ValueError("bad paths")
    return [*_PREFIX[:-1], "--literal-pathspecs", "-C", directory, *RESTORE_FIXED, f"--source={source}", "--", *paths]


def _drop_added(directory: str, rel: str) -> bool:
    """Delete a file (or link) the failed try added, inside the worktree only."""
    root = os.path.realpath(directory)
    full = os.path.join(root, *rel.split("/"))
    if os.path.realpath(os.path.dirname(full)) != os.path.dirname(full) or not full.startswith(root + os.sep):
        return False
    try:
        if os.path.lexists(full):
            os.unlink(full)
    except OSError:
        return False
    d = os.path.dirname(full)
    while d.startswith(root + os.sep):
        try:
            os.rmdir(d)  # only a folder with nothing in it goes
        except OSError:
            break
        d = os.path.dirname(d)
    return True


def main_tip(directory: str):
    """G-0724d: the sha of the newest main this repo knows (`refs/remotes/origin/main`, else `refs/heads/main`), or None. Reads only."""
    for ref in ("refs/remotes/origin/main", "refs/heads/main"):
        code, out = _in(directory, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
        if code == 0 and _SHA.fullmatch(out.decode("ascii", "replace").strip()):
            return out.decode("ascii").strip()
    return None


def _blob(directory: str, rev: str, path: str):
    """The blob name of `path` at `rev`, or None when the path is not there (or git did not answer)."""
    code, out = _in(directory, "rev-parse", "--verify", "--quiet", f"{rev}:{path}")
    return out.decode("ascii", "replace").strip() if code == 0 else None


def main_owned(root, worktree: str, base: str, tip: str, paths) -> set:
    """G-0724d (Q-1817, e2e49: the scope check read the five files PR 590 had merged into main as the builder's, and the take-out sent them back to
    the base): the paths of `paths` that main changed since `base` and that the branch at `tip` holds exactly as main now has them. Such a path
    is main's work, merged into the branch, not the builder's. A path the builder changed on top of main's is not in the set. Never raises."""
    try:
        directory = gg.check_path(root, worktree, must_exist=True)
        main = main_tip(directory)
        if not main or not base:
            return set()
        owned = set()
        for p in paths:
            if safe_relative(p):
                m = _blob(directory, main, p)
                if _blob(directory, base, p) != m and _blob(directory, tip, p) == m:
                    owned.add(p)
        return owned
    except (gg.GitError, gg.PathRefused, ValueError, OSError):
        return set()


def reverted_main_work(root, worktree: str, base: str, tip: str) -> list:
    """G-0724d (Q-1817, pre-publish gate): [(path, short commit and subject of main's change)] of the files that main changed since `base`, that the
    branch at `tip` (which already holds main) deletes or holds as they were at the base. [] when main is not in the branch yet, when nothing was
    reverted, or on any doubt. Never raises."""
    try:
        directory = gg.check_path(root, worktree, must_exist=True)
        main = main_tip(directory)
        if not main or not base or _in(directory, "merge-base", "--is-ancestor", main, tip)[0] != 0:
            return []
        names = _in(directory, "diff", "--name-only", "-z", "--no-renames", base, main)[1].split(b"\0")
        found = []
        for raw in names[:2000]:
            p = raw.decode("utf-8", "replace")
            if not safe_relative(p):
                continue
            m, t, b = _blob(directory, main, p), _blob(directory, tip, p), _blob(directory, base, p)
            if m is not None and t != m and (t is None or t == b):
                why = _in(directory, "log", "-1", "--format=%h %s", f"{base}..{main}", "--", p)[1].decode("utf-8", "replace").strip()
                found.append((p, why[:80]))
        return found
    except (gg.GitError, gg.PathRefused, ValueError, OSError):
        return []


def revert_paths(root, worktree: str, branch: str, before: str, entries) -> bool:
    """Take `entries` ((name-status code, path) pairs, the paths a failed try changed outside its scope) back to their state at the commit
    `before`, in a clean worktree at the branch tip, and commit that on the branch. True only when the commit was made. A path with code
    `A` was added by the failed try and is deleted; any other code is restored from `before`. Anything that fails puts the tree back to
    its head (`restore --source=HEAD`, the list `abort_merge` already uses), so the tree is as it was found."""
    entries = [(c, p) for c, p in entries]
    if not entries or len(entries) > MAX_REVERT_PATHS or not all(isinstance(c, str) and safe_relative(p) for c, p in entries):
        return False
    try:
        directory = gg.check_path(root, worktree, must_exist=True)
        added = [p for c, p in entries if c == "A"]
        kept = [p for c, p in entries if c != "A"]
        # G-0724d (Q-1817): a path that main changed since `before` goes back to main's content, never to the old base: the take-out must not
        # revert work that was merged into main. A path main has deleted is deleted.
        main = main_tip(directory)
        from_main = []
        if main and _in(directory, "rev-parse", "--verify", "--quiet", before + "^{commit}")[0] == 0:
            for p in [*added, *kept]:
                m = _blob(directory, main, p)
                if m != _blob(directory, before, p):
                    from_main.append(p)
            added = [p for p in added if p not in from_main]
            kept = [p for p in kept if p not in from_main]
            gone = [p for p in from_main if _blob(directory, main, p) is None]
            added += gone
            from_main = [p for p in from_main if p not in gone]
        if _in(directory, "status", "--porcelain", "--untracked-files=all")[1].strip():
            return False
        ok = True
        if kept:
            ok = _git(restore_argv(directory, before, kept))[0] == 0
        if ok and from_main:
            ok = _git(restore_argv(directory, main, from_main))[0] == 0
        ok = ok and all(_drop_added(directory, p) for p in added)
        if ok and commit_worktree(root, worktree, branch):
            return True
        _in(directory, "restore", "--source=HEAD", "--staged", "--worktree", "--", ".")
        return False
    except (gg.GitError, gg.PathRefused, ValueError):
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


# --------------------------------------------------------------------------------- resolving by code (muse try 4)

# A builder must still never edit a generated file or a limits number line (the scope file and the scope check keep it
# that way). Before the builder of a merge by hand starts, the supervisor resolves those paths itself, as
# `tools/merge_main.py` does: a listed generated file takes main's version and is regenerated after the builder; a
# known-limits part where both sides only changed the `number:` line takes main's number; `renumber_clashes` then frees
# a number of this branch that main also holds, so the regenerate gives it the next free one. Only the paths that are
# left go to the builder and into its scope. Nothing here weakens a guard: a path the code cannot resolve stays, and
# the caller still refuses a left path a builder may not touch.
GENERATED_LIST = "tools/generated_files.json"  # the same list tools/merge_main.py reads
_NUMBER_LINE = re.compile(r"^number: ([1-9][0-9]{0,5})\n", re.M)  # the same line tools/merge_main.py reads


def generated_regen(worktree: str):
    """{generated path: {"regenerate": the argument lists, "writes": the covered paths}} from the list in the worktree,
    or None when the list cannot be read. Pure file read, no git. A bad entry (no path, no commands) is left out; a
    missing `writes` reads as []."""
    import json

    try:
        with open(os.path.join(worktree, GENERATED_LIST), "rb") as f:
            entries = json.loads(f.read().decode("utf-8"))["files"]
        out = {}
        for e in entries:
            path, regen = e["path"], e["regenerate"]
            writes = e.get("writes", [])
            if isinstance(path, str) and path and isinstance(regen, list) and regen \
                    and all(isinstance(c, dict) and isinstance(c.get("argv"), list) and c["argv"]
                            and all(isinstance(w, str) and w for w in c["argv"]) for c in regen) \
                    and isinstance(writes, list) and all(isinstance(w, str) and w for w in writes):
                out[path] = {"regenerate": [list(c["argv"]) for c in regen], "writes": list(writes)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    return out


def _header_number(text):
    """(the number, its match) of a limits part, read from its header (the lines before the first blank line), or None.
    The same rule tools/merge_main.py uses."""
    head = text.split("\n\n", 1)[0] + "\n"
    m = _NUMBER_LINE.search(head)
    return (int(m.group(1)), m) if m else None


def limits_number_resolution(ours, theirs):
    """The resolved text when both sides of a known-limits part changed only the header `number:` line, or None. Pure.
    Takes main's (theirs) number and keeps the branch's (ours) words, as tools/merge_main.py does."""
    if not (isinstance(ours, str) and isinstance(theirs, str)):
        return None
    try:
        ours_n, theirs_n = _header_number(ours), _header_number(theirs)
    except (AttributeError, TypeError):
        return None
    if ours_n is None or theirs_n is None or ours_n[0] == theirs_n[0]:
        return None
    ours_m, theirs_m = ours_n[1], theirs_n[1]
    if ours[:ours_m.start()] + ours[ours_m.end():] != theirs[:theirs_m.start()] + theirs[theirs_m.end():]:
        return None
    return ours[:ours_m.start()] + theirs[theirs_m.start():theirs_m.end()] + ours[ours_m.end():]


def _limits_part(path):
    """True when `path` is a known-limits part (goaldocs.LIMITS_DIR, read here so the two never drift apart)."""
    from umwayi import goaldocs

    return isinstance(path, str) and path.startswith(goaldocs.LIMITS_DIR + "/") and path.endswith(".md")


def _stage_text(directory: str, path: str, text: bytes) -> bool:
    """Write `text` to `path` in the worktree and stage it. False when the write or the stage failed. A link or an
    escape of the worktree is refused: the path is left for the caller."""
    try:
        full = os.path.join(directory, path)
        if os.path.realpath(full) != full:
            return False
        with open(full, "wb") as f:
            f.write(text)
        return _in(directory, "add", "--", path)[0] == 0
    except (OSError, gg.GitError, ValueError):
        return False


def _take_theirs(directory: str, path: str) -> bool:
    """Stage main's version of the conflicted `path`. False when it cannot be read, written or staged."""
    try:
        blob = _read(directory, "cat-file", "-p", f":3:{path}")
    except (gg.GitError, ValueError):
        return False
    return _stage_text(directory, path, blob)


def _resolve_number(directory: str, path: str) -> bool:
    """Stage the number resolution of the conflicted limits part `path` (main's number, the branch's words). False when
    either side cannot be read or changed more than the number line."""
    try:
        ours = _read(directory, "cat-file", "-p", f":2:{path}").decode("utf-8")
        theirs = _read(directory, "cat-file", "-p", f":3:{path}").decode("utf-8")
    except (gg.GitError, ValueError, UnicodeDecodeError):
        return False
    text = limits_number_resolution(ours, theirs)
    if text is None:
        return False
    try:
        data = text.encode("utf-8")
    except (UnicodeDecodeError, ValueError):
        return False
    return _stage_text(directory, path, data)


def _renumber_clashes(directory: str, main: str) -> None:
    """Free a number of a limits part of this branch that a part at `main` also holds: take the number line out, so the
    regenerate that runs next gives it the next free number. Main's parts are never changed. The same rule
    tools/merge_main.py uses. A part that cannot be read is left alone."""
    from umwayi import goaldocs

    directory = os.path.realpath(directory)  # a root through a link (macOS /var) still compares equal below
    folder = os.path.join(directory, goaldocs.LIMITS_DIR)
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return
    found = {}
    for name in names:
        if name.startswith("00-") or not name.endswith(".md"):
            continue
        full = os.path.join(folder, name)
        if os.path.realpath(full) != full:
            continue
        try:
            with open(full, "rb") as f:
                text = f.read().decode("utf-8")
            n = _header_number(text)
            if n is None:
                continue
            rel = f"{goaldocs.LIMITS_DIR}/{name}"
            on_main = _in(directory, "cat-file", "-e", f"{main}:{rel}")[0] == 0
            found.setdefault(n[0], []).append((rel, full, text, n[1], on_main))
        except (OSError, ValueError, UnicodeDecodeError):
            continue
    for number, parts in sorted(found.items()):
        if len(parts) < 2 or not any(on_main for *_x, on_main in parts):
            continue
        keep = parts[0][0] if all(on_main for *_x, on_main in parts) else None
        for rel, full, text, m, on_main in parts:
            if rel == keep or (keep is None and on_main):
                continue
            try:
                with open(full, "wb") as f:
                    f.write((text[:m.start()] + text[m.end():]).encode("utf-8"))
            except (OSError, ValueError):
                pass


def auto_resolve_merge(root, worktree: str, merge: Merge):
    """Resolve by code the conflicted paths a builder must never edit, and stage them: a listed generated file takes
    main's version; a known-limits part that only changed the number line takes main's number; then clashing numbers of
    this branch are freed for the regenerate. Returns (resolved, remaining): the conflicted paths the code resolved and
    the ones still left for the builder. When the generated list cannot be read nothing is resolved: the caller refuses
    as before. Never raises: a path the code cannot resolve stays in remaining."""
    resolved, remaining = [], []
    try:
        directory = gg.check_path(root, worktree, must_exist=True)
        try:
            use = anyproject.tool_enabled(root, "generated_files")
        except Exception:  # noqa: BLE001  any doubt uses the list
            use = True
        entries = generated_regen(directory) if use else None
        if entries is None:
            return (), tuple(merge.conflicted)
        for path in merge.conflicted:
            try:
                if path in entries:
                    done = _take_theirs(directory, path)
                elif _limits_part(path):
                    done = _resolve_number(directory, path)
                else:
                    done = False
            except (gg.GitError, gg.PathRefused, OSError, ValueError, UnicodeDecodeError):
                done = False
            (resolved if done else remaining).append(path)
        if resolved:
            try:
                _renumber_clashes(directory, merge.main)
            except (gg.GitError, OSError, ValueError):
                pass
    except (gg.GitError, gg.PathRefused, ValueError):
        return (), tuple(merge.conflicted)
    return tuple(resolved), tuple(remaining)


def number_part(branch: str) -> str:
    """The one path a number commit may hold: the task's status part. `umwayi/g-0002-t-01` gives `docs-parts/status-log/G-0002-T-01.md`."""
    if not (isinstance(branch, str) and _BRANCH.fullmatch(branch)):
        raise ValueError("bad branch")
    return "docs-parts/status-log/" + branch.split("/", 1)[1].upper() + ".md"


def status_part_text(date: str, goal: str, task: str, nfiles: int) -> str:
    """G-0587: a minimal status part made from facts umwayi knows (the date, the goal and task ids, the count of files the task changed).
    No helper text and no free text. It is the form `goaldocs.read_status_part` reads: date, pr none, what, tests, one newline at the end."""
    n = int(nfiles)
    return f"date: {date}\npr: none\nwhat: {goal} {task}: {n} file{'s' if n != 1 else ''} changed, written by umwayi, not the helper\ntests: none\n"


def write_status_part(root, worktree: str, branch: str, rel: str, text: str) -> bool:
    """G-0587, G-0592: write the task's status part (a missing or invalid one) in its worktree and commit that one path as the supervisor. True
    when both ran. Derivable bookkeeping is made by the tool, not asked of the model (towncrier and release-please make their entries the same way).
    A path that is not a plain relative one, a link, a folder in the way, or a parent that leaves the worktree is False and nothing is written.
    G-0592: the tree must hold no other change (`status --porcelain`); with one, or when that cannot be read, nothing is written and nothing is
    committed. The commit names the one path (`commit -- PATH`), so no other staged path can go in. A failed write or commit leaves the tree
    as it was: the new file is removed, an old one is restored. The commit has no `--no-verify`: `_PREFIX` already turns every hook off.
    The message and the part's `what` line say that umwayi wrote it and not the helper."""
    directory = gg.check_path(root, worktree)
    if not safe_relative(rel) or not isinstance(text, str):
        return False
    target = os.path.join(directory, rel)
    pre = [*_PREFIX, directory]
    try:
        code, out = _git([*pre, "status", "--porcelain", "--untracked-files=all"])
        if code != 0 or out.strip():
            return False
        existed = os.path.lexists(target)
        if existed and not stat.S_ISREG(os.lstat(target).st_mode):
            return False
    except (gg.GitError, OSError, ValueError):
        return False
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        real = os.path.realpath(os.path.dirname(target))
        if os.path.commonpath([real, os.path.realpath(directory)]) != os.path.realpath(directory):
            return False
        path = os.path.join(real, os.path.basename(target))
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        if _git([*pre, "add", "--", rel])[0] == 0 and _git(
                [*pre, "commit", "--quiet", "--message", f"{AUTHOR}: the status part of {branch}, written by umwayi, not the helper", "--", rel])[0] == 0:
            return True
    except (gg.GitError, OSError, ValueError):
        pass
    _undo_part(pre, target, rel, existed)
    return False


def _undo_part(pre: list, target: str, rel: str, existed: bool) -> None:
    """Put the one path back as it was after a failed write or commit. Never raises."""
    try:
        _git([*pre, "reset", "--quiet", "--", rel])
        if existed:
            _git([*pre, "checkout", "--quiet", "--", rel])
        elif os.path.lexists(target):
            os.remove(target)
    except (gg.GitError, OSError, ValueError):
        pass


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
