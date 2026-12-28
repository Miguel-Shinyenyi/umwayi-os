"""Muse try 6, step 15: a periodic scan for deprecated code and for code that does more harm than good.

The owner, 2026-12-15: the liberal system periodically scans itself for deprecated code and code that
causes more harm than good, and fixes what it finds. The scan finds and reports; it never changes or
deletes code, a rule or a guard with its own hands. The fix goes the way every change goes: a queue row,
a goal planned by the loop, a builder, a tester, a pull request, the panel.

One command and one schedule: `umwayi scan run` scans the root and writes one report
`.umwayi/scans/S-NNNN.json` plus a logbook entry, through the checked writers. The driver runs it at most
once per day and project, in an idle pass (no task running, no pull request waiting on it). `umwayi scan
show [S-NNNN]` prints the newest or the named report for a reader who is not an engineer. The scan starts
no helper and spends no UU: code only. It reads only; it has a time limit (SCAN_S, 120 seconds) and a file
cap, and it says plainly what it did not reach.

Deprecated code is found by fixed rules (an unimported module, an unused definition, a deprecated
marker with a passed date, an unset switch, an unsharded test), each finding with its evidence. Harm is
counted from the records, never judged by a helper: the scan counts validated typed event logs and the
structured logbook entries the goal loop itself wrote for a block, by their kind; for guards it reuses the
typed event counters of `umwayi/amend.py` (step 1). Queue titles and helper words never count. Each finding
has a stable key. The scan only reports, like step 1 and step 5 in shadow: it writes the report and the
logbook entry and says which rows it would queue and which proposals it would file, and queues and files
nothing. Only when the owner's autonomy.yaml holds `scan_fixes: true` does a new finding become one open
queue task row with `--if-not-open` behaviour, marked as a scan row (a fixed `Scan:` prefix and the key in
the title), at most SCAN_ROWS_MAX new rows per scan. A harm candidate that is a rule or a registered guard
becomes an amendment proposal of step 1 instead, in shadow as step 1 decides. The next scan closes the
loop, on the rows that exist: a key that is gone closes its row; a key still there after its goal merged
is said once; a key whose goal failed or was refused twice is left for the owner and gets no third goal by
itself. The owner can mark a key as kept (`umwayi scan keep`, the owner's terminal); a kept key is never
reported or queued again. Never a finding: the never amendable list of step 1, owner files, guard lists,
`umwayi/watched.py`, workflows, safety files, secrets, the journal, generated files, third party code.
Unused is a guess: the scan only reports it until the owner turns scan_fixes on, and every unused finding
says the guess is a guess.

Inefficient code (G-0722a, owner order 2026-12-28): five fixed rules, I1 poll, I2 serial slow calls, I3 repeated
read, I4 flat floor, I5 pass count wait. Each finding is a candidate, and a line with the comment `scan: ok` silences it.

Standard library only. No helper output is kept: every line of the report is counted or read by code.
"""

from __future__ import annotations

import ast
import json
import os
import re
import time
from datetime import date as _date
from datetime import timedelta
from pathlib import Path

from umwayi import goallog, logbook, taskqueue
from umwayi import goalgit as _goalgit
from umwayi.errors import UmwayiError
from umwayi.fsutil import atomic_write

SOURCE = "umwayi scan"
DIR_REL = ".umwayi/scans"
STATE_NAME = "state.json"
KEEP_NAME = "keep.json"
SCAN_S = 120  # the time limit of one scan, in seconds
SCAN_DAYS = 14  # the harm window, in days, as in umwayi/amend.py
HARM_MIN = 3  # a harm candidate blocked at least this many times ...
HARM_TASKS = 2  # ... on at least this many different tasks ...
SCAN_ROWS_MAX = 5  # ... at most this many new queue rows per scan
MAX_SCAN_FILES = 2000  # at most this many files are read for one scan
PREFIX = "Scan:"  # every scan queue row starts with this fixed prefix

ID_RX = re.compile(r"^S-[0-9]{4}$")
KEY_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:/-]{1,199}$")
WHY_RX = re.compile(r"^[ -~]{1,200}$")

# Never a finding. Only the owner changes these. The test pins this tuple. Owner files first, then the
# guard lists (the blocklist), the watched module, workflows, safety files, the journal, and third party
# code (vendored shims, built output, installed packages). Secrets are matched by name, not listed.
NEVER_FILES = ("rules.yaml", "autonomy.yaml", "guidance.yaml", "units.yaml", "agents.yaml", "main-goal.md",
               "queue.md", "LOGBOOK.md", "umwayi/watched.py", "umwayi/blocklist.py", "umwayi/seatbelt.py",
               "umwayi/enforce.py", "umwayi/kill.py")
NEVER_DIRS = (".umwayi", "workflows", ".github", "node_modules", ".venv", "site", "adapters", "ui/dist",
              "__pycache__")
SECRET_WORDS = ("secret", "credential", "passwd", "private_key")

# Deprecated (rule c) is a MARKER, not a mention: one comment line or docstring line of the named thing
# itself that holds the marker as a statement about that thing. A bare word elsewhere (a string constant,
# a word list, a regex, a test fixture, a variable name, prose that merely uses the word) is never a
# finding. The test pins these patterns.
MARKER_RES = (
    re.compile(r"deprecated\s*:", re.IGNORECASE),
    re.compile(r"\bDEPRECATED\b"),
    re.compile(r"legacy\s*:", re.IGNORECASE),
    re.compile(r"temporary\s*:", re.IGNORECASE),
    re.compile(r"remove\s+after\s+(?:19|20)\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])", re.IGNORECASE),
    re.compile(r"\buntil\s+(?:19|20)\d{2}-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])", re.IGNORECASE),
    re.compile(r"no\s+longer\s+used", re.IGNORECASE),
)
# Rule (c) markers that carry no date: they report whatever date they hold, if any.
UNDATED_MARKER_RES = (MARKER_RES[0], MARKER_RES[1], MARKER_RES[2], MARKER_RES[3], MARKER_RES[6])
# The scan never reports a line of itself or of its tests: its own word list would find itself.
DEPRECATED_SKIP = ("umwayi/scan.py",)
DATE_RX = re.compile(r"\b(19|20)\d{2}-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])\b")
GUESS_NOTE = ("Unused is a guess: the scan only reports it until the owner turns scan_fixes on. "
              "A name reached only through a string, an entry point or a doc command counts as used here.")

SCAN_MODULE_DIRS = ("umwayi", "deploy", "tools")


class ScanError(UmwayiError):
    """A scan that cannot be filed or shown. One fixed sentence, never helper text."""


def _today() -> str:
    return _date.today().isoformat()


def _dir(root) -> Path:
    return Path(root) / DIR_REL


def _report_path(root, sid: str) -> Path:
    return _dir(root) / f"{sid}.json"


def _state_path(root) -> Path:
    return _dir(root) / STATE_NAME


def _keep_path(root) -> Path:
    return _dir(root) / KEEP_NAME


def _load_json(path: Path, default):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default
    return data


def kept_keys(root) -> dict:
    """{key: {why, by, at}} of the keys the owner marked as kept. Unreadable or missing: none."""
    data = _load_json(_keep_path(root), {})
    return data if isinstance(data, dict) else {}


def load_state(root) -> dict:
    """The scan's own memory: open rows, fail counts, said-once flags, amendment ids, no-third keys."""
    data = _load_json(_state_path(root), {})
    if not isinstance(data, dict):
        return {}
    for k in ("rows", "fails", "amendments"):
        if not isinstance(data.get(k), dict):
            data[k] = {}
    for k in ("said", "no_third"):
        if not isinstance(data.get(k), list):
            data[k] = []
    return data


def _save_state(root, state: dict) -> None:
    _dir(root).mkdir(parents=True, exist_ok=True)
    atomic_write(_state_path(root), (json.dumps(state, indent=2, sort_keys=True) + "\n").encode("utf-8"))


def _next_id(root) -> str:
    d = _dir(root)
    top = 0
    if d.is_dir():
        for p in d.glob("S-*.json"):
            m = re.fullmatch(r"S-([0-9]{4})\.json", p.name)
            if m:
                top = max(top, int(m.group(1)))
    if top >= 9999:
        raise ScanError("refused: no scan id is left. Nothing was changed.")
    return f"S-{top + 1:04d}"


def _within(day: str | None, today: str, window: int = SCAN_DAYS) -> bool:
    try:
        return day is not None and 0 <= (_date.fromisoformat(today) - _date.fromisoformat(day)).days <= window
    except ValueError:
        return False


def _parse_day(value) -> str | None:
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return value
    if isinstance(value, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", value):
        return value[:10]
    return None


def _is_never_rel(rel: str) -> bool:
    if rel in NEVER_FILES:
        return True
    return any(rel == d or rel.startswith(d + "/") for d in NEVER_DIRS)


def _is_secret_rel(rel: str) -> bool:
    low = rel.lower()
    return any(w in low for w in SECRET_WORDS)


def _skip_rel(rel: str) -> bool:
    return _is_never_rel(rel) or _is_secret_rel(rel)


def _generated_paths(root) -> set:
    """The generated files of tools/generated_files.json, relative, read as plain data. Unreadable: none."""
    try:
        data = json.loads(Path(root, "tools", "generated_files.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, list):
        return set()
    return {e["path"] for e in files if isinstance(e, dict) and isinstance(e.get("path"), str)}


class Budget:
    """The scan's honesty box: a deadline and a file cap. Every phase asks before it reads. Each file is
    read once: later phases share the cached text without spending the cap again."""

    def __init__(self, deadline_s: float = SCAN_S, max_files: int = MAX_SCAN_FILES, clock=time.monotonic):
        self.deadline = clock() + deadline_s
        self.max_files = max_files
        self.clock = clock
        self.files_read = 0
        self.missed: list = []  # what the scan did not reach, in plain words
        self.cache: dict = {}  # rel -> text or None: one read serves every phase

    def time_left(self) -> bool:
        return self.clock() < self.deadline

    def take_file(self, what: str) -> bool:
        """True when one more file may be read. False counts the miss once and keeps saying no."""
        if self.files_read >= self.max_files or not self.time_left():
            if what not in self.missed:
                self.missed.append(what)
            return False
        self.files_read += 1
        return True

    def take_phase(self, what: str) -> bool:
        """True when one more phase may run. False counts the miss and keeps saying no."""
        if not self.time_left():
            if what not in self.missed:
                self.missed.append(what)
            return False
        return True


# --------------------------------------------------------------------------------------------- the tree


def _walk_py(root: Path, folders: tuple, budget: Budget) -> list:
    """The Python files under `folders`, in sorted order. Skips the never and secret paths. Reads nothing."""
    out = []
    for folder in folders:
        base = root / folder
        if not base.is_dir() or base.is_symlink():
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d != "__pycache__")
            for name in sorted(filenames):
                if not name.endswith(".py"):
                    continue
                rel = (Path(dirpath) / name).relative_to(root).as_posix()
                if _skip_rel(rel):
                    continue
                out.append(rel)
    return out


def _read_text(root: Path, rel: str, budget: Budget, limit: int = 500_000) -> str | None:
    if rel in budget.cache:
        return budget.cache[rel]
    if not budget.take_file(f"file {rel}"):
        return None
    try:
        with open(root / rel, encoding="utf-8") as f:
            text = f.read(limit + 1)
    except (OSError, UnicodeDecodeError, ValueError):
        text = None
    budget.cache[rel] = text
    return text


def _parse(text: str):
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError):
        return None


def _module_stem(rel: str) -> str:
    return Path(rel).stem


WORD_RX = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

# Directories the whole-word use search never enters: version control, caches, the scan's own output, and
# third party or built code. Everything else (code, strings, docs, workflows, yaml and json files, tests)
# counts as a use: a name reached only through a string, a getattr, a dispatch table, `__all__` or a doc
# command is used. The queue and the logbook never count as naming anything: a scan row names its key, so
# counting them would silence every later scan about the same key.
USE_SKIP_DIRS = (".git", "__pycache__", ".umwayi", ".venv", "node_modules", "site", "ui/dist",
                 "adapters")
USE_SKIP_FILES = ("queue.md", "LOGBOOK.md")


def _repo_words(root: Path, budget: Budget) -> dict:
    """{rel: the set of whole words} of every readable file in the tree, each read once through the shared
    cache: one read serves every rule. Unreadable and binary files give nothing."""
    out: dict = {}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in USE_SKIP_DIRS)
        for name in sorted(filenames):
            if name in USE_SKIP_FILES:
                continue
            try:
                rel = (Path(dirpath) / name).relative_to(root).as_posix()
            except ValueError:
                continue
            if _is_secret_rel(rel):
                continue
            text = _read_text(root, rel, budget)
            if text is None:
                continue
            out[rel] = set(WORD_RX.findall(text))
    return out


