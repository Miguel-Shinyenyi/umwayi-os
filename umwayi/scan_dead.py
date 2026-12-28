"""G-0505 (owner, 2026-12-23): a daily scan for deprecated or dead code that no longer works for the system's main goal.

The owner's order: the liberal system's daily scan checks for deprecated code, passes it to main goal creation, and that loop
continues (goal creation, planning, building, fixing, and the vetted close of the pull request). This module is the read only,
deterministic part. It finds candidates by fixed rules and turns at most 3 a day into queue task rows. It deletes nothing and
never reaches a never-panel path (`umwayi/scan.py` NEVER_FILES and NEVER_DIRS, secrets, generated files).

Rules: (a) a module of umwayi/ or deploy/ that no other file names (no import, no test, no doc, no command; the whole word
search of `umwayi/scan.py`, reused), at most 10 a day; (b) a docs paragraph that names a file of umwayi/, deploy/, tools/ or
tests/ that no longer exists; (c) a goal with no file change for 30 days that no task finished. Queue rows carry no date, so
they are not a rule. The text of main-goal.md is private: it is read only to drop a candidate that the owner's own words name,
and no word of it reaches a row, a line or a file. Titles hold fixed words and paths only.

A row is `Shadow: scan: dead code candidate: KIND PATH (WHY)`, at most 200 characters, no `|`. At most 3 new rows a day and 5
open rows of this kind. A row that is closed is not added again. The queue write is `taskqueue.add_row(... if_not_open=True)`,
the same call `queue add --if-not-open` makes. The day stamp is one small file of the project's home, as `scan.maybe_scan` does
it. Standard library only; no network, no subprocess."""
from __future__ import annotations

import json
import os
import re
import sys
import time
from pathlib import Path

from umwayi import goalpacket, scan, taskqueue
from umwayi.errors import UmwayiError
from umwayi.fsutil import atomic_write

PREFIX = "Shadow: scan:"
FIXED = "dead code candidate"
HEAD = "%s %s:" % (PREFIX, FIXED)
MAX_FOUND_A = 10  # rule (a) findings listed a day
MAX_FOUND = 20  # all findings kept for one scan
MAX_NEW = 3  # new rows a day
MAX_OPEN = 5  # open rows of this kind at once
STALE_DAYS = 30
DIRS_A = ("umwayi", "deploy")
DOC_DIR = "docs"
STAMP = "scan-dead-day.json"
LINE = "Dead code scan: %d candidates, %d rows queued"  # G-0655: named, so it is not read as the project scan of the same pass
LINE_SKIPPED = "Dead code scan: skipped, it already ran today (the project scan is another scan)"
RECOMMENDATION = "Plan this as a task: check the candidate and say whether it is still needed. Answering this queue item starts nothing."
SUFFIX = "; plan whether it is still needed"
# G-0512: the guard files and never-panel paths the scan never names. The list of `goalpacket.PROTECTED` (the goal guard) and
# `scan.NEVER_FILES` and `scan.NEVER_DIRS` are read live, so they cannot drift; these are the guarded panel files on top.
GUARD_FILES = ("rules.yaml", "agents.yaml", "units.yaml", "autonomy.yaml", "guidance.yaml", "credits.yaml", "jobs.yaml",
               "queue.md", "main-goal.md", ".github/", "deploy/panelstep.py", "umwayi/panel.py", "deploy/shadow.py",
               "deploy/judgelog.py", "deploy/driver.py", "deploy/judgeprime.py", "deploy/autocount.py", "umwayi/goalloop.py")
