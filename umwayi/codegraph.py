"""G-0722b: code map version 2, what each Python file does and how the files lead into each other.

Fixed code only: `ast` parses each file, nothing runs, no helper, no network, no subprocess. the codemap module calls
`analyze` on the text of each tracked `.py` file it already read, then `link` once over the whole set. A file that does not
parse keeps empty fields and never fails the build.

Fields added to a Python file entry of the map:
  purpose      first sentence of the module docstring (a leading goal tag `G-NNNN[a-z]? (...)` is dropped), at most 160 chars, or null
  defs         [kind, name, lineno, summary] for each top level function (def, async), class, and each method as Class.method;
               at most MAX_DEFS, and defs_total holds the real count
  imports      tracked files this file imports (in repo edges only), sorted
  imported_by  tracked non test files that import this file, sorted
  tested_by    tracked test files that import this file, sorted
  entry        true when the file has an `if __name__ == "__main__"` block or is a `__main__.py`
Top level of the record: log_index [[fixed_prefix, "path:line"], ...] for fixed log lines (see LOG_CALLS and LINE_), and flow
{folder: {"core": [...], "leaf": [...], "leaf_total": n}, "edges": {folder: {other_folder: count}}} for each top level folder that holds non test Python files (the hubs by
imported_by count, and files nothing imports). The project's own files say which folders.
"""

from __future__ import annotations

import ast
import hashlib
import re

MAX_DEFS = 200  # defs with a summary
MAX_NAMES = 800  # defs kept by name only beyond MAX_DEFS
PURPOSE_CAP = 160
SUMMARY_CAP = 120
PREFIX_MIN = 12
PREFIX_CAP = 60
CORE_COUNT = 8
LEAF_CAP = 40
SHOW_DEFS = 40
LOG_NAMES = ("out", "say")  # a bare call
LOG_CALLS = (("ctx", "say"), ("ctx", "warn"), ("ctx", "note"), ("st", "note"), ("self", "out"))  # object.method calls
LINE_PREFIX = "LINE_"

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


def _called(node, count=3) -> str:
    """'calls a, b, c' from the first called names of a def with no docstring, in source order, or ''."""
    seen = []
    for sub in sorted((n for n in ast.walk(node) if isinstance(n, ast.Call)), key=lambda n: (n.lineno, n.col_offset)):
        fn = sub.func
        name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else ""
        if name and name not in seen:
            seen.append(name)
        if len(seen) == count:
            break
    return "calls " + ", ".join(seen) if seen else ""


def _summary(node) -> str:
    """The docstring sentence of a def or class, else what it calls."""
    return _sentence(ast.get_docstring(node, clean=True), SUMMARY_CAP) or _cut(_called(node), SUMMARY_CAP)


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
    return {"purpose": None, "defs": [], "defs_total": 0, "imports_raw": [], "logs": [], "entry": False}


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
    return {"purpose": None, "defs": [], "defs_total": 0, "imports_raw": raw, "logs": [], "entry": False}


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
            "logs": [[p, n] for p, n in got["logs"]], "entry": got["entry"]}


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
        return {"purpose": purpose, "defs": defs[:MAX_DEFS] + [d[:3] + [""] for d in defs[MAX_DEFS:MAX_NAMES]], "defs_total": len(defs), "imports_raw": raw,
                "logs": logs, "entry": any(_is_main_guard(n) for n in tree.body)}
    except (ValueError, RecursionError, MemoryError):
        return _empty()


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


def link(analysed: dict, tests: set) -> dict:
    """{rel: {"imports", "imported_by", "tested_by"}} for the analysed Python files (rel -> analyze result).
    `tests` is the set of test file paths. Pure: sorted lists, no file read."""
    py = set(analysed)
    edges = {rel: set() for rel in analysed}
    for rel, res in analysed.items():
        for raw in res["imports_raw"]:
            for target in _resolve(rel, raw, py):
                if target != rel:
                    edges[rel].add(target)
    by = {rel: set() for rel in analysed}
    tested = {rel: set() for rel in analysed}
    for rel, targets in edges.items():
        for target in targets:
            (tested if rel in tests else by)[target].add(rel)
    return {rel: {"imports": sorted(edges[rel]), "imported_by": sorted(by[rel]), "tested_by": sorted(tested[rel])}
            for rel in analysed}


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


def _entry_line(e: dict) -> str:
    return "%s %s lines" % (e.get("path"), e.get("lines"))


def file_lines(entry: dict) -> list:
    """Plain lines for one file entry of the map: purpose, defs, imports, imported_by."""
    lines = [_entry_line(entry) + " tests: %s rules: %s" % (", ".join(entry.get("tests", [])) or "none", entry.get("rules"))]
    if "purpose" not in entry:
        lines.append("no code analysis for this file (not Python, or version 1 map)")
        return lines
    lines.append("purpose: %s" % (entry.get("purpose") or "none"))
    for key in ("imports", "imported_by", "tested_by"):
        vals = entry.get(key) or []
        lines.append("%s: %s" % (key, ", ".join(vals) if vals else "none"))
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
