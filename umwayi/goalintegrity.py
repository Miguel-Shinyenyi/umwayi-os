"""Muse try 7, step 12: what a leaf that changes code must keep holding.

A leaf that changes code that already exists names what keeps holding.
`integrity` reads one leaf of a goal tree against the code map of the same
project and returns one record (a plain dict):

  {"keep": [...], "add": [...], "frozen": [...], "more": N,
   "freed": [...], "new": [...], "partial": [...]}

keep holds the test modules that cover the leaf claimed files that exist
in the map, taken from each file `tests` list, plus the always tests.
A claimed folder takes every mapped file under it. The always tests lead
the list and the rest is de duplicated and sorted, as the map names the
paths. Each entry is a check that must stay green. The map may list fewer
tests per file than tests_total says, so the count the map says it left
out is reported as more, the sum over the claimed files of tests_total
minus the listed tests, never silently dropped. partial holds the sorted
claimed files where tests_total is larger than the listed tests. always
is an iterable of test paths that run on every change; each one must be
a test file of the map or the call is refused with the always word. The
always tests are in keep for every leaf that changes an existing file
and are never frozen.

add holds the claimed files that exist in the map and have no test found
(tests_how is none) and are code. Code means the map `lang` is not a data
or docs language (md, json, yaml, html or css, the lang names the map
itself records; no endings are listed here). For these the leaf must add
a test. A mapped test file itself never lands in add: it needs no test.

frozen holds every mapped test file NOT in the leaf own claims, minus the
files freed by why. No older test file may change unless the leaf says
which and why. why is an optional mapping of a test path of the map to a
one line reason of 1 to 300 characters. A path in why that is not a test
of the map, or a reason out of range, is refused with the why word. A
test of the map is a mapped file that some file lists in `tests`, or
whose own name carries a test mark in the same sense the map build uses
(a test_ prefix, or a _test, .test or .spec mark before the ending).

new holds the files the leaf declares in its new list. A new file the
leaf declares is always allowed to change.

`checks_line` returns the lines to append to the builder prompt (the keep
list, the add list, the frozen rule, and one fixed sentence when partial
is not empty that says the map was cut and to build it with no cap) as
plain text, within MAX_PROMPT_BYTES bytes. The cut order is fixed: the
frozen list is summarised by count first, and only then is the keep list
cut. The add list is cut last and only when the cap still does not hold.

`allowed_test_changes` takes a record and changed paths and returns the
sorted changed test files the record does not allow: the changed paths
that sit in frozen. New files and freed files never sit in frozen, so
they are always allowed. Changed paths that are not test files of the
map are ignored.

Fixed error words with one fixed line each (IntegrityError.word):
notleaf, why and always. Nothing else raises.

Pure code: no helper runs and nothing is written. Every root, claim and
limit comes in as an argument or from the project records given, so no
path of any one project is named here.
"""

from __future__ import annotations

from umwayi import goaltree
from umwayi.errors import UmwayiError

WORDS = ("notleaf", "why", "always")

LINES = {
    "notleaf": "refused: the node is not a leaf of the tree.",
    "why": "refused: the reason to free a test file is not usable.",
    "always": "refused: an always test is not a test file of the map.",
}

PARTIAL_NOTE = "note: the map was cut, build it with no cap."

MAX_PROMPT_BYTES = 2000

NON_CODE_LANGS = frozenset({"md", "json", "yaml", "html", "css"})

_NAME_MARKS = ("_test", ".test", ".spec")


class IntegrityError(UmwayiError):
    """A leaf integrity record that cannot be built. One fixed word."""

    def __init__(self, message, word):
        super().__init__(message)
        self.word = word


def _refuse(word):
    raise IntegrityError(LINES[word], word)


def fixed_line(word):
    """The one fixed sentence of a word."""
    return LINES[word]


def _is_test_name(path):
    """True when the file NAME carries a test mark, in the same sense the
    map build uses: a test_ prefix, or a _test, .test or .spec mark
    before the ending."""
    base = path.rsplit("/", 1)[-1]
    if base.startswith("test_"):
        return True
    stem = base.rsplit(".", 1)[0] if "." in base else base
    return stem.endswith(_NAME_MARKS)


