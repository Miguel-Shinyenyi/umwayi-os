"""G-0722b: code map version 2, what each Python file does and how the files lead into each other.

Fixed code only: `ast` parses each file, nothing runs, no helper, no network, no subprocess. the codemap module calls
`analyze` on the text of each tracked `.py` file it already read, then `link` once over the whole set. A file that does not
parse keeps empty fields and never fails the build.

Fields added to a Python file entry of the map:
  purpose      first sentence of the module docstring (a leading goal tag `G-NNNN[a-z]? (...)` is dropped), at most 160 chars, or null
  defs         [kind, name, lineno, summary] for each top level function (def, async), class, and each method as Class.method;
               at most MAX_NAMES, and defs_total holds the real count
  imports      tracked files this file imports (in repo edges only), sorted
  imported_by  tracked non test files that import this file, sorted
  tested_by    tracked test files that import this file, sorted
  entry        true when the file has an `if __name__ == "__main__"` block or is a `__main__.py`
A def with no docstring gets its name as words, then the first CALL_NAMES names it calls (a weak "calls x" alone is gone).
Parse results also hold `calls` {qualified def: called names}, `where` {qualified def: line} and `data` [[path, mode, def]] for
the string constants that name a .json, .jsonl or .md file (mode w, r, rw or ref); they feed the three top level keys below.
Top level of the record: callgraph (`callgraph`: who calls which def, by name inside the repo, capped), data_files (`data_files`:
the state files the code writes and reads), flow["phases"] (`phases`: the ordered run phases and the def that owns each), log_index [[fixed_prefix, "path:line"], ...] for fixed log lines (see LOG_CALLS and LINE_), and flow
{folder: {"core": [...], "leaf": [...], "leaf_total": n}, "edges": {folder: {other_folder: count}}} for each top level folder that holds non test Python files (the hubs by
imported_by count, and files nothing imports). The project's own files say which folders.
Q-1804, owner order 2026-12-30 (a builder or judge with only the map finds the right file): each non test Python file entry also
holds calls_into {file it imports: [names it calls there]}, called_from {file that imports it: [names that file calls here]} (by name,
one definer among the imported files, `file_calls`) and layer (0 = the core: imports no other file of the project; each layer
above imports only lower ones, `layers`). flow["order"] lists the layers from the core upward and the import cycles. A file the
scan never reads (guard and secret names) keeps purpose null and its importers are found from the paths alone.
"""

from __future__ import annotations

import ast
import hashlib
import re

MAX_NAMES = 800  # defs kept per file, each with its docstring sentence or its name as words and called names
PURPOSE_CAP = 160
SUMMARY_CAP = 120
PREFIX_MIN = 12
PREFIX_CAP = 60
CORE_COUNT = 8
LEAF_CAP = 40
FILE_CALL_FILES = 8  # files kept in calls_into and in called_from of one file
FILE_CALL_NAMES = 5  # names kept per file in those two lists
LAYER_FILES = 40  # files listed per layer of flow["order"] (the real count is in total)
CYCLE_CAP = 20  # import cycles listed
CYCLE_FILES = 12  # files listed per cycle
SHOW_DEFS = 40
LOG_NAMES = ("out", "say")  # a bare call
LOG_CALLS = (("ctx", "say"), ("ctx", "warn"), ("ctx", "note"), ("st", "note"), ("self", "out"))  # object.method calls
LINE_PREFIX = "LINE_"
STATE_DIR = "." + "umwayi"  # the folder of a project's own state files, built from parts so no project path is written here
STATE_PREFIX = STATE_DIR + "/"
CALL_NAMES = 5  # names a def with no docstring says it calls
CALLS_KEPT = 40  # called names kept per def for the call graph
GRAPH_TARGETS = 4000  # defs that keep a callers list, the most called first
GRAPH_CALLERS = 8  # callers kept per def
GRAPH_AMBIGUOUS = 3  # a bare name that more than this many defs share is not followed (get, run, main)
DATA_CAP = 300  # data files kept
DATA_USERS = 6  # users kept per data file and mode
_DATA = re.compile(r"[\w.\-/]{1,80}\.(?:json|jsonl|md)\Z")
_WRITE_WORDS = ("write", "save", "dump", "atomic", "touch", "o_wronly", "o_append", "o_creat")
_READ_WORDS = ("read", "load", "exists", "is_file", "stat", "o_rdonly")

