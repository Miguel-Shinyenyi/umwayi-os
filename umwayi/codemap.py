"""Muse try 7, step 1: the code map that leads the planning of a goal.

A helper plans work with little view of the code, and the panel sees the
plan late. The map gives both a view of the code first. This step builds that
map with fixed code and no helper: `build` walks the files git tracks in the
project at root and returns one record (a plain dict, written as JSON).

The record:
  {"version": 2, "made": "YYYY-MM-DD", "rules_as": name or null,
   "areas": [...], "skipped": [...], "rules_file": true|false,
   "log_index": [...], "flow": {...}, "callgraph": {...}, "data_files": {...}}
Version 2 (G-0722b) keeps every version 1 field and adds, for each Python file, purpose, defs, imports, imported_by,
tested_by and entry, and the two top level keys above. the codegraph module holds the fields and says what each means.
The N10 keys: flow["phases"] (the ordered run phases and their def), callgraph (callers by name, capped) and data_files (the
state files written and read); a map without them still reads.
A reader accepts version 1 and 2: a version 1 file has none of the new fields.
An area is one folder that directly holds tracked files ("." for the root).
Areas and files are sorted. Every tracked file appears exactly once, in areas
or in skipped. The same tree gives the same bytes on every run apart from
"made".

Each file entry:
  {"path", "lang", "bytes", "lines", "tests", "tests_total", "tests_how",
   "rules"}
lang comes from the file ending through one small table, with "other" as the
fall back, so no language is left out. bytes is the file size; lines counts
the text lines. tests holds at most max_tests test files, sorted, twelve
by default; tests_total holds the real count, so a file many tests touch
does not bloat the map.
tests_how says how they were found: "map", "names", "folder" or "none".
By default tests holds at most twelve test files, sorted; build takes
max_tests, and max_tests=None holds the full sorted list for every file.
rules is what the project rules answer for a builder of this project writing
that file in a task: "yes", "ask" or "no".

The tests ladder, first hit wins:
  map: test_map names the file. test_map is a path to a JSON file inside the
    project that maps source files to test files, in the plain shape
    {"source": ["test", ...]} or {"files": {"source": [...]}}.
  names: a tracked test file covers the file by name. A test file is a
    tracked file whose NAME carries a test mark: the name starts with test_,
    or the stem ends with _test, .test or .spec. A file that merely sits in a
    folder named test, tests, __tests__ or spec, without such a name, is a
    helper, not a test. A name hit is one of three: (a) the test text holds
    the file's full path relative to the project root; (b) the test imports
    the file's module, for Python the dotted path of the file or a from
    import of the file's own package that names the file's module (with or
    without as names, in a list of names, at any indent, in parentheses over
    several lines); for JS and TS a quoted relative import that resolves to
    the file, with or without the ending, resolved against the folder of
    the importing test; (c) the test's
    own name is the file's base name with a test mark (test_ at the start, or
    _test, .test or .spec before the same ending) in any folder. A bare base
    name inside the text is no longer a match.
  folder: the test files of the same folder, in the same name-marked sense.
  none: no test file found. A test file itself always gets [] and "none".
A test found by name may not really cover the file; the known limits part of
this step says what else the map does not know.

rules is asked through the rules reader and decider with no logbook entry,
the way a task run asks for a builder writing a file inside its worktree:
the platform's own write action, with the relative path joined under a
worktree path, and that path as the
work, with no worktree made and nothing written. With a builder named, a
protected path, which only the owner changes, is no without asking. The builder
is the first builder the project's own goal records name, and the platform
is that builder's platform from the project's own agents file; the record
names the builder in "rules_as". With none named the record says
"rules_as": null and every file is asked with the bare event
{"type": "write_file", "path"} as before. yes means a builder of this project
may write the file in a task; ask or no means not without the owner. An ask
that the same question with no file named answers through the same rule
counts as yes: it is the project's blanket write gate, which a task's builder
rules replace. With no rules file in the project every file gets "yes" and
the record says "rules_file": false.

Limits: a file over 1,000,000 bytes or one that is not UTF-8 text is listed
in skipped, not read. Only git, the rules reader and a read of the project's
own goal and agent records run; no helper runs and build writes nothing (the
command layer writes the record file).

Every function takes the project root. What differs between projects comes
from that project own files. Nothing here names a path, file name, folder
layout, language or list of any one project.
"""

