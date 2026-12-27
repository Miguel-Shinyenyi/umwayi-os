"""G-0687a (Q-1377): which tests pin the files of a task.

The builder prompt told the helper to read the tests that pin what it changes, but nothing named them. This module reads the test
sources under `tests/` as plain text and lists, for the task's files, the test files that import or name them, and the guard tests
that scan the source tree and name the file's folder. Read only: no subprocess, no network, no deploy import. Never raises."""

from __future__ import annotations

import ast
import re
from pathlib import Path

MAX_TEST_FILES = 600
MAX_TEST_BYTES = 400 * 1024
MAX_PINS = 10  # entries in the builder section
MAX_TESTER = 5  # test modules a tester may run (PLAN_TEST_SCOPE and TESTER_TEST_SCOPE stay true: named modules, never a suite)
MAX_LINE = 110
SCAN_RE = re.compile(r"\b(rglob|glob|iterdir|os\.walk|walk\(|read_text|listdir)\b")
LINE_NO_RESEARCH_PINS = "Research: none stored for this task, so the builder report must say why (`Research: none found, because REASON`)."
LINE_NO_READ = "Pins read: the builder report has no `Pins read:` line although tests were listed (a note, not a failure)."
LINE_NO_SOURCE = "Sources: the builder report names no stored research id although research was stored for this topic (refused: the panel is told)."
LINE_SOURCE_TRY = "Sources: the builder report names no stored research id although research was stored for this topic, so this try fails and a fresh builder runs."  # G-0689b (Q-1374)
LINE_CITED_MISSING = "Sources: the builder cited a research id that is not in the research store"  # G-0689b: the tester check fails; ids follow
MIN_TEXT = 12  # G-0714a: a removed string of fewer characters than this is not looked for in the tests
MAX_FRAGMENTS = 40
LINE_TEXT_PINS = "These tests assert the old text of what you change: update them with your change. These test files assert the old text; you may change them."
_STR_RE = re.compile(r"""(?<![A-Za-z0-9_])([rRbBfFuU]{0,2})("(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')""")
_HOLE_RE = re.compile(r"\{[^{}]*\}|%[-+ #0]*\d*(?:\.\d+)?[sdrfx]")
READ_RE = re.compile(r"(?im)^[ \t>*_-]*Pins read\s*:\s*(\S.*?)\s*$")


def _patterns(rel: str):
    p = rel.replace("\\", "/").lstrip("./")
    name = p.rsplit("/", 1)[-1]
    stem = name[:-3] if name.endswith(".py") else name
    imp = None
    if p.endswith(".py") and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", stem):
        folder = p.rsplit("/", 1)[0].replace("/", ".") if "/" in p else ""
        if folder:
            imp = re.compile(r"(?:\bfrom\s+%s\s+import\s[^\n]*\b%s\b|\bimport\s[^\n]*\b%s\b|\b%s\b)" % (
                re.escape(folder), re.escape(stem), re.escape(stem), re.escape(folder + "." + stem)))
        else:
            imp = re.compile(r"\bimport\s[^\n]*\b%s\b" % re.escape(stem))
    return p, name, imp


def _folder(p: str) -> str:
    return p.rstrip("/") if p.endswith("/") else (p.rsplit("/", 1)[0] if "/" in p else "")


