"""G-0334 (queue Q-0904): the scribe, a small background job beside each builder run.

A builder at its usage limit cannot be asked to write down what it did. The scribe does that while the builder works, so a
swap has something to hand over (G-0335) and nothing depends on the builder remembering. It makes no model call, so it
costs no units and no allowance of any helper.

Two designs are copied. A write ahead log: every change is recorded as it happens, so a crash loses nothing that was
already seen. Linux auditd: the record is kept by a separate small process (here a thread) that the audited work cannot
switch off, and the record is only ever replaced whole, never edited in place.

Two files, both inside the task's own folder `<root>/.umwayi/handover/<task-id>/` and nowhere else:
  notes.md   human readable, at most NOTES_MAX bytes.
  slice.json at most SLICE_MAX bytes:
    {"task": id, "agent": name, "updated": ISO time,
     "files": [{"path", "area", "language", "status": "added|modified|deleted", "symbols": [...], "tests": [...]}],
     "areas": [...], "commit": sha or null}

What is recorded: file names, the status of each, the names of functions and classes found in the changed files, the
tests the code map says name them, the commit, and the last lines the builder printed after they passed a strict filter.
What is never recorded: the contents of any file, a patch body, an environment value, a key. A line of the builder's
output that holds a key shaped run, a Bearer word, an email address or a path outside the worktree is dropped whole.

The module starts no process and imports no network library. Everything that runs a process is injected:
  read_diff(worktree) -> [(status, path, text)]   status is added, modified or deleted; text is the file as it is now
                                                   (or a patch); only def and class names are read from it, never kept
  build_map(worktree) -> a record of `umwayi/codemap.py`
  tail() -> the last lines the builder printed
  commit() -> the sha of the worktree head, or None
A fault in any of them, or in the writing, is counted in `errors` and never raised: the build goes on."""
import json
import os
import re
import tempfile
import threading
import time
from pathlib import Path

NOTES_MAX = 32 * 1024
SLICE_MAX = 64 * 1024
INTERVAL_S = 15
MAP_EVERY_S = 60  # the code map is rebuilt at most this often, and only when the set of changed files changed
FOLDER = (".umwayi", "handover")
NOTES_NAME, SLICE_NAME = "notes.md", "slice.json"
MAX_FILES = 200
MAX_SYMBOLS = 40
MAX_TESTS = 6
MAX_TAIL = 20
LINE_MAX = 200
MAX_TEXT = 256 * 1024  # of one file read for its names
TIMELINE_MAX = 60
STATUSES = ("added", "modified", "deleted")

_TASK = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_KEYISH = re.compile(r"[A-Za-z0-9_\-]{20,}")
_HUMPS = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")
_VOWEL = re.compile(r"[AEIOUYaeiouy]")
_HEXISH = re.compile(r"[0-9A-Fa-f]{20,}")
NAME_MAX = 80  # a long identifier is kept up to this many characters


def name_like(run) -> bool:
    """G-0328 point 7: whether a run of 20 or more token characters is a long NAME (a function or a class) and not a key. It
    is a name when it holds only letters, digits and underscores, starts with a letter, has at most 2 digits and no run of 3,
    is not all hex, is at most NAME_MAX long, and every word part of it (split at underscores and camel case) of 2 or more
    characters has a vowel and is at most 15 long. A random key fails the vowel test almost every time. When in doubt it is
    a key: a lost name is better than a leaked key."""
    if not isinstance(run, str) or len(run) > NAME_MAX or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", run):
        return False
    if _HEXISH.fullmatch(run) or sum(c.isdigit() for c in run) > 2 or re.search(r"[0-9]{3}", run):
        return False
    parts = [x for x in _HUMPS.findall(run.replace("_", " ")) if not x.isdigit()]
    if len(parts) < 3:
        return False
    return all(len(x) <= 15 and (len(x) < 2 or _VOWEL.search(x)) for x in parts)