from __future__ import annotations

import copy
import json
import os
import posixpath
import re
from datetime import date as _date
from pathlib import Path

from umwayi import codegraph, fsutil
from umwayi import goalgit as _git
from umwayi import goalpacket as _packet
from umwayi import goalrefuse as _refuse
from umwayi import rules as _rules
from umwayi.errors import UmwayiError

VERSION = 2
READ_VERSIONS = (1, 2)
MAX_BYTES = 1_000_000
TEXT_PURPOSE_MAX = 200_000  # a larger non Python file gets no purpose line
HIDDEN_PURPOSE = "not read by the map (guard, secret or protected file)"  # purpose of a Python file the scan never reads
_MEMO: dict = {}  # (path, mtime_ns, size) -> (analysis, line count) of a non test Python file; a file that did not change is not read or parsed again
_MEMO_MAX = 6000
MAX_TESTS = 12
OUT_DIR = "." + "umwayi"
OUT_NAME = "code-map.json"
RULES_NAME = "rules.yaml"
LANGS = {
    "py": "py",
    "js": "js",
    "ts": "ts",
    "tsx": "tsx",
    "jsx": "jsx",
    "sql": "sql",
    "md": "md",
    "json": "json",
    "yaml": "yaml",
    "yml": "yaml",
    "html": "html",
    "htm": "html",
    "css": "css",
    "sh": "sh",
    "go": "go",
    "rs": "rs",
    "java": "java",
}
HOW_MAP = "map"
HOW_NAMES = "names"
HOW_FOLDER = "folder"
HOW_NONE = "none"
WHY_BINARY = "binary"
WHY_TOO_LARGE = "too_large"
WHY_UNREADABLE = "unreadable"
_BARE_TYPE = "write_file"
_JS_LANGS = ("js", "ts", "tsx", "jsx")
_NAME_MARKS = ("_test", ".test", ".spec")
_IMPORT_RE = re.compile(r"""["'`](\.\.?/[^\s"'`]+)["'`]""")
_FROM_RE = re.compile(r"(?m)^[ \t]*from[ \t]+([A-Za-z_][\w.]*?)[ \t]+import[ \t]+(\([^)]*\)|[^\n#]+)")
_NAME_RE = re.compile(r"[A-Za-z_]\w*\Z")
_PREFIX = ("git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false", "-C")


class CodemapError(UmwayiError):
    """A map that cannot be built, read or shown. Fixed sentences, never helper text."""


def _today() -> str:
    return _date.today().isoformat()


def _tracked(base: Path) -> list:
    """The sorted relative posix paths git tracks under base. git runs through
    the one guarded runner, with a fixed argument list, no shell, no hooks."""
    try:
        code, out = _git._spawn([*_PREFIX, os.fspath(base), "ls-files", "-z"])
    except _git.GitError as e:
        raise CodemapError("refused: git could not list the tracked files. Nothing was read.") from e
    if code != 0:
        raise CodemapError("refused: git could not list the tracked files. Nothing was read.")
    rels = set()
    for raw in out.split(b"\0"):
        if not raw:
            continue
        try:
            rels.add(raw.decode("utf-8"))
        except UnicodeDecodeError:
            rels.add(raw.decode("utf-8", errors="backslashreplace"))
    return sorted(rels)


def _is_test(rel: str) -> bool:
    """True when the tracked path is a test file: its NAME carries a test
    mark. A file that merely sits in a test folder, without such a name, is
    a helper, not a test."""
    name = rel.rsplit("/", 1)[-1]
    if name.startswith("test_"):
        return True
    stem = name.rsplit(".", 1)[0] if "." in name else name
    return stem.endswith(_NAME_MARKS)


def _lang(rel: str) -> str:
    """The language from the file ending through one small table, else other."""
    base = rel.rsplit("/", 1)[-1]
    ending = base.rsplit(".", 1)[1].lower() if "." in base else ""
    return LANGS.get(ending, "other")


