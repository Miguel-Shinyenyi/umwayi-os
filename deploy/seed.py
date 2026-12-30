"""The seed step (G-0326): the personal files of a root reach a project on Modal, once, without going through git.

A fresh slice clones the public repo and has none of the files that stay out of git: the queue, `agents.yaml`,
`autonomy.yaml`, `main-goal.md`, `memory/`, the logbook files. The owner copies them to the project's Volume through the
terminal (`docs/umwayi-seed.sh`, which runs `modal volume put`) into the folder `seed/` at the top of the Volume. A slice
then does two small steps, in the way a new user's home is filled from /etc/skel: it never overwrites a file that is there.

    stage  (`apply`)  at slice start, after the home is restored and the project's user exists: the files of `seed/` are
                      copied into `<home>/.seed/`, owned by the project's user. The marker `seed/.applied` (a count only) says
                      it was done; a later slice stages nothing until the owner adds a marker `seed/.again`. n59 (e2e60): the
                      marker is NOT written at stage time (a container preempted after it restored an older snapshot and the seed
                      was lost for good). The stage writes `<home>/.seed-pending` (in the home, so a snapshot carries it); `place`
                      marks it placed; the next start writes `.applied` and drops `.again` only when the home came back from a
                      snapshot that holds that note, so the placed files are on the Volume. A start whose snapshot lacks the note
                      stages again, which is safe: no file is overwritten, and `.again` files are replaced again.
    place  (`place`)  in the driver's `prepare`, after the clone: each staged file that is absent from the project's root
                      is copied there (folders mode 0700, files 0600), and the root's own `.git/info/exclude` gets a line
                      for each name, so a builder cannot commit a personal file into the public repo. The staging is
                      removed. No file is ever overwritten, except the three whole files of rule A on a seed staged with `.again` (G-0347) and the
                      two TRACKED personal files (`rules.yaml`, `units.yaml`), which replace the generic committed copy whenever
                      they are staged (G-0350a).

Only counts are printed. No file name and no content is ever printed or returned except by `plan`, which is names and
sizes for the owner's own terminal. Standard library only; nothing here uses the network or starts a process.

    python3 -m deploy.seed plan --root DIR [--queue-file NAME] [--with-state]   names and sizes; exit 2 when anything is refused
    python3 -m deploy.seed info PROJECT [--projects FILE]                       volume=NAME and queue_file=NAME
"""
from __future__ import annotations

import os
import re
import shutil
import stat
import sys
from pathlib import Path

SEED_DIR = "seed"  # inside a project's Volume store
STAGE_DIR = ".seed"  # inside a project's home
APPLIED, AGAIN = ".applied", ".again"
# G-0347: the whole files of rule A (the owner's machine is the primary, Modal receives them). A seed staged with the
# `.again` marker replaces these three in the root; every other file is still never overwritten.
MAIN_GOAL_LINE = "Main goal: the seeded text goes through main goal creation at the next slice, after the helpers got the context and the code map (sha %s)."
REPLACE_NAMES = ("main-goal.md", "agents.yaml", "autonomy.yaml")
# G-0350a: `rules.yaml` and `units.yaml` are TRACKED in the public repo (a generic version the clone already has), and the
# owner's live files differ (rules: the goal agent rules; units: the open budget). The clone always has them, so "absent" never
# holds: a staged copy REPLACES the generic one, on a first seed too. Each is then hidden from git with `skip-worktree` (as on the
# owner's machine), or the root would count as changed and the fast forward of the next slice would be refused.
REPLACE_TRACKED = ("rules.yaml", "units.yaml")
# G-0419 (the owner, 2026-12-21): the panel's earlier shadow rows travel to the project as a MERGE file, never a replace. The staged
# file goes into `<home>/panel-shadow.jsonl` (where the driver reads it), not into the root.
SHADOW_ROWS = "panel-shadow.jsonl"
TEMPLATE_NAME = "approval-template.json"  # G-0422: the facts the panel copies for a first approval, placed in `<root>/.umwayi/`
WORKTREES_SUFFIX = "-worktrees"  # umwayi/goalgit.py SUFFIX: the goal worktrees live in `<root real path>-worktrees`
# `cwd__prefix: /abs/...-worktrees[/more]` (also `path__prefix`, `input_path__prefix`, `input_filePath__prefix`); group 3 is the worktree root part.
PREFIX_LINE = re.compile(r"""^(\s*(?:-\s+)?(?:cwd|path|input_path|input_filePath)__prefix:\s*)(["']?)(/[^"'#\r\n]*?-worktrees)([^"'#\r\n]*?)(\2)(\s*(?:#.*)?)$""")
WORKDIR_FOLDER = "agentwork"  # G-0347: in the project's home; where a `workdir:` of another machine is moved to
# `workdir: /abs/path` (list dash, quotes and a trailing comment allowed); group 3 is the path, groups 1, 2, 4 and 5 stay as they are.
WORKDIR_LINE = re.compile(r"""^(\s*(?:-\s+)?workdir:\s*)(["']?)(/[^"'#\r\n]*?)(\2)(\s*(?:#.*)?)$""")
BACKUP_DIR = ".seed-backup"  # G-0351: in the project's home (not in the root's git tree): `<home>/.seed-backup/YYYY-MM-DD/<name>`
PENDING = ".seed-pending"  # n59: in the home; `staged=N`, `again=STAMP` (the `.again` marker's stamp, 0 for none), `placed=0|1`
LINE_COMMIT = "project %s: Seed: staged %d files, applied, marker written (the restored snapshot holds them)."
REPLACE_MARK = ".seed-replace"  # next to STAGE_DIR in the home, so the staged files stay only seed files
MAX_FILE = 64 << 20  # bytes in one file
MAX_TOTAL = 1 << 30  # bytes in the whole seed
MAX_FILES = 20000
NAMES = ("agents.yaml", "autonomy.yaml", "main-goal.md", "LOGBOOK.md", "LOGBOOK.record", *REPLACE_TRACKED)  # the queue file is added
FOLDERS = ("memory",)
STATE_FOLDERS = (".umwayi",)  # only with `--with-state`: it can be large
# Inside a state folder: a lock or a pid says that a process runs on the machine it was made on, so it must not travel; a
# token is a secret; a backup is a copy of what is already there. They are left out, not refused, and only counted.
LEFT_OUT_SUFFIXES = (".lock", ".pid", ".sock", ".token", ".tmp")
LEFT_OUT_FOLDERS = ("backup",)
# G-0327 point 5: a name that holds one of these words (any case) is a secret or a login whatever its suffix: left out and counted,
# in a state folder only (a plain file of the seed set, such as `agents.yaml`, is named by the allowlist above).
LEFT_OUT_WORDS = ("token", "auth", "secret", "key", "credential", "password")
REASONS = ("symlink", "kind", "too_big", "too_many", "too_large")  # the closed set of why an entry is refused