_TAG = re.compile(r"^\s*(?:E2E\s+\d+|[A-Z]{1,3}-?\d+(?:\.\d+)?[a-z]?\d?)(?:\s+step\s+\d+)?(?=[\s:(,.\-]|$)(?:\s*\((?:[^()]|\([^)]*\))*\))?\s*[:,.\-]?\s*")
_MARKS = ("#", "//", "<!--", "/*", "--")
_SENTENCE = re.compile(r"(?<=[.!?])\s")
_CACHE: dict = {}
_CACHE_MAX = 6000


def _sentence(doc, cap) -> str:
    """The first sentence of a docstring after a leading goal tag, on one line, cut at cap."""
    if not isinstance(doc, str):
        return ""
    text = doc.strip()
    for _ in range(2):  # a ticket tag (G-0001, Q-1448, E49, W9.13) is not a summary
        text = _TAG.sub("", text, count=1)
    para = []
    for line in text.splitlines():
        if not line.strip():
            if para:
                break
            continue
        para.append(line.strip())
    flat = " ".join(para)
    flat = _SENTENCE.split(flat, maxsplit=1)[0].strip()
    return _cut(flat, cap)


def _cut(text, cap) -> str:
    """text cut at a word boundary under cap."""
    if len(text) <= cap:
        return text
    head = text[:cap]
    if text[cap] != " " and " " in head:
        head = head.rsplit(" ", 1)[0]
    return head.rstrip(" ,;:-")


def _call_names(node, count=CALLS_KEPT) -> list:
    """The names a def calls, in source order, no repeats, at most count."""
    seen = []
    for sub in sorted((n for n in ast.walk(node) if isinstance(n, ast.Call)), key=lambda n: (n.lineno, n.col_offset)):
        fn = sub.func
        name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else ""
        if name and name not in seen:
            seen.append(name)
        if len(seen) == count:
            break
    return seen


def _called(node, count=CALL_NAMES) -> str:
    """'calls a, b, c, d, e' from the first called names of a def with no docstring, in source order, or ''."""
    seen = _call_names(node, count)
    return "calls " + ", ".join(seen) if seen else ""


def _words(name) -> str:
    """A def name as words: `_wait_for_checks` -> `wait for checks`, `parseHTTPLine` -> `parse HTTP Line`."""
    spaced = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name.rsplit(".", 1)[-1])
    return " ".join(w for w in spaced.replace("__", "_").split("_") if w)


def _summary(node) -> str:
    """The docstring sentence of a def or class, else its name as words and what it calls."""
    said = _sentence(ast.get_docstring(node, clean=True), SUMMARY_CAP)
    if said:
        return said
    words = _words(node.name)
    called = _called(node)
    return _cut((words + ": " + called) if called else words, SUMMARY_CAP)


def text_purpose(text) -> str:
    """The purpose of a file that is not parsed as Python: its first markdown heading, else the first comment line (a shebang
    and an encoding line are skipped), at most PURPOSE_CAP chars, or ''. Reads only the first 60 lines."""
    for line in text.splitlines()[:60]:
        low = line.strip()
        if low.startswith("#!") or (low.startswith("#") and "coding" in low[:20]):
            continue
        mark = next((m for m in _MARKS if low.startswith(m)), None)
        if mark is None:
            continue
        low = _TAG.sub("", low[len(mark):].strip(" #*/-!>"), count=1).strip()
        if low:
            return _cut(low, PURPOSE_CAP)
    return ""