def _dotted(rel: str) -> str:
    """The dotted module path of a Python file: folders joined with dots, no ending."""
    base = rel.rsplit("/", 1)[-1]
    stem = base.rsplit(".", 1)[0] if "." in base else base
    head = rel.rpartition("/")[0]
    return (head.replace("/", ".") + "." + stem) if head else stem


def _noext(rel: str) -> str:
    """The relative path without its ending, when the base name has one."""
    base = rel.rsplit("/", 1)[-1]
    if "." not in base:
        return rel
    return rel.rsplit(".", 1)[0]


def _import_targets(text: str, folder: str) -> set:
    """The paths the quoted relative imports of the text resolve to, against
    the folder of the importing test."""
    out = set()
    for match in _IMPORT_RE.finditer(text):
        out.add(posixpath.normpath(posixpath.join(folder, match.group(1))))
    return out


def _from_imports(text: str) -> dict:
    """{package: names} for every absolute `from package import ...` line of
    a Python file, with or without `as` names, in a plain or a parenthesised
    list over several lines, at any indent. A continued line with a backslash
    counts as one line. A relative import, and a star on its own, give
    nothing."""
    out: dict = {}
    for match in _FROM_RE.finditer(text.replace("\\\n", "")):
        clause = match.group(2).strip()
        if clause.startswith("("):
            clause = clause[1:]
            if clause.rstrip().endswith(")"):
                clause = clause.rstrip()[:-1]
        names = out.setdefault(match.group(1), set())
        for chunk in clause.split(","):
            word = chunk.strip().split()
            if word and _NAME_RE.match(word[0]):
                names.add(word[0])
    return out


def _test_names(src_base: str) -> set:
    """Every test file name that `_base_matches` accepts for the source base name."""
    names = {"test_" + src_base}
    if "." in src_base:
        stem, ending = src_base.rsplit(".", 1)
        names.update(stem + mark + "." + ending for mark in _NAME_MARKS)
    else:
        names.update(src_base + mark for mark in _NAME_MARKS)
    return names


def _base_matches(test_base: str, src_base: str) -> bool:
    """True when the test file's own name is the source base name with a test
    mark: test_ at the start, or _test, .test or .spec before the same ending."""
    if test_base == "test_" + src_base:
        return True
    if "." in src_base:
        stem, ending = src_base.rsplit(".", 1)
        return any(test_base == stem + mark + "." + ending for mark in _NAME_MARKS)
    return any(test_base == src_base + mark for mark in _NAME_MARKS)


def _area(rel: str) -> str:
    return rel.rpartition("/")[0] or "."


def _norm_key(value: str) -> str | None:
    """A map key or entry as a clean relative posix path, or None to skip it."""
    parts = [p for p in value.strip().split("/") if p not in ("", ".")]
    if not parts or any(p == ".." for p in parts):
        return None
    return "/".join(parts)


def _load_test_map(base: Path, given) -> dict:
    """{source path: sorted test paths} from the JSON file at given, which must
    sit inside the project. Both plain shapes are read from the file itself."""
    p = Path(given)
    if not p.is_absolute():
        p = base / p
    try:
        inside = p.resolve().is_relative_to(base.resolve())
    except (OSError, ValueError):
        raise CodemapError("refused: the test map cannot be read. Nothing was read.") from None
    if not inside:
        raise CodemapError("refused: the test map is not inside the project. Nothing was read.")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise CodemapError("refused: the test map cannot be read. Nothing was read.") from e
    if not isinstance(data, dict):
        raise CodemapError("refused: the test map is not a JSON object. Nothing was read.")
    mapping = data.get("files") if isinstance(data.get("files"), dict) else data
    out = {}
    for key, value in mapping.items():
        if not isinstance(key, str):
            continue
        src = _norm_key(key)
        if src is None:
            continue
        items = value if isinstance(value, list) else [value]
        tests = sorted({n for x in items if isinstance(x, str) for n in [_norm_key(x)] if n is not None})
        out[src] = tests
    return out