def safe_rel(rel) -> bool:
    """A relative path of plain parts: no `..`, no `.`, no empty part, not absolute, no backslash or NUL."""
    if not isinstance(rel, str) or not rel or "\0" in rel or "\\" in rel or rel.startswith("/"):
        return False
    return all(part not in ("", ".", "..") for part in rel.split("/"))


_PARTS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")
_JOINED = re.compile(r"(?:api)?(?:(?:%s)s?)+" % "|".join(LEFT_OUT_WORDS + ("passwd", "oauth")))


def _secret_name(name: str) -> bool:
    """G-0328 point 6: a name is a secret when one of its WORD PARTS is a listed word (or the plural, or a joined run of listed
    words such as `authtoken` or `apikey`). The parts are split at dots, hyphens, underscores, spaces, digits and camel case
    (`AuthToken` is Auth and Token). `monkey.md`, `author.md`, `keyboard.md` and `turkey.md` are not secrets: `key` and `auth`
    are only part of a longer word there."""
    return any(_JOINED.fullmatch(part.lower()) for part in _PARTS.findall(name))


def _queue_name(queue_file) -> str:
    if not isinstance(queue_file, str) or "/" in queue_file or not safe_rel(queue_file):
        raise ValueError("the queue file is a plain file name")
    return queue_file


def plan(root, queue_file, with_state: bool = False, max_file: int = MAX_FILE, max_files: int = MAX_FILES,
         max_total: int = MAX_TOTAL) -> dict:
    """What would be seeded from the root `root`: `{"files": [(rel, size)], "refused": [(rel, reason word)], "left_out": n}`, the lists sorted.
    Names and sizes only. A symlink anywhere, anything that is not a regular file or a folder, a file over `max_file`, more
    than `max_files` files or more than `max_total` bytes is refused, never followed."""
    queue = _queue_name(queue_file)
    root = Path(root)
    files, refused, total, left_out = [], [], 0, 0

    def take(rel: str, path: Path) -> None:
        nonlocal total
        try:
            info = os.lstat(path)
        except OSError:
            return
        if stat.S_ISLNK(info.st_mode):
            refused.append((rel, "symlink"))
        elif not stat.S_ISREG(info.st_mode):
            refused.append((rel, "kind"))
        elif info.st_size > max_file:
            refused.append((rel, "too_big"))
        elif len(files) >= max_files:
            refused.append((rel, "too_many"))
        elif total + info.st_size > max_total:
            refused.append((rel, "too_large"))
        else:
            files.append((rel, info.st_size))
            total += info.st_size

    for name in (*NAMES, queue):
        path = root / name
        if os.path.lexists(path):
            take(name, path)
    for folder in (*FOLDERS, *(STATE_FOLDERS if with_state else ())):
        base = root / folder
        if os.path.islink(base):
            refused.append((folder, "symlink"))
            continue
        if not base.is_dir():
            continue
        state = folder in STATE_FOLDERS
        for here, dirs, names in os.walk(base):
            dirs.sort()
            for entry in sorted(dirs):  # a symlinked folder is listed by os.walk as a folder: refuse it, do not enter it
                if os.path.islink(os.path.join(here, entry)):
                    refused.append((os.path.relpath(os.path.join(here, entry), root).replace(os.sep, "/"), "symlink"))
            dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(here, d))]
            if state and Path(here) == base:
                for gone in [d for d in dirs if d in LEFT_OUT_FOLDERS]:
                    left_out += sum(len(n) for _, _, n in os.walk(base / gone))
                dirs[:] = [d for d in dirs if d not in LEFT_OUT_FOLDERS]
            if state:  # a folder named with a secret word is left out whole, at any depth
                for gone in [d for d in dirs if _secret_name(d)]:
                    left_out += sum(len(n) for _, _, n in os.walk(Path(here) / gone))
                dirs[:] = [d for d in dirs if not _secret_name(d)]
            for entry in sorted(names):
                full = Path(here) / entry
                if state and (entry.endswith(LEFT_OUT_SUFFIXES) or _secret_name(entry)):
                    left_out += 1
                    continue
                take(os.path.relpath(full, root).replace(os.sep, "/"), full)
    return {"files": sorted(files), "refused": sorted(refused), "left_out": left_out}