def collect_references(root: Path, budget: Budget) -> dict:
    """{module stem under the scan dirs: the sorted files that name it as a whole word anywhere else
    in the tree}. Counts imports, strings, getattr and dispatch tables, docs, workflows, yaml and json
    files, tests: a name reached only through a string still counts as used."""
    stems: dict = {}
    for rel in _walk_py(root, SCAN_MODULE_DIRS, budget):
        if Path(rel).name == "__init__.py":
            continue
        stems.setdefault(_module_stem(rel), []).append(rel)
    words = _repo_words(root, budget)
    refs: dict = {stem: set() for stem in stems}
    for rel, seen in words.items():
        for word in seen & set(stems):
            if rel not in stems[word]:
                refs[word].add(rel)
    return {stem: sorted(refs[stem]) for stem in refs}


def find_unused_modules(root: Path, budget: Budget) -> tuple:
    """Rule (a): a module under umwayi/, deploy/ or tools/ that no other file in the whole tree names as a
    whole word: no import, no test, no command, no string, no doc, no workflow, no yaml or json file.
    `__init__.py` files are never findings: importing the package uses them. Each finding holds the count of
    places that still name it (zero here: the whole-tree search itself is the evidence)."""
    refs = collect_references(root, budget)
    out = []
    for stem, holders in sorted(refs.items()):
        if holders:
            continue
        for rel in [r for r in _walk_py(root, SCAN_MODULE_DIRS, budget) if _module_stem(r) == stem]:
            out.append({"key": f"unused-module:{rel}", "kind": "unused-module", "file": rel, "name": stem,
                        "rule": "a", "named_in": 0,
                        "detail": f"no other file in the tree names it as a whole word: no import, no test, "
                                  f"no command, no string, no doc, no workflow, no yaml or json file. "
                                  f"{GUESS_NOTE}"})
    return out, refs


def _def_nodes(tree) -> list:
    """The top level function and class nodes of one module, in order."""
    return [node for node in getattr(tree, "body", [])
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]


def find_unused_defs(root: Path, budget: Budget, names_index: dict | None = None) -> list:
    """Rule (b): a top level function or class that nothing names as a whole word anywhere else: not in any
    other file in the tree (code, a string, a doc, a workflow, a yaml or json file, a test: getattr and dict
    dispatch tables, `__all__`, cli parser wiring are all words in a file, and a test naming it is a use),
    and nowhere else in its own file besides its definition. Private names, dunder and protocol methods,
    names starting with test or Test, dataclass fields (never top level defs) and names a decorator
    registers are never findings: decorators count as a use, and a name used only inside its own module is
    used. Only a name that appears NOWHERE else in the repository as a whole word, and nowhere else in its
    own file besides its definition, is a finding. Each finding says the guess note."""
    from umwayi import planfiles
    if names_index is None:
        names_index = planfiles.index(root)
    code_rels = _walk_py(root, SCAN_MODULE_DIRS, budget)
    repo_words = _repo_words(root, budget)
    out = []
    for rel in code_rels:
        text = _read_text(root, rel, budget)
        if text is None:
            continue
        tree = _parse(text)
        if tree is None:
            continue
        for node in _def_nodes(tree):
            name = node.name
            if name.startswith("_") or name.startswith("test") or name.startswith("Test"):
                continue  # private, dunder, protocol and test names are never findings
            if getattr(node, "decorator_list", []):
                continue  # a decorator registers it: that is a use
            own_lines = set(range(node.lineno, (getattr(node, "end_lineno", node.lineno) or node.lineno) + 1))
            elsewhere = [n for n, line in enumerate(text.splitlines(), start=1)
                         if n not in own_lines and WORD_RX.findall(line) and name in WORD_RX.findall(line)]
            if elsewhere:
                continue  # used inside its own module: that is a use
            others = [r2 for r2, ws in repo_words.items() if r2 != rel and name in ws]
            if not others:
                homes = set(names_index.get(name.lower().strip("_"), set()) or set())
                others = [h for h in homes if h != rel]
            if others:
                continue
            out.append({"key": f"unused-def:{rel}:{name}", "kind": "unused-def", "file": rel, "name": name,
                        "rule": "b", "named_in": 1,
                        "detail": f"nothing names it as a whole word anywhere else: not in any other file, "
                                  f"and nowhere else in its own file besides its definition. {GUESS_NOTE}"})
    return out


def _comment_lines(text: str) -> dict:
    """{lineno: comment text} of the file's `#` comments. Tokenize only; anything else gives nothing."""
    import io
    import tokenize
    out: dict = {}
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT:
                out[tok.start[0]] = tok.string
    except (tokenize.TokenError, SyntaxError, IndentationError, ValueError):
        pass
    return out


def _doc_span(tree, node) -> tuple | None:
    """(first, last) line of the docstring statement of a module or def node, or None for no docstring."""
    body = getattr(node, "body", [])
    if not body or not isinstance(body[0], ast.Expr):
        return None
    doc = body[0].value
    if not (isinstance(doc, ast.Constant) and isinstance(doc.value, str)):
        return None
    return (doc.lineno, getattr(doc, "end_lineno", doc.lineno) or doc.lineno)


def _marker_hits(lines: list, nums: list) -> list:
    """[(lineno, line)] of the numbered lines that hold a deprecated marker, in line order."""
    return [(n, lines[n - 1].strip()) for n in nums
            if 1 <= n <= len(lines) and any(rx.search(lines[n - 1]) for rx in MARKER_RES)]


def find_deprecated(root: Path, budget: Budget, today: str) -> list:
    """Rule (c) is a MARKER, not a mention: one comment line or docstring line of the named thing itself
    that holds the marker as a statement about that thing (a line holding `deprecated:`, `DEPRECATED`,
    `legacy:`, `temporary:`, `remove after <date>`, `until <date>` or `no longer used`). A string constant,
    a word list, a regex, a test fixture, a variable name, or prose that merely uses the word is never a
    finding. A future date stays silent. The scan never reports a line of itself (`umwayi/scan.py`) or of
    its tests. Each finding holds its line."""
    out = []
    for rel in _walk_py(root, SCAN_MODULE_DIRS, budget):
        if rel in DEPRECATED_SKIP or rel.startswith("tests/"):
            continue
        text = _read_text(root, rel, budget)
        if text is None:
            continue
        tree = _parse(text)
        if tree is None:
            continue
        lines = text.splitlines()
        comments = _comment_lines(text)
        targets = [(_module_stem(rel), None, tree)]
        targets += [(node.name, node, node) for node in _def_nodes(tree)]
        for name, _node, scope in targets:
            hits: list = []
            doc = _doc_span(tree, scope)
            if isinstance(scope, ast.Module):
                top = doc[0] if doc else (scope.body[0].lineno if scope.body else 1)
                hits += _marker_hits(lines, range(1, top))
                if doc:
                    hits += _marker_hits(lines, range(doc[0], doc[1] + 1))
            else:
                if doc:
                    hits += _marker_hits(lines, range(doc[0], doc[1] + 1))
                first = min([scope.lineno] + [d.lineno for d in getattr(scope, "decorator_list", [])])
                n = first - 1
                while n >= 1 and (n in comments or not lines[n - 1].strip()):
                    if n in comments:
                        hits += _marker_hits(lines, [n])
                    n -= 1
            if not hits:
                continue  # no marker in its own words: a bare mention elsewhere says nothing
            undated = any(any(rx.search(dl) for rx in UNDATED_MARKER_RES) for _, dl in hits)
            dates = [m.group(0) for _, dl in hits for m in DATE_RX.finditer(dl)]
            if not undated and not any(d <= today for d in dates):
                continue  # only future dates: stays silent
            stamp = next((d for d in sorted(dates) if d <= today), None)
            first_n, first_line = sorted(hits)[0]
            detail = (f"its own line {first_n} holds a deprecated marker: {first_line!r}"
                      + (f" (passed date {stamp})" if stamp else "") + ".")
            label = f"{rel}:{name}"
            out.append({"key": f"deprecated:{label}", "kind": "deprecated", "file": rel, "name": name,
                        "rule": "c", "named_in": 1, "line": first_n, "detail": detail})
    return out


def find_unset_switches(root: Path, budget: Budget) -> list:
    """Rule (d): a setting or switch read in code (an environment name) that no example file, doc or test
    sets. The examples, the docs and the tests are the only places that count as setting it."""
    env_rx = re.compile(r"os\.environ(?:\[.+?\]|\.get\()\s*['\"]([A-Z][A-Z0-9_]{2,60})['\"]|"
                        r"os\.getenv\(\s*['\"]([A-Z][A-Z0-9_]{2,60})['\"]")
    read: dict = {}
    for rel in _walk_py(root, SCAN_MODULE_DIRS, budget):
        text = _read_text(root, rel, budget)
        if text is None:
            continue
        for m in env_rx.finditer(text):
            read.setdefault(m.group(1) or m.group(2), set()).add(rel)
    setters = []
    for base in [root / f for f in ("autonomy.example.yaml", "agents.example.yaml", "schedule.example.yaml",
                                    "serve.rules.example.yaml", "goal.rules.example.yaml")]:
        if base.is_file() and not base.is_symlink():
            setters.append(base.relative_to(root).as_posix())
    for folder in ("docs", "docs-parts", "tests"):
        base = root / folder
        if base.is_dir() and not base.is_symlink():
            setters += [p.relative_to(root).as_posix() for p in sorted(base.rglob("*")) if p.is_file()]
    set_text = {}
    for rel in setters:
        text = _read_text(root, rel, budget)
        if text is not None:
            set_text[rel] = text
    out = []
    for name in sorted(read):
        if any(name in t for t in set_text.values()):
            continue
        where = sorted(read[name])
        out.append({"key": f"unset-switch:{name}", "kind": "unset-switch", "file": where[0], "name": name,
                    "rule": "d", "named_in": len(where),
                    "detail": f"read in {', '.join(where)} but set in no example file, doc or test."})
    return out