def _first_builder(base: Path) -> str | None:
    """The first builder the project's own goal records name, or None.

    Mirrors how a task run finds the known builders of a root: the approved
    goals in order, each goal's builder then each of its tasks', first named
    wins. Anything unreadable gives None: fail closed, the caller asks the
    bare event."""
    try:
        from umwayi import goalstate as _gs
    except Exception:
        return None
    try:
        names: list = []
        for goal in _gs.list_goals(base) or ():
            try:
                record = _gs.read_goal(base, goal)
            except Exception:
                continue
            if not isinstance(record, dict) or not record.get("approved"):
                continue
            builders = [record.get("builder")]
            try:
                tasks = _gs.list_tasks(base, goal)
            except Exception:
                tasks = []
            for task in tasks or ():
                try:
                    one = _gs.read_task(base, goal, task)
                except Exception:
                    continue
                try:
                    builders.append(_gs.task_roles(record, one).get("builder"))
                except Exception:
                    continue
            for name in builders:
                if isinstance(name, str) and name and name not in names:
                    names.append(name)
    except Exception:
        return None
    return names[0] if names else None


def _builder_platform(base: Path, name: str) -> str | None:
    """The platform of the named agent from the project's own agents file,
    or None when the file cannot be read or names no such agent."""
    try:
        from umwayi import agents as _agents
        return _agents.find(_agents.load(base), name).platform
    except Exception:
        return None


def _ask(loaded, action: dict):
    """The rules decision for one action, or None when it cannot be asked."""
    try:
        return _rules.decide(loaded, action)
    except Exception:
        return None


def _task_worktree(base: Path) -> str:
    """Where a builder run would write: the fixed worktree root of the
    project with one map name under it. Pure: no worktree is made and
    nothing is written; the path only asks the rules the run's question."""
    root = os.path.abspath(base)
    return os.path.join(root + _git.SUFFIX, "map")


def _rules_answer(loaded, has_rules: bool, builder, platform, base: Path, rel: str) -> str:
    """yes, ask or no for one tracked file, asked the way a task run asks for
    a builder writing that file inside its worktree, for the relative path as
    if in a task worktree, with no worktree made and nothing written. With a
    builder named, a protected path, which only the owner changes, is no.
    With none named the bare event is asked as before. An ask that the same
    question with no file
    named answers through the same rule counts as yes: the project's blanket
    write gate, which a task's builder rules replace."""
    if not has_rules:
        return "yes"
    if loaded is None:
        return "ask"
    root = os.path.abspath(base)
    if builder is None:
        apath = os.path.normpath(os.path.join(root, rel))
        action: dict = {"type": _BARE_TYPE, "path": apath}
        bare: dict = {"type": _BARE_TYPE}
    else:
        if _packet.is_protected(rel):
            return "no"
        shape = _refuse.WRITES.get(platform) if isinstance(platform, str) else None
        if shape is None:
            return "ask"
        kind, field = shape
        wt = _task_worktree(base)
        action = {"type": kind, "platform": platform, field: os.path.join(wt, rel), "cwd": wt}
        bare = {"type": kind, "platform": platform, "cwd": wt}
    first = _ask(loaded, action)
    if first is None:
        return "ask"
    if first.answer == _rules.YES:
        return "yes"
    if first.answer == _rules.NO:
        return "no"
    second = _ask(loaded, bare)
    if (second is not None and second.answer == _rules.ASK
            and second.rule_id is not None and second.rule_id == first.rule_id):
        return "yes"
    return "ask"


def _cap(tests: list, limit=MAX_TESTS) -> tuple:
    """At most limit tests per file in the record, sorted, with the real count."""
    ordered = sorted(tests)
    if limit is None:
        return ordered, len(ordered)
    return ordered[:limit], len(ordered)