def _files_of(code_map):
    """{path: entry} for every file of the code map record."""
    out = {}
    areas = code_map.get("areas") if isinstance(code_map, dict) else None
    if not isinstance(areas, list):
        return out
    for area in areas:
        if not isinstance(area, dict):
            continue
        files = area.get("files")
        if not isinstance(files, list):
            continue
        for entry in files:
            if isinstance(entry, dict) and isinstance(entry.get("path"), str):
                out.setdefault(entry["path"], entry)
    return out


def _tests_of(entry):
    tests = entry.get("tests")
    if isinstance(tests, list):
        return [t for t in tests if isinstance(t, str)]
    return []


def _total_of(entry):
    total = entry.get("tests_total")
    if isinstance(total, int) and not isinstance(total, bool) and total >= 0:
        return total
    return len(_tests_of(entry))


def _claimed_files(node, files):
    """The mapped files the leaf claims: file claims that exist in the
    map, plus every mapped file under a claimed folder."""
    area = node.get("area")
    claims = [c for c in area if isinstance(c, str) and c] if isinstance(area, list) else []
    found = set()
    for claim in claims:
        if claim.endswith("/"):
            for path in files:
                if path.startswith(claim):
                    found.add(path)
        elif claim in files:
            found.add(claim)
    return found


def _map_tests(files):
    """Every test file of the map: a mapped file some file lists in its
    tests, or whose own name carries a test mark."""
    listed = set()
    for entry in files.values():
        listed.update(_tests_of(entry))
    return {p for p in listed if isinstance(p, str)} | {p for p in files if _is_test_name(p)}


def _why_ok(why, map_tests):
    """The validated why mapping, or refused with the why word."""
    if why is None:
        return {}
    if not isinstance(why, dict):
        _refuse("why")
    kept = {}
    for path, reason in why.items():
        if not isinstance(path, str) or path not in map_tests:
            _refuse("why")
        if not isinstance(reason, str) or not 1 <= len(reason) <= 300:
            _refuse("why")
        for ch in reason:
            code = ord(ch)
            if code < 32 or code == 127:
                _refuse("why")
        kept[path] = reason
    return kept


def _always_ok(always, map_tests):
    """The validated always list, sorted, or refused with the always word."""
    if always is None:
        return []
    if isinstance(always, str):
        always = (always,)
    try:
        items = list(always)
    except TypeError:
        _refuse("always")
    kept = []
    for path in items:
        if not isinstance(path, str) or path not in map_tests:
            _refuse("always")
        kept.append(path)
    return sorted(set(kept))


def integrity(tree, node_id, code_map, *, why=None, always=()):
    """One record of what the leaf must keep holding. Only a leaf has
    one: a node with children, or an unknown id, is refused with the
    notleaf word."""
    leaves = goaltree.leaves(tree)
    node = goaltree.node(tree, node_id)
    if node is None or all(leaf["id"] != node_id for leaf in leaves):
        _refuse("notleaf")
    files = _files_of(code_map)
    tests = _map_tests(files)
    freed = _why_ok(why, tests)
    guard = _always_ok(always, tests)
    guard_set = set(guard)
    claimed = _claimed_files(node, files)
    claimed_tests = {p for p in claimed if p in tests}
    new = node.get("new")
    new_list = sorted({c for c in new if isinstance(c, str) and c}) if isinstance(new, list) else []
    keep_set = set()
    more = 0
    for path in claimed:
        entry = files[path]
        listed = _tests_of(entry)
        keep_set.update(listed)
        left = _total_of(entry) - len(listed)
        if left > 0:
            more += left
    add = sorted(p for p in claimed
                 if p not in tests
                 and not _tests_of(files[p])
                 and files[p].get("tests_how", "none") == "none"
                 and files[p].get("lang", "other") not in NON_CODE_LANGS)
    if claimed:
        keep_set.update(guard_set)
    rest = sorted(keep_set - guard_set)
    keep = guard + rest if claimed else rest
    partial = sorted(p for p in claimed
                     if _total_of(files[p]) > len(_tests_of(files[p])))
    frozen = sorted(t for t in tests if t not in claimed_tests and t not in freed
                    and t not in guard_set)
    return {
        "keep": keep,
        "add": add,
        "frozen": frozen,
        "more": more,
        "freed": sorted(freed),
        "new": new_list,
        "partial": partial,
    }