def _walk(base) -> list:
    """(rel, path) for each regular file under `base`, sorted. A symlink, a folder that is a symlink and the marker files
    at the top are left out."""
    base = Path(base)
    found = []
    for here, dirs, names in os.walk(base):
        dirs.sort()
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(here, d))]
        for entry in sorted(names):
            full = Path(here) / entry
            rel = os.path.relpath(full, base).replace(os.sep, "/")
            found.append((rel, full))
    return found


def _regular(path) -> bool:
    try:
        return stat.S_ISREG(os.lstat(path).st_mode)
    except OSError:
        return False


def _refused_by_reason(base) -> dict:
    """Entries under `base` that `_walk` leaves out, by reason word: `symlink`, or `kind` (anything that is not a regular
    file or a folder). Counts only, never a name."""
    found = {}
    for here, dirs, names in os.walk(base):
        for entry in (*dirs, *names):
            full = os.path.join(here, entry)
            if os.path.islink(full):
                found["symlink"] = found.get("symlink", 0) + 1
            elif not (os.path.isdir(full) or _regular(full)):
                found["kind"] = found.get("kind", 0) + 1
    return found


def _count_refused(base) -> int:
    """Entries under `base` that `_walk` leaves out (symlinks, other kinds), for the one count that is printed."""
    return sum(_refused_by_reason(base).values())


def by_reason(counts: dict) -> str:
    """` By reason: a 1, b 2.` for the non zero counts, in a fixed order, or the empty string. Words and numbers only."""
    order = (*REASONS, "exists")
    if all(not n for word, n in counts.items() if word != "exists"):
        return ""  # G-0635: `exists` alone repeats the `skipped N that already exist` count before it
    parts = [f"{word} {counts[word]}" for word in order if counts.get(word)]
    return f" By reason: {', '.join(parts)}." if parts else ""


def _stamp(path) -> str:
    """n59: `mtime_ns:size` of a marker file, or `0` when it is not there. Says whether the `.again` that was seen at stage time is the one that is there now."""
    try:
        info = os.stat(path)
    except OSError:
        return "0"
    return f"{info.st_mtime_ns}:{info.st_size}"


def _read_pending(home) -> dict | None:
    """n59: the pending note of the home as a dict of words, or None when it is not there or not a plain file."""
    path = Path(home) / PENDING
    try:
        if path.is_symlink() or not path.is_file():
            return None
        got = dict(line.split("=", 1) for line in path.read_text(encoding="ascii").splitlines() if "=" in line)
    except (OSError, UnicodeError):
        return None
    return got if "staged" in got else None


def _write_pending(home, staged, again, placed, owner_ids=None, chown=None) -> None:
    path = Path(home) / PENDING
    path.write_text(f"staged={staged}\nagain={again}\nplaced={placed}\n", encoding="ascii")
    path.chmod(0o600)
    if owner_ids is not None and chown is not None:
        chown(path, *owner_ids)


def _mark_placed(home) -> None:
    """n59: `place` says the staged files are in the root (so the home that a snapshot takes from now on shows it). A note that is not there stays so."""
    got = _read_pending(home)
    if got is not None:
        try:
            _write_pending(home, got.get("staged", "0"), got.get("again", "0"), 1)
        except OSError:
            pass


def _snapshot_holds_note(store) -> bool:
    """n59: True when the newest snapshot of `store` is whole (its checksum matches) and holds the home's note with `placed=1`. A warm container
    (home not wiped, so no restore) has no other proof that the end snapshot of its last slice reached the Volume. Never raises."""
    try:
        import tarfile

        from deploy import snapshot
        nums = snapshot.numbers(store)
        if not nums or not snapshot.valid(store, nums[-1]):
            return False
        with tarfile.open(snapshot._paths(store, nums[-1])[0], mode="r") as t:
            for m in t:
                if m.isfile() and m.name in (PENDING, "./" + PENDING):
                    got = t.extractfile(m).read(512).decode("ascii", "replace")
                    return "placed=1" in got.split()
        return False
    except Exception:  # noqa: BLE001  no proof is no commit
        return False


