"""G-0677q (auditor RC13): the changes of a failed try that were saved as `T-01.outside.patch` are used again by the next fix try.

Pure Python, no subprocess, no git: a saved patch (text diffs of tracked files, `git diff --binary`) is applied to the fresh worktree,
and the untracked files of the saved folder are copied in. Everything is checked first and written after, or nothing is written:
a path that `ok` refuses (protected, outside the packet, unsafe), a binary, new, deleted, renamed or mode change, a hunk whose lines
do not match the file, or a file that is already there for an untracked copy refuses the whole reuse with one fixed reason.
The caller says one fixed line and the try goes on without the changes, as it did before this module."""
import os
import re
from pathlib import Path

MAX_FILES = 40
_HEAD = re.compile(r"^diff --git a/(\S+) b/(\S+)$")
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_REFUSED = ("GIT binary patch", "new file mode", "deleted file mode", "rename ", "old mode", "new mode", "similarity index",
            "\\ No newline")


class Reason(str):
    """G-0702a (E36-10): a fixed reason word that also names the file and the cause of a `path_refused`. It equals the plain word, so every
    caller and test that compares words is unchanged."""
    path = None
    cause = None


def _refuse(path, cause):
    r = Reason("path_refused")
    r.path, r.cause = path, cause
    return r


CAUSE_SCOPE = "the file is outside the task's files or protected"
CAUSE_LINK = "a link in the path leads out of the tree"


def _safe(rel):
    return isinstance(rel, str) and bool(rel) and not rel.startswith("/") and ".." not in rel.split("/") and "\\" not in rel \
        and rel.isprintable()


def _inside(worktree, path):
    """G-0683 (guide G-0394 ask 3): True when the real path of `path` is the worktree or under it. A link in a folder part of the path
    (not only the last part) leads out of the tree, so it is refused."""
    try:
        real, top = os.path.realpath(str(path)), os.path.realpath(str(worktree))
    except (OSError, ValueError):
        return False
    return real == top or real.startswith(top.rstrip(os.sep) + os.sep)


def _blocks(text):
    cur = None
    for line in text.split("\n"):
        m = _HEAD.match(line)
        if m:
            if cur:
                yield cur
            cur = [m.group(1), m.group(2), []]
        elif cur is not None:
            cur[2].append(line)
    if cur:
        yield cur


def _apply_hunks(old, body):
    """The new lines of a file after the hunks of `body`, or None when a hunk does not fit exactly."""
    out, pos, i = [], 0, 0
    while i < len(body) and not body[i].startswith("@@"):
        if not body[i].startswith(("---", "+++", "index ")):
            return None
        i += 1
    while i < len(body):
        m = _HUNK.match(body[i])
        if not m:
            if body[i] == "" and i == len(body) - 1:
                break
            return None
        start = int(m.group(1)) - (0 if m.group(2) == "0" else 1)
        if start < pos or start > len(old):
            return None
        out += old[pos:start]
        pos = start
        i += 1
        while i < len(body) and not body[i].startswith("@@"):
            tag, rest = body[i][:1], body[i][1:]
            if body[i] == "" and i == len(body) - 1:
                break
            if tag == " ":
                if pos >= len(old) or old[pos] != rest:
                    return None
                out.append(rest)
                pos += 1
            elif tag == "-":
                if pos >= len(old) or old[pos] != rest:
                    return None
                pos += 1
            elif tag == "+":
                out.append(rest)
            else:
                return None
            i += 1
    return out + old[pos:]


_INDEX = re.compile(r"^index ([0-9a-f]{4,64})\.\.[0-9a-f]{4,64}")
CAUSE_STALE = "the file changed on main since the patch was made"


def _stale(path, body):
    """G-0724d (Q-1817): True when the `index OLD..NEW` line of a diff names a blob that is not the file in the tree now. The saved patch
    was made against that blob; a file that main changed since must not be written over from it. No index line (a hand made patch): False."""
    import hashlib
    for line in body:
        m = _INDEX.match(line)
        if m:
            try:
                data = path.read_bytes()
            except OSError:
                return True
            return not hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest().startswith(m.group(1))
    return False