def _keyish(text) -> bool:
    """A key shaped run in `text`: a run of 20 or more token characters that is not a long name (`name_like`)."""
    return any(not name_like(m.group(0)) for m in _KEYISH.finditer(text))
_BEARER = re.compile(r"(?i)\bbearer\b")
_EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[A-Za-z]{2,}")
_ABS = re.compile(r"(?<![\w.:-])(~/[^\s\"'`:;,)]*|/[^\s\"'`:;,)]*)")
# G-0548: an AWS secret access key is 40 characters of base64 (`/` and `+` break the token run, so no run of 20 was found), and an access key id is AKIA or ASIA and 16 more.
_AWS_SECRET = re.compile(r"(?<![A-Za-z0-9/+])(?=[A-Za-z0-9/+]*[A-Z])(?=[A-Za-z0-9/+]*[a-z])[A-Za-z0-9/+]{40}(?![A-Za-z0-9/+])")
_AWS_KEY_ID = re.compile(r"\b(?:AKIA|ASIA|ABIA|ACCA)[A-Z0-9]{16}\b")
_WORDISH = re.compile(r"(?i)\b(password|passwd|secret|api[_-]?key|authorization)\b\s*[:=]")
_PY_DEF = re.compile(r"^[ \t]*(?:async[ \t]+)?(?:def|class)[ \t]+([A-Za-z_][A-Za-z0-9_]*)", re.M)
_JS_DEF = re.compile(r"^[ \t]*(?:export[ \t]+)?(?:default[ \t]+)?(?:async[ \t]+)?(?:function\*?|class)[ \t]+([A-Za-z_$][A-Za-z0-9_$]*)",
                     re.M)