def build(root, test_map=None, max_tests=MAX_TESTS, phases=None) -> dict:
    """Walk the files git tracks in the project at root and return one record.

    test_map is a path to a JSON file inside the project that maps source
    files to test files. max_tests caps the tests list of each file; None
    holds the full sorted list. Every tracked file appears exactly once, in
    areas or in skipped. The same tree gives the same record on every run
    apart from "made". `phases` is the ordered phases table (default: orient.PHASES).
    """
    base = Path(os.path.abspath(root))
    rels = _tracked(base)
    wanted = _load_test_map(base, test_map) if test_map is not None else {}
    rules_path = base / RULES_NAME
    has_rules = rules_path.is_file()
    loaded = None
    if has_rules:
        try:
            loaded = _rules.load_rules(rules_path)
        except UmwayiError:
            loaded = None
    builder = _first_builder(base)
    platform = _builder_platform(base, builder) if builder is not None else None
    files: dict = {}
    skipped: list = []
    texts: dict = {}
    analysed: dict = {}
    purposes: dict = {}
    hidden: set = set()
    for rel in rels:
        path = base / rel
        try:
            info = path.stat()
            size = info.st_size
        except OSError:
            skipped.append({"path": rel, "why": WHY_UNREADABLE})
            continue
        if size > MAX_BYTES:
            skipped.append({"path": rel, "why": WHY_TOO_LARGE})
            continue
        memo_key = None
        if _lang(rel) == "py" and not _is_test(rel):
            memo_key = (os.fspath(path), info.st_mtime_ns, size)
            seen = _MEMO.get(memo_key)
            if seen is not None:  # one pass: a file with the same path, mtime and size is not read, decoded or parsed again
                answer = _rules_answer(loaded, has_rules, builder, platform, base, rel)
                if answer != "no" and not _never_rel(rel):
                    analysed[rel] = copy.deepcopy(seen[0])
                    files[rel] = {"path": rel, "lang": "py", "bytes": size, "lines": seen[1], "tests": [], "tests_total": 0,
                                  "tests_how": HOW_NONE, "rules": answer}
                    continue
                memo_key = None
        try:
            data = fsutil.read_regular(path, MAX_BYTES)
        except (fsutil.TooBig, fsutil.NotRegular, OSError):
            skipped.append({"path": rel, "why": WHY_UNREADABLE})
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            skipped.append({"path": rel, "why": WHY_BINARY})
            continue
        nlines = len(text.splitlines())
        if _is_test(rel):
            texts[rel] = text
        elif _lang(rel) != "py" and size <= TEXT_PURPOSE_MAX:
            said = codegraph.text_purpose(text)
            if said:
                purposes[rel] = said
        answer = _rules_answer(loaded, has_rules, builder, platform, base, rel)
        if _lang(rel) == "py" and answer != "no" and not _never_rel(rel):
            analysed[rel] = codegraph.analyze(rel, text, light=_is_test(rel))
            if not analysed[rel]["purpose"] and not _is_test(rel) and size <= TEXT_PURPOSE_MAX:
                analysed[rel]["purpose"] = codegraph.text_purpose(text) or None  # no docstring: the first comment line
            if not analysed[rel]["purpose"] and not _is_test(rel) and analysed[rel]["defs"]:
                analysed[rel]["purpose"] = "defines " + ", ".join(d[1] for d in analysed[rel]["defs"][:3])
            if memo_key is not None:
                if len(_MEMO) >= _MEMO_MAX:
                    _MEMO.clear()
                _MEMO[memo_key] = (analysed[rel], nlines)
        elif _lang(rel) == "py":
            hidden.add(rel)
        files[rel] = {
            "path": rel,
            "lang": _lang(rel),
            "bytes": size,
            "lines": nlines,
            "tests": [],
            "tests_total": 0,
            "tests_how": HOW_NONE,
            "rules": answer,
        }
    is_test = {rel for rel in files if _is_test(rel)}
    test_rels = sorted(is_test)
    folders = {t: (t.rpartition("/")[0] or ".") for t in test_rels}
    targets = {t: _import_targets(texts[t], folders[t]) for t in test_rels}
    bases = {t: t.rsplit("/", 1)[-1] for t in test_rels}
    froms = {t: _from_imports(texts[t]) for t in test_rels if _lang(t) == "py"}
    t_langs = {t: _lang(t) for t in test_rels}
    for rel in files:
        if rel in is_test:
            continue
        if rel in wanted:
            capped, total = _cap(wanted[rel], max_tests)
            files[rel]["tests"] = capped
            files[rel]["tests_total"] = total
            files[rel]["tests_how"] = HOW_MAP
            continue
        found = set()
        base = rel.rsplit("/", 1)[-1]
        lang = _lang(rel)
        dotted = _dotted(rel) if lang == "py" else None
        package = rel.rpartition("/")[0].replace("/", ".") if lang == "py" and "/" in rel else ""
        module = base.rsplit(".", 1)[0] if lang == "py" and "." in base else ""
        plain = {rel, _noext(rel)}
        accepted = _test_names(base)
        for t in test_rels:
            if bases[t] in accepted:
                found.add(t)
                continue
            text = texts.get(t)
            if text is None:
                continue
            if rel in text:
                found.add(t)
                continue
            t_lang = t_langs[t]
            if dotted is not None and t_lang == "py":
                if dotted in text:
                    found.add(t)
                    continue
                if package and module and module in froms.get(t, {}).get(package, ()):
                    found.add(t)
                    continue
            if lang in _JS_LANGS and t_lang in _JS_LANGS:
                if plain & targets[t]:
                    found.add(t)
        if found:
            capped, total = _cap(sorted(found), max_tests)
            files[rel]["tests"] = capped
            files[rel]["tests_total"] = total
            files[rel]["tests_how"] = HOW_NAMES
            continue
        same = sorted(t for t in test_rels if _area(t) == _area(rel))
        if same:
            capped, total = _cap(same, max_tests)
            files[rel]["tests"] = capped
            files[rel]["tests_total"] = total
            files[rel]["tests_how"] = HOW_FOLDER
    linked = codegraph.link(analysed, is_test, hidden)
    calls = codegraph.file_calls(analysed, is_test, linked)
    ranks = codegraph.layers({r: {**files[r], **linked[r]} for r in analysed}, is_test)
    for rel, res in analysed.items():
        files[rel].update({"purpose": res["purpose"], "defs": res["defs"], "defs_total": res["defs_total"],
                           "entry": res["entry"], **linked[rel], **calls.get(rel, {})})
        if rel in ranks["layer"]:
            files[rel]["layer"] = ranks["layer"][rel]
    for rel in files:
        if _lang(rel) == "py" and rel not in analysed:
            files[rel].update({"purpose": HIDDEN_PURPOSE if rel in hidden else None, "defs": [], "defs_total": 0, "entry": False,
                               "imports": [], "imported_by": [], "tested_by": [], **linked.get(rel, {})})
    for rel, said in purposes.items():
        files[rel]["purpose"] = said
    areas = [{"area": area, "files": [files[rel] for rel in sorted(rels)]} for area, rels in sorted(_by_area(files).items())]
    skipped.sort(key=lambda e: e["path"])
    return {
        "version": VERSION,
        "made": _today(),
        "rules_as": builder,
        "areas": areas,
        "skipped": skipped,
        "rules_file": has_rules,
        "log_index": codegraph.log_index(analysed),
        "flow": {**codegraph.flow({r: files[r] for r in analysed}, is_test), "phases": codegraph.phases(analysed, _phase_table(phases)),
                 "order": {"layers": ranks["order"], "cycles": ranks["cycles"]}},
        "callgraph": codegraph.callgraph(analysed, is_test),
        "data_files": codegraph.data_files(analysed, is_test),
    }