def apply(store, home, owner_ids, chown, out, project_id: str, restored: bool = False):
    """Stage the seed of `store` into `<home>/.seed` (step one of two, above). None when there is nothing to do: no seed
    folder, or the marker `.applied` is there and `.again` is not. Otherwise `{"staged": n, "refused": r}` and one line of
    counts. `chown(path, uid, gid)` is called for what is made when `owner_ids` is not None. n59: `restored` says the home came back
    from a snapshot of the Volume at this start; a warm home (not wiped) is proved by the newest snapshot holding the note. A home whose note says the files were placed, with either proof, shows the
    snapshot holds them: then (and only then) `.applied` is written and a consumed `.again` is dropped. The stage itself writes neither."""
    seed_dir = Path(store) / SEED_DIR
    if not seed_dir.is_dir():
        return None
    applied, again = seed_dir / APPLIED, seed_dir / AGAIN
    note = _read_pending(home)
    if note is not None and note.get("placed") == "1" and not (Path(home) / STAGE_DIR).exists():
        consumed = not again.exists() or note.get("again", "0") not in ("0", "") and _stamp(again) == note["again"]
        if restored or _snapshot_holds_note(store):
            try:
                if not applied.exists():
                    applied.write_text(f"{note['staged']}\n", encoding="ascii")
                if again.exists() and consumed:
                    again.unlink()
                (Path(home) / PENDING).unlink()
                out(LINE_COMMIT % (project_id, int(note["staged"]) if note["staged"].isdigit() else 0))
            except OSError:
                pass
        elif consumed:
            return None  # a warm home whose last snapshot is not proven (it failed): the placed files, with the edits made since, stay; the commit is tried again at the next start
    if applied.exists() and not again.exists():
        return None
    replace_asked = again.exists()
    stage = Path(home) / STAGE_DIR
    staged = 0
    reasons = _refused_by_reason(seed_dir)
    refused = sum(reasons.values())
    try:
        for rel, path in _walk(seed_dir):
            if rel in (APPLIED, AGAIN) or not safe_rel(rel):
                continue
            if not _regular(path):
                continue
            target = stage / rel
            parents = []
            cursor = target.parent
            while cursor != stage.parent and cursor not in parents:
                parents.append(cursor)
                cursor = cursor.parent
            target.parent.mkdir(parents=True, exist_ok=True)
            for folder in parents:
                try:
                    folder.chmod(0o700)
                    if owner_ids is not None:
                        chown(folder, *owner_ids)
                except OSError:
                    pass
            shutil.copyfile(path, target)
            target.chmod(0o600)
            if owner_ids is not None:
                chown(target, *owner_ids)
            staged += 1
        mark = Path(home) / REPLACE_MARK
        if replace_asked:
            mark.write_text("1\n", encoding="ascii")
            mark.chmod(0o600)
            if owner_ids is not None:
                chown(mark, *owner_ids)
        else:
            try:
                mark.unlink()
            except OSError:
                pass
        _write_pending(home, staged, _stamp(again), 0, owner_ids, chown)  # n59: the Volume markers stay as they are until a restored snapshot proves the placement
    except OSError:
        out(f"project {project_id}: the seed could not be staged. The slice goes on.")
        return None
    out(f"project {project_id}: seed staged, {staged} files, {f'refused {refused}' if refused else 'none refused'}.{by_reason(reasons)}")
    return {"staged": staged, "refused": refused}


def _exclude(root: Path, tops: list) -> None:
    """Add a line to the root's own `.git/info/exclude` for each top level name, once."""
    info = root / ".git" / "info"
    if not (root / ".git").is_dir():
        return
    info.mkdir(parents=True, exist_ok=True)
    path = info / "exclude"
    try:
        have = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        have = []
    add = [line for line in tops if line not in have]
    if add:
        with open(path, "a", encoding="utf-8") as f:
            if have and not path.read_text(encoding="utf-8").endswith("\n"):
                f.write("\n")
            f.write("\n".join(add) + "\n")


def _rewrite_workdirs(home, target, why: dict, notes: list | None = None) -> int:
    """G-0347: in the placed agents.yaml, every `workdir:` that is an absolute path which is not a folder in this container
    (a folder of the owner's own machine) becomes `<home>/agentwork`, which is made (0700). Lines are edited one by one; no
    other byte of the file changes. A link or a file where the folder should be refuses the whole rewrite (counted in `why`).
    Returns how many lines were rewritten. A workdir that exists is never touched. G-0363 (guide G-0337 p2): with `notes` given,
    each rewritten line adds the NAME of its agent (never a path value) so the caller prints one line per rewrite."""
    try:
        text = Path(target).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return 0
    lines = text.splitlines(keepends=True)
    hits = []
    for i, raw in enumerate(lines):
        body = raw.rstrip("\r\n")
        m = WORKDIR_LINE.match(body)
        if m and not os.path.isdir(m.group(3)):
            hits.append((i, m, raw[len(body):]))
    if not hits:
        return 0
    folder = Path(home) / WORKDIR_FOLDER
    if folder.is_symlink():
        why["symlink"] = why.get("symlink", 0) + 1
        return 0
    if folder.exists() and not folder.is_dir():
        why["kind"] = why.get("kind", 0) + 1
        return 0
    try:
        folder.mkdir(mode=0o700, exist_ok=True)
        folder.chmod(0o700)
    except OSError:
        why["kind"] = why.get("kind", 0) + 1
        return 0
    for i, m, eol in hits:
        if notes is not None:
            notes.append(_agent_of(lines, i))
        lines[i] = f"{m.group(1)}{m.group(2)}{folder}{m.group(4)}{m.group(5)}{eol}"
    temp = Path(target).with_name(Path(target).name + ".seed-new")
    temp.write_text("".join(lines), encoding="utf-8")
    temp.chmod(0o600)
    os.replace(temp, target)
    return len(hits)


