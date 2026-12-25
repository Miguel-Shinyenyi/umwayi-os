"""G-0672q (Q-1317, Q-1331): take an existing project in, with one command.

    python3 -m deploy.absorb ROOT [--guide NAME --panel A,B,C]

The owner's flow (2026-12-25): an existing project is absorbed through the same chat as a new one, but it starts with a bigger
context and a code map to sieve through, and it is refactored where that is needed. This command does the three parts that
code can do, in order, and then hands over to the one chat:

1. It builds the code map of the tracked files and writes `.umwayi/code-map.json` (the same record as `umwayi map build`).
2. It writes `.umwayi/absorbed.json`. From then on `umwayi/orient.py` gives every helper the bigger context (more of CLAUDE.md,
   README.md and docs/, a bigger total) next to the code map.
3. It writes the draft of the main goal (`maingoal.DRAFT_FILE`) with a `Refactor` module first and as the current module. The
   module lists what the map shows: the biggest files and the code files that no test was found for. Nothing is written when a
   `main-goal.md` or a draft is there already.

With `--guide` and `--panel` it then runs the stand-in talk of `deploy/maingoal.py` (the panel researches, votes and writes
`main-goal.md` through the talk's one writer). The refactor module is then the first module the grow pass turns into goals.
The pull requests of a refactor go through the same gates as any other task.

G-0677s: `due` and `absorb_if_due` also take in a project that has code but no README (the file tree and the code map are the
context) and say why in one line.

Standard library only. It starts no helper without `--guide` and `--panel`.
"""
from __future__ import annotations

import datetime
import json
import re
import sys
from pathlib import Path

TOP = 8  # candidates of each kind in the refactor module
BIG_LINES = 400  # a code file of at least this many lines is a candidate for a split
CODE_LANGS = ("py", "js", "ts", "tsx", "jsx", "go", "rs", "java", "rb", "sh")


PIN_MAX = 5  # G-0684d (F-6): at most this many characterisation tasks come first in the Refactor module
PIN_TASK = "Pin the current behaviour of %s with tests before any change"  # a refactor of a file with no test starts with a test that pins what it does now


def _num(v):
    return v if isinstance(v, int) and not isinstance(v, bool) else 0


def candidates(record) -> tuple:
    """(big, untested): the biggest code files at BIG_LINES or more, and the biggest code files with no test found, from a code
    map record. Each is a list of (path, lines), at most TOP long. Pure."""
    files = []
    for area in record.get("areas", ()) if isinstance(record, dict) else ():
        for f in area.get("files", ()) if isinstance(area, dict) else ():
            if isinstance(f, dict) and isinstance(f.get("path"), str) and f.get("lang") in CODE_LANGS:
                files.append(f)
    big = sorted((f for f in files if _num(f.get("lines")) >= BIG_LINES), key=lambda f: -_num(f.get("lines")))
    bare = sorted((f for f in files if not (_num(f.get("tests_total")) or f.get("tests")) and not _is_test(f["path"])
                   and _num(f.get("lines")) >= 20), key=lambda f: -_num(f.get("lines")))
    return ([(f["path"], _num(f.get("lines"))) for f in big[:TOP]], [(f["path"], _num(f.get("lines"))) for f in bare[:TOP]])


def _is_test(path: str) -> bool:
    parts = path.lower().split("/")
    return any(p in ("tests", "test", "__tests__", "spec") for p in parts[:-1]) or re.search(r"(^test_|_test\.|\.test\.|\.spec\.)", parts[-1]) is not None


SKIP_DIRS = frozenset((".git", ".umwayi", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".tox"))
SCAN_LIMIT = 3000  # entries looked at when a project has no README; a bigger tree is cut here
LINE_WHY = "Absorb: started because %s."
WHY_README = "a README.md exists and no main-goal.md"
WHY_CODE = "code files exist but no README.md, so the file tree and the code map are the context, and there is no main-goal.md"


def has_code(root) -> bool:
    """G-0677s (FLOW 8): whether the folder holds a code file, by a bounded walk that skips build and vendor folders. Reads names only."""
    seen = 0
    stack = [Path(root)]
    while stack:
        try:
            entries = sorted(stack.pop().iterdir())
        except OSError:
            continue
        for e in entries:
            seen += 1
            if seen > SCAN_LIMIT:
                return False
            try:
                if e.is_symlink():
                    continue
                if e.is_dir():
                    if e.name not in SKIP_DIRS:
                        stack.append(e)
                elif e.suffix.lstrip(".").lower() in CODE_LANGS:
                    return True
            except OSError:
                continue
    return False


def due(root) -> tuple:
    """(whether to absorb, the one fixed line that says why). An absorb is due when there is no `main-goal.md` and no draft yet, and the
    folder has a README.md or code files (G-0677s: a project with code and no README is taken in too, from its file tree and code
    map). A `main-goal.md` is never overwritten: with one there, nothing is due. Pure but for reading names."""
    from deploy import maingoal
    base = Path(root)
    if (base / maingoal.FILE).exists() or (base / maingoal.DRAFT_FILE).exists():
        return False, ""
    if (base / "README.md").is_file():
        return True, LINE_WHY % WHY_README
    if has_code(base):
        return True, LINE_WHY % WHY_CODE
    return False, ""


def absorb_if_due(root, today=None, out=print, **kw) -> dict:
    """Say why, then `absorb`. With nothing due it returns {"ok": False, "draft": False, "files": 0, "line": ""} and says nothing."""
    go, why = due(root)
    if not go:
        return {"ok": False, "draft": False, "files": 0, "line": ""}
    out(why)
    return absorb(root, today=today, out=out, **kw)