def _prefix(node):
    """The fixed text at the front of a string constant, an f-string, or a `"..." % x` expression, or None."""
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mod):
        node = node.left
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        text = node.value
    elif isinstance(node, ast.JoinedStr):
        text = ""
        for part in node.values:
            if isinstance(part, ast.Constant) and isinstance(part.value, str):
                text += part.value
            else:
                break
    else:
        return None
    for mark in ("{", "%"):
        text = text.split(mark, 1)[0]
    text = " ".join(text.split()) if "\n" in text else text
    return text[:PREFIX_CAP] if len(text) >= PREFIX_MIN else None


def _is_log_call(func) -> bool:
    if isinstance(func, ast.Name):
        return func.id in LOG_NAMES
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        return (func.value.id, func.attr) in LOG_CALLS
    return False


def _is_main_guard(node) -> bool:
    if not isinstance(node, ast.If) or not isinstance(node.test, ast.Compare):
        return False
    names = [node.test.left, *node.test.comparators]
    return any(isinstance(n, ast.Name) and n.id == "__name__" for n in names)


def _defs(tree) -> list:
    out = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            kind = "async" if isinstance(node, ast.AsyncFunctionDef) else "def"
            out.append([kind, node.name, node.lineno, _summary(node)])
        elif isinstance(node, ast.ClassDef):
            out.append(["class", node.name, node.lineno, _summary(node)])
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    kind = "async" if isinstance(sub, ast.AsyncFunctionDef) else "def"
                    out.append([kind, node.name + "." + sub.name, sub.lineno,
                                _summary(sub)])
    return out


def _empty() -> dict:
    return {"purpose": None, "defs": [], "defs_total": 0, "imports_raw": [], "logs": [], "entry": False, "calls": {}, "where": {},
            "data": []}


_IMPORT_LINE = re.compile(r"(?m)^[ \t]*import[ \t]+([\w.]+(?:[ \t]+as[ \t]+\w+)?(?:[ \t]*,[ \t]*[\w.]+(?:[ \t]+as[ \t]+\w+)?)*)")
_FROM_LINE = re.compile(r"(?m)^[ \t]*from[ \t]+(\.*)([\w.]*)[ \t]+import[ \t]+(\([^)]*\)|[^\n#]+)")


def _light(text: str) -> dict:
    """Imports only, by pattern: for a test file, which is read for what it imports and nothing else (no parse, so the
    build stays fast on a repo with thousands of tests)."""
    raw = []
    for match in _IMPORT_LINE.finditer(text):
        for chunk in match.group(1).split(","):
            word = chunk.split()
            if word:
                raw.append((0, word[0], ()))
    for match in _FROM_LINE.finditer(text.replace("\\\n", "")):
        names = tuple(w.split()[0] for w in match.group(3).strip("() \t\n").replace("\n", " ").split(",") if w.split())
        raw.append((len(match.group(1)), match.group(2), names))
    return {"purpose": None, "defs": [], "defs_total": 0, "imports_raw": raw, "logs": [], "entry": False, "calls": {}, "where": {},
            "data": []}


def analyze(rel: str, text: str, light: bool = False) -> dict:
    """One Python file: purpose, defs, raw imports, fixed log lines and the entry flag. A syntax error gives the empty result.
    `light` reads the imports by pattern and nothing else (used for test files)."""
    if light:
        return _light(text)
    key = hashlib.sha1(text.encode("utf-8", "replace")).hexdigest()
    got = _CACHE.get(key)
    if got is None:
        got = _parse(text)
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.clear()
        _CACHE[key] = got
    return {"purpose": got["purpose"], "defs": [list(d) for d in got["defs"]], "defs_total": got["defs_total"],
            "imports_raw": list(got["imports_raw"]),
            "logs": [[p, n] for p, n in got["logs"]], "entry": got["entry"],
            "calls": {k: list(v) for k, v in got["calls"].items()}, "where": dict(got["where"]),
            "data": [list(d) for d in got["data"]]}