_AGENT_NAME = re.compile(r"^\s*(?:-\s+)?name:\s*[\"']?([A-Za-z0-9][A-Za-z0-9._-]{0,63})[\"']?\s*(?:#.*)?$")


def _agent_of(lines, i) -> str:
    """The `name:` of the agent entry that holds line `i`: the nearest `name:` line at or above it, or `(unnamed)`."""
    for j in range(i, -1, -1):
        m = _AGENT_NAME.match(lines[j].rstrip("\r\n"))
        if m:
            return m.group(1)
    return "(unnamed)"


_ENTRY_START = re.compile(r"^(\s*)-(\s+)name:")
_KEY_LINE = re.compile(r"^(\s+)([A-Za-z_][A-Za-z0-9_]*):(?:\s|$)")
_TOKEN_NAME = "CLAUDE_CODE_OAUTH_TOKEN"  # the one name umwayi/agents.py TOKEN_ENV_NAMES allows; a name, never a value


def _entries(lines) -> list:
    """n53: the agent entries of an agents.yaml as `(name, start, end, {key: line index})`, found line by line. Top level only
    (the keys at the entry's own indent); a nested key is not a key of the row. Never reads a value."""
    out, i = [], 0
    while i < len(lines):
        m = _ENTRY_START.match(lines[i])
        if not m:
            i += 1
            continue
        dash = len(m.group(1))
        j = i + 1
        while j < len(lines) and not (lines[j].strip() and not lines[j].lstrip().startswith("#") and len(lines[j]) - len(lines[j].lstrip()) <= dash):
            j += 1
        indent = len(m.group(1)) + 1 + len(m.group(2))
        keys = {"name": i}
        for k in range(i + 1, j):
            km = _KEY_LINE.match(lines[k])
            if km and len(km.group(1)) == indent:
                keys.setdefault(km.group(2), k)
        name = _agent_of(lines, i)
        out.append((name, i, j, keys))
        i = j
    return out


def _value(line: str) -> str:
    return line.split(":", 1)[1].split("#", 1)[0].strip().strip("\"'")


def _lost_keys(old_text: str, new_text: str) -> dict:
    """{key: rows}: keys the OLD agents.yaml has on a row that the same-named row of the NEW one lacks. Names and counts only."""
    old_lines, new_lines = old_text.splitlines(), new_text.splitlines()
    new_keys = {n: k for n, _, _, k in _entries(new_lines)}
    lost: dict = {}
    for name, _, _, keys in _entries(old_lines):
        for key in keys:
            if name in new_keys and key not in new_keys[name]:
                lost[key] = lost.get(key, 0) + 1
    return lost


def _token_rows(target, token_ok: bool) -> list:
    """n53: for the admin's Modal project (`token_ok`, the cooperative container word of umwayi/agents.py), add the line
    `token_env: CLAUDE_CODE_OAUTH_TOKEN` to every claude-code row with `command: claude` that has none; the old Modal copy had it
    and the owner's Mac copy cannot. Returns the agent names that now carry it (kept or added). Not the admin's: nothing changes.
    The name is written, never a value."""
    if not token_ok:
        return []
    try:
        text = Path(target).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    lines = text.splitlines(keepends=True)
    names, inserts = [], []
    for name, start, end, keys in _entries([ln.rstrip("\r\n") for ln in lines]):
        if "platform" not in keys or "command" not in keys or _value(lines[keys["platform"]]) != "claude-code" or _value(lines[keys["command"]]) != "claude":
            continue
        names.append(name)
        if "token_env" not in keys:
            at = keys.get("timeout_minutes", keys["command"])
            ref = lines[at]
            inserts.append((at + 1, ref[:len(ref) - len(ref.lstrip())] + f"token_env: {_TOKEN_NAME}" + (ref[len(ref.rstrip("\r\n")):] or "\n")))
    if inserts:
        for at, line in reversed(inserts):
            if at > 0 and not lines[at - 1].endswith(("\n", "\r")):
                lines[at - 1] += "\n"
            lines.insert(at, line)
        temp = Path(target).with_name(Path(target).name + ".seed-new")
        temp.write_text("".join(lines), encoding="utf-8")
        temp.chmod(0o600)
        os.replace(temp, target)
    return names


def _hide(git, rel: str) -> bool:
    """`git update-index --skip-worktree rel` through the driver's seam; True when git accepted it. A fault is False, never raised."""
    try:
        return getattr(git("update-index", "--skip-worktree", rel), "returncode", 1) == 0
    except Exception:  # noqa: BLE001  a root that cannot hide a file is left as it is; the slice goes on
        return False