def _tree_body(record) -> list:
    """With no README: one line of the areas the code map shows, as the context of the draft."""
    areas = [a for a in record.get("areas", ()) if isinstance(a, dict)] if isinstance(record, dict) else []
    named = [f"{a.get('area') or 'area'} ({len(a.get('files', ()))} files)" for a in areas[:8]]
    return ["No README.md was found. The code map shows these areas: " + ", ".join(named) + "."] if named else []


def _readme(root) -> tuple:
    """(title, first lines) of README.md: the first heading and up to 12 more lines that say something."""
    try:
        text = (Path(root) / "README.md").read_text(encoding="utf-8")[:16000]
    except (OSError, UnicodeDecodeError):
        return "", []
    lines = [x.rstrip() for x in text.splitlines()]
    title = next((re.sub(r"^#+\s*", "", x).strip() for x in lines if x.startswith("#")), "")
    body = [x for x in lines if x.strip() and not x.startswith("#")][:12]
    return title[:80], [x[:200] for x in body]


def draft_text(root, record, today: str) -> str:
    """The draft of the main goal of an existing project: what it is, where the refactor ends, the Refactor module first and
    current, and the context of what the code map shows. Pure but for reading README.md."""
    title, body = _readme(root)
    readme = bool(body)
    body = body or _tree_body(record)  # G-0677s: no README, so the file tree and the code map say what the project is
    big, bare = candidates(record)
    files = sum(len(a.get("files", ())) for a in record.get("areas", ()) if isinstance(a, dict))
    lines = ["# Main goal", "",
             f"Bring the existing project {title or 'in this folder'} under umwayi: read it, refactor where the code map shows it is "
             "needed, then grow it toward what " + ("its README says. " if readme else "the code map shows. ") + " ".join(body)[:600], "",
             "## Where this ends", "",
             "- Every code file named under Refactor is split or covered by a test, and its tests pass.",
             "- No change to what the project does for its users comes with the refactor.",
             "- The panel agreed the modules that come after it, and each is built from the core upwards.", "",
             "## Refactor", "",
             "Before any new work, the panel sieves the code map and refactors where needed: split what is too big, give code that has "
             "no test a test first, and change no behaviour. Candidates from the code map:"]
    pins = [p for p, _n in big if p in {b for b, _m in bare}][:PIN_MAX]  # G-0684d (F-6): characterise first, the biggest file with no test first
    lines += [f"- task: {PIN_TASK % p}" for p in pins]
    lines += [f"- big: {p} ({n} lines)" for p, n in big] or ["- big: none at %d lines or more" % BIG_LINES]
    lines += [f"- no test found: {p} ({n} lines)" for p, n in bare] or ["- no test found: none"]
    lines += ["", "## Current module", "", "Refactor", "",
              "## Context", "", f"Taken in on {today}: {files} tracked files. The code map and a bigger context are given to every helper."]
    return "\n".join(lines) + "\n"


def absorb(root, today=None, out=print, build=None) -> dict:
    """Do the three parts. Returns {"ok": bool, "draft": whether a draft was written, "files": number, "line": one line}.
    `build` is the code map builder (a seam for a test; default `umwayi.codemap.build`). A project that is not a git work
    tree is refused with one line and nothing is written."""
    from deploy import maingoal
    from umwayi import codemap, fsutil
    base = Path(root)
    today = today or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")

    def done(ok, line, draft=False, files=0):
        out(line)
        return {"ok": ok, "draft": draft, "files": files, "line": line}

    try:
        record = (build or codemap.build)(base)
    except Exception as e:  # noqa: BLE001  one word of the fault, never its text
        return done(False, f"No: the code map could not be built ({type(e).__name__}). Nothing was written.")
    files = sum(len(a.get("files", ())) for a in record.get("areas", ()) if isinstance(a, dict))
    try:
        path = codemap.record_path(base)
        path.parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(path, (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8"))
        fsutil.atomic_write(base / ".umwayi" / "absorbed.json",
                            (json.dumps({"made": today, "files": files}, sort_keys=True) + "\n").encode("utf-8"))
    except OSError as e:
        return done(False, f"No: the code map could not be written ({type(e).__name__}).", files=files)
    draft = base / maingoal.DRAFT_FILE
    if (base / maingoal.FILE).exists() or draft.exists():
        return done(True, f"Absorbed: code map of {files} files and the bigger context are in place. "
                          f"{maingoal.FILE} or a draft is there already, so no draft was written.", files=files)
    fsutil.atomic_write(draft, draft_text(base, record, today).encode("utf-8"))
    return done(True, f"Absorbed: code map of {files} files and the bigger context are in place; the draft with a Refactor module "
                      f"first is {maingoal.DRAFT_FILE}.", draft=True, files=files)


def main(argv=None, out=print, **kw) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    usage = "usage: python3 -m deploy.absorb ROOT [--guide NAME --panel A,B,C]"
    if len(argv) not in (1, 5) or (len(argv) == 5 and (argv[1] != "--guide" or argv[3] != "--panel")):
        out(usage)
        return 64
    root = Path(argv[0])
    if not root.is_dir():
        out(usage)
        return 64
    result = absorb(root, out=out, **{k: v for k, v in kw.items() if k in ("today", "build")})
    if not result["ok"]:
        return 2
    if len(argv) == 5 and result["draft"]:
        from deploy import maingoal
        today = kw.get("today") or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
        run = kw.get("run")
        ok = maingoal.standin_talk(root, argv[2], argv[4].split(","), today, run=run, out=out)
        return 0 if ok else 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