def _parse(text: str) -> dict:
    try:
        tree = ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return _empty()
    try:
        purpose = _sentence(ast.get_docstring(tree, clean=True), PURPOSE_CAP) or None
        defs = _defs(tree)
        raw = []
        logs = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                raw.extend((0, a.name, ()) for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                raw.append((node.level or 0, node.module or "", tuple(a.name for a in node.names)))
            elif isinstance(node, ast.Call) and node.args and _is_log_call(node.func):
                said = _prefix(node.args[0])
                if said:
                    logs.append((said, node.lineno))
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1:
                target = node.targets[0]
                if isinstance(target, ast.Name) and target.id.startswith(LINE_PREFIX):
                    said = _prefix(node.value)
                    if said:
                        logs.append((said, node.lineno))
        calls, where, data = _graph_parts(tree)
        return {"purpose": purpose, "calls": calls, "where": where, "data": data, "defs": defs[:MAX_NAMES], "defs_total": len(defs), "imports_raw": raw,
                "logs": logs, "entry": any(_is_main_guard(n) for n in tree.body)}
    except (ValueError, RecursionError, MemoryError):
        return _empty()


def _def_nodes(tree):
    """[(qualified name, node)] for each top level def and each method, the same names `_defs` lists."""
    out = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out.append((node.name, node))
        elif isinstance(node, ast.ClassDef):
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    out.append((node.name + "." + sub.name, sub))
    return out


def _data_path(text) -> bool:
    return isinstance(text, str) and bool(_DATA.match(text)) and " " not in text


def _mode(names) -> str:
    """w, r, rw or ref for the called names of a def that holds a data file name."""
    low = [n.lower() for n in names]
    write = any(w in n for n in low for w in _WRITE_WORDS)
    read = any(w in n for n in low for w in _READ_WORDS)
    return "rw" if write and read else "w" if write else "r" if read else "ref"


def _graph_parts(tree) -> tuple:
    """(calls, where, data) of one parsed file: called names per def, line per def, and [path, mode, def] for each data file
    name a def holds (a string constant ending in .json, .jsonl or .md under .umwayi, or a module level NAME = "x.json")."""
    consts = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if isinstance(node.value, ast.Constant) and _data_path(node.value.value):
                consts[node.targets[0].id] = node.value.value
    calls, where, data, holders = {}, {}, [], {}
    for qual, node in _def_nodes(tree):
        where[qual] = node.lineno
        names = _call_names(node)
        if names:
            calls[qual] = names
        flags = [n.attr if isinstance(n, ast.Attribute) else n.id for n in ast.walk(node)
                 if (isinstance(n, ast.Attribute) and n.attr.startswith("O_")) or (isinstance(n, ast.Name) and n.id.startswith("O_"))]
        names = names + flags  # os.open(path, os.O_APPEND) writes, os.O_RDONLY reads
        held = set()
        under = False
        for sub in ast.walk(node):
            if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                if sub.value.strip("/") == STATE_DIR:
                    under = True
                elif _data_path(sub.value) and (STATE_PREFIX in sub.value or "/" not in sub.value):
                    held.add((sub.value, "inline"))
            elif isinstance(sub, ast.Name) and sub.id in consts:
                held.add((consts[sub.id], "const"))
        mode = _mode(names)
        for path, how in sorted(held):
            if how == "inline" and not (under or path.startswith(STATE_PREFIX)):
                continue
            if how == "inline" and under and "/" not in path:
                path = STATE_PREFIX + path  # root / ".umwayi" / "name.json": the file under the state folder
            data.append([path, mode, qual])
            if mode == "ref":
                holders.setdefault(qual.rsplit(".", 1)[-1], []).append(path)
    for qual, node in _def_nodes(tree):  # one hop: a def of this file that calls a def holding the name inherits its own mode
        for name in calls.get(qual, ()):
            for path in holders.get(name, ()):
                mode = _mode(calls[qual])
                if mode != "ref" and [path, mode, qual] not in data:
                    data.append([path, mode, qual])
    return calls, where, data


def _module_file(dotted: str, py: set):
    """The tracked file of a dotted module path, or None."""
    if not dotted:
        return None
    path = dotted.replace(".", "/")
    for cand in (path + ".py", path + "/__init__.py"):
        if cand in py:
            return cand
    return None


def _resolve(rel: str, raw: tuple, py: set) -> set:
    level, module, names = raw
    out = set()
    if level:
        parts = rel.split("/")[:-1]
        if level - 1 > len(parts):
            return out
        parts = parts[:len(parts) - (level - 1)]
        base = ".".join(parts + ([module] if module else []))
    else:
        base = module
    whole = _module_file(base, py)
    if not names:  # a plain `import a.b.c`
        if whole:
            out.add(whole)
        return out
    plain = False
    for name in names:
        sub = _module_file(base + "." + name if base else name, py)
        if sub:
            out.add(sub)
        else:
            plain = True
    if plain and whole:
        out.add(whole)
    return out


def link(analysed: dict, tests: set, hidden=()) -> dict:
    """{rel: {"imports", "imported_by", "tested_by"}} for the analysed Python files (rel -> analyze result).
    `tests` is the set of test file paths. `hidden` holds Python paths the scan never reads (guard and secret names): they are
    never read here either, but an import of one by an analysed file is an edge, so their imported_by is found from the paths alone
    (their own imports stay empty). Pure: sorted lists, no file read."""
    py = set(analysed) | set(hidden)
    edges = {rel: set() for rel in analysed}
    for rel, res in analysed.items():
        for raw in res["imports_raw"]:
            for target in _resolve(rel, raw, py):
                if target != rel:
                    edges[rel].add(target)
    by = {rel: set() for rel in py}
    tested = {rel: set() for rel in py}
    for rel, targets in edges.items():
        for target in targets:
            (tested if rel in tests else by)[target].add(rel)
    return {rel: {"imports": sorted(edges.get(rel, ())), "imported_by": sorted(by[rel]), "tested_by": sorted(tested[rel])}
            for rel in sorted(py)}


def file_calls(analysed: dict, tests: set, links: dict) -> dict:
    """File level calls, at import level: {rel: {"calls_into": {file: [names]}, "called_from": {file: [names]}}} for the non test
    analysed files. A name a file calls counts for an imported file when that file defines it and no other imported file does
    (and this file does not define it itself); it is found by name, as the call graph does. Each dict keeps FILE_CALL_FILES files
    (the most names first), each with FILE_CALL_NAMES names. One pass over the calls the parse already kept. Pure."""
    defined: dict = {}
    for rel, res in analysed.items():
        if rel in tests:
            continue
        names = set()
        for qual in res.get("where", {}):
            bare = qual.rsplit(".", 1)[-1]
            if not (bare.startswith("__") and bare.endswith("__")):
                names.add(bare)
        defined[rel] = names
    into: dict = {rel: {} for rel in defined}
    came: dict = {rel: {} for rel in defined}
    for rel in sorted(defined):
        mine = [t for t in links.get(rel, {}).get("imports", ()) if t in defined]
        if not mine:
            continue
        seen = []
        for qual, names in sorted(analysed[rel].get("calls", {}).items(), key=lambda kv: analysed[rel]["where"].get(kv[0], 0)):
            for name in names:
                if name not in seen:
                    seen.append(name)
        for name in seen:
            if name in defined[rel]:
                continue
            home = [t for t in mine if name in defined[t]]
            if len(home) == 1:
                into[rel].setdefault(home[0], []).append(name)
                came[home[0]].setdefault(rel, []).append(name)

    def keep(row: dict) -> dict:
        ranked = sorted(row.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:FILE_CALL_FILES]
        return {k: v[:FILE_CALL_NAMES] for k, v in sorted(ranked)}
    return {rel: {"calls_into": keep(into[rel]), "called_from": keep(came[rel])} for rel in sorted(defined)}


def layers(files: dict, tests: set) -> dict:
    """The dependency flow from the core upward. `files` is {rel: entry with "imports" and "imported_by"} of the analysed files; test
    files are left out. Files that import each other in a ring (a cycle) share one layer. Layer 0 is the core: files that import no
    other file of the project. Every file of layer n imports at least one file of layer n-1 and none above. Returns
    {"layer": {rel: n}, "order": [{"layer": n, "total": count, "files": [rel, ...]}], "cycles": [[rel, ...]]}. Each layer lists
    at most LAYER_FILES files, the most imported first. Pure and deterministic: no recursion, sorted ties."""
    nodes = sorted(r for r, e in files.items() if r not in tests and "imports" in e)
    mine = set(nodes)
    deps = {r: sorted(d for d in files[r]["imports"] if d in mine and d != r) for r in nodes}
    index, low, on, stack, comp = {}, {}, set(), [], {}
    groups: list = []
    counter = 0
    for root in nodes:  # Tarjan, with an explicit stack
        if root in index:
            continue
        work = [(root, 0)]
        while work:
            node, i = work.pop()
            if i == 0:
                index[node] = low[node] = counter
                counter += 1
                stack.append(node)
                on.add(node)
            advanced = False
            while i < len(deps[node]):
                nxt = deps[node][i]
                i += 1
                if nxt not in index:
                    work.append((node, i))
                    work.append((nxt, 0))
                    advanced = True
                    break
                if nxt in on:
                    low[node] = min(low[node], index[nxt])
            if advanced:
                continue
            if low[node] == index[node]:
                group = []
                while True:
                    top = stack.pop()
                    on.discard(top)
                    comp[top] = len(groups)
                    group.append(top)
                    if top == node:
                        break
                groups.append(sorted(group))
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
    level: dict = {}
    for gid in range(len(groups)):  # Tarjan emits a group after every group it imports
        lows = [level[comp[d]] for r in groups[gid] for d in deps[r] if comp[d] != gid]
        level[gid] = (max(lows) + 1) if lows else 0
    layer = {r: level[comp[r]] for r in nodes}
    by_layer: dict = {}
    for r in nodes:
        by_layer.setdefault(layer[r], []).append(r)
    order = []
    for n in sorted(by_layer):
        rows = sorted(by_layer[n], key=lambda r: (-len(files[r].get("imported_by") or []), r))
        order.append({"layer": n, "total": len(rows), "files": rows[:LAYER_FILES]})
    cycles = [g[:CYCLE_FILES] for g in sorted(groups, key=lambda g: g[0]) if len(g) > 1][:CYCLE_CAP]
    return {"layer": layer, "order": order, "cycles": cycles}


def log_index(analysed: dict) -> list:
    """The fixed log lines of every analysed file: sorted unique [prefix, "path:line"]."""
    seen = set()
    for rel, res in analysed.items():
        for prefix, line in res["logs"]:
            seen.add((prefix, "%s:%d" % (rel, line)))
    return [list(item) for item in sorted(seen)]


def flow(files: dict, tests: set) -> dict:
    """For each top level folder with non test Python files: the CORE_COUNT files with the most importers (core) and the files that
    nothing imports and that are not entry points (leaf, at most LEAF_CAP, with leaf_total). The key "edges" holds the dependency
    flow between folders: {folder: {other_folder: number of import links}}, non test files, root files left out. `files` is {rel: entry}, `tests`
    the test paths. A file in the root has no folder and is left out."""
    folders: dict = {}
    for rel, entry in files.items():
        if "imported_by" in entry and "/" in rel and rel not in tests:
            folders.setdefault(rel.split("/", 1)[0], []).append(rel)
    out = {}
    for folder, mine in sorted(folders.items()):
        mine.sort()
        ranked = sorted(mine, key=lambda r: (-len(files[r]["imported_by"]), r))
        core = [r for r in ranked if files[r]["imported_by"]][:CORE_COUNT]
        leaf = [r for r in mine if not files[r]["imported_by"] and not files[r].get("entry")]
        out[folder] = {"core": core, "leaf": leaf[:LEAF_CAP], "leaf_total": len(leaf)}
    edges: dict = {}
    for rel in sorted(r for mine in folders.values() for r in mine):
        src = rel.split("/", 1)[0]
        for dep in files[rel].get("imports") or []:
            dst = dep.split("/", 1)[0]
            if "/" in dep and dst != src:
                row = edges.setdefault(src, {})
                row[dst] = row.get(dst, 0) + 1
    out["edges"] = {k: dict(sorted(v.items())) for k, v in sorted(edges.items())}
    return out


def _node_key(rel, qual) -> str:
    return "%s:%s" % (rel, qual)


def callgraph(analysed: dict, tests: set) -> dict:
    """Who calls which def, by bare name, inside the repo (non test files). {"callers": {"file:Def": ["file:Caller", ...]}, "defs": n,
    "edges": n, "capped": bool}. A name that more than GRAPH_AMBIGUOUS defs share, a dunder name and a call to the def's own name
    from itself are left out. Like a repo map that ranks by how often a symbol is referenced, the GRAPH_TARGETS most called defs are
    kept, each with at most GRAPH_CALLERS callers, nearest to the callers in other files first. Pure."""
    sites: dict = {}
    for rel, res in analysed.items():
        if rel in tests:
            continue
        for qual in res.get("where", {}):
            bare = qual.rsplit(".", 1)[-1]
            if not (bare.startswith("__") and bare.endswith("__")):
                sites.setdefault(bare, []).append((rel, qual))
    found: dict = {}
    edges = 0
    for rel in sorted(analysed):
        if rel in tests:
            continue
        for qual, names in sorted(analysed[rel].get("calls", {}).items()):
            me = _node_key(rel, qual)
            for name in names:
                at = sites.get(name)
                if not at or len(at) > GRAPH_AMBIGUOUS:
                    continue
                for trel, tqual in at:
                    key = _node_key(trel, tqual)
                    if key != me:
                        found.setdefault(key, set()).add(me)
                        edges += 1
    ranked = sorted(found, key=lambda k: (-len(found[k]), k))
    out = {}
    for key in sorted(ranked[:GRAPH_TARGETS]):
        home = key.split(":", 1)[0]
        callers = sorted(found[key], key=lambda c: (c.split(":", 1)[0] == home, c))
        out[key] = callers[:GRAPH_CALLERS]
    return {"callers": out, "defs": len(found), "edges": edges, "capped": len(ranked) > GRAPH_TARGETS}


def callees_of(graph: dict, key: str) -> list:
    """The defs that `key` ("file:Def") calls, read back from the callers lists of the call graph. Sorted."""
    callers = graph.get("callers") if isinstance(graph, dict) else None
    if not isinstance(callers, dict):
        return []
    return sorted(t for t, who in callers.items() if isinstance(who, list) and key in who)


def callers_lines(graph: dict, name: str) -> list:
    """Plain lines: for each graph def whose name is `name` (or `file:Def`), its callers and its callees."""
    callers = graph.get("callers") if isinstance(graph, dict) else None
    if not isinstance(callers, dict):
        return []
    out = []
    for key in sorted(callers):
        if name == key or key.rsplit(":", 1)[-1].rsplit(".", 1)[-1] == name:
            out.append("%s called by: %s" % (key, ", ".join(callers[key]) or "none"))
            out.append("%s calls: %s" % (key, ", ".join(callees_of(graph, key)) or "none"))
    return out


def data_files(analysed: dict, tests: set) -> dict:
    """{path: {"written_by": [...], "read_by": [...], "named_by": [...]}} for the data files (.json, .jsonl, .md) the non test code
    names, by `file:Def`. A bare file name joins the state folder path that ends with it. At most DATA_CAP paths, DATA_USERS users each."""
    rows: dict = {}
    for rel in sorted(analysed):
        if rel in tests:
            continue
        for path, mode, qual in analysed[rel].get("data", []):
            row = rows.setdefault(path, {"written_by": set(), "read_by": set(), "named_by": set()})
            who = _node_key(rel, qual)
            if "w" in mode:
                row["written_by"].add(who)
            if mode in ("r", "rw"):
                row["read_by"].add(who)
            if mode == "ref":
                row["named_by"].add(who)
    full = {p for p in rows if p.startswith(STATE_PREFIX)}
    for path in sorted(rows):
        if "/" not in path:
            home = next((f for f in sorted(full) if f.endswith("/" + path)), None)
            if home:
                for key, val in rows.pop(path).items():
                    rows[home][key] |= val
    out = {}
    for path in sorted(rows)[:DATA_CAP]:
        out[path] = {k: sorted(v)[:DATA_USERS] for k, v in rows[path].items()}
    return out


def phases(analysed: dict, table=()) -> list:
    """The rows of `table` ((phase, file, qualified def, what it does), in run order) whose file and def exist in the analysed
    project: [{"n", "phase", "file", "function", "line", "does"}]. The table is data of the project that owns the flow (orient.PHASES)."""
    out = []
    for phase, rel, qual, does in table:
        line = (analysed.get(rel) or {}).get("where", {}).get(qual)
        if line:
            out.append({"n": len(out) + 1, "phase": phase, "file": rel, "function": qual, "line": line, "does": does})
    return out


def phase_lines(rows) -> list:
    """The phases as plain lines `n phase: file Def (line)` for a prompt."""
    return ["%s. %s: %s %s" % (r.get("n"), r.get("phase"), r.get("file"), r.get("function"))
            for r in rows or [] if isinstance(r, dict)]


def _entry_line(e: dict) -> str:
    return "%s %s lines" % (e.get("path"), e.get("lines"))


def file_lines(entry: dict) -> list:
    """Plain lines for one file entry of the map: purpose, defs, imports, imported_by."""
    lines = [_entry_line(entry) + " tests: %s rules: %s" % (", ".join(entry.get("tests", [])) or "none", entry.get("rules"))]
    if "purpose" not in entry:
        lines.append("no code analysis for this file (not Python, or version 1 map)")
        return lines
    lines.append("purpose: %s" % (entry.get("purpose") or "none"))
    if isinstance(entry.get("layer"), int):
        lines.append("layer: %d (0 is the core; a file imports only lower layers)" % entry["layer"])
    for key in ("imports", "imported_by", "tested_by"):
        vals = entry.get(key) or []
        lines.append("%s: %s" % (key, ", ".join(vals) if vals else "none"))
    for key in ("calls_into", "called_from"):
        row = entry.get(key)
        if isinstance(row, dict):
            lines.append("%s: %s" % (key, "; ".join("%s (%s)" % (k, ", ".join(v)) for k, v in sorted(row.items())) or "none"))
    defs = entry.get("defs") or []
    total = entry.get("defs_total", len(defs))
    lines.append("defs: %d" % total)
    for d in defs[:SHOW_DEFS]:
        if isinstance(d, list) and len(d) == 4:
            lines.append("  %s %s line %s%s" % (d[0], d[1], d[2], (": " + d[3]) if d[3] else ""))
    if total > SHOW_DEFS:
        lines.append("  and %d more" % (total - SHOW_DEFS))
    return lines


def deps_lines(files: dict, rel: str, depth: int = 1) -> list:
    """The imports and imported_by of rel, depth levels out (1 to 3), one indented line per file."""
    out = [rel]
    for key in ("imports", "imported_by"):
        out.append("%s:" % key)
        seen = {rel}
        level = [rel]
        for step in range(1, depth + 1):
            nxt = []
            for node in level:
                for dep in (files.get(node) or {}).get(key) or []:
                    if dep not in seen:
                        seen.add(dep)
                        nxt.append(dep)
                        out.append(("  " * step + "%s (from %s)" % (dep, node)) if step > 1 else ("  " + dep))
            level = sorted(nxt)
        if len(out) and out[-1] == key + ":":
            out.append("  none")
    return out


def where_lines(index: list, text: str) -> list:
    """The log_index entries whose prefix holds text (any case), as `path:line prefix`."""
    low = text.lower()
    return ["%s %s" % (where, prefix) for prefix, where in index
            if isinstance(prefix, str) and low in prefix.lower()]