def _rewrite_prefixes(root, target, why: dict) -> int:
    """G-0350a (G-0718d: and `input_filePath__prefix`, the key OpenCode 2.3.0 sends): in the placed rules.yaml, every `cwd__prefix`, `path__prefix`, `input_path__prefix` and `input_filePath__prefix` whose value is a worktree
    root of another machine (`/abs/path-worktrees`) names this root's worktree root instead (`<root real path>-worktrees`, the
    one `umwayi/goalgit.py` makes). Without it no rule that names a goal worktree matches on Modal, and every tool call there asks.
    Lines are edited one by one, by KEY; the part after `-worktrees` (a sub folder) and every other byte stay. Returns how many
    lines were rewritten; a value that already names this root's worktree root is left alone."""
    try:
        text = Path(target).read_text(encoding="utf-8")
        wt = os.path.realpath(root) + WORKTREES_SUFFIX
    except (OSError, UnicodeDecodeError):
        return 0
    lines = text.splitlines(keepends=True)
    n = 0
    for i, raw in enumerate(lines):
        body = raw.rstrip("\r\n")
        m = PREFIX_LINE.match(body)
        if m and m.group(3) != wt:
            lines[i] = f"{m.group(1)}{m.group(2)}{wt}{m.group(4)}{m.group(5)}{m.group(6)}{raw[len(body):]}"
            n += 1
    if not n:
        return 0
    temp = Path(target).with_name(Path(target).name + ".seed-new")
    try:
        temp.write_text("".join(lines), encoding="utf-8")
        temp.chmod(0o600)
        os.replace(temp, target)
    except OSError:
        why["kind"] = why.get("kind", 0) + 1
        return 0
    return n


def _same(a, b) -> bool:
    try:
        with open(a, "rb") as x, open(b, "rb") as y:
            return x.read() == y.read()
    except OSError:
        return False


def _backup_name(home, today) -> str:
    """G-0613: the backup folder name for this seed: `today`, or `today-2`, `today-3` ... when that folder already holds an earlier seed's copies.
    Nothing older is touched."""
    base = Path(home) / BACKUP_DIR
    name, n = today, 1
    while (base / name).exists():
        n += 1
        name = f"{today}-{n}"
    return name


def _keep_copy(home, target, rel, today) -> bool:
    """G-0351 (the guide's point on PR 517): before a staged file replaces a different one, the old file is copied to
    `<home>/.seed-backup/<today>/<rel>`. A fault leaves the replace to go on without the copy. True when a copy was made."""
    try:
        keep = Path(home) / BACKUP_DIR / today / rel
        keep.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(target, keep)
        keep.chmod(0o600)
        return True
    except OSError:
        return False


def _row_key(row: dict) -> str:
    return str(row.get("id") or f"pr:{row.get('pr')}")


def _json_rows(path):
    """(rows, dropped) of a JSON lines file: `(line, key)` for each line that is a JSON object, and how many lines were not.
    A line that is only white space is not counted."""
    import json
    rows, dropped = [], 0
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return None, 0
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except ValueError:
            dropped += 1
            continue
        if isinstance(row, dict):
            rows.append((line, _row_key(row)))
        else:
            dropped += 1
    return rows, dropped


def merge_shadow_rows(home, staged, out, project_id: str):
    """G-0419: merge the staged shadow rows into `<home>/panel-shadow.jsonl`. The staged rows come first (older), then every
    row that is already there. A staged row is left out when its exact line is already kept or when the project already
    has a row of the same key (`id`, or `pr:N`): the project's own rows are the newer state. A line that is not a JSON
    object is dropped. The result is written under a temporary name and renamed, mode 0600. Running it again changes nothing.
    One line of counts, never a row. Returns `(added, already, dropped)`, or None when the staged file is refused (a symlink,
    not a regular file, over MAX_FILE) or cannot be read."""
    staged, target = Path(staged), Path(home) / SHADOW_ROWS
    try:
        refused = (staged.is_symlink() or not staged.is_file() or staged.stat().st_size > MAX_FILE
                   or target.is_symlink() or (os.path.lexists(target) and not target.is_file()))
    except OSError:
        refused = True
    if refused:
        out(f"project {project_id}: seed shadow rows: the staged file was refused.")
        return None
    new_rows, dropped_new = _json_rows(staged)
    old_rows, dropped_old = _json_rows(target) if os.path.lexists(target) else ([], 0)
    if new_rows is None or old_rows is None:
        out(f"project {project_id}: seed shadow rows: the staged file was refused.")
        return None
    keys = {key for _line, key in old_rows}
    seen = {line for line, _key in old_rows}
    added, already, merged = 0, 0, []
    for line, key in new_rows:
        if key in keys or line in seen:
            already += 1
            continue
        seen.add(line)
        merged.append(line)
        added += 1
    merged.extend(line for line, _key in old_rows)
    text = "".join(line + "\n" for line in merged)
    dropped = dropped_new + dropped_old
    if len(text.encode("utf-8")) > MAX_FILE:
        out(f"project {project_id}: seed shadow rows: the staged file was refused.")
        return None
    current = None
    try:
        current = target.read_text(encoding="utf-8") if target.is_file() else None
    except (OSError, UnicodeError):
        current = None
    if current != text:
        temp = target.with_name(target.name + ".seed-new")
        temp.write_text(text, encoding="utf-8")
        temp.chmod(0o600)
        os.replace(temp, target)
    out(f"project {project_id}: seed shadow rows: added {added}, already there {already}, dropped {dropped}")
    return added, already, dropped