def plan(patch, worktree, ok, skipped=None):
    """[(path, new text)] for the tracked files of `patch` (bytes), or a fixed reason word (str): `unreadable`, `too_many`, `unsupported`,
    `path_refused`, `no_match`. Reads only. G-0724d: a file whose blob in the tree is not the one the patch was made against is left out
    and, when `skipped` is a list, added to it as (path, cause)."""
    try:
        text = patch.decode("utf-8")
    except UnicodeDecodeError:
        return "unreadable"
    blocks = list(_blocks(text))
    if len(blocks) > MAX_FILES:
        return "too_many"
    work = []
    for a, b, body in blocks:
        if a != b or not _safe(a):
            return "unsupported"
        if any(line.startswith(_REFUSED) for line in body):
            return "unsupported"
        if not ok(a):
            return _refuse(a, CAUSE_SCOPE)
        path = Path(worktree).joinpath(*a.split("/"))
        if not _inside(worktree, path):
            return _refuse(a, CAUSE_LINK)
        try:
            if path.is_symlink() or not path.is_file():
                return "no_match"
            old = path.read_text(encoding="utf-8").split("\n")
        except (OSError, UnicodeDecodeError):
            return "no_match"
        if _stale(path, body):
            if skipped is not None:
                skipped.append((a, CAUSE_STALE))
            continue
        new = _apply_hunks(old, body)
        if new is None:
            return "no_match"
        work.append((path, "\n".join(new)))
    return work


def untracked_plan(folder, worktree, ok):
    """[(source, destination)] for the files of the saved folder, or a fixed reason word. A file already in the tree refuses."""
    pairs = []
    folder = Path(folder)
    if not folder.is_dir():
        return pairs
    for dirpath, _dirs, files in os.walk(folder):
        for f in files:
            src = Path(dirpath) / f
            rel = src.relative_to(folder).as_posix()
            if not _safe(rel) or src.is_symlink():
                return "unsupported"
            if not ok(rel):
                return _refuse(rel, CAUSE_SCOPE)
            dest = Path(worktree).joinpath(*rel.split("/"))
            if not _inside(worktree, dest):
                return _refuse(rel, CAUSE_LINK)
            if dest.exists() or dest.is_symlink():
                return "no_match"
            try:
                if "\0" in src.read_bytes().decode("utf-8"):  # G-0683: a binary file is refused here as `GIT binary patch` is in a diff
                    return "unsupported"
            except (OSError, UnicodeDecodeError):
                return "unsupported"
            pairs.append((src, dest))
    if len(pairs) > MAX_FILES:
        return "too_many"
    return pairs


def reuse(patch_path, worktree, ok, skipped=None):
    """Apply the saved patch and copy the saved untracked files into `worktree`. Returns (count of files, None) or (0, reason word).
    Nothing is written unless every file can be written. G-0724d: `skipped` (a list) receives (path, cause) of each file left out."""
    patch_path = Path(patch_path)
    folder = patch_path.with_name(patch_path.name[:-len(".patch")]) if patch_path.name.endswith(".patch") else None
    try:
        data = patch_path.read_bytes() if patch_path.is_file() else b""
    except OSError:
        return 0, "unreadable"
    tracked = plan(data, worktree, ok, skipped) if data.strip() else []
    if isinstance(tracked, str):
        return 0, tracked
    extra = untracked_plan(folder, worktree, ok) if folder is not None else []
    if isinstance(extra, str):
        return 0, extra
    if not tracked and not extra:
        return 0, "nothing"
    try:
        for path, text in tracked:
            path.write_text(text, encoding="utf-8")
        for src, dest in extra:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(src.read_bytes())
    except OSError:
        return 0, "unreadable"
    return len(tracked) + len(extra), None