_HUNK = re.compile(r"^@@ .*? @@[ \t]*(?:async[ \t]+)?(?:def|class|function)[ \t]+([A-Za-z_$][A-Za-z0-9_$]*)", re.M)
_TEST_NAME = re.compile(r"(^|/)(test_[^/]*|[^/]*_test\.[^/]*|[^/]*\.(test|spec)\.[^/]*)$")
_PY_EXT, _JS_EXT = (".py",), (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs")
_LANG = {".py": "py", ".js": "js", ".jsx": "js", ".ts": "ts", ".tsx": "ts", ".mjs": "js", ".cjs": "js", ".md": "md",
         ".json": "json", ".yml": "yaml", ".yaml": "yaml", ".sh": "sh", ".toml": "toml", ".html": "html", ".css": "css"}

FAULT_LINE = "Scribe: stopped, the build goes on."


def valid_task(task_id) -> bool:
    """A task id is a plain name: no separator, no dot dot, at most 64 characters."""
    return isinstance(task_id, str) and _TASK.fullmatch(task_id) is not None and ".." not in task_id


def handover_id(goal, task) -> str:
    """The folder name of one task's handover: the goal id and the task id, so two goals never share a folder."""
    return f"{goal}-{task}"


def paths(root, task_id):
    """`{"folder", "notes", "slice"}` (Path values) of the task's handover folder, or None for an id that is not a plain
    name. Nothing is made here."""
    if not valid_task(task_id):
        return None
    folder = Path(os.path.abspath(root)).joinpath(*FOLDER, task_id)
    return {"folder": folder, "notes": folder / NOTES_NAME, "slice": folder / SLICE_NAME}


def read(root, task_id):
    """What the scribe wrote for a task: `{"notes": str, "slice": dict}`, or None when there is no readable file or the id
    is not a plain name. A slice that cannot be read as JSON reads as `{}`; a missing notes file reads as ''."""
    where = paths(root, task_id)
    if where is None:
        return None
    notes, slice_, found = "", {}, False
    try:
        notes = where["notes"].read_text(encoding="utf-8", errors="replace")[:NOTES_MAX]
        found = True
    except OSError:
        pass
    try:
        data = json.loads(where["slice"].read_text(encoding="utf-8"))
        if isinstance(data, dict):
            slice_ = data
        found = True
    except (OSError, ValueError):
        pass
    return {"notes": notes, "slice": slice_} if found else None


def clean_line(line, worktree=None):
    """One printed line of the builder, cut to LINE_MAX, or None when the line must be dropped whole: it has a run of 20 or
    more token characters, a Bearer word, an email address, a name that looks like a stored secret, or an absolute path
    that is not under the worktree. Control characters are removed first."""
    if not isinstance(line, str):
        return None
    text = "".join(c for c in line if c.isprintable()).strip()
    if not text:
        return None
    if _keyish(text) or _BEARER.search(text) or _EMAIL.search(text) or _WORDISH.search(text) or _AWS_SECRET.search(text):
        return None
    base = os.path.abspath(worktree) if worktree else None
    for m in _ABS.finditer(text):
        token = m.group(1)
        if token.startswith("~/") or base is None or not (token == base or token.startswith(base + os.sep)):
            if token not in ("/", ""):
                return None
    return text[:LINE_MAX]


def scrub_message(text, limit=LINE_MAX, worktree=None) -> str:
    """G-0363 (guide G-0337 p3): the same filter as `clean_line`, for a message that must be shown rather than dropped: each
    token-like run, Bearer word, email, secret-like name and foreign absolute path is replaced by a placeholder, the rest is kept,
    cut to `limit`. `clean_line` stays the rule for the builder's lines; both use the same patterns. Empty text gives \"\"."""
    if not isinstance(text, str):
        return ""
    # G-0343 point 3: a newline or a tab between the words is a space, not nothing, or `Bearer` and the token after it run together
    # and the word is no longer found; and the word after Bearer goes with it, whatever its length.
    out = "".join(" " if c in "\r\n\t" else c for c in text if c.isprintable() or c in "\r\n\t").strip()
    out = _EMAIL.sub("<email>", out)
    out = re.sub(_BEARER.pattern + r"\s*\S*", "<redacted>", out)
    out = re.sub(_WORDISH.pattern + r"\s*\S*", "<redacted>", out)  # the secret-like name and the word after it
    base = os.path.abspath(worktree) if worktree else None

    def _path(m):
        token = m.group(1)
        if token in ("/", ""):
            return token
        if not token.startswith("~/") and base is not None and (token == base or token.startswith(base + os.sep)):
            return token
        return "<path>"

    out = _ABS.sub(_path, out)
    out = _AWS_KEY_ID.sub("<redacted>", _AWS_SECRET.sub("<redacted>", out))
    out = re.sub(_KEYISH.pattern, "<redacted>", out)
    return out[:limit]


def symbols_of(path, text):
    """The names of the functions and classes a file or a patch defines, in order, without repeats. Only the names."""
    if not isinstance(text, str):
        return []
    text = text[:MAX_TEXT]
    low = str(path).lower()
    found = []
    if low.endswith(_PY_EXT):
        found = _PY_DEF.findall(text)
    elif low.endswith(_JS_EXT):
        found = _JS_DEF.findall(text)
    found += _HUNK.findall(text)
    out = []
    for name in found:
        if name not in out:
            out.append(name)
        if len(out) >= MAX_SYMBOLS:
            break
    return out


def _language(path):
    return _LANG.get(os.path.splitext(str(path))[1].lower(), "other")


def _area(path):
    folder = str(path).rpartition("/")[0]
    return folder or "."


def _index(record):
    """`{path: (area, tests)}` from a code map record, for the paths it holds."""
    out = {}
    if not isinstance(record, dict):
        return out
    for area in record.get("areas") or ():
        if not isinstance(area, dict):
            continue
        for entry in area.get("files") or ():
            if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                tests = entry.get("tests")
                out[entry["path"]] = (area.get("area"), [t for t in tests if isinstance(t, str)] if isinstance(tests, list) else [])
    return out


EARLIER_MAX = 12 * 1024  # bytes of the earlier helpers' and earlier tries' part of the notes
EARLIER_HEAD = "## Earlier helper "
EARLIER_TRY_HEAD = "## Earlier try "  # G-0539: `## Earlier try K by NAME`; K is 0 for the first build, 1 to 3 for a fix try
TRY_LINE = "Try: "


def notes_try(prior) -> int:
    """G-0539: the fix try number a notes file was written in (its `Try: N` line); 0 for the first build, which has none."""
    for line in str(prior or "").splitlines()[:12]:
        if line.startswith(TRY_LINE) and line[len(TRY_LINE):].strip().isdigit():
            return int(line[len(TRY_LINE):].strip())
    return 0


def earlier_part(prior, agent, try_n=None) -> list:
    """G-0531: the lines of the notes that the NEXT scribe of the same task keeps, so a swap never loses what the first helper
    left. `prior` is the notes file as the earlier run wrote it, `agent` the helper that now builds. The earlier run's files and
    last printed lines become a part named after it (when it was another helper); parts the earlier file already held stay. Cut to
    EARLIER_MAX bytes, oldest part first. Pure; a text of another shape gives no lines.
    G-0539: with `try_n` (a fix try), a prior file written in an EARLIER try (its `Try:` line is lower) becomes a part named
    `## Earlier try K by NAME` whoever wrote it, so a failed try's files and printed lines reach the next try, also when the same
    helper tries again. Parts stay in time order: the ones the file already held, then the new one."""
    if not isinstance(prior, str) or not prior.strip():
        return []
    lines = prior.splitlines()
    who = None
    for line in lines:
        if line.startswith("Agent: "):
            who = line[7:].strip()
            break
    was = notes_try(prior)
    by_try = try_n is not None and was < try_n
    parts, fresh, cur = [], [], None
    for line in lines:
        if line.startswith(EARLIER_HEAD) or line.startswith(EARLIER_TRY_HEAD):
            cur = [line]
            parts.append(cur)
        elif line.startswith("## "):
            cur = None
            if who and (who != agent or by_try) and (line.startswith("## Files") or line.startswith("## The last lines")):
                head = (f"{EARLIER_TRY_HEAD}{was} by {who}" if by_try else EARLIER_HEAD + who)
                cur = next((p for p in fresh if p[0] == head), None) or next((p for p in parts if p[0] == head), None)
                if cur is None:
                    cur = [head]
                    fresh.append(cur)
                cur.append("### " + line[3:] + " (of " + who + ")")
        elif cur is not None:
            cur.append(line)
    parts += fresh
    while parts and sum(len("\n".join(p).encode("utf-8")) + 1 for p in parts) > EARLIER_MAX:
        parts.pop(0)
    for p in parts:
        while len(p) > 1 and not p[-1].strip():
            p.pop()
    return [line for p in parts for line in p + [""]]


TRIES_NAME = "tries.json"  # G-0539: what each failed try did and why, written by the run, read for the next fix try's prompt
TRIES_MAX = 32 * 1024
TRIES_KEEP = 6


def last_printed(notes) -> str:
    """G-0539: the last line the builder printed (filtered) in a notes file, or ''."""
    seen, out = False, ""
    for line in str(notes or "").splitlines():
        if line.startswith("## "):
            seen = line.startswith("## The last lines")
        elif seen and line.startswith("    ") and line.strip() and line.strip() != "none":
            out = line.strip()
    return out[:LINE_MAX]


def note_failed_try(root, task_id, entry) -> bool:
    """G-0539: keep one failed try of a task in `<task folder>/tries.json` (a list, the newest TRIES_KEEP tries, a try of the same
    number replaced), written whole. `entry` is a dict with the key `try`. True when written. Never raises."""
    try:
        where = paths(root, task_id)
        if where is None or not isinstance(entry, dict) or not isinstance(entry.get("try"), int):
            return False
        path = where["folder"] / TRIES_NAME
        old = []
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            old = [e for e in value if isinstance(e, dict)] if isinstance(value, list) else []
        except (OSError, ValueError):
            old = []
        rows = [e for e in old if e.get("try") != entry["try"]] + [entry]
        rows = rows[-TRIES_KEEP:]
        body = json.dumps(rows, sort_keys=True, indent=1)
        while len(body.encode("utf-8")) > TRIES_MAX and len(rows) > 1:
            rows = rows[1:]
            body = json.dumps(rows, sort_keys=True, indent=1)
        _atomic(path, body, TRIES_MAX)
        return True
    except Exception:  # noqa: BLE001
        return False


def _atomic(path, text, cap):
    """Write `text` (at most `cap` bytes) whole: a temp file in the same folder, then a rename. A crash between the two
    leaves the old file as it was."""
    data = text.encode("utf-8")[:cap]
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".scribe-", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class Scribe:
    """One scribe for one builder run. `start` begins the thread, `stop` writes once more and ends it. Nothing here raises
    out of `start`, `stop` or `snapshot`: a fault is added to `errors` (and the last fault class to `last_fault`)."""

    def __init__(self, root, task_id, agent, worktree, read_diff, build_map, now=time.time, interval_s=INTERVAL_S,
                 tail=None, commit=None, title="", try_n=None):
        self.root, self.task_id, self.agent, self.worktree = root, task_id, agent, worktree
        self.read_diff, self.build_map, self.now = read_diff, build_map, now
        self.interval_s = interval_s
        self.tail, self.commit, self.title = tail, commit, title
        self.try_n = try_n  # G-0539: the fix try number, or None for a first build
        self.errors = 0
        self.last_fault = None
        self.writes = 0
        self._stop = threading.Event()
        self._thread = None
        self._timeline = []
        self._map = None
        self._map_paths = None
        self._map_at = None
        self._earlier = []

    # -- the thread ---------------------------------------------------------------------------------------------------

    def start(self):
        try:
            if self._thread is not None or paths(self.root, self.task_id) is None:
                return
            try:  # G-0531: a second helper of the task starts from the first one's notes, not over them
                self._earlier = earlier_part((read(self.root, self.task_id) or {}).get("notes", ""), self.agent, self.try_n)
            except Exception:  # noqa: BLE001
                self._earlier = []
            self._thread = threading.Thread(target=self._run, name="scribe", daemon=True)
            self._thread.start()
        except Exception as exc:  # noqa: BLE001  a scribe that cannot start leaves the build as it was
            self._fault(exc)

    def stop(self):
        try:
            self._stop.set()
            thread = self._thread
            if thread is not None:
                thread.join(timeout=5)
            self.snapshot()
        except Exception as exc:  # noqa: BLE001
            self._fault(exc)

    def _run(self):
        try:
            self.snapshot()
            while not self._stop.wait(self.interval_s):
                self.snapshot()
        except BaseException as exc:  # noqa: BLE001  the thread never raises
            self._fault(exc)

    def _fault(self, exc):
        self.errors += 1
        self.last_fault = type(exc).__name__

    # -- one write ----------------------------------------------------------------------------------------------------

    def snapshot(self):
        """Read the work as it is, and replace both files whole. Returns True when both were written. Never raises."""
        try:
            where = paths(self.root, self.task_id)
            if where is None:
                self.errors += 1
                self.last_fault = "BadTaskId"
                return False
            changes = self._changes()
            record = self._record(changes)
            commit = self._call(self.commit)
            files = self._files(changes, record)
            slice_ = {"task": self.task_id, "agent": self.agent, "updated": self._iso(), "files": files,
                      "areas": sorted({f["area"] for f in files}), "commit": commit if isinstance(commit, str) else None}
            self._mark(len(files))
            notes = self._notes(files, commit)
            body = json.dumps(slice_, sort_keys=True, indent=1)
            while len(body.encode("utf-8")) > SLICE_MAX and slice_["files"]:  # the cap drops whole files, never half a JSON
                slice_["files"] = slice_["files"][:len(slice_["files"]) // 2]
                slice_["areas"] = sorted({f["area"] for f in slice_["files"]})
                body = json.dumps(slice_, sort_keys=True, indent=1)
            _atomic(where["slice"], body, SLICE_MAX)
            _atomic(where["notes"], notes, NOTES_MAX)
            self.writes += 1
            return True
        except Exception as exc:  # noqa: BLE001
            self._fault(exc)
            return False

    def _call(self, fn, *args):
        if fn is None:
            return None
        try:
            return fn(*args)
        except Exception as exc:  # noqa: BLE001
            self._fault(exc)
            return None

    def _changes(self):
        got = self._call(self.read_diff, self.worktree)
        out = []
        for item in got if isinstance(got, (list, tuple)) else ():
            try:
                status, path, text = item
            except (TypeError, ValueError):
                self.errors += 1
                continue
            if status in STATUSES and isinstance(path, str) and path and not path.startswith("/") and ".." not in path.split("/"):
                out.append((status, path, text if isinstance(text, str) else ""))
            if len(out) >= MAX_FILES:
                break
        out.sort(key=lambda c: c[1])
        return out

    def _record(self, changes):
        paths_now = tuple(p for _s, p, _t in changes)
        due = self._map_at is None or (self.now() - self._map_at >= MAP_EVERY_S and paths_now != self._map_paths)
        if due and paths_now:
            self._map = self._call(self.build_map, self.worktree)
            self._map_paths, self._map_at = paths_now, self.now()
        return self._map

    def _files(self, changes, record):
        index = _index(record)
        out = []
        for status, path, text in changes:
            area, tests = index.get(path, (None, []))
            if _TEST_NAME.search(path):
                tests = []
            out.append({"path": path, "area": area if isinstance(area, str) else _area(path), "language": _language(path),
                        "status": status, "symbols": [] if status == "deleted" else symbols_of(path, text),
                        "tests": tests[:MAX_TESTS]})
        return out

    def _iso(self):
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(self.now()))

    def _mark(self, count):
        stamp = time.strftime("%H:%M:%S", time.gmtime(self.now()))
        if not self._timeline or self._timeline[-1][1] != count:
            self._timeline.append((stamp, count))
            del self._timeline[:-TIMELINE_MAX]

    def _notes(self, files, commit):
        lines = [f"# Notes of task {self.task_id}", ""]
        if self.title:
            cleaned = clean_line(self.title, self.worktree)
            if cleaned:
                lines += [f"Task: {cleaned}", ""]
        lines += [f"Agent: {self.agent}", *([f"{TRY_LINE}{self.try_n}"] if self.try_n is not None else []), f"Updated: {self._iso()}",
                  f"Commit: {commit if isinstance(commit, str) and commit else 'none yet'}", "",
                  "These notes are written by code while the builder works. They hold names only, never file contents.", "",
                  "## Timeline (time, files changed)"]
        lines += [f"- {stamp}: {count}" for stamp, count in self._timeline] or ["- nothing changed yet"]
        lines += ["", "## Files"]
        if not files:
            lines.append("- none yet")
        for f in files:
            lines.append(f"- {f['status']} {f['path']} (area {f['area']}, {f['language']})")
            if f["symbols"]:
                lines.append("  - names: " + ", ".join(f["symbols"][:12]))
            if f["tests"]:
                lines.append("  - tests that name it: " + ", ".join(f["tests"]))
        lines += ["", "## The last lines the builder printed (filtered)"]
        shown = []
        for raw in self._call(self.tail) or ():
            cleaned = clean_line(raw, self.worktree)
            if cleaned:
                shown.append(cleaned)
        lines += [f"    {text}" for text in shown[-MAX_TAIL:]] or ["    none"]
        if self._earlier:
            lines += [""] + list(self._earlier)
        return "\n".join(lines) + "\n"