def place_template(root, staged, out, project_id: str):
    """G-0422: place the staged approval template into `<root>/.umwayi/approval-template.json`. Never when the root has an
    approved goal of its own (`kept`, the panel copies that one). A file that does not fit the schema, a symlink or a file over
    the size limit is `refused`. A template already there is replaced only when the staged one has a newer `built` stamp.
    Written under a temporary name and renamed, mode 0600, folder 0700. One line, never a value. Returns the word."""
    from umwayi import approvaltemplate as at
    root, staged = Path(root), Path(staged)
    word, why = "placed", ""
    try:
        if staged.is_symlink() or not staged.is_file() or staged.stat().st_size > at.MAX_BYTES:
            word, why = "refused", "kind"
        else:
            new = at.parse(staged.read_text(encoding="utf-8"))
            if new is None:
                word, why = "refused", "schema"
            elif at.build(root) is not None:
                word, why = "kept", "own_approval"
            else:
                target = at.path_of(root)
                if os.path.lexists(target):
                    old = at.read(root)
                    if target.is_symlink() or not target.is_file():
                        word, why = "refused", "symlink"
                    elif old is not None and old["built"] >= new["built"]:
                        word, why = "kept", "same_or_newer"
                if word == "placed":
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.parent.chmod(0o700)
                    at.write(new, target)
    except (OSError, UnicodeError):
        word, why = "refused", "unreadable"
    out(f"project {project_id}: seed approval template: {word}" + (f" ({why})" if why else ""))
    return word


def place(home, root, out, project_id: str, git=None, today=None, token_ok: bool = False):
    """Copy each staged file that is absent from `root` into it (step two of two, above). None when nothing is staged or
    the root does not exist yet (the staging stays for the next start). Otherwise `{"placed": n, "skipped": m}` and one
    line of counts. n53: `token_ok` (the driver says True only for the admin's project in a cooperative container) lets the
    seed keep or add `token_env` on the claude rows of agents.yaml (`_token_rows`). A file or a symlink that is there is never touched, except as the module doc says. `git(*args)` (the driver's
    own git seam, run in the root; this module starts no process) hides a replaced tracked file with `skip-worktree`."""
    stage = Path(home) / STAGE_DIR
    root = Path(root)
    if not stage.is_dir() or not root.is_dir():
        return None
    placed = skipped = replaced = workdirs = prefixes = hidden = merged = 0
    rewrites: list = []  # G-0363: the agent name of each rewritten workdir line
    token_names: list = []  # n53: the claude rows that carry token_env after the seed
    lost_keys: dict = {}  # n53: key -> rows of the old agents.yaml that the owner copy lacks
    today = today or __import__("datetime").date.today().isoformat()
    today = _backup_name(home, today)  # G-0613: a second seed of the same day gets its own backup folder
    changed = []  # the files that replaced a different file, named in one line
    goal_written = False  # G-0364: main-goal.md was written by this seed (the main goal hook did not run)
    queue_written = False  # G-0368: the queue file was placed by this seed
    mark = Path(home) / REPLACE_MARK
    replace_on = mark.is_file() and not mark.is_symlink()
    why = {}
    tops = []
    for rel, path in _walk(stage):
        if not safe_rel(rel) or not _regular(path):
            skipped += 1
            why["kind"] = why.get("kind", 0) + 1
            continue
        if rel == SHADOW_ROWS:  # G-0419: a merge file in the home, not a file of the root
            merged += 1
            try:
                merge_shadow_rows(home, path, out, project_id)
            except OSError:
                out(f"project {project_id}: seed shadow rows: the merge could not be written.")
            continue
        if rel == TEMPLATE_NAME:  # G-0422: a file of `.umwayi/`, placed by its own rule
            merged += 1
            place_template(root, path, out, project_id)
            continue
        target = root / rel
        if os.path.lexists(target) and (rel in REPLACE_TRACKED or (replace_on and rel in REPLACE_NAMES)):
            if target.is_symlink() or not target.is_file():
                skipped += 1
                why["symlink"] = why.get("symlink", 0) + 1
            else:
                # G-0671 (e2e31 B5): the staged copy gets its workdir and prefix rewrites first; when the result is the file already
                # there, nothing is kept, written or counted as rewritten (before, 49 workdirs were rewritten again every slice)
                temp = target.with_name(target.name + ".seed-new")
                shutil.copyfile(path, temp)
                temp.chmod(0o600)
                w = r = 0
                rewrites_new: list = []
                if rel == "agents.yaml":
                    w = _rewrite_workdirs(home, temp, why, rewrites_new)
                    try:
                        lost_new = _lost_keys(target.read_text(encoding="utf-8"), temp.read_text(encoding="utf-8"))
                    except (OSError, UnicodeDecodeError):
                        lost_new = {}
                    names_new = _token_rows(temp, token_ok)
                if rel == "rules.yaml":
                    r = _rewrite_prefixes(root, temp, why)
                replaced += 1
                goal_written = goal_written or rel == "main-goal.md"
                if _same(temp, target):
                    temp.unlink()
                else:
                    _keep_copy(home, target, rel, today)
                    changed.append(rel)
                    os.replace(temp, target)
                    workdirs += w
                    prefixes += r
                    if rel == "agents.yaml":
                        rewrites.extend(rewrites_new)
                        lost_keys.update(lost_new)
                        token_names.extend(names_new)
                if rel in REPLACE_TRACKED and git is not None and _hide(git, rel):
                    hidden += 1
        elif os.path.lexists(target):
            skipped += 1
            why["exists"] = why.get("exists", 0) + 1
        else:
            created = []
            cursor = target.parent
            while not cursor.exists() and cursor != root:
                created.append(cursor)
                cursor = cursor.parent
            target.parent.mkdir(parents=True, exist_ok=True)
            for folder in created:
                folder.chmod(0o700)
            shutil.copyfile(path, target)
            target.chmod(0o600)
            placed += 1
            goal_written = goal_written or rel == "main-goal.md"
            queue_written = queue_written or rel == "queue.md"
            if rel == "agents.yaml":
                workdirs += _rewrite_workdirs(home, target, why, rewrites)
                token_names.extend(_token_rows(target, token_ok))
            if rel == "rules.yaml":
                prefixes += _rewrite_prefixes(root, target, why)
            if rel in REPLACE_TRACKED and git is not None and _hide(git, rel):
                hidden += 1
        if rel in REPLACE_TRACKED:
            continue  # a tracked file needs no line in `.git/info/exclude`
        top = rel.split("/")[0]
        line = f"/{top}/" if "/" in rel else f"/{top}"
        if line not in tops:
            tops.append(line)
    _exclude(root, tops)
    shutil.rmtree(stage, ignore_errors=True)
    try:
        mark.unlink()
    except OSError:
        pass
    _mark_placed(home)  # n59: the marker on the Volume waits for a restored snapshot that holds this note
    said = ((f", replaced {replaced}" if replaced else "") + (f", workdirs rewritten {workdirs}" if workdirs else "")
            + (f", rule paths rewritten {prefixes}" if prefixes else "") + (f", hidden from git {hidden}" if hidden else ""))
    if rewrites:  # G-0613: one line for all the rewrites: the key and the agent names (first five), never a path value
        shown = ", ".join(rewrites[:5]) + (f" and {len(rewrites) - 5} more" if len(rewrites) > 5 else "")
        out(f"project {project_id}: agents.yaml key workdir was rewritten for {len(rewrites)} agents: {shown}.")
    for key, n in sorted(lost_keys.items()):  # n53: a loss like token_env is visible; keys and counts only, never a value
        out(f"project {project_id}: Seed: the Modal agents.yaml has key {key} on {n} rows that the owner copy lacks.")
    if token_names:
        out(f"project {project_id}: agents.yaml key token_env was kept or added for {len(token_names)} claude rows: {', '.join(token_names)}.")
    if replaced > len(changed):  # G-0666c (e2e31 F9): the staged number is the sum of these parts, said once when the line below would not add up
        out(f"project {project_id}: seed counts: placed {placed} + replaced {replaced} ({len(changed)} differed and are named below, "
            f"{replaced - len(changed)} were the same file) + skipped {skipped} + merged {merged} (shadow rows, approval template) = {placed + replaced + skipped + merged} staged files.")
    if changed:  # before the counts line, which stays the last line of the seed report
        out(f"project {project_id}: the seed replaced {', '.join(changed)}; the old copies are in {BACKUP_DIR}/{today}/ of the home.")
    if goal_written:  # G-0367: the seed writes the file itself, so it is pushed through main goal creation by the next slice
        from deploy import seedgoal
        sha = seedgoal.mark(root)
        if sha is not None:
            out(f"project {project_id}: {MAIN_GOAL_LINE % sha[:8]}")
            queue_written = True  # G-0368: a new main goal also puts the open rows through goal creation, after the main goal
    if queue_written:
        from deploy import seedqueue
        seedqueue.mark(root, today)  # silent: the seed report stays one counts line; the next slice prints its own Queue lines
    out(f"project {project_id}: seeded {placed} files{said}, skipped {skipped} that already exist.{by_reason(why)}")
    return {"placed": placed, "skipped": skipped, **({"replaced": replaced} if replaced else {}),
            **({"workdirs": workdirs} if workdirs else {}), **({"prefixes": prefixes} if prefixes else {}),
            **({"hidden": hidden} if hidden else {})}


