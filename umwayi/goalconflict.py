"""Goal publish: resolve a merge conflict where both sides only add lines (G-0069 T-02).

`resolve(root, goal, task, path, tip, log)` is called by `umwayi/goalpush.py` when the merge tool said Ask me first (exit
3) in the task's worktree. In this order:

  1. the worktree is clean at the reviewed tip, and `git merge --no-commit --no-ff` of origin/main really leaves conflicts
     (else the word is `merge_failed`, as before);
  2. every conflicted file is a plain text file that the base, the task and main all hold with one mode, is not protected
     and not generated, and each side kept every base line in order (only added lines). Else `conflict`;
  3. each conflict is resolved by keeping both sides, the task's lines first;
  4. the task's own check runs: the acceptance checks of the approved packet that are a `python3 -m unittest tests.NAME
     passes` or `The command python3 -m unittest tests.NAME exits 0` sentence, as a fixed argument list with no shell. A
     packet with no such check is `conflict_no_check`, and a check that does not exit 0 or that changes the tree is
     `conflict_check`;
  5. only then is the merge committed. Until then every refusal ends with `git merge --abort`, so the branch stays at the
     reviewed tip. The kill switch is looked at before the merge, before each check and before the commit.

Nothing here pushes. git runs through the one runner of `umwayi/goalgit.py` with fixed argument lists, no hooks and no
signing. A logbook entry is written before the merge (no entry, no merge) and after it. Entries and results hold ids,
counts and fixed words, never file text, a path or output.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import stat
import sys
import tempfile

from umwayi import anyproject, goalgit as gg, goalpacket as gp, goalstate as gs, kill
from umwayi.errors import UmwayiError

ORIGIN_MAIN = "refs/remotes/origin/main"
GENERATED_LIST = "tools/generated_files.json"
UNITTEST = "python3 -m unittest"
MARKER = 40  # the length of a conflict marker of `merge-file`; a file that holds such a line is not resolved
_SHA = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_CHECK = re.compile(r"(The command )?python3(?: -[Bb])? -m unittest((?: tests(?:\.[A-Za-z_][A-Za-z0-9_]*)+)+)"
                    r" (?(1)exits 0|pass(?:es)?)\.?")  # two wordings: `... passes` and `The command ... exits 0`
_PREFIX = ("git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-c", "commit.gpgSign=false",
           "-c", "rerere.enabled=false", "-c", "user.name=umwayi-os supervisor", "-c", "user.email=umwayi-os@invalid",
           "--literal-pathspecs", "-C")


class _Refuse(Exception):
    def __init__(self, word):
        super().__init__(word)
        self.word = word


def _git(directory: str, *args) -> tuple:
    """The one way this module starts git: (exit code, output)."""
    return gg._spawn([*_PREFIX, directory, *args])


def _ok(directory: str, *args) -> bytes:
    code, out = _git(directory, *args)
    if code != 0:
        raise _Refuse("merge_failed")
    return out


def _run_check(argv: list, worktree: str):
    """Start one check in the worktree (goalrun's one place for a repo tool). Its exit code or None. A test replaces it."""
    from umwayi import goalrun  # late, as in goalpush
    return goalrun._run_tool(argv, worktree, goalrun.tool_environ())


def check_argvs(checks, command=None) -> list:
    """The argument lists of the checks that name the test command. The
    default command reads the unittest sentences of the fixed shape, as
    before; another command of the project reads its own two wordings
    (`<cmd> passes` and `The command <cmd> exits 0`). Pure. Other
    checks give nothing; a command that cannot be split gives nothing,
    never an error."""
    if command is None or command == UNITTEST:
        out = []
        for text in checks:
            m = _CHECK.fullmatch(text) if isinstance(text, str) else None
            if m:
                out.append([sys.executable, "-B", "-m", "unittest", *m.group(2).split()])
        return out
    try:
        argv = shlex.split(command)
    except (ValueError, AttributeError):
        return []
    if not argv:
        return []
    wants = {f"{command} passes", f"{command} passes.",
             f"The command {command} exits 0", f"The command {command} exits 0."}
    return [list(argv) for text in checks if isinstance(text, str) and text.strip() in wants]


def _project_command(root):
    """The test command of the project at root, or None on any doubt
    (the checks then read as today)."""
    try:
        return anyproject.test_command(root)
    except Exception:  # noqa: BLE001  the checks read as before
        return None


def task_checks(root, goal: str, task: str) -> list:
    """`check_argvs` of the approved packet of the task, with the
    project's own test command. Empty when the record cannot be read
    or its hash does not fit."""
    try:
        t = gs.read_task(root, goal, task)
        packet = gp.packet_from_dict(t["packet"])
    except (UmwayiError, ValueError):
        return []
    return check_argvs(packet.checks, _project_command(root)) if packet.sha256() == t["sha256"] else []


def only_adds(base: list, side: list) -> bool:
    """True when every line of `base` is in `side`, in order: the side changed and deleted nothing. Pure."""
    rest = iter(side)
    return all(any(line == other for other in rest) for line in base)


def keep_both(marked: bytes):
    """The text of a `merge-file --diff3` result with both sides of every conflict kept, ours first. None when a conflict has
    base lines or the markers are not whole. Pure."""
    start, base, middle, end = (c * MARKER for c in (b"<", b"|", b"=", b">"))
    out, ours, theirs, part = [], [], [], None
    for line in marked.splitlines(keepends=True):
        if part is None and line.startswith(start):
            part, ours, theirs = "ours", [], []
        elif part == "ours" and line.startswith(base):
            part = "base"
        elif part == "base" and line.startswith(middle):
            part = "theirs"
        elif part == "theirs" and line.startswith(end):
            out += ours + theirs
            part = None
        elif part == "ours":
            ours.append(line)
        elif part == "theirs":
            theirs.append(line)
        elif part == "base":
            return None
        else:
            out.append(line)
    return None if part is not None else b"".join(out)


def _merge_both(directory: str, base: bytes, ours: bytes, theirs: bytes) -> bytes:
    """The three versions of one file with both sides' additions, or _Refuse("conflict")."""
    versions = {"ours": ours, "base": base, "theirs": theirs}
    for data in versions.values():
        if b"\0" in data or any(line.startswith(tuple(c * MARKER for c in (b"<", b"|", b"=", b">")))
                                for line in data.split(b"\n")):
            raise _Refuse("conflict")
    lines = {k: v.splitlines(keepends=True) for k, v in versions.items()}
    if not (only_adds(lines["base"], lines["ours"]) and only_adds(lines["base"], lines["theirs"])):
        raise _Refuse("conflict")
    with tempfile.TemporaryDirectory(prefix="umwayi-conflict-") as tmp:
        names = []
        for name in ("ours", "base", "theirs"):
            names.append(os.path.join(tmp, name))
            with open(names[-1], "wb") as f:
                f.write(versions[name])
        code, marked = _git(directory, "merge-file", "-p", "--diff3", f"--marker-size={MARKER}", *names)
    merged = keep_both(marked) if 0 <= code < 128 else None  # the exit code counts the conflicts; above that it failed
    if merged is None:
        raise _Refuse("conflict")
    result = merged.splitlines(keepends=True)
    if not (only_adds(lines["ours"], result) and only_adds(lines["theirs"], result)):
        raise _Refuse("conflict")  # a line of one side would be lost
    return merged


def _generated(directory: str) -> set:
    path = os.path.join(directory, GENERATED_LIST)
    if not os.path.lexists(path):
        return set()
    try:
        with open(path, "rb") as f:
            return {e["path"] for e in json.loads(f.read().decode("utf-8"))["files"]}
    except (OSError, ValueError, KeyError, TypeError):
        raise _Refuse("conflict") from None


def _unmerged(directory: str) -> dict:
    """{path: {stage: (mode, blob)}} of the index."""
    found = {}
    for record in _ok(directory, "ls-files", "--unmerged", "-z").split(b"\0"):
        if record:
            info, _, path = record.partition(b"\t")
            mode, blob, number = info.decode("ascii").split(" ")
            found.setdefault(path.decode("utf-8"), {})[number] = (mode, blob)
    return found


def _resolve_files(directory: str, unmerged: dict) -> None:
    generated = _generated(directory)
    results = {}
    for path, stages in unmerged.items():  # every file is judged before the first one is written
        modes = {mode for mode, _blob in stages.values()}
        if set(stages) != {"1", "2", "3"} or len(modes) != 1 or modes.pop() not in ("100644", "100755") \
                or gp.is_protected(path) or path in generated:
            raise _Refuse("conflict")
        results[path] = _merge_both(directory, *(_ok(directory, "cat-file", "blob", stages[n][1]) for n in "123"))
    for path, data in results.items():
        full = os.path.join(directory, path)
        if os.path.realpath(full) != full or not stat.S_ISREG(os.lstat(full).st_mode):
            raise _Refuse("conflict")
        with open(full, "wb") as f:
            f.write(data)
        _ok(directory, "add", "--", path)


def _stop_if_killed(root) -> None:
    if kill.stopped(kill.state(root)):
        raise _Refuse("kill")


def _unchanged(directory: str, tip: str, tree: bytes) -> bool:
    """True when a check left the head, the index and the work tree as they were."""
    return _ok(directory, "rev-parse", "HEAD").strip().decode("ascii") == tip and _ok(directory, "write-tree") == tree \
        and _git(directory, "diff", "--quiet")[0] == 0 and not _ok(directory, "ls-files", "--others", "--exclude-standard")


def resolve(root, goal: str, task: str, path: str, tip: str, log):
    """None when the merge of origin/main is committed on the task branch with both sides kept and the task's check passed.
    Otherwise one word and the branch is not moved: `merge_failed`, `conflict`, `conflict_no_check`, `conflict_check`,
    `kill` or `unlogged`. `path` is the task's worktree, already verified; `log(what, counts)` writes one entry."""
    try:
        directory = gg.check_path(root, path, must_exist=True)
        if gg.dirty(root, goal, task, tip=tip) is not None:
            return "merge_failed"  # the tool left something behind: nothing is touched
        code, out = _git(directory, "rev-parse", "--verify", "--quiet", ORIGIN_MAIN)
        main = out.decode("ascii", "replace").strip()
        if code != 0 or not _SHA.fullmatch(main):
            return "merge_failed"
    except (gg.GitError, gg.Refused, gg.PathRefused):
        return "merge_failed"
    if kill.stopped(kill.state(root)):
        return "kill"
    if not log("conflict resolution starts", "Merges to try: 1."):
        return "unlogged"
    word, files, runs, committed = "merge_failed", 0, 0, False
    try:
        _git(directory, "merge", "--no-commit", "--no-ff", main)
        unmerged = _unmerged(directory)
        if not unmerged:
            raise _Refuse("merge_failed")  # the tool asked for another reason than a conflict
        _resolve_files(directory, unmerged)
        files = len(unmerged)
        checks = task_checks(root, goal, task)
        if not checks:
            raise _Refuse("conflict_no_check")
        tree = _ok(directory, "write-tree")
        for argv in checks:
            _stop_if_killed(root)
            runs += 1
            code = _run_check(argv, directory)
            if code != 0 or not _unchanged(directory, tip, tree):
                raise _Refuse("conflict_check")
        _stop_if_killed(root)
        _ok(directory, "commit", "--no-verify", "--no-edit", "--quiet")
        committed, word = True, None
    except _Refuse as e:
        word = e.word
    except (gg.GitError, OSError, ValueError):
        word = "merge_failed"
    finally:
        if not committed:
            try:  # the tree was clean at the start, so an edit of the check is dropped, or git would refuse the abort
                _git(directory, "restore", "--worktree", "--", ".")
                _git(directory, "merge", "--abort")
            except gg.GitError:
                pass
        recorded = log("conflict resolution ended",
                       f"Files resolved: {files}. Check runs: {runs}. Merge commits: {1 if committed else 0}.")
    if not recorded and word is None:
        return "unlogged"
    return word