def _phase_table(given):
    """The ordered run phases table: the one given, else the one the orientation module holds (a project's own flow). () on a fault."""
    if given is not None:
        return given
    try:
        from umwayi import orient
        return orient.PHASES
    except Exception:
        return ()


def _never_rel(rel: str) -> bool:
    """True for a file the scan never reads: owner files, guard lists, the journal, secret names (the scan's own lists)."""
    try:
        from umwayi import scan
        return bool(scan._skip_rel(rel))
    except Exception:
        return False


def _by_area(files: dict) -> dict:
    by_area: dict = {}
    for rel in files:
        by_area.setdefault(_area(rel), []).append(rel)
    return by_area


def dumps(record: dict) -> str:
    """The record as JSON text for the file: one line per file entry, sorted keys, so the file stays small and a diff reads.
    Same record, same bytes."""
    def one(value) -> str:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    head = {k: v for k, v in record.items() if k != "areas"}
    areas = []
    for area in record.get("areas", []):
        rest = {k: v for k, v in area.items() if k != "files"}
        rows = ",\n".join("    " + one(f) for f in area.get("files", []))
        areas.append("  {" + one(rest)[1:-1] + ',"files":[\n' + rows + "\n  ]}")
    tail = ",\n".join("\"%s\":%s" % (k, one(head[k])) for k in sorted(head))
    return '{\n"areas":[\n' + ",\n".join(areas) + "\n],\n" + tail + "\n}\n"