def main(argv=None, out=print) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="python3 -m deploy.seed", description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("plan")
    p.add_argument("--root", required=True)
    p.add_argument("--queue-file", default="queue.md")
    p.add_argument("--with-state", action="store_true")
    i = sub.add_parser("info")
    i.add_argument("project")
    i.add_argument("--projects", default=os.environ.get("UMWAYI_PROJECTS") or None)
    try:
        args = parser.parse_args(argv)
    except SystemExit as e:
        return 64 if e.code else 0
    if args.command == "info":
        from deploy import projects as pj

        try:
            found = pj.find(pj.load(args.projects) if args.projects else pj.load(), args.project)
        except (pj.ProjectsError, OSError, ValueError) as e:
            sys.stderr.write(f"deploy.seed: {e}\n")
            return 2
        out(f"volume={found.volume}")
        out(f"queue_file={found.queue_file}")
        return 0
    try:
        result = plan(args.root, args.queue_file, with_state=args.with_state)
    except ValueError as e:
        sys.stderr.write(f"deploy.seed: {e}\n")
        return 64
    for rel, size in result["files"]:
        out(f"file {size} {rel}")
    for rel, word in result["refused"]:
        out(f"refused {word} {rel}")
    if result["left_out"]:
        out(f"left_out {result['left_out']} locks, pids, tokens and backups of the state folder (they must not travel)")
    return 2 if result["refused"] else 0


if __name__ == "__main__":
    sys.exit(main())