_DOC_PATH = re.compile(r"`((?:umwayi|deploy|tools|tests)/[A-Za-z0-9_./-]+\.(?:py|md|json|yaml))`")
_PLACEHOLDER = re.compile(r"[<>*{}$]|NNNN|NN\b|XXXX|_NNNN")
_GOAL_DIR = ".umwayi/goals"
# a line that says the path is an example, another project's file, the owner's own, not on main yet, dropped or not built is no dead reference
_SAYS_NOT_OURS = re.compile(r"\bexample\b|e\.g\.|for instance|owner's|not on `main`|\bon `main`|another repo|other project|\bwould\b|\bplanned\b|\bdropped\b|\bnot built\b", re.I)


def say(line) -> None:
    sys.stdout.write(line + "\n")
    sys.stdout.flush()


def _never(rel: str) -> bool:
    """True for a path no row may name: the scan's never list, the goal guard list, or a guarded panel file."""
    if scan._skip_rel(rel) or goalpacket.is_protected(rel):
        return True
    for g in GUARD_FILES:
        if rel == g or (g.endswith("/") and rel.startswith(g)) or ("/" not in g and rel.rsplit("/", 1)[-1] == g):
            return True
    return False


def guarded(finding) -> bool:
    """True when the finding's file or any path in its reason is a never path."""
    words = re.findall(r"[A-Za-z0-9_.][A-Za-z0-9_./-]*", "%s %s" % (finding.get("file", ""), finding.get("why", "")))
    return any(_never(w) for w in words)


def find_modules(root, budget=None) -> list:
    """Rule (a). Findings are `{"key", "kind": "module", "file", "why"}`, sorted, at most MAX_FOUND_A."""
    root = Path(root)
    budget = budget or scan.Budget()
    found, _refs = scan.find_unused_modules(root, budget)
    out = []
    generated = scan._generated_paths(root)
    for f in found:
        rel = f["file"]
        if rel.split("/", 1)[0] not in DIRS_A or Path(rel).name == "__main__.py" or rel in generated or _never(rel):
            continue
        out.append({"key": "module:" + rel, "kind": "module", "file": rel, "why": "no import, test, doc or command names it"})
    return out[:MAX_FOUND_A]


def _doc_findings(doc, text, root, seen) -> list:
    out = []
    for line in text.splitlines():
        if _SAYS_NOT_OURS.search(line):
            continue
        for path in _DOC_PATH.findall(line):
            if _PLACEHOLDER.search(path) or Path(path).stem.isupper() or path in seen or _never(path):
                continue
            seen.add(path)
            if not (root / path).exists():
                out.append({"key": "doc:%s:%s" % (doc.name, path), "kind": "doc", "file": "docs/" + doc.name,
                            "why": "names %s, which is not there" % path})
    return out


def find_doc_refs(root, limit=MAX_FOUND) -> list:
    """Rule (b). A backticked path in docs/*.md that is not a file of the tree. One finding per path, sorted. A line that says
    the path is an example, another project's or the owner's is passed over; so is a generated doc."""
    root = Path(root)
    base = root / DOC_DIR
    out, seen = [], set()
    if not base.is_dir() or base.is_symlink():
        return out
    generated = scan._generated_paths(root)
    for doc in sorted(base.glob("*.md")):
        if "docs/" + doc.name in generated:
            continue
        try:
            text = doc.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        out.extend(_doc_findings(doc, text, root, seen))
        if len(out) >= limit:
            return out[:limit]
    return out


def find_stale_goals(root, now=None, limit=MAX_FOUND) -> list:
    """Rule (c). A goal folder whose newest file is older than STALE_DAYS and that has no task in a finished state."""
    root = Path(root)
    now = time.time() if now is None else now
    base = root / _GOAL_DIR
    out = []
    if not base.is_dir() or base.is_symlink():
        return out
    for d in sorted(p for p in base.iterdir() if p.is_dir() and not p.is_symlink() and re.fullmatch(r"G-[A-Z]?\d{4,}", p.name)):
        try:
            newest = max((f.stat().st_mtime for f in d.iterdir() if f.is_file()), default=None)
            texts = [f.read_text(encoding="utf-8") for f in sorted(d.glob("T-??.json"))]
        except (OSError, UnicodeDecodeError):
            continue
        if newest is None or now - newest < STALE_DAYS * 86400:
            continue
        if any('"state": "' + s + '"' in t for t in texts for s in ("done", "merged", "closed")):
            continue
        out.append({"key": "goal:" + d.name, "kind": "goal", "file": d.name, "why": "no progress for %d days" % STALE_DAYS})
        if len(out) >= limit:
            break
    return out