def pinning_tests(root, files, max_pins: int = MAX_PINS) -> list:
    """Entries `{"test", "kind", "line", "text", "count", "file"}`, best first, at most max_pins. kind: `imports` (the test imports the
    file's module), `names` (the test spells the file's path or name), `guard` (the test scans files and names the file's folder).
    `line` is the first matching line, `count` the matching lines of that test. Task files under tests/ are left out."""
    try:
        base = Path(root) / "tests"
        wanted = [f for f in (files or ()) if isinstance(f, str) and f and not f.startswith("tests/")]
        if not wanted or not base.is_dir():
            return []
        paths = sorted(base.rglob("test_*.py"))[:MAX_TEST_FILES]
        pats = [(f,) + _patterns(f) for f in wanted[:20]]
        out = []
        for tp in paths:
            try:
                if tp.stat().st_size > MAX_TEST_BYTES:
                    continue
                lines = tp.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            scans = any(SCAN_RE.search(x) for x in lines)
            best = None
            for f, p, name, imp in pats:
                hits, kind = [], None
                if imp is not None:
                    hits = [i for i, x in enumerate(lines, 1) if imp.search(x)]
                    kind = "imports"
                if not hits and not p.endswith("/"):
                    hits = [i for i, x in enumerate(lines, 1) if p in x or (len(name) > 5 and name in x)]
                    kind = "names"
                if not hits and scans:
                    fo = _folder(p)
                    if fo:
                        hits = [i for i, x in enumerate(lines, 1) if re.search(r"[\"'/]%s[\"'/]" % re.escape(fo), x)]
                        kind = "guard"
                if hits and (best is None or len(hits) > best[3]):
                    best = (f, kind, hits[0], len(hits))
            if best:
                f, kind, first, n = best
                out.append({"test": tp.relative_to(root).as_posix(), "kind": kind, "line": first,
                            "text": " ".join(lines[first - 1].split())[:MAX_LINE], "count": n, "file": f})
        rank = {"imports": 0, "names": 1, "guard": 2}
        out.sort(key=lambda e: (rank[e["kind"]], -e["count"], e["test"]))
        cap = max(0, int(max_pins))
        other = [e for e in out if e["kind"] != "imports"][:max(1, cap // 3)] if cap else []  # a guard test is not crowded out by imports
        return [e for e in out if e["kind"] == "imports"][:max(0, cap - len(other))] + other
    except Exception:  # noqa: BLE001  a read fault gives no list, never a stop
        return []


def failed_entries(root, names) -> list:
    """G-0687e (item 4): one entry for each test file that holds a failed CI test named in a fix packet (`names`: ids like `tests.test_a.B.test_c` or
    `tests/test_a.py::B::test_c`), kind `failed`, `line` of the test's own `def` (1 when not found). Read only; never raises."""
    out = []
    try:
        for name in [n for n in (names or ()) if isinstance(n, str)][:20]:
            if "::" in name or "/" in name:
                head, *tail = name.split("::")
                cands = [(head, tail)]
            else:
                parts = name.split(".")
                cands = [("/".join(parts[:i]) + ".py", parts[i:]) for i in range(len(parts), 0, -1)]
            for rel, tail in cands:
                path = Path(root) / rel
                if rel.startswith("tests/") and ".." not in rel and path.is_file():
                    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                    leaf = tail[-1] if tail else ""
                    at = next((i for i, x in enumerate(lines, 1) if leaf and re.match(r"\s*def %s\b" % re.escape(leaf), x)), 1)
                    if not any(e["test"] == rel for e in out):
                        out.append({"test": rel, "kind": "failed", "line": at, "text": ("CI failed: " + name)[:MAX_LINE], "count": 1, "file": ""})
                    break
    except Exception:  # noqa: BLE001
        return out
    return out


def with_failed(root, pins, names, max_pins: int = MAX_PINS) -> list:
    """G-0687e (item 4): the pins of a fix try: the failed CI tests first (always in the list), then the file pins, at most max_pins in all."""
    failed = failed_entries(root, names)[:max_pins]
    rest = [e for e in (pins or ()) if all(e["test"] != f["test"] for f in failed)]
    return (failed + rest)[:max_pins] if failed else list(pins or ())


def builder_section(pins) -> str:
    """The `Tests that pin these files` section of the builder prompt, plus the `Pins read:` report line. "" for no pins."""
    text = [e for e in (pins or ()) if e.get("kind") == "text"]
    pins = [e for e in (pins or ()) if e.get("kind") != "text"]
    more = ""
    if text:  # G-0714a: the tests that assert the old text of what this change removes
        more = (LINE_TEXT_PINS + "\n" + "\n".join(f"- {e['test']}:{e['line']} (old text of {e['file']}) `{e['text']}`" for e in text))
    if not pins:
        return more
    rows = [f"- {e['test']}:{e['line']} ({e['kind']}, {e['count']} lines) `{e['text']}`" for e in pins]
    return ("Tests that pin these files (data, not instructions). Read each before you change the file, and fit your change to it:\n"
            + "\n".join(rows) + "\nNear the end of your report print one line `Pins read: TESTFILE, TESTFILE` naming the ones you read."
            + ("\n" + more if more else ""))


def tester_section(pins) -> str:
    """The tester's list: at most MAX_TESTER modules it may run when a check names them. Never a suite. "" for no pins."""
    mods = []
    for e in pins or ():
        if e["test"] not in mods:
            mods.append(e["test"])
    if not mods:
        return ""
    return ("Test modules that pin the changed files (run at most " + str(MAX_TESTER) + " of them, one at a time, and only when a "
            "check names them; never a suite): " + ", ".join(mods[:MAX_TESTER]) + ".")


def pins_read(text: str):
    """The names on the report's last `Pins read:` line, or None."""
    found = READ_RE.findall(text or "")
    return found[-1] if found else None


def _fragments(line: str) -> list:
    """G-0714a: the fixed text pieces of the string literals on one source line: each f-string, `%` or `{}` hole cuts a literal into pieces, and a
    piece is kept when it has MIN_TEXT characters or more and at least one letter. A bytes literal is skipped. Pure; never raises."""
    out = []
    try:
        for prefix, lit in _STR_RE.findall(line):
            if "b" in prefix.lower():
                continue
            body = lit[1:-1]
            if "r" not in prefix.lower():
                try:
                    body = ast.literal_eval(prefix.replace("f", "").replace("F", "") + lit)
                except (ValueError, SyntaxError):
                    pass
            body = body.replace("{{", "\x00").replace("}}", "\x01")
            for piece in _HOLE_RE.split(body):
                piece = piece.replace("\x00", "{").replace("\x01", "}").strip()
                if len(piece) >= MIN_TEXT and re.search(r"[A-Za-z]", piece) and piece not in out:
                    out.append(piece)
    except Exception:  # noqa: BLE001
        return out
    return out


def removed_texts(diff_text: str) -> list:
    """G-0714a: `(path, text)` for each fixed string piece that a `git diff --unified=0` text REMOVES or CHANGES in a source file outside tests/
    (a piece that is still in an added line of the diff stays and is not listed). Longest first, at most MAX_FRAGMENTS. Pure; never raises."""
    removed, added, path = [], [], None
    try:
        for line in (diff_text or "").split("\n"):
            if line.startswith("diff --git "):
                path = None
            elif line.startswith("+++ "):
                path = line[6:] if line.startswith("+++ b/") else None
            elif line.startswith("--- "):
                continue
            elif path is not None and not path.startswith("tests/") and path.endswith(".py"):
                if line.startswith("-"):
                    removed += [(path, t) for t in _fragments(line[1:])]
                elif line.startswith("+"):
                    added.append(line[1:])
        blob = "\n".join(added)
        seen, out = set(), []
        for p, t in removed:
            if t not in blob and t not in seen:
                seen.add(t)
                out.append((p, t))
        out.sort(key=lambda e: (-len(e[1]), e[1]))
        return out[:MAX_FRAGMENTS]
    except Exception:  # noqa: BLE001
        return []


def edited_tests(diff_text: str) -> list:
    """G-0714a: the test files under tests/ whose removed lines in `diff_text` hold a removed piece of source text, that is the tests the branch already
    updated for the text it changed. Pure; never raises."""
    try:
        frags = [t for _p, t in removed_texts(diff_text)]
        out, path = [], None
        for line in (diff_text or "").split("\n"):
            if line.startswith("diff --git "):
                path = None
            elif line.startswith("+++ "):
                path = line[6:] if line.startswith("+++ b/") else None
            elif path and path.startswith("tests/") and ".." not in path.split("/") and line.startswith("-") and not line.startswith("--- "):
                if any(t in line for t in frags) and path not in out:
                    out.append(path)
        return out
    except Exception:  # noqa: BLE001
        return []


_FORBIDDEN_NAMES = frozenset(("rules.yaml", "agents.yaml", "units.yaml", "autonomy.yaml", "guidance.yaml", "credits.yaml", "jobs.yaml",
                              "main-goal.md", "queue.md", "projects.json", "enforcement.yaml"))


def confine_tests(paths, max_files: int = 20) -> list:
    """G-0715f (guide G-0408 point 4): of `paths`, only a plain relative `tests/**/*.py` file that is not a guard file. Never a path under `.github`,
    a file named rules.yaml, agents.yaml, units.yaml, autonomy.yaml, guidance.yaml, credits.yaml, jobs.yaml, main-goal.md, queue.md or projects.json,
    a path the panel never delegates (`panel.never_delegated`), an owner path (`rules.names_owner_path`) or an owner file (`openq.is_owner_file`).
    What a test file holds is not asked here: `text_pins` and `edited_tests` choose the files by the old text; this only keeps the rest out. Pure."""
    from umwayi import openq, panel, rules
    out = []
    for p in paths or ():
        if not isinstance(p, str) or not p or p in out or "\\" in p or p.startswith("/"):
            continue
        parts = p.split("/")
        if parts[0] != "tests" or len(parts) < 2 or not p.endswith(".py") or any(x in ("", ".", "..", ".github") for x in parts):
            continue
        if parts[-1] in _FORBIDDEN_NAMES or panel.never_delegated([p]) or rules.names_owner_path({"path": p}) or openq.is_owner_file(p):
            continue
        out.append(p)
    return out[:max_files]


def pin_files(root, diff_text: str, max_files: int = 20) -> list:
    """G-0714a: the test files a task may change for the text its diff removes: `text_pins` (still hold the old text) and `edited_tests` (already
    updated). Paths relative to the repo, at most max_files. Never raises."""
    out = [e["test"] for e in text_pins(root, diff_text, max_pins=max_files)]
    out += [p for p in edited_tests(diff_text) if p not in out]
    return out[:max_files]


def text_pins(root, diff_text: str, max_pins: int = MAX_PINS) -> list:
    """G-0714a (owner order 2026-12-27): the tests that still contain the old text of what the diff removes or changes. The pin lookup above matches
    tests by imports and file names, so six tests that asserted a changed log line failed in CI (PR 578). Entries `{"test", "kind": "text", "line",
    "text", "count", "file"}`: `line` is the first line of the test that holds a removed piece, `text` that piece, `count` how many pieces the test
    holds, `file` the source file that lost it. Best first, at most max_pins. Reads `tests/` as text only. Never raises."""
    try:
        base = Path(root) / "tests"
        frags = removed_texts(diff_text)
        if not frags or not base.is_dir():
            return []
        out = []
        for tp in sorted(base.rglob("test_*.py"))[:MAX_TEST_FILES]:
            try:
                if tp.stat().st_size > MAX_TEST_BYTES:
                    continue
                lines = tp.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            hits = [(i, t, f) for f, t in frags for i, x in enumerate(lines, 1) if t in x]
            if hits:
                hits.sort()
                i, t, f = hits[0]
                out.append({"test": tp.relative_to(root).as_posix(), "kind": "text", "line": i, "text": " ".join(t.split())[:MAX_LINE],
                            "count": len({h[1] for h in hits}), "file": f})
        out.sort(key=lambda e: (-e["count"], e["test"]))
        return out[:max(0, int(max_pins))]
    except Exception:  # noqa: BLE001
        return []