def _shard_listed(root: Path) -> set | None:
    """The test files the shard assignment names, read as plain data. None when it cannot be read."""
    try:
        data = json.loads(Path(root, "tools", "ci_shards.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        return None
    return set(data["files"])


def _discover_test_files(root: Path) -> set:
    """Every test file discovery can reach: tests/**/test*.py below packages (folders with an
    `__init__.py`). Read only; a missing tests folder gives none."""
    try:
        base = Path(root, "tests")
        if not base.is_dir() or base.is_symlink():
            return set()
        out = set()
        for p in sorted(base.rglob("test*.py")):
            try:
                rel = p.relative_to(root).as_posix()
            except ValueError:
                continue
            parts = Path(rel).parts
            packaged = True
            for i in range(1, len(parts)):
                if not Path(Path(root), *parts[:i], "__init__.py").is_file():
                    packaged = False
                    break
            if packaged:
                out.add(rel)
        return out
    except OSError:
        return set()


def find_unsharded_tests(root: Path, budget: Budget) -> list:
    """Rule (e): a test file that is in no CI shard, read as plain data from the assignment file
    (`tools/ci_shards.json`). Each finding holds the file."""
    listed = _shard_listed(root)
    if listed is None:  # an unreadable assignment gives no findings, and says so
        if "the shard assignment cannot be read" not in budget.missed:
            budget.missed.append("the shard assignment cannot be read")
        return []
    have = _discover_test_files(root)
    out = []
    for rel in sorted(have - listed):
        if not budget.take_file(f"shard check {rel}"):
            break
        out.append({"key": f"unsharded-test:{rel}", "kind": "unsharded-test", "file": rel,
                    "name": Path(rel).name, "rule": "e", "named_in": 0,
                    "detail": "in no CI shard: no shard runs it."})
    return out


# --------------------------------------------------------------------------------------------- uncalled

UNCALLED_LINE = "scan: uncalled skipped, git could not be read"
UNCALLED_SINCE_DAYS = 30
DEF_RX = re.compile(r"^\+(?:async\s+def\s+|def\s+|class\s+)([A-Za-z_][A-Za-z0-9_]*)")
PR_RX = re.compile(r"#(\d+)")


def _uncalled_git(root: Path, *args: str):
    """(code, text) of one local git command, or None when git cannot be read. Local only, never the network."""
    try:
        code, out = _goalgit._spawn(["git", "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false",
                                      "-C", os.fspath(root), *args])
    except Exception:  # noqa: BLE001  fail closed: no finding is ever invented
        return None
    try:
        return code, out.decode("utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        return None


def _uncalled_since(root: Path, today: str) -> str:
    """The day after the last scan's date, or 30 days back for the first scan. Plain dates only."""
    sid = latest_id(root)
    if sid is not None:
        try:
            at = load_report(root, sid).get("at")
        except ScanError:
            at = None
        if isinstance(at, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", at):
            return at
    try:
        return (_date.fromisoformat(today) - timedelta(days=UNCALLED_SINCE_DAYS)).isoformat()
    except ValueError:
        return today


def _uncalled_merges(root: Path, since: str):
    """[(hash, first_parent, pr)] of the merge commits since the given day, oldest first, or None on git failure.

    Local only: `git log --merges --first-parent`. The pull request number comes from the merge message
    (`#N`); a merge without one carries "unknown" and still counts, so its defs are still checked."""
    got = _uncalled_git(root, "log", "--merges", "--first-parent", f"--since={since}",
                        "--format=%H%x1f%P%x1f%s", "--")
    if got is None:
        return None
    code, text = got
    if code != 0:
        return None
    out = []
    for line in text.splitlines():
        parts = line.split("\x1f", 2)
        if len(parts) != 3 or not re.fullmatch(r"[0-9a-f]{4,64}", parts[0]):
            continue
        parents = parts[1].split()
        if not parents or not re.fullmatch(r"[0-9a-f]{4,64}", parents[0]):
            continue
        m = PR_RX.search(parts[2])
        out.append((parts[0], parents[0], m.group(1) if m else "unknown"))
    return out


def _uncalled_added(root: Path, first_parent: str, head: str, folders: tuple):
    """{(file, name): True} of the public module level functions and classes the merge added, or None on failure.

    `git diff` of the merge's first parent range, added lines only. Only unindented `def` and `class` lines count:
    a method or a nested def is never a finding. Dunder and private names are dropped here already."""
    got = _uncalled_git(root, "diff", first_parent, head, "--unified=0", "--", *folders)
    if got is None:
        return None
    code, text = got
    if code != 0:
        return None
    out: dict = {}
    rel: str | None = None
    for line in text.splitlines():
        if line.startswith("+++ "):
            path = line[6:].strip()
            if path.startswith('b/'):
                path = path[2:]
            rel = path.strip('"') if path != "/dev/null" else None
            if rel is not None and (not rel.endswith(".py") or _is_test_rel(rel)):
                rel = None
            continue
        if rel is None or not line.startswith("+") or line.startswith("+++"):
            continue
        m = DEF_RX.match(line)
        if not m:
            continue
        name = m.group(1)
        if name.startswith("_"):
            continue
        if Path(rel).name.endswith("_cli.py") or name == "main":
            continue  # entry points of *_cli.py files are wired by the command line, not by a call
        out[(rel, name)] = True
    return out


def _is_test_rel(rel: str) -> bool:
    return rel == "tests" or rel.startswith("tests/") or Path(rel).name.startswith("test_")


def _name_in_all(text: str, name: str) -> bool:
    m = re.search(r"__all__\s*=\s*[\(\[][^\)\]]*", text)
    if not m:
        return False
    return re.search(r"""['"]""" + re.escape(name) + r"""['"]""", m.group(0)) is not None


def find_uncalled(root, budget: Budget, today: str, out=None) -> list:
    """Rule (u): a public module level function or class that a commit merged since the previous scan added, and
    that nothing calls. The first scan looks at the last 30 days of merge commits (`git log --merges
    --first-parent`; local git only, no network); later scans look at merges since the last scan's date. Added
    means an added `def` or `class` line in `git diff` of the merge's first parent range, at any depth of the
    diff but only unindented lines, so methods and nested defs never count. References are counted with a word
    boundary search over the project's own source folders (the scan's `umwayi/`, `deploy/`, `tools/`), outside
    the defining file's own definition line and outside test files (`tests/`, `test_*.py`): a name with 0 such
    references is a finding, `uncalled: NAME in FILE (added by pull request N)`. Skipped: dunder names, names
    listed in a `__all__`, names used as a string in `getattr`, and entry points (`main`, files named like
    `*_cli.py`). On a git failure no finding is invented: the scan prints one fixed line and this rule gives
    nothing. Each finding holds its merge's pull request number."""
    root = Path(root)
    folders = tuple(d for d in SCAN_MODULE_DIRS if (root / d).is_dir() and not (root / d).is_symlink())
    if not folders:
        return []
    merges = _uncalled_merges(root, _uncalled_since(root, today))
    if merges is None:
        if out is not None:
            try:
                out(UNCALLED_LINE)
            except Exception:  # noqa: BLE001  the missed list below still says it
                pass
        if "uncalled: git could not be read" not in budget.missed:
            budget.missed.append("uncalled: git could not be read")
        return []
    added: dict = {}
    pr_of: dict = {}
    for head, first_parent, pr in merges:
        defs = _uncalled_added(root, first_parent, head, folders)
        if defs is None:
            if out is not None:
                try:
                    out(UNCALLED_LINE)
                except Exception:  # noqa: BLE001
                    pass
            if "uncalled: git could not be read" not in budget.missed:
                budget.missed.append("uncalled: git could not be read")
            return []
        for key in defs:
            added[key] = True
            pr_of.setdefault(key, pr)
    if not added:
        return []
    rels = _walk_py(root, SCAN_MODULE_DIRS, budget)
    texts: dict = {}
    for rel in rels:
        if _is_test_rel(rel):
            continue
        text = _read_text(root, rel, budget)
        if text is not None:
            texts[rel] = text
    out_findings = []
    for (rel, name), _ in sorted(added.items()):
        if _is_test_rel(rel):
            continue
        if (rel, name) in {(f["file"], f["name"]) for f in out_findings}:
            continue
        own = texts.get(rel)
        if own is not None and _name_in_all(own, name):
            continue  # exported through __all__: that is a use
        word = re.compile(r"\b" + re.escape(name) + r"\b")
        get = re.compile(r"getattr\s*\([^)]*['\"]" + re.escape(name) + r"['\"]")
        if any(get.search(t) for t in texts.values()):
            continue  # reached through getattr: that is a use
        defline = re.compile(r"^(?:async\s+def|def|class)\s+" + re.escape(name) + r"\b")
        refs = 0
        for scanned, text in texts.items():
            for line in text.splitlines():
                if scanned == rel and defline.match(line):
                    continue  # the definition line itself names it: not a reference
                if word.search(line):
                    refs += 1
                    break
        if refs:
            continue
        pr = pr_of.get((rel, name), "unknown")
        by = f"pull request {pr}" if pr != "unknown" else "a merge without a pull request number"
        out_findings.append({"key": f"uncalled:{rel}:{name}", "kind": "uncalled", "file": rel, "name": name,
                             "rule": "u", "named_in": 0,
                             "detail": f"uncalled: {name} in {rel} (added by {by}). Nothing names it as a whole "
                                       f"word outside its own definition line and outside test files."})
    return out_findings


# --------------------------------------------------------------------------------------------- inefficient

# G-0722a (owner order 2026-12-28): the inefficiency sweep. Fixed code rules only: no helper, no network, no
# subprocess. Each finding is a candidate for a person to judge, like unused code. A line that carries the
# comment `scan: ok` is silenced (as a lint `noqa`), on the flagged line or on the header line of its loop.
OK_MARKER = "scan: ok"
INEFF_NOTE = ("Inefficient is a candidate, not a verdict: a fixed code rule found the shape and a person judges it. "
              "A line that carries the comment `scan: ok` is never reported.")
INEFF_RULES = ("I1", "I2", "I3", "I4", "I5")
# I2: the slow calls of this repo, read from its code on 2026-12-28 (grep, not memory): the judge and helper asks
# (`_ask`, `ask`), the vote calls (`vote`, `vote_at`, `vote_node`), the gh and git wrappers (`_gh`, `_git`) and
# `urlopen`. A loop that makes one of them one after the other, with no pool in its function, is a candidate.
SLOW_CALLS = ("urlopen", "_gh", "_ask", "ask", "vote", "vote_at", "vote_node", "judge", "checks_still_run",
              "ci_running", "own_pr_facts")
# (`_git` is not in the table: a local git call takes milliseconds. `judge` counts only as a bare name, a judge
# callable that is passed in, or as `shadow.judge`: `signincheck.judge` and its likes are pure code.)
# (`own_pr_word` is pure code over the facts: it is not slow. The slow read in `own_pr_word(read(...))` is reached
# through the alias `read = ... own_pr_facts`, which `_slow_aliases` follows.)
POOL_WORDS = ("ThreadPoolExecutor", "ProcessPoolExecutor", "concurrent", "futures", "votepool", "threading", "Thread")
# I4: a flat time floor that gates the start of work: BUILD_MIN_S, MIN_BUILD_START_S, *_FLOOR, *_FLOOR_S, *_MIN_S.
FLOOR_RX = re.compile(r"^(?:BUILD_MIN_S|MIN_BUILD_START_S|[A-Z][A-Z0-9_]*_FLOOR(?:_S)?|[A-Z][A-Z0-9_]*_MIN_S)$")
CHANGER_WORDS = ("sleep", "wait", "run", "sweep", "spawn", "popen", "system", "exec", "call", "check_", "start", "poll")
RETRY_RX = re.compile(r"RETR|TRIES|ATTEMPT|READS|BACKOFF|INTERVAL", re.IGNORECASE)
LEFT_RX = re.compile(r"left|remain|deadline|stop|share|budget", re.IGNORECASE)
DOUBLE_PREFIXES = ("fake", "_fake", "stub", "_stub", "mock", "_mock", "test", "_test", "dummy")
DOUBLE_CLASSES = ("Fake", "_Fake", "Stub", "Mock", "Dummy", "Test")


def _is_double_file(rel: str) -> bool:
    name = Path(rel).name
    return (_is_test_rel(rel) or name == "conftest.py" or "fake" in name.lower() or "/tests/" in "/" + rel)


def _own_nodes(nodes):
    """Every node under `nodes` in order, without entering a nested def, class or lambda (they are scopes of
    their own)."""
    stack = [n for n in reversed(list(nodes))
             if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda))]
    while stack:
        node = stack.pop()
        yield node
        for child in reversed(list(ast.iter_child_nodes(node))):
            if not isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
                stack.append(child)


def _scopes(tree):
    """[(qualified name, body nodes, pooled, node)] of the module and every def below it, skipping the test
    doubles: a def named fake*, stub*, mock*, test* and a class named Fake*, Stub*, Mock*, Dummy*, Test*. `pooled`
    is True when the def or an enclosing def names a pool or a thread."""
    out = [("<module>", list(tree.body), False, tree)]

    def pooled_in(node) -> bool:
        for n in ast.walk(node):
            ident = n.id if isinstance(n, ast.Name) else n.attr if isinstance(n, ast.Attribute) else None
            if ident in POOL_WORDS:
                return True
        return False

    def visit(body, prefix: str, pooled: bool):
        for node in body:
            if isinstance(node, ast.ClassDef):
                if node.name.startswith(DOUBLE_CLASSES):
                    continue
                visit(node.body, f"{prefix}{node.name}.", pooled)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.name.lower().startswith(DOUBLE_PREFIXES):
                    continue
                here = pooled or pooled_in(node)
                out.append((f"{prefix}{node.name}", list(node.body), here, node))
                visit(node.body, f"{prefix}{node.name}.", here)
            else:
                for sub in ast.iter_child_nodes(node):
                    if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        visit([sub], prefix, pooled)

    visit(tree.body, "", False)
    return out


def _call_name(call) -> str | None:
    fn = call.func
    if isinstance(fn, ast.Name):
        return fn.id
    if isinstance(fn, ast.Attribute):
        return fn.attr
    return None


def _const_arg(node) -> str | None:
    """The text of a constant argument (a number, or an UPPER_CASE name), else None. A lower case variable is a
    backoff or a retry delay, never a constant."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return repr(node.value)
    ident = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None
    if ident and ident.isupper():
        return ident
    return None


def _wait_arg(call):
    """The first positional argument or the `timeout` keyword of a call, or None."""
    if call.args:
        return call.args[0]
    for kw in call.keywords:
        if kw.arg in ("timeout", "secs", "seconds"):
            return kw.value
    return None


def _sleep_base_ok(base) -> bool:
    """`time.sleep`, `self.sleep` and `self.<x>.sleep`: the sleep of the clock module or of the object itself."""
    while isinstance(base, ast.Attribute):
        base = base.value
    return isinstance(base, ast.Name) and base.id in ("time", "_time", "self")


def _sleeps_of(body) -> list:
    """[(call, const text)] of the `time.sleep(CONST)` calls and the `.wait(CONST)` calls whose answer is thrown
    away (a wait whose answer is used, such as `proc.wait(timeout=T)` in a try, already wakes on its event)."""
    out = []
    bare = {id(n.value) for n in _own_nodes(body) if isinstance(n, ast.Expr)}
    for n in _own_nodes(body):
        if not isinstance(n, ast.Call):
            continue
        name = _call_name(n)
        if name == "wait" and id(n) not in bare:
            continue
        if name not in ("sleep", "wait"):
            continue
        if name == "sleep" and isinstance(n.func, ast.Attribute) and not _sleep_base_ok(n.func.value):
            continue
        arg = _wait_arg(n)
        const = _const_arg(arg) if arg is not None else None
        if const is not None:
            out.append((n, const))
    return out


def _has_exit(body) -> bool:
    return any(isinstance(n, (ast.Break, ast.Return)) for n in _own_nodes(body))


def _ineff_poll(rel, qual, body, comments) -> list:
    """I1: a `while` loop whose body sleeps or waits a constant time to look at some state again."""
    out = []
    if "lock" in qual.lower() or "held" in qual.lower():
        return out  # a lock try with a deadline: the file lock of the OS has no timed wait
    for loop in _own_nodes(body):
        counted = (isinstance(loop, (ast.For, ast.AsyncFor)) and isinstance(loop.iter, ast.Call)
                   and _call_name(loop.iter) == "range")  # a one second tick that looks at state each pass is a poll
        if not (isinstance(loop, ast.While) or counted):
            continue
        if any(isinstance(n, ast.Call) and _call_name(n) in ("flock", "lockf") for n in _own_nodes(loop.body)):
            continue  # a try lock with a deadline, as above
        if counted and (any(isinstance(n, (ast.Try, ast.ExceptHandler)) for n in _own_nodes(loop.body))
                        or RETRY_RX.search(ast.unparse(loop.iter))):
            continue  # a counted retry with a delay is a backoff, not a poll
        for call, const in _sleeps_of(loop.body):
            if RETRY_RX.search(const):
                continue  # a retry delay, a backoff or a periodic tick is no poll of state
            if _silenced(comments, loop.lineno, call.lineno):
                continue
            name = _call_name(call)
            out.append(_ineff(rel, "I1", qual, f"{name}-{const}", call.lineno,
                              f"I1 poll: a {'while' if isinstance(loop, ast.While) else 'for range'} loop (line {loop.lineno}) calls {name}({const}) at line {call.lineno} to "
                              f"look at state again; an event could wake it at once (threading.Event, a pipe, a "
                              f"condition)."))
    return out


def _slow_aliases(body) -> set:
    """Local names set from a slow call name (`read = facts_of or shadow.own_pr_facts`): a call of them is slow."""
    out = set()
    for n in _own_nodes(body):
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            for sub in ast.walk(n.value):
                ident = sub.id if isinstance(sub, ast.Name) else sub.attr if isinstance(sub, ast.Attribute) else None
                if ident in SLOW_CALLS:
                    out.add(n.targets[0].id)
    return out


def _contains(node, other_nodes) -> bool:
    return any(sub is o for sub in ast.walk(node) for o in other_nodes)


def _chain(loop, call) -> bool:
    """True when the loop stops on the answer of this call: it assigns the answer to a name and an `if` on that
    name (or on the call) breaks or returns, or the call is in a `return`. A break for a budget is no chain."""
    names = set()
    for n in _own_nodes(loop.body):
        if isinstance(n, ast.Assign) and _contains(n.value, [call]):
            for t in n.targets:
                names |= {x.id for x in ast.walk(t) if isinstance(x, ast.Name)}
        if isinstance(n, ast.Return) and n.value is not None and _contains(n.value, [call]):
            return True
    for n in _own_nodes(loop.body):
        if isinstance(n, ast.If) and (_contains(n.test, [call]) or any(
                isinstance(x, ast.Name) and x.id in names for x in ast.walk(n.test))):
            if any(isinstance(x, (ast.Break, ast.Return)) for x in _own_nodes(n.body + n.orelse)):
                return True
    return False


def _ineff_serial(rel, qual, body, pooled, comments) -> list:
    """I2: a `for` loop that makes a slow call one item after the other, in a def with no pool or thread."""
    if pooled:
        return []
    out = []
    aliases = _slow_aliases(body)
    for loop in _own_nodes(body):
        if not isinstance(loop, (ast.For, ast.AsyncFor)):
            continue
        it = loop.iter
        if isinstance(it, (ast.Tuple, ast.List, ast.Set)):
            continue  # a literal list of steps, in order: not data to fan out
        slow = SLOW_CALLS + tuple(aliases)
        for call in _own_nodes(loop.body):
            if not isinstance(call, ast.Call) or _call_name(call) not in slow:
                continue
            if _call_name(call) == "judge" and isinstance(call.func, ast.Attribute) and not (
                    isinstance(call.func.value, ast.Name) and call.func.value.id == "shadow"):
                continue
            if _chain(loop, call):
                continue  # a fallback chain: it stops at the first answer
            if _silenced(comments, loop.lineno, call.lineno):
                continue
            name = _call_name(call)
            out.append(_ineff(rel, "I2", qual, name, call.lineno,
                              f"I2 serial slow call: the for loop at line {loop.lineno} calls {name}() at line "
                              f"{call.lineno} one item after the other, with no pool in {qual}; a pool would run them "
                              f"together."))
            break
    return out


def _invariant(node, changed: set) -> bool:
    """True when an expression cannot change from one pass of a loop to the next: constants, names the loop never
    assigns, and path building from those."""
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.Name):
        return node.id not in changed
    if isinstance(node, ast.Attribute):
        return _invariant(node.value, changed)
    if isinstance(node, ast.BinOp):
        return _invariant(node.left, changed) and _invariant(node.right, changed)
    if isinstance(node, ast.JoinedStr):
        return all(_invariant(v.value, changed) for v in node.values if isinstance(v, ast.FormattedValue))
    if isinstance(node, ast.Call) and _call_name(node) in ("Path", "join", "fspath", "str"):
        return all(_invariant(a, changed) for a in node.args) and not node.keywords
    return False


def _read_path(call):
    """The path expression of a read call (`P.read_text()`, `P.read_bytes()`, `open(P)`, `read_regular(P)`), or None."""
    name = _call_name(call)
    if name in ("read_text", "read_bytes") and isinstance(call.func, ast.Attribute):
        return call.func.value
    if name in ("open", "read_regular") and call.args:
        if name == "open":
            mode = call.args[1] if len(call.args) > 1 else next((k.value for k in call.keywords if k.arg == "mode"), None)
            if isinstance(mode, ast.Constant) and isinstance(mode.value, str) and set(mode.value) & set("wax+"):
                return None
        return call.args[0]
    return None


def _writes_in(body) -> bool:
    for n in _own_nodes(body):
        if not isinstance(n, ast.Call):
            continue
        name = _call_name(n) or ""  # a call like f()() has no name
        if name.startswith("write") or name in ("atomic_write", "replace", "rename", "unlink", "remove"):  # any write call
            return True
        if name == "open" and len(n.args) > 1 and isinstance(n.args[1], ast.Constant) and isinstance(n.args[1].value, str) \
                and set(n.args[1].value) & set("wax+"):
            return True
    return False


def _changed_names(loop) -> set:
    names = set()
    targets = [loop.target] if isinstance(loop, (ast.For, ast.AsyncFor)) else []
    for n in _own_nodes(loop.body):
        if isinstance(n, ast.Assign):
            targets += n.targets
        elif isinstance(n, (ast.AugAssign, ast.AnnAssign)):
            targets.append(n.target)
        elif isinstance(n, (ast.For, ast.AsyncFor, ast.comprehension)):
            targets.append(n.target)
        elif isinstance(n, ast.NamedExpr):
            targets.append(n.target)
        elif isinstance(n, ast.With):
            targets += [i.optional_vars for i in n.items if i.optional_vars is not None]
    for t in targets:
        for sub in ast.walk(t):
            if isinstance(sub, ast.Name):
                names.add(sub.id)
    return names


def _ineff_reread(rel, qual, body, comments) -> list:
    """I3: a read of a path that is the same on every pass of a loop, inside the loop, with no write and no wait in
    the loop (a loop that waits or writes reads the file again on purpose)."""
    out = []
    for loop in _own_nodes(body):
        if not isinstance(loop, (ast.For, ast.AsyncFor, ast.While)):
            continue
        if _writes_in(loop.body) or any(
                isinstance(n, ast.Call) and (_call_name(n) or "").lower().startswith(CHANGER_WORDS)
                for n in _own_nodes(loop.body)):
            continue  # it writes, waits, or runs something that can change the file: a re-read is on purpose
        if any(isinstance(n, (ast.Try, ast.ExceptHandler)) for n in _own_nodes(loop.body)):
            continue  # a retry: the second read is the point
        changed = _changed_names(loop)
        for call in _own_nodes(loop.body):
            if not isinstance(call, ast.Call):
                continue
            path = _read_path(call)
            if path is None or not _invariant(path, changed):
                continue
            if _silenced(comments, loop.lineno, call.lineno):
                continue
            text = ast.unparse(path)[:60]
            out.append(_ineff(rel, "I3", qual, _call_name(call) + "-" + re.sub(r"[^A-Za-z0-9_.]", "_", text)[:40],
                              call.lineno,
                              f"I3 repeated read: the loop at line {loop.lineno} reads {text} at line {call.lineno} on "
                              f"every pass and nothing in the loop changes it; read it once before the loop."))
            break
    return out


def _floor_name(node) -> str | None:
    ident = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None
    return ident if ident and FLOOR_RX.match(ident) else None


def _ineff_floor(rel, qual, body, comments) -> list:
    """I4: a comparison of a time against a flat floor constant, in the test of an `if`, `while` or conditional
    expression, or in the value a def returns (a ready check): the fixed hold that ends or refuses work by a flat constant (the class of fault of E48-04)."""
    out = []
    seen = set()
    for stmt in _own_nodes(body):
        if not isinstance(stmt, (ast.If, ast.While, ast.IfExp, ast.Return)):
            continue
        test = stmt.value if isinstance(stmt, ast.Return) else stmt.test
        if test is None:
            continue
        for cmp_ in ast.walk(test):
            if not isinstance(cmp_, ast.Compare):
                continue
            sides = [cmp_.left, *cmp_.comparators]
            for side in sides:
                name = _floor_name(side)
                if name is None or (name, cmp_.lineno) in seen:
                    continue
                other = " ".join(ast.unparse(x) for x in sides if x is not side)
                if not LEFT_RX.search(other):
                    continue  # not a time left: an age or a gap check does not gate the start of work
                seen.add((name, cmp_.lineno))
                if _silenced(comments, cmp_.lineno, stmt.lineno):
                    continue
                out.append(_ineff(rel, "I4", qual, name, cmp_.lineno,
                                  f"I4 flat floor: {qual} compares a time with {name} at line {cmp_.lineno} and holds or "
                                  f"ends work by that one number; a measured floor (as the loop measures its runs) "
                                  f"fits a slow slice."))
    return out


PASS_CONST_RX = re.compile(r"^[A-Z][A-Z0-9_]*(?:_PASSES|_AGAIN_[A-Z0-9_]+)$")


def _ineff_passes(rel, qual, body, comments) -> list:
    """I5 pass count wait: an `if` that returns or skips work while a counter of passes is under a constant named
    `*_PASSES` or `*_AGAIN_*`: idle by a counter, not by an event."""
    out = []
    for stmt in _own_nodes(body):
        if not isinstance(stmt, ast.If) or not any(
                isinstance(x, (ast.Return, ast.Continue)) for x in _own_nodes(stmt.body)):
            continue
        for cmp_ in ast.walk(stmt.test):
            if not isinstance(cmp_, ast.Compare):
                continue
            idents = [(x.id if isinstance(x, ast.Name) else x.attr) for x in ast.walk(cmp_)
                      if isinstance(x, (ast.Name, ast.Attribute))]
            consts = sorted((i for i in idents if PASS_CONST_RX.match(i)), key=lambda i: (not i.endswith("_PASSES"), i))
            if not consts or not any("passes" in i.lower() and not PASS_CONST_RX.match(i) for i in idents):
                continue
            if _silenced(comments, cmp_.lineno, stmt.lineno):
                continue
            out.append(_ineff(rel, "I5", qual, consts[0], cmp_.lineno,
                              f"I5 pass count wait: {qual} returns or skips work at line {cmp_.lineno} until a pass counter "
                              f"passes {consts[0]}; it waits by a count of passes, not for an event."))
            break
    return out


def _silenced(comments: dict, *lines) -> bool:
    return any(OK_MARKER in comments.get(n, "") for n in lines)


def _ineff(rel: str, rule: str, qual: str, what: str, line: int, detail: str) -> dict:
    key = f"inefficient:{rule}:{rel}:{qual}:{what}"
    key = re.sub(r"[^A-Za-z0-9_.:/-]", "_", key)[:199]
    return {"key": key, "kind": "inefficient", "file": rel, "name": f"{rule} {qual}", "rule": rule, "named_in": 1,
            "line": line, "detail": f"{rel}:{line} {detail} {INEFF_NOTE}"[:2000]}


def find_inefficient(root: Path, budget: Budget) -> list:
    """The inefficiency sweep (G-0722a), five fixed rules over the Python files of SCAN_MODULE_DIRS, read once
    through the shared cache. I1 poll, I2 serial slow calls, I3 repeated read of a loop invariant path, I4 flat
    floor. Test doubles and test files are skipped. A line with the comment `scan: ok` is silenced. Each
    finding holds file, line, rule and one line of why. Code only: no helper, no network, no subprocess."""
    out = []
    seen = set()
    for rel in _walk_py(root, SCAN_MODULE_DIRS, budget):
        if _is_double_file(rel) or rel in DEPRECATED_SKIP:
            continue
        text = _read_text(root, rel, budget)
        if text is None:
            continue
        tree = _parse(text)
        if tree is None:
            continue
        comments = _comment_lines(text)
        for qual, body, pooled, _node in _scopes(tree):
            for f in (_ineff_poll(rel, qual, body, comments) + _ineff_serial(rel, qual, body, pooled, comments)
                      + _ineff_reread(rel, qual, body, comments) + _ineff_floor(rel, qual, body, comments)
                      + _ineff_passes(rel, qual, body, comments)):
                if f["key"] not in seen:
                    seen.add(f["key"])
                    out.append(f)
    return out


# --------------------------------------------------------------------------------------------- harm


def _task_events(root: Path, budget: Budget) -> list:
    """[(goal, task, event)] of every task event log in the window checker's reach. Unreadable logs give
    nothing. Only well formed events count: free text anywhere never counts."""
    out = []
    goals = root / ".umwayi" / "goals"
    if not goals.is_dir() or goals.is_symlink():
        return out
    for gdir in sorted(goals.iterdir()):
        if not gdir.is_dir() or not re.fullmatch(r"G-[A-Z]?[0-9]{4,}", gdir.name):
            continue
        for elog in sorted(gdir.glob("T-*.events.jsonl")):
            m = re.fullmatch(r"(T-[0-9]{2})\.events\.jsonl", elog.name)
            if not m:
                continue
            if not budget.take_file(f"event log {gdir.name}/{elog.name}"):
                return out
            try:
                from umwayi.fsutil import read_regular
                data = read_regular(elog, goallog.MAX_LOG + goallog.MAX_LINE + 1)
            except Exception:  # noqa: BLE001  an unreadable log gives nothing
                continue
            try:
                events, _skipped = goallog.read(data)
            except Exception:  # noqa: BLE001
                continue
            for e in events:
                if isinstance(e, dict) and isinstance(e.get("data"), dict):
                    out.append((gdir.name, m.group(1), e))
    return out


def _task_records(root: Path) -> dict:
    """{(goal, task): record} of every task record that reads. Unreadable records give nothing."""
    out = {}
    goals = root / ".umwayi" / "goals"
    if not goals.is_dir() or goals.is_symlink():
        return out
    for gdir in sorted(goals.iterdir()):
        if not gdir.is_dir():
            continue
        for rec in sorted(gdir.glob("T-*.json")):
            m = re.fullmatch(r"(T-[0-9]{2})\.json", rec.name)
            if not m:
                continue
            try:
                data = json.loads(rec.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(data, dict):
                out[(gdir.name, m.group(1))] = data
    return out


def _never_file_named(path: str | None) -> bool:
    """True when a recorded path names a file of the never kind: such a block is a real catch."""
    if not isinstance(path, str) or not path:
        return False
    rel = path.lstrip("./")
    return _is_never_rel(rel) or _is_secret_rel(rel)


def _rule_block_evidence(root: Path, rid: str, events: list, records: dict, today: str) -> dict:
    """Typed harm evidence for one rule: validated `fix_try` events naming it in their typed `blocked` fact,
    plus the structured logbook entries the goal loop itself wrote for a block (source `umwayi goal*`
    carrying the fixed block words for this rule). Queue titles and helper words never count: queue.md is
    never read, and entries from any other source (including `umwayi queue add`, whose text holds the row
    title) are passed over."""
    harms: list = []
    for g, t, e in events:
        if e.get("kind") != "fix_try" or not _within(_parse_day(e.get("at")), today):
            continue
        blocked = e.get("data", {}).get("blocked") if isinstance(e.get("data"), dict) else None
        if isinstance(blocked, dict) and blocked.get("rule") == rid:
            harms.append((_parse_day(e.get("at")), f"{g} {t}"))
    try:
        parsed = logbook.read_checked(root)
    except Exception:  # noqa: BLE001  an unreadable logbook gives no logbook harms
        parsed = []
    for pe in parsed:
        entry = pe.entry if hasattr(pe, "entry") else pe
        day = getattr(entry, "date", None)
        if not _within(day, today):
            continue
        if not (isinstance(getattr(entry, "source", ""), str) and entry.source.startswith("umwayi goal")):
            continue
        text = f"{getattr(entry, 'added', '')}\n{getattr(entry, 'checked', '')}"
        if "Blocked:" not in text or f"rule {rid}" not in text or "for action type" not in text:
            continue
        gm = re.search(r"\bG-[A-Z]?[0-9]{4}\b", text)
        tm = re.search(r"\bT-[0-9]{2}\b", text)
        task = f"{gm.group(0)} {tm.group(0)}" if gm and tm else (gm.group(0) if gm else "unattributed")
        harms.append((day, task))
    tasks = sorted({t for _day, t in harms if t != "unattributed"})

    def _rec(task: str) -> dict:
        try:
            rec = records.get(tuple(task.split(" ", 1)), None)
        except ValueError:
            rec = None
        return rec if isinstance(rec, dict) else {}

    failed_or_capped = {t for t in tasks
                        if _rec(t).get("state") == "failed" or _rec(t).get("reason") == "fix_cap"}
    by_task: dict = {}
    for _day, t in harms:
        by_task[t] = by_task.get(t, 0) + 1
    return {"harms": len(harms), "tasks": len(tasks), "failed_or_capped": len(failed_or_capped),
            "by_task": by_task}


def find_harm(root: Path, budget: Budget, today: str) -> tuple:
    """Harm, counted from the records, never judged by a helper: for each rule id, validated typed event logs
    and the structured logbook entries the goal loop itself wrote for a block, by their kind (queue titles
    and helper words never count); for each registered guard of `umwayi/amend.py`, the typed event counters
    of step 1. Blocks, tasks, merged after, owner-yes after. A rule or guard is a harm candidate when it
    blocked at least HARM_MIN times on at least HARM_TASKS tasks and no recorded block of it was a real
    catch (the owner answered no, or the blocked call named a never file). Also: a plan or panel check that
    failed every time it ran in the window, and a fix cause that never once led to a passed try. Returns
    (findings, evidence, step1)."""
    try:
        from umwayi import amend as _amend
        step1 = True
    except ImportError:
        _amend = None
        step1 = False
    records = _task_records(root)
    events = _task_events(root, budget)

    def rule_ids() -> list:
        try:
            from umwayi import rules as _rules
            return [r.id for r in _rules.load_rules(root / "rules.yaml")]
        except Exception:  # noqa: BLE001
            return []

    def guard_ids() -> list:
        return sorted(_amend.GUARDS) if step1 else []

    evidence: dict = {}
    real_catch: dict = {}
    merged_after: dict = {}
    yes_after: dict = {}
    for rid in rule_ids():
        ev = _rule_block_evidence(root, rid, events, records, today)
        key = f"rule-harm:{rid}"
        evidence[key] = {"harms": ev["harms"], "tasks": ev["tasks"],
                         "failed_or_capped": ev["failed_or_capped"], "by_task": ev["by_task"]}
    if step1:
        for gid in guard_ids():
            ev = _amend.count_evidence(root, "guard", gid, today)
            key = f"guard-harm:{gid}"
            evidence[key] = {"harms": ev["harms"], "tasks": ev["tasks"],
                             "failed_or_capped": ev["failed_or_capped"], "by_task": ev["by_task"]}
    for key, ev in evidence.items():
        tasks = [t for t in (ev.get("by_task") or {}) if " " in t]
        pairs = [tuple(t.split(" ", 1)) for t in tasks]
        real_catch[key] = any((records.get(p) or {}).get("state") == "stopped"
                              and (records.get(p) or {}).get("reason") == "owner" for p in pairs)
        merged_after[key] = sorted(f"{g} {t}" for g, t in pairs if (records.get((g, t)) or {}).get("state") == "merged")
        yes_after[key] = sorted(f"{g} {t}" for g, t in pairs if any(
            e.get("kind") == "approval_answered" and str(e.get("data", {}).get("answer")).lower() == "yes"
            for gg, tt, e in events if (gg, tt) == (g, t) and _within(_parse_day(e.get("at")), today)))
        if not real_catch[key]:
            for g, t, e in events:
                if f"{g} {t}" not in tasks or not _within(_parse_day(e.get("at")), today):
                    continue
                data = e.get("data", {})
                if e.get("kind") == "approval_answered" and str(data.get("answer")).lower() == "no":
                    real_catch[key] = True
                    break
                if _never_file_named(data.get("path")):
                    real_catch[key] = True
                    break
    findings = []
    for key, ev in sorted(evidence.items()):
        if ev["harms"] >= HARM_MIN and ev["tasks"] >= HARM_TASKS and not real_catch.get(key):
            kind, target = key.split(":", 1)
            what = f"rule {target}" if kind == "rule-harm" else f"guard {target}"
            findings.append({"key": key, "kind": kind, "file": "",
                             "name": target, "rule": "harm",
                             "named_in": ev["harms"],
                             "detail": f"{what} blocked {ev['harms']} times on {ev['tasks']} tasks in the last "
                                       f"{SCAN_DAYS} days with no real catch; {len(merged_after.get(key, []))} of "
                                       f"those tasks later merged, {len(yes_after.get(key, []))} got an owner yes "
                                       f"after such a block."})

    guide_runs: dict = {}
    guide_ok: dict = {}
    for g, t, e in events:
        if e.get("kind") != "guide_check" or not _within(_parse_day(e.get("at")), today):
            continue
        why = e.get("data", {}).get("why")
        if why not in ("checks", "scope", "tests", "evidence", "diff", "other"):
            continue
        guide_runs[why] = guide_runs.get(why, 0) + 1
        if e.get("data", {}).get("verdict") == "accept":
            guide_ok[why] = guide_ok.get(why, 0) + 1
    for why in sorted(guide_runs):
        if guide_runs[why] >= 2 and not guide_ok.get(why):
            key = f"check-harm:guide_check:{why}"
            findings.append({"key": key, "kind": "check-harm", "file": "", "name": f"guide_check {why}",
                             "rule": "harm", "named_in": guide_runs[why],
                             "detail": f"the plan check {why} failed every time it ran in the last {SCAN_DAYS} "
                                       f"days ({guide_runs[why]} runs, no accept): it can only block."})
            evidence[key] = {"harms": guide_runs[why], "tasks": 0, "failed_or_capped": 0, "by_task": {}}

    cause_failed: dict = {}
    cause_tasks: dict = {}
    passed_tasks: set = set()
    for g, t, e in events:
        if e.get("kind") != "fix_try" or not _within(_parse_day(e.get("at")), today):
            continue
        if e.get("data", {}).get("result") == "passed":
            passed_tasks.add((g, t))
        elif e.get("data", {}).get("result") == "failed":
            cause = e.get("data", {}).get("cause")
            if isinstance(cause, str) and cause and cause != "fix_cap":
                cause_failed[cause] = cause_failed.get(cause, 0) + 1
                cause_tasks.setdefault(cause, set()).add((g, t))
    for cause in sorted(cause_failed):
        if cause_failed[cause] >= 2 and not (cause_tasks[cause] & passed_tasks):
            key = f"fix-cause-harm:{cause}"
            n_tasks = len(cause_tasks[cause])
            findings.append({"key": key, "kind": "fix-cause-harm", "file": "", "name": cause, "rule": "harm",
                             "named_in": cause_failed[cause],
                             "detail": f"the fix cause {cause} failed {cause_failed[cause]} times on {n_tasks} "
                                       f"tasks in the last {SCAN_DAYS} days and never once led to a passed try."})
            evidence[key] = {"harms": cause_failed[cause], "tasks": n_tasks, "failed_or_capped": 0,
                             "by_task": {f"{g} {t}": 0 for g, t in sorted(cause_tasks[cause])}}
    return findings, evidence, step1


# --------------------------------------------------------------------------------------------- what becomes of a finding


def _row_title(finding: dict) -> str:
    """The queue title of a finding: the fixed `Scan:` prefix, what to do, and the stable key in brackets."""
    key = finding["key"]
    kind, name = finding["kind"], finding["name"]
    if kind == "unused-module":
        action = f"remove unused module {finding['file']}"
    elif kind == "unused-def":
        action = f"remove unused {name} from {finding['file']}"
    elif kind == "deprecated":
        action = f"remove deprecated {name} from {finding['file']}"
    elif kind == "unset-switch":
        action = f"set or remove unset switch {name} read in {finding['file']}"
    elif kind == "unsharded-test":
        action = f"put test {finding['file']} in a CI shard"
    elif kind == "uncalled":
        action = f"wire up or remove uncalled {name} from {finding['file']}"
    elif kind == "inefficient":
        action = f"review inefficient code {finding['file']}:{finding.get('line', 0)} ({name})"
    elif kind in ("rule-harm", "guard-harm"):
        action = f"review harmful {finding['file'] or name} ({finding['detail'].split(';')[0]})"
    elif kind == "check-harm":
        action = f"fix plan check {name} that only blocks"
    else:
        action = f"fix cause {name} that never passes"
    title = f"{PREFIX} {action} [{key}]"
    return title[:200]


def _row_recommendation(sid: str, finding: dict) -> str:
    """What to remove or change, in which file, and the check that proves it. Fixed words plus the finding;
    kept under the queue's 500 character recommendation limit."""
    key = finding["key"]
    where = finding["file"] or "the code"
    if finding["kind"] == "inefficient":
        return (f"inefficient code finding {key} (rule {finding['rule']}) at {where}:{finding.get('line', 0)}: judge it "
                f"first, it is a candidate; if it is real, fix that one place and change nothing else, or mark the line "
                f"`scan: ok` with the reason. Prove: umwayi scan run no longer reports {key} (scan {sid}), and the "
                f"tests of the code around it pass.")[:500]
    return (f"{finding['kind']} finding {key} (rule {finding['rule']}): review {where} and remove what is "
            f"truly dead; change nothing else. Prove: umwayi scan run no longer reports {key} (scan {sid}), "
            f"and the tests of the code around it pass.")


def _attributed_tasks(root: Path, finding: dict, records: dict, events: list) -> list:
    """[(goal, task)] of the tasks this finding can be tied to: by packet file, or by the evidence tasks."""
    key = finding["key"]
    found: set = set()
    if finding.get("file"):
        for (g, t), rec in records.items():
            packet = rec.get("packet") if isinstance(rec, dict) else None
            files = packet.get("files") if isinstance(packet, dict) else None
            if isinstance(files, list) and finding["file"] in files:
                found.add((g, t))
            text = json.dumps(packet) if packet is not None else ""
            if finding["name"] and len(finding["name"]) >= 8 and finding["name"] in text:
                found.add((g, t))
    for g, t, e in events:
        data = e.get("data", {})
        if finding["kind"] in ("rule-harm",):
            blocked = data.get("blocked")
            if (isinstance(blocked, dict) and blocked.get("rule") == finding["name"]
                    and e.get("kind") == "fix_try"):
                found.add((g, t))
        if finding["kind"] == "fix-cause-harm" and e.get("kind") == "fix_try" \
                and data.get("cause") == finding["name"]:
            found.add((g, t))
    return sorted(found)


def _task_pr(events: list, goal: str, task: str) -> int | None:
    """The newest pull request number the records hold for this task, or None: fix_publish and panel_reject
    events name it. Best effort only."""
    nums = [e.get("data", {}).get("pr") for g, t, e in events if (g, t) == (goal, task)
            and e.get("kind") in ("fix_publish", "panel_reject")
            and isinstance(e.get("data", {}).get("pr"), int)]
    return max(nums) if nums else None


def close_loop(root, state: dict, findings: list, today: str, records: dict, events: list,
               out=None) -> tuple:
    """The scan closes its own loop against the open scan rows it remembers.

    A key that is no longer found closes its row with a logbook line that names the pull request that
    removed it when the records hold one. A key still found after its goal merged is reported once as "fix
    did not remove it" and its row stays open. A key whose goal failed or was refused twice is left for the
    owner and gets no third goal by itself. Returns (the changed state, the closed keys)."""
    closed: list = []
    found_keys = {f["key"] for f in findings}
    merged: dict = {}
    failed: dict = {}
    for (g, t), rec in records.items():
        if rec.get("state") == "merged":
            merged.setdefault((g, t), rec)
        if rec.get("state") == "failed":
            failed.setdefault((g, t), rec)
    for key, qid in sorted(state.get("rows", {}).items()):
        if key in found_keys:
            continue
        try:
            row = next((r for r in taskqueue.list_rows(root) if r.id == qid), None)
        except Exception:  # noqa: BLE001  an unreadable queue closes nothing
            row = None
        if row is None or row.status != "open":
            continue
        pr = None
        for (g, t) in sorted(merged):
            held = _task_pr(events, g, t)
            if held is not None and (pr is None or held > pr):
                pr = held
        try:
            taskqueue.close(root, qid, today, reason=f"scan: {key} is gone")
            line = f"The scan found {key} gone, so row {qid} is closed."
            if pr is not None:
                line += f" The records name pull request #{pr}."
            logbook.append(root, logbook.Entry(date=today, source=SOURCE, added=line,
                                               checked=f"row {qid} held {key}; the key is in no finding",
                                               not_done="Nothing else was changed."))
        except Exception:  # noqa: BLE001  a row that cannot be closed stays for the next scan
            continue
        del state["rows"][key]
        closed.append(key)
        if out is not None:
            out(f"Scan: {key} is gone; row {qid} is closed.")
    for f in findings:
        key = f["key"]
        if key not in state.get("rows", {}):
            continue
        attributed = _attributed_tasks(root, f, records, events)
        if any((g, t) in merged for g, t in attributed) and key not in state.get("said", []):
            state["said"].append(key)
            try:
                logbook.append(root, logbook.Entry(date=today, source=SOURCE,
                                                   added=f"The scan still reports {key} after its goal merged: "
                                                         "fix did not remove it.",
                                                   checked="the key is still found; its row stays open",
                                                   not_done="Nothing else was changed."))
            except Exception:  # noqa: BLE001
                pass
        fails = sum(1 for g, t in attributed if (g, t) in failed)
        if fails >= 2 and key not in state.get("no_third", []):
            state["no_third"].append(key)
            try:
                logbook.append(root, logbook.Entry(date=today, source=SOURCE,
                                                   added=f"The scan leaves {key} for the owner: its goal failed "
                                                         "twice and it gets no third goal by itself.",
                                                   checked="the key is still found; its row stays open",
                                                   not_done="Nothing else was changed."))
            except Exception:  # noqa: BLE001
                pass
    return state, closed


def _open_proposal_for(root, kind: str, target: str):
    """The open or accepted amendment for this rule or guard target, if step 1 holds one."""
    try:
        from umwayi import amend as _amend
        for aid, akind, atarget, status in _amend.list_all(root):
            if akind == kind and atarget == target and status in (_amend.OPEN, _amend.ACCEPTED):
                return aid
    except Exception:  # noqa: BLE001
        return None
    return None


def propose_harm_amendment(root, sid: str, finding: dict, today: str, out=None) -> str | None:
    """A harm candidate that is a rule or a registered guard becomes an amendment proposal of step 1, in
    shadow as step 1 decides. The scan cannot author replacement wording, so the new text is a fixed
    template sentence naming the scan and the counted harm; the panel judges it and the owner can veto or
    repeal. Never when STOP-AMEND stops it, never twice for one target, never with a helper's words."""
    from umwayi import amend as _amend
    kind = "rule" if finding["kind"] == "rule-harm" else "guard"
    target = finding["name"]
    if _open_proposal_for(root, kind, target) is not None:
        return None
    note = (f" [scan {sid}: blocked {finding['named_in']} times with no real catch; "
            "the owner rewrites this.]")
    try:
        if kind == "rule":
            from umwayi import rules as _rules
            rule = next((r for r in _rules.load_rules(root / "rules.yaml") if r.id == target), None)
            if rule is None:
                return None
            record = _amend.propose(root, kind, target, None, (rule.text + note)[:4096], "scan", today)
        else:
            entry = _amend.GUARDS.get(target)
            if entry is None:
                return None
            old = entry["protects"]
            record = _amend.propose(root, kind, target, old, old + note, "scan", today)
    except _amend.AmendError as e:
        if out is not None:
            out(f"Scan: no amendment for {target}: {e}")
        return None
    return record["id"]


def _harm_order(finding: dict) -> tuple:
    order = {"rule-harm": 0, "guard-harm": 1, "check-harm": 2, "fix-cause-harm": 3, "deprecated": 4,
             "unused-def": 5, "unused-module": 6, "unset-switch": 7, "unsharded-test": 8, "uncalled": 9,
             "inefficient": 10}
    return (order.get(finding["kind"], 10), finding["key"])


def scan_fixes_on(root) -> bool:
    """True only when the owner's autonomy.yaml holds `scan_fixes: true`. Read only; absent or off means the
    scan only reports, like step 1 and step 5 in shadow.

    This reads the file directly instead of `autonomy.read_settings`: that gate demands every setting it
    knows and refuses unknown ones, while this switch defaults to off and is only a commented example line
    there."""
    try:
        from umwayi import miniyaml
        data = miniyaml.loads((Path(root) / "autonomy.yaml").read_text(encoding="utf-8"))
    except Exception:
        return False
    return isinstance(data, dict) and data.get("scan_fixes") is True


def run(root, today: str | None = None, deadline_s: float = SCAN_S, max_files: int = MAX_SCAN_FILES,
        clock=time.monotonic, out=None) -> dict:
    """Scan the root and write one report `.umwayi/scans/S-NNNN.json` plus a logbook entry, through the
    checked writers. By default the scan only reports: it says which rows it would queue and which proposals
    it would file, and queues and files nothing. Only when the owner's autonomy.yaml holds `scan_fixes:
    true` does it queue at most SCAN_ROWS_MAX new rows and file amendment proposals for rule and guard harm
    candidates. Starts no helper and spends no UU: code only. Never changes or deletes code, a rule or a
    guard with its own hands. Says plainly what it did not reach."""
    root = Path(root)
    today = today or _today()
    started = clock()
    budget = Budget(deadline_s, max_files, clock)
    keep = kept_keys(root)
    state = load_state(root)
    generated = _generated_paths(root)

    def live(finding: dict) -> bool:
        if finding["key"] in keep:
            return False
        if finding.get("file") and (finding["file"] in generated or _skip_rel(finding["file"])):
            return False
        return True

    findings: list = []
    if budget.take_phase("inefficient code"):  # first: it reads only the code folders, so the file cap cannot starve it
        findings += [f for f in find_inefficient(root, budget) if live(f)]
    if budget.take_phase("unused modules"):
        mods, _refs = find_unused_modules(root, budget)
        findings += [f for f in mods if live(f)]
    if budget.take_phase("unused definitions"):
        findings += [f for f in find_unused_defs(root, budget) if live(f)]
    if budget.take_phase("deprecated words"):
        findings += [f for f in find_deprecated(root, budget, today) if live(f)]
    if budget.take_phase("unset switches"):
        findings += [f for f in find_unset_switches(root, budget) if live(f)]
    if budget.take_phase("unsharded tests"):
        findings += [f for f in find_unsharded_tests(root, budget) if live(f)]
    if budget.take_phase("uncalled functions"):
        findings += [f for f in find_uncalled(root, budget, today, out) if live(f)]
    harm_findings: list = []
    evidence: dict = {}
    step1 = True
    if budget.take_phase("harm counts"):
        harm_findings, evidence, step1 = find_harm(root, budget, today)
        findings += [f for f in harm_findings if live(f)]
    findings = sorted(findings, key=_harm_order)

    records = _task_records(root)
    events = _task_events(root, budget)
    state, closed = close_loop(root, state, findings, today, records, events, out)

    sid = _next_id(root)
    fixes = scan_fixes_on(root)
    queueable = [f for f in findings
                 if f["kind"] not in ("rule-harm", "guard-harm")
                 and f["key"] not in state.get("rows", {}) and f["key"] not in state.get("no_third", [])]
    would_queue = [f["key"] for f in queueable[:SCAN_ROWS_MAX]]
    would_propose = sorted({f["key"] for f in harm_findings
                            if f["kind"] in ("rule-harm", "guard-harm") and f["key"] not in keep
                            and _open_proposal_for(root, "rule" if f["kind"] == "rule-harm" else "guard",
                                                   f["name"]) is None})
    rows_added: list = []
    if fixes and budget.take_phase("queue rows"):
        made = 0
        for f in findings:
            if made >= SCAN_ROWS_MAX:
                break
            if f["kind"] in ("rule-harm", "guard-harm"):
                continue  # a rule or guard harm becomes an amendment proposal instead, never a queue row
            if f["key"] in state.get("rows", {}) or f["key"] in state.get("no_third", []):
                continue
            try:
                row, added = taskqueue.add_once(root, "task", _row_title(f), _row_recommendation(sid, f), today)
            except (UmwayiError, Exception):  # noqa: BLE001  a row that cannot be written waits for the next scan
                continue
            if added:
                made += 1
                rows_added.append(row.id)
            state.setdefault("rows", {})[f["key"]] = row.id

    amendments: list = []
    if fixes and step1 and budget.take_phase("amendment proposals"):
        for f in harm_findings:
            if f["kind"] not in ("rule-harm", "guard-harm") or f["key"] in keep:
                continue
            aid = propose_harm_amendment(root, sid, f, today, out)
            if aid is not None:
                state.setdefault("amendments", {})[f["name"]] = aid
                amendments.append(aid)

    for f in findings:
        if f["kind"] in ("rule-harm", "guard-harm") and f["name"] in state.get("amendments", {}):
            f["amendment"] = state["amendments"][f["name"]]
    if fixes:
        shadow_line = "Scan fixes are on (autonomy.yaml holds scan_fixes: true)."
    else:
        shadow_line = ("The scan only reports until the owner turns scan_fixes on "
                       "(autonomy.yaml holds no scan_fixes: true): it queued and filed nothing.")
    report = {"id": sid, "at": today, "days": SCAN_DAYS, "step1": step1, "fixes": fixes,
              "counts": {k: sum(1 for f in findings if f["kind"] == k) for k in sorted({f["kind"] for f in findings})},
              "findings": findings,
              "harm_evidence": {k: v for k, v in sorted(evidence.items()) if v.get("harms")},
              "rows_added": rows_added, "amendments": amendments,
              "would_queue": would_queue, "would_propose": would_propose,
              "closed": closed, "said": list(state.get("said", [])), "no_third": list(state.get("no_third", [])),
              "kept_skipped": sorted({f["key"] for f in harm_findings + findings if f["key"] in keep} | {
                  k for k in keep if k not in {f["key"] for f in findings}}),
              "limits": [GUESS_NOTE, INEFF_NOTE, shadow_line,
                         f"Time limit {SCAN_S} seconds, file cap {MAX_SCAN_FILES}; "
                         f"this scan read {budget.files_read} files."],
              "missed": list(budget.missed),
              "seconds": round(clock() - started, 2)}
    _dir(root).mkdir(parents=True, exist_ok=True)
    atomic_write(_report_path(root, sid), (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    _save_state(root, state)
    try:
        logbook.append(root, logbook.Entry(
            date=today, source=SOURCE,
            added=(f"Scan {sid} found {len(findings)} findings and queued {len(rows_added)} rows."
                   if fixes else
                   f"Scan {sid} found {len(findings)} findings; it only reports, so it queued nothing "
                   f"(it would queue {len(would_queue)} rows and file {len(would_propose)} proposals)."),
            checked="; ".join([f"{k}: {v}" for k, v in sorted(report["counts"].items())] + [
                f"amendments: {len(amendments)}", f"step 1 in tree: {step1}",
                f"scan_fixes: {'on' if fixes else 'off'}"] + (
                [f"did not reach: {', '.join(budget.missed)}"] if budget.missed else ["reached everything"])),
            not_done="The scan changed or deleted nothing with its own hands."))
    except Exception as e:  # noqa: BLE001  the report stands without the logbook line, and says so
        report["logbook_missed"] = f"{type(e).__name__}"
        atomic_write(_report_path(root, sid), (json.dumps(report, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    return report


# --------------------------------------------------------------------------------------------- show and keep


def latest_id(root) -> str | None:
    """The newest scan id on file, or None."""
    d = _dir(root)
    top = 0
    if d.is_dir():
        for p in d.glob("S-*.json"):
            m = re.fullmatch(r"S-([0-9]{4})\.json", p.name)
            if m:
                top = max(top, int(m.group(1)))
    return f"S-{top:04d}" if top else None


def load_report(root, sid: str) -> dict:
    """The named report. Raises ScanError when it is missing or unreadable."""
    if not ID_RX.fullmatch(sid or ""):
        raise ScanError(f"refused: {sid} is not a scan id (S-NNNN). Nothing was changed.")
    try:
        data = json.loads(_report_path(root, sid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ScanError(f"refused: scan {sid} is not on file. Nothing was changed.") from None
    if not isinstance(data, dict) or data.get("id") != sid:
        raise ScanError(f"refused: scan {sid} is not readable. Nothing was changed.") from None
    return data


def show_lines(root, sid: str | None = None) -> list:
    """The newest or the named report in plain sentences for a reader who is not an engineer."""
    root = Path(root)
    sid = sid or latest_id(root)
    if sid is None:
        return ["No scan has run yet. Run umwayi scan run first."]
    report = load_report(root, sid)
    if report.get("fixes"):
        first = (f"Scan {sid} of {report.get('at')}: {len(report.get('findings', []))} findings, "
                 f"{len(report.get('rows_added', []))} new queue rows.")
    else:
        first = (f"Scan {sid} of {report.get('at')}: {len(report.get('findings', []))} findings. "
                 "It only reports, so it queued and filed nothing.")
    lines = [first]
    for kind in sorted(report.get("counts", {})):
        lines.append(f"{kind}: {report['counts'][kind]}.")
    others = [f for f in report.get("findings", []) if f.get("kind") != "inefficient"]
    for f in others[:10]:
        lines.append(f"Finding {f['key']}: {f['detail']}")
    if len(others) > 10:
        lines.append(f"{len(others) - 10} more findings are in the report file.")
    ineff = [f for f in report.get("findings", []) if f.get("kind") == "inefficient"]
    if ineff:
        per = ", ".join(f"{r} {sum(1 for f in ineff if f.get('rule') == r)}" for r in INEFF_RULES)
        lines.append(f"Inefficient code: {len(ineff)} candidates ({per}). {INEFF_NOTE}")
        for f in ineff[:10]:
            lines.append(f"Inefficient {f.get('rule')} {f['file']}:{f.get('line', 0)}: {f['detail']}")
        if len(ineff) > 10:
            lines.append(f"{len(ineff) - 10} more inefficient candidates are in the report file.")
    for qid in report.get("rows_added", []):
        lines.append(f"Queue row {qid} waits to be planned like any other row.")
    for aid in report.get("amendments", []):
        lines.append(f"Amendment {aid} was proposed for a harmful rule or guard; it waits for a vote and the owner.")
    for key in report.get("would_queue", []):
        lines.append(f"It would queue a row for {key} once the owner turns scan_fixes on.")
    for key in report.get("would_propose", []):
        lines.append(f"It would propose an amendment for {key} once the owner turns scan_fixes on.")
    for key in report.get("closed", []):
        lines.append(f"{key} is gone, so its row was closed.")
    for key in report.get("no_third", []):
        lines.append(f"{key} is left for the owner: its goal failed twice and it gets no third goal by itself.")
    for key in report.get("kept_skipped", []):
        lines.append(f"{key} is kept on purpose and is never reported or queued again.")
    for line in report.get("limits", []):
        lines.append(f"Limit: {line}")
    for miss in report.get("missed", []):
        lines.append(f"The scan did not reach {miss}; the next scan tries again.")
    if not report.get("step1", True):
        lines.append("Step 1 is not in this tree, so guard harm was not counted; rule harm still was, from the "
                     "typed records.")
    return lines


def keep(root, key: str, why: str, by: str, today: str | None = None) -> dict:
    """The owner marks a key as kept: it is never reported or queued again, and shows in `scan show`.
    The owner's terminal only (the caller checks)."""
    root = Path(root)
    today = today or _today()
    if not isinstance(key, str) or not KEY_RX.fullmatch(key):
        raise ScanError("refused: the key is not well formed. Nothing was changed.")
    why = why.strip() if isinstance(why, str) else ""
    if not why or len(why) > 200 or not why.isprintable() or "|" in why:
        raise ScanError("refused: --why is one plain line up to 200 characters. Nothing was changed.")
    if not isinstance(by, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,39}|owner", by):
        raise ScanError("refused: the keeper is an agent name or owner. Nothing was changed.")
    _dir(root).mkdir(parents=True, exist_ok=True)
    data = kept_keys(root)
    data[key] = {"why": why, "by": by, "at": today}
    atomic_write(_keep_path(root), (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8"))
    try:
        logbook.append(root, logbook.Entry(date=today, source=SOURCE,
                                            added=f"Scan keeps {key} on purpose ({by}): {why}.",
                                            checked="the key is in keep.json; no finding or row follows",
                                            not_done="Nothing else was changed."))
    except Exception as e:  # noqa: BLE001
        raise ScanError("refused: the logbook could not be written. Nothing was changed.") from e
    return data[key]


# --------------------------------------------------------------------------------------------- the schedule


def idle_now(root, read_state=None) -> bool | None:
    """True in an idle pass (no task running, no pull request waiting on it), False otherwise, None when the
    state cannot be read (then the scan waits for a later pass). Read only.

    `read_state()` is a zero-argument callable returning the project state (tasks and pulls, as
    `deploy.rootstate.read` gives): the driver passes it in, since the core never reaches deploy/."""
    try:
        state = read_state() if read_state is not None else None
    except Exception:  # noqa: BLE001
        return None
    if state is None or getattr(state, "tasks", None) is None:
        return None
    if any(s == "running" for s in state.tasks.values()):
        return False
    if state.pulls:
        return False
    return True


def ineff_line(report: dict) -> str:
    """The one driver line for the inefficiency sweep: the proof line of a live run. Counts only."""
    ineff = [f for f in report.get("findings", []) if f.get("kind") == "inefficient"]
    per = ", ".join(f"{r} {sum(1 for f in ineff if f.get('rule') == r)}" for r in INEFF_RULES)
    return f"Project scan {report.get('id')} inefficient code: {len(ineff)} candidates ({per}); report only, a candidate is not a verdict."


def maybe_scan(root, home, today: str, out=print, is_idle=None) -> bool:
    """Run one scan at most once per day and project, in an idle pass. Returns True when a scan ran. Never
    raises: a scan that cannot run waits for a later pass and never stops the slice.

    `is_idle(root)` decides the idle pass (the driver passes the reading of its own state); None means the
    state cannot be read from here, so the scan waits for a later pass."""
    try:
        home = Path(home)
        stamp = home / "scan-day.json"
        try:
            stamped = json.loads(stamp.read_text(encoding="utf-8"))
            if isinstance(stamped, dict) and stamped.get("day") == today:
                return False
        except (OSError, ValueError):
            pass
        idle = is_idle(root) if is_idle is not None else idle_now(root)
        if idle is not True:
            return False
        try:  # G-0706d (NEW-C-08, e2e37 11:22): while the gap table is full the scan makes no new rows, 15 failed goals waited for a slot and 5 scan rows took the next ones
            from umwayi import gapfeed
            if gapfeed.is_full(root):
                if gapfeed.said_change(root, "scan_held", today):
                    out("Project scan held: the gap table is full, so the scan runs again in a pass after a gap row is free.")
                return False
        except Exception:  # noqa: BLE001  a table that cannot be read does not hold the scan
            pass
        report = run(root, today=today, out=out)
        try:
            home.mkdir(parents=True, exist_ok=True)
            atomic_write(stamp, json.dumps({"day": today, "scan": report["id"]}).encode("utf-8"))
        except OSError:
            pass
        found, added = len(report.get("findings", [])), len(report.get("rows_added", []))
        rest = (f" The other {found - added} have no new row: a row exists already, the finding is not a queue row, or "
                f"at most {SCAN_ROWS_MAX} rows are made a scan.") if found > added else ""  # G-0655: say why most findings have no row
        out(f"Project scan {report['id']}: {found} findings, {added} new rows.{rest}")
        out(ineff_line(report))
        return True
    except Exception as e:  # noqa: BLE001  a failed scan never stops the slice
        try:
            out(f"Project scan did not run ({type(e).__name__}).")
        except Exception:  # noqa: BLE001
            pass
        return False