def _owner_names(goal_text, finding) -> bool:
    """True when the owner's main goal text names the file's stem or the path: the owner wants it, so it is no candidate."""
    if not isinstance(goal_text, str) or not goal_text:
        return False
    if finding["kind"] == "goal":
        return False
    path = finding["file"]
    return path in goal_text or (finding["kind"] == "module" and Path(path).stem in set(re.findall(r"[A-Za-z_][A-Za-z0-9_]*", goal_text)))


def find(root, goal_text="", now=None) -> list:
    """All candidates, most certain first (a, b, c), the ones the main goal names dropped. Reads only."""
    root = Path(root)
    found = find_modules(root) + find_doc_refs(root) + find_stale_goals(root, now)
    return [f for f in found if not _owner_names(goal_text, f)][:MAX_FOUND]


def title(finding) -> str:
    """`Shadow: scan: dead code candidate: module umwayi/x.py (why)`. Fixed words and a path only."""
    text = ("%s %s %s (%s)" % (HEAD, finding["kind"], finding["file"], finding["why"])).replace("|", "/")
    room = taskqueue.MAX_TITLE - len(SUFFIX)
    if len(text) > room:
        text = text[:room - 4].rstrip() + " ..."
    return text + SUFFIX


def _open_rows(root) -> list:
    return [r for r in taskqueue.open_tasks(root) if r.title.startswith(PREFIX)]


def _closed_titles(root) -> set:
    try:
        return {r.title for r in taskqueue.list_rows(root, "closed", "task") if r.title.startswith(PREFIX)}
    except (OSError, UnicodeDecodeError, UmwayiError):
        return set()


def queue(root, findings, when) -> int:
    """Add up to MAX_NEW rows within MAX_OPEN open ones. Returns the number added. A closed row is not added again."""
    added = 0
    try:
        open_n = len(_open_rows(root))
        closed = _closed_titles(root)
        for f in findings:
            if guarded(f):
                continue
            if added >= MAX_NEW or open_n + added >= MAX_OPEN:
                break
            text = title(f)
            if text in closed or taskqueue.find_open(root, "task", text) is not None:
                continue
            _row, was_added = taskqueue.add_row(root, "task", text, RECOMMENDATION, when, True)
            if was_added:
                added += 1
    except (OSError, UnicodeDecodeError, UmwayiError):
        pass
    return added


def run(root, today, goal_text="", out=say, now=None) -> tuple:
    """One scan: (candidates, rows queued). Prints one line. Never raises."""
    try:
        found = find(root, goal_text, now)
        queued = queue(root, found, today)
    except Exception:  # noqa: BLE001  a scan never stops the slice
        found, queued = [], 0
    out(LINE % (len(found), queued))
    return len(found), queued


def maybe_run(root, home, today, goal_text="", out=say, now=None) -> bool:
    """At most once per UTC day and project. True when a scan ran. Never raises."""
    try:
        stamp = Path(home) / STAMP
        try:
            stamped = json.loads(stamp.read_text(encoding="utf-8"))
            if isinstance(stamped, dict) and stamped.get("day") == today:
                out(LINE_SKIPPED)
                return False
        except (OSError, ValueError):
            pass
        run(root, today, goal_text, out, now)
        try:
            Path(home).mkdir(parents=True, exist_ok=True)
            atomic_write(stamp, json.dumps({"day": today}).encode("utf-8"))
        except OSError:
            pass
        return True
    except Exception:  # noqa: BLE001
        return False