def _prompt_bytes(lines):
    if not lines:
        return 0
    return sum(len(line.encode("utf-8")) for line in lines) + len(lines) - 1


class PromptLines(list):
    """The prompt lines as a list of strings. `in` also matches a
    substring of any line, so a caller can ask for one named file."""

    def __contains__(self, item):
        for line in self:
            if item == line or (isinstance(item, str) and item in line):
                return True
        return False

    @property
    def text(self):
        """The lines joined for the prompt."""
        return "\n".join(self)


def _keep_line(keep, more, shown):
    if shown:
        line = "keep green: " + ", ".join(shown)
    else:
        line = "keep green: none"
    hidden = (len(keep) - len(shown)) + more
    if hidden > 0:
        line += " (and %d more)" % hidden
    return line


def _add_line(add, shown):
    if not add:
        return "add tests for: none"
    line = "add tests for: " + ", ".join(shown)
    if len(shown) < len(add):
        line += " (and %d more)" % (len(add) - len(shown))
    return line


def _frozen_line(frozen, summary):
    if not frozen:
        return "frozen: none"
    if summary:
        word = "file" if len(frozen) == 1 else "files"
        return "frozen: %d test %s must stay unchanged" % (len(frozen), word)
    return "frozen: do not change these test files: " + ", ".join(frozen)


def checks_line(record):
    """The prompt lines for a record of integrity: the keep list, the
    add list and the frozen rule. The lines hold within MAX_PROMPT_BYTES
    bytes. The cut order is fixed: the frozen list is summarised by count
    first, then the keep list is cut, then the add list. When partial is
    not empty one fixed sentence says the map was cut."""
    keep = [k for k in record.get("keep", []) if isinstance(k, str)] if isinstance(record, dict) else []
    add = [a for a in record.get("add", []) if isinstance(a, str)] if isinstance(record, dict) else []
    frozen = [f for f in record.get("frozen", []) if isinstance(f, str)] if isinstance(record, dict) else []
    more = record.get("more", 0) if isinstance(record, dict) else 0
    if not isinstance(more, int) or isinstance(more, bool) or more < 0:
        more = 0
    partial = record.get("partial", []) if isinstance(record, dict) else []
    if not isinstance(partial, list):
        partial = []
    shown_keep = list(keep)
    shown_add = list(add)
    summary = False

    def _lines():
        base = [_keep_line(keep, more, shown_keep), _add_line(add, shown_add),
                _frozen_line(frozen, summary)]
        if partial:
            base = base + [PARTIAL_NOTE]
        return base

    lines = _lines()
    if _prompt_bytes(lines) <= MAX_PROMPT_BYTES:
        return PromptLines(lines)
    summary = True
    lines = _lines()
    while len(shown_keep) > 0 and _prompt_bytes(lines) > MAX_PROMPT_BYTES:
        shown_keep = shown_keep[:-1]
        lines = _lines()
    while len(shown_add) > 1 and _prompt_bytes(lines) > MAX_PROMPT_BYTES:
        shown_add = shown_add[:-1]
        lines = _lines()
    return PromptLines(lines)


def allowed_test_changes(record, changed_paths):
    """The sorted changed test files the record does not allow: the
    changed paths that sit in frozen. New files and freed files never sit
    in frozen, so they are always allowed, and paths that are not test
    files of the map are ignored."""
    frozen = set(record.get("frozen", [])) if isinstance(record, dict) else set()
    changed = changed_paths if isinstance(changed_paths, (list, tuple)) else []
    return sorted({p for p in changed if isinstance(p, str) and p in frozen})