def record_path(root) -> Path:
    """Where the build command writes the record. Built from parts, so no path
    of any one project is written here."""
    return Path(root) / OUT_DIR / OUT_NAME


def _load(root) -> dict:
    """The written record, read. Version 1 and 2 are accepted; anything else is refused with a fixed sentence."""
    try:
        data = json.loads(record_path(root).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise CodemapError("refused: no code map was built here yet. Run the build command first.") from e
    if not isinstance(data, dict) or not isinstance(data.get("areas"), list):
        raise CodemapError("refused: the code map cannot be read. Run the build command again.")
    if data.get("version", 1) not in READ_VERSIONS:
        raise CodemapError("refused: the code map has a version this reader does not know. Run the build command again.")
    return data


def _all_files(data: dict) -> dict:
    out = {}
    for area in data["areas"]:
        for entry in area.get("files", []) if isinstance(area, dict) else []:
            if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                out[entry["path"]] = entry
    return out


def show_lines(root, folder=None) -> list:
    """Plain lines for the areas of the written record, or of one area, or (a file path) one file: purpose, defs, imports."""
    data = _load(root)
    areas = data["areas"]
    if folder is not None:
        one = _all_files(data).get(folder)
        if one is not None:
            return codegraph.file_lines(one)
        areas = [a for a in areas if isinstance(a, dict) and a.get("area") == folder]
        if not areas:
            raise CodemapError("refused: the map has no such area or file. Nothing was printed.")
    lines = []
    for area in areas:
        members = area.get("files", [])
        word = "file" if len(members) == 1 else "files"
        lines.append(f"{area.get('area')} ({len(members)} {word})")
        for entry in members:
            tests = ", ".join(entry.get("tests", [])) or "none"
            lines.append(
                f"  {entry.get('path')} {entry.get('lang')} {entry.get('bytes')} bytes "
                f"{entry.get('lines')} lines tests: {tests} rules: {entry.get('rules')}"
            )
    if folder is None and isinstance(data.get("skipped"), list):
        count = len(data["skipped"])
        lines.append(f"skipped: {count} {'file' if count == 1 else 'files'}")
    return lines


def deps_lines(root, rel, depth=1) -> list:
    """The imports and importers of one file, depth levels out (1 to 3). Reads the written record, builds nothing."""
    files = _all_files(_load(root))
    if rel not in files:
        raise CodemapError("refused: the map has no such file. Nothing was printed.")
    if "imports" not in files[rel]:
        raise CodemapError("refused: the map holds no dependencies for this file (not Python, or a version 1 map).")
    return codegraph.deps_lines(files, rel, depth)


def where_lines(root, text) -> list:
    """The fixed log lines whose text holds `text` (any case), as `path:line prefix`. Reads the written record."""
    data = _load(root)
    index = data.get("log_index")
    if not isinstance(index, list):
        raise CodemapError("refused: the map holds no log index (a version 1 map). Run the build command again.")
    return codegraph.where_lines(index, text)


def callers_lines(root, name) -> list:
    """The callers and callees of the def `name` (or `file:Def`) from the written record's call graph. Reads the record, builds nothing."""
    graph = _load(root).get("callgraph")
    if not isinstance(graph, dict):
        raise CodemapError("refused: the map holds no call graph. Run the build command again.")
    return codegraph.callers_lines(graph, name)
