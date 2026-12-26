"""The main goal of a project (the owner, 2026-12-12): where the work is headed, and the question asked again and again.

The owner writes one file in the project's root, `main-goal.md`: what the project is for, where it ends (the
eventuality), and context that may grow. That is the owner's job; building is umwayi's. When the queue runs low, the
guide is asked one question about that file: are we there, and if not, what is left? What it names as left becomes
task rows of `queue.md`, which `goal next` then plans and the loop builds. When the owner adds to the file, the
question is asked again, so the queue grows as the main goal grows. A hackathon project and the self build work the
same way.

    python3 -m deploy.maingoal ROOT                   print the main goal and whether its shape is right; start nothing
    python3 -m deploy.maingoal ROOT --ask GUIDE       ask the guide once and add what is left as task rows
    python3 -m deploy.maingoal ROOT --talk DRAFT --panel A,B,C [--tree]
                                                      the owner and the panel talk a draft over; the file is created
                                                      only when they agree (see "How a main goal is made" below);
                                                      with --tree the talk is instead about the goal tree
    python3 -m deploy.maingoal grow --guide NAME --judges A,B [--max-asks N] [--proven-all] [--dry-run]
                                                      [--save-asks DIR] [--fresh]
                                                      one real grow pass from the main goal to a vetted tree with
                                                      a named guide and two named judges (see `grow` below); the root
                                                      is the current folder
    python3 -m deploy.maingoal grow --auto [--guides A,B] [--panel A,B,C] [--projects FILE] [--save-asks DIR]
                                                      one grow pass when one is due, with the settings of the root
                                                      itself (flags, environment, the projects file, agents.yaml);
                                                      the printed line names the source
    python3 -m deploy.maingoal keep [--every SECONDS] [--rounds N] [--save-asks DIR]
                                                      the grow runner: a due pass every SECONDS until the stop file
                                                      is set; it runs on its own, apart from the driver's loop
    python3 -m deploy.maingoal stop|go                 set or remove the grow runner's stop file
    python3 -m deploy.maingoal modules ROOT --guide NAME [--replace]
                                                      a person at the terminal agrees the modules with the guide, one
                                                      suggestion at a time (deploy/modulechat.py, G-0689c)

How a main goal is made (the owner, 2026-12-12). It is not written alone: it is a talk between the owner and the panel.
The owner brings a draft, a file in the shape of `main-goal.md`. Each of the three panel members reads it and says
whether what it asks for can be built: yes, partly or no, why, what it would change, and what it wants to ask. The
owner reads the three views at the terminal and answers: a line of text is a reply the panel reads in the next round
(the owner may also change the draft file between rounds, it is read again each time), `agree` accepts the verdict,
`stop` ends the talk. `main-goal.md` is written only when both sides agree: at least two members say yes or partly,
none of the three is missing, and the owner types `agree` at a terminal. What the panel said is written into the file
under "## What the panel said", so the guide later reads the limits that were agreed. A verdict of no from two
members creates nothing: the owner changes the draft and asks again. At most MAX_ROUNDS rounds, three helper runs each.
The draft and the owner's replies are sent to all three helpers, so nothing private belongs in them.

What this is not. The guide's answer is a helper's text: it can be wrong, and it can miss something. So it only ever
adds task rows, at most MAX_NEW a time, through the queue's one writer. It closes nothing, approves nothing and
changes no file but `queue.md` and the logbook. Every row it adds still needs a plan, the plan's approval and every
gate of a task. `main-goal.md` itself is the owner's: a plan or a pull request that changes it goes to the owner
(`umwayi/panel.py`, the never list). Cooperative: nothing here stops a helper; the gates of a task do.

The current module (Muse try 7, step 4). The file names one current module under `## Current module`, and each
module of the file is a second level or deeper heading. `current_module` reads the name, or raises ModuleError
with `none` or `unknown`. `ask` and the talk refuse before any helper runs when the module is bad, and `ask`
drops rows of other modules, counted in one line. `module_root` says whether a tree record's root title is the
current module (`same`, `other`, `empty`).

Exit codes: 0 done, 2 the file is missing or not in shape or the guide gave no answer, 64 usage. Standard library only.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sys
from dataclasses import dataclass
from pathlib import Path

FILE = "main-goal.md"
TAG = "UMWAYI-MAIN-GOAL"
MAX_FILE = 60_000     # characters of main-goal.md: it may grow, but it is read whole into one prompt
MAX_NEW = 5           # task rows one answer may add
MAX_TITLES = 60       # row titles shown to the guide, of each kind
LOW_ROWS = 2          # the question is asked when fewer open task rows than this can be planned
MAX_ASKS_A_DAY = 6    # a bound on what the question may spend in one day
ROW_PREFIX = "Main goal: "
VIEW_TAG = "UMWAYI-MAIN-GOAL-VIEW"
FEASIBLE = ("yes", "partly", "no")
MAX_ROUNDS = 6        # rounds of one talk: each is three helper runs
MAX_SAID = 400        # characters of one "why", one change, one question or one reply of the owner
MAX_ITEMS = 5         # changes or questions one member may give
SAID_HEAD = "## What the panel said"
DRAFT_FILE = ".umwayi/main-goal-draft.md"  # G-0672q: the idea of a project with no user, the draft the stand-in talk starts from
DRAFT_TAG = "UMWAYI-MAIN-GOAL-DRAFT"
STANDIN_NOTE = "No person was at a terminal: the panel's stand-in typed agree for the owner (shadow mode, no user)."
MAX_REVISIONS = 3
_END = re.compile(r"^##\s+Where this ends\s*$", re.I | re.M)
_HEAD = re.compile(r"^#\s+\S", re.M)
_NEXT = re.compile(r"^##\s", re.M)
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


class MainGoalError(Exception):
    """main-goal.md is missing or not in shape. One fixed line, never the file's text."""


MODULE_LINES = {
    "none": "refused: the main goal names no current module",
    "unknown": 'refused: the current module is not a module of the main goal. Add a heading line "## NAME" for it, with its text under it.',
}
_UNKNOWN_NAME_MAX = 60
MODULE_HEADING = "## Current module"  # G-0683: the one place that spells the heading, so other files (deploy/chatwire.py) take it from here
_MODULE_RESERVED = ("where this ends", "context", "what the panel said", "current module")


def _clean_module_name(name) -> str:
    """One bounded line for the refused module name: single spaced, no quotes, at most 60 characters."""
    clean = " ".join(str(name).split()).replace('"', "'")[:_UNKNOWN_NAME_MAX].strip()
    return clean or "NAME"


def unknown_line(name) -> str:
    """The refused unknown-module line with the heading to add named."""
    return MODULE_LINES["unknown"].replace('"## NAME"', '"## %s"' % _clean_module_name(name), 1)


class ModuleError(MainGoalError):
    """The current module of main-goal.md: missing or not a module of the file. One fixed word."""

    def __init__(self, word, name=None):
        if word == "unknown" and name is not None:
            super().__init__(unknown_line(name))
        else:
            super().__init__(MODULE_LINES[word])
        self.word = word


def _refuse_module(word, name=None):
    raise ModuleError(word, name)


@dataclass(frozen=True)
class Answer:
    there: bool
    left: tuple  # of (title, what)


def read(root) -> str:
    """The text of ROOT/main-goal.md. It needs a first heading, and a `## Where this ends` part that says something:
    without an end to look towards, "are we there" has no answer."""
    path = Path(root) / FILE
    if path.is_symlink() or not path.is_file():
        raise MainGoalError(f"{FILE} is not there")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise MainGoalError(f"{FILE} could not be read") from None
    if len(text) > MAX_FILE:
        raise MainGoalError(f"{FILE} is longer than {MAX_FILE} characters")
    if not _HEAD.search(text):
        raise MainGoalError(f"{FILE} has no first heading (# Main goal)")
    m = _END.search(text)
    if not m:
        raise MainGoalError(f"{FILE} has no part '## Where this ends'")
    rest = text[m.end():]
    nxt = _NEXT.search(rest)
    if not (rest[:nxt.start()] if nxt else rest).strip():
        raise MainGoalError(f"{FILE} says nothing under '## Where this ends'")
    return text


def prompt(text: str, open_titles, closed_titles, nonce: str) -> str:
    """The whole question. The file and the row titles are data between marker lines; the answer is one tagged line."""
    from deploy import shadow
    lines = ["You are the guide of this project. You only read: change no file, run nothing that writes. You may use your "
             "own read tools to look at the repository.",
             "The owner wrote the project's main goal and where it ends. Answer one question: are we there? If not, what "
             f"is left to do? Name at most {MAX_NEW} next tasks, the most needed first. Each must be small enough for one "
             "pull request, must be something the repository does not do yet, and must not repeat a task row that is "
             "already open or closed. A gap or an error you see on the way is a task too. Name nothing that only the "
             "owner can do (a sign-in, a payment, a submission, a recording of the owner)."]
    lines += shadow.data_block(nonce, "The main goal", text)
    lines += shadow.data_block(nonce, "Task rows that are open", "\n".join(list(open_titles)[:MAX_TITLES]) or "(none)")
    lines += shadow.data_block(nonce, "Task rows that are closed", "\n".join(list(closed_titles)[-MAX_TITLES:]) or "(none)")
    lines += [f'End with exactly one line: {TAG} {nonce} {{"there": true or false, "left": [{{"title": "at most 150 '
              'characters", "what": "what to build and how to check it, at most 400 characters"}}]}}',
              '"there" is true only when everything under "Where this ends" is true today; then "left" is empty.',
              f"Nonce: {nonce}"]
    return "\n".join(lines)


def parse(text: str, nonce: str) -> Answer | None:
    """The answer on the last line that carries the tag and this nonce, or None. Closed: any other shape is no answer."""
    found = None
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith(f"{TAG} {nonce} "):
            found = line[len(TAG) + len(nonce) + 2:]
    if found is None:
        return None
    try:
        d = json.loads(found)
    except ValueError:
        return None
    if not isinstance(d, dict) or set(d) != {"there", "left"} or not isinstance(d["there"], bool) \
            or not isinstance(d["left"], list) or len(d["left"]) > MAX_NEW or (d["there"] and d["left"]):
        return None
    left = []
    for item in d["left"]:
        if not isinstance(item, dict) or set(item) != {"title", "what"} \
                or not all(isinstance(item[k], str) and item[k].strip() for k in ("title", "what")):
            return None
        left.append((" ".join(item["title"].split()), " ".join(item["what"].split())))
    return Answer(d["there"], tuple(left))


def _titles(root) -> tuple:
    from umwayi import taskqueue
    if not (Path(root) / "queue.md").exists():  # a new project: the first answer creates the queue
        return [], []
    rows = taskqueue.list_rows(Path(root), kind="task")
    return [r.title for r in rows if r.status == "open"], [r.title for r in rows if r.status != "open"]


def key(root) -> str | None:
    """One value for "what the question would be asked about": the file and the task rows. The same key means the same
    question, which is not asked twice. None when the file is not in shape."""
    try:
        text = read(root)
        open_t, closed_t = _titles(root)
    except Exception:  # noqa: BLE001
        return None
    return hashlib.sha256(json.dumps([text, open_t, closed_t]).encode("utf-8")).hexdigest()[:16]


def modules(text) -> list:
    """The modules of the file: each second level or deeper heading that is not one of the fixed parts
    (`Where this ends`, `Context`, `What the panel said`, `Current module`), in file order."""
    out = []
    for line in (text or "").splitlines():
        m = re.match(r"\s*(#{2,6})\s+(.*?)\s*$", line)
        if m and m.group(2).strip() and m.group(2).strip().lower() not in _MODULE_RESERVED:
            out.append(m.group(2).strip())
    return out


def _current_name(text):
    """The raw name on the first line that is not empty under `## Current module`, or None."""
    lines = (text or "").splitlines()
    for i, line in enumerate(lines):
        if re.match(r"\s*#{1,6}\s*current\s+module\s*$", line, re.IGNORECASE) is None:
            continue
        for later in lines[i + 1:]:
            if re.match(r"\s*#{1,6}(\s|$)", later):
                return None
            name = later.strip().strip("`\"'")
            if name:
                return name
        return None
    return None


def current_module(text) -> str:
    """The current module the file names under `## Current module`. Raises ModuleError with the word `none`
    when the line is missing or empty, or `unknown` when the name is not a heading of a module in the file.
    The unknown line names the heading to add (`## NAME`); the none line is unchanged. Never a path."""
    name = _current_name(text)
    if not name:
        _refuse_module("none")
    if name.lower() not in {m.lower() for m in modules(text)}:
        _refuse_module("unknown", name)
    return name


def _module_mark(module) -> str:
    """How a row title marks the module: the first word of the module name and a colon."""
    return f"{module.split()[0]}:"


def _row_of_module(title, what, module) -> bool:
    """True when the named row is of the module: its title starts with the first word of the module name
    and a colon, or the whole module name sits in its title or text, without regard to case."""
    lowered = module.lower()
    if (title or "").lower().startswith(_module_mark(module).lower()):
        return True
    return lowered in f"{title or ''}\n{what or ''}".lower()


def module_root(tree_record, text) -> str:
    """Whether the tree record's root node title is the file's current module: `same`, `other` or `empty`
    (empty when the file names no current module). Pure: it reads no file and writes none."""
    name = _current_name(text)
    if not name:
        return "empty"
    title = None
    try:
        nodes = tree_record.get("nodes") if isinstance(tree_record, dict) else None
        for item in nodes or []:
            if isinstance(item, dict) and item.get("parent") is None:
                title = item.get("title")
                break
    except Exception:  # noqa: BLE001  a record out of shape is simply not the current module
        title = None
    if isinstance(title, str) and title.strip().lower() == name.strip().lower():
        return "same"
    return "other"


def plannable(root) -> int:
    """How many open task rows `goal next` could plan from: the rows that do not ask the owner to decide."""
    from umwayi import taskqueue
    if not (Path(root) / "queue.md").exists():
        return 0
    return sum(not taskqueue.asks_the_owner(r.title) for r in taskqueue.open_tasks(Path(root)))


MAX_DROPPED_NAMED = 40  # dropped answer rows named in the one logbook entry of an ask
_DROPPED_TITLE_MAX = 40  # characters of one dropped row title kept in that entry


# G-0682a (owner flow step 3): modules are built from the core up. When every goal of the current module is done and merged,
# the `## Current module` line moves to the next module, so the next module is grown without a person editing the file.
# Copied from Nx (`dependsOn`: a task starts when what it depends on has finished) and Bazel (build order follows the
# dependency graph, a cycle is refused, so a cycle here only falls back to the listing order).
MODULE_BACKUP_KEEP = 10
ADVANCE_LINES = {
    "final": "Main goal: module %s is the last module of the main goal. The current module stays. Nothing was changed.",
    "open": "Main goal: module %s still has open work. The current module stays. Nothing was changed.",
    "advanced": "Main goal: module %s is done. The current module is now %s (backup %s).",
    "refused": "Main goal: the current module could not be moved (%s). Nothing was changed.",
}
FRESH_UNSAVED_LINE = "Main goal: --fresh is refused: a task worktree holds unsaved changes. Save them first. Nothing was changed."  # Q-1382
_DEPENDS = re.compile(r"^\s*(?:[-*]\s*)?depends\s+on\s*:\s*(.+?)\s*$", re.I | re.M)
_TICKED = re.compile(r"`([^`\s]+)`")


def _module_sections(text) -> list:
    """[(level, name, body)] of the module headings in file order: the fixed parts and the dated `Agreed` parts are not modules."""
    lines = (text or "").splitlines()
    heads = []
    for i, line in enumerate(lines):
        m = re.match(r"\s*(#{2,6})\s+(.*?)\s*$", line)
        if m:
            heads.append((i, len(m.group(1)), m.group(2).strip()))
    out = []
    for n, (i, level, name) in enumerate(heads):
        if not name or name.lower() in _MODULE_RESERVED or re.match(r"agreed\s+\d{4}-\d{2}-\d{2}", name, re.I):
            continue
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        out.append((level, name, "\n".join(lines[i + 1:end])))
    return out


def module_order(text, root=None) -> list:
    """The modules at the level of the current module, core first. A module comes after the modules it depends on: the
    ones named on its `Depends on: A, B` line, and (when `root` is given) the ones whose Python files it imports, found
    from the paths in backticks in its text. Ties keep the listing order. A cycle has no order, so the rest keep the listing order."""
    secs = _module_sections(text)
    try:
        cur = _current_name(text)
        level = next((lv for lv, n, _b in secs if cur and n.lower() == cur.lower()), None)
    except Exception:  # noqa: BLE001
        level = None
    if level is None:
        level = min((lv for lv, _n, _b in secs), default=2)
    mods = [(n, b) for lv, n, b in secs if lv == level]
    names = [n for n, _b in mods]
    lower = {n.lower(): n for n in names}
    deps = {n: set() for n in names}
    for n, body in mods:
        for m in _DEPENDS.finditer(body):
            for part in re.split(r",|\band\b", m.group(1)):
                other = lower.get(part.strip().strip("`\"'.").lower())
                if other and other != n:
                    deps[n].add(other)
    if root is not None:
        try:
            from umwayi import goalfiles
            files = {}
            for n, body in mods:
                found = {p for p in _TICKED.findall(body) if p.endswith(".py") and (Path(root) / p).is_file()}
                files[n] = found
            for n in names:
                imported = goalfiles._imports(root, sorted(files[n]))
                for o in names:
                    if o != n and files[o] and imported & files[o]:
                        deps[n].add(o)
        except Exception:  # noqa: BLE001  the import order is a help: any doubt leaves the declared order
            pass
    order, left = [], list(names)
    while left:
        ready = [n for n in left if deps[n] <= set(order)]
        pick = ready[0] if ready else left[0]  # a cycle: the listing order
        order.append(pick)
        left.remove(pick)
    return order


def next_module(text, root=None):
    """The module after the current one in `module_order`, or None for the last. Raises ModuleError like `current_module`."""
    cur = current_module(text)
    order = module_order(text, root)
    low = [n.lower() for n in order]
    if cur.lower() not in low:
        return None
    i = low.index(cur.lower())
    return order[i + 1] if i + 1 < len(order) else None


def _set_current(text, name) -> str:
    """The text with the first non empty line under `## Current module` replaced by `name`."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if re.match(r"\s*#{1,6}\s*current\s+module\s*$", line, re.I) is None:
            continue
        for j in range(i + 1, len(lines)):
            if re.match(r"\s*#{1,6}(\s|$)", lines[j]):
                break
            if lines[j].strip():
                lines[j] = name
                return "\n".join(lines)
    raise ModuleError("none")


def _module_done(root, cur) -> bool:
    """True when the module's goals are all done and merged. With a tree: it is the current module's, has goals, every leaf
    is done. With no tree (never grown, or removed after the goals merged): at least one closed task row is of the module.
    Either way no open task row is of the module. A module never grown has no rows, so it stays the one to grow."""
    from umwayi import goaltree, taskqueue
    try:
        tree = goaltree.read(root)
        if tree is not None:
            if len(tree.get("nodes", [])) <= 1 or module_root(tree, f"## Current module\n{cur}\n") != "same":
                return False
            if any(n.get("state") != "done" for n in goaltree.leaves(tree)):
                return False
        elif not (Path(root) / "queue.md").exists() or not any(
                _row_of_module(r.title, "", cur) for r in taskqueue.list_rows(Path(root), kind="task") if r.status != "open"):
            return False
        return not any(_row_of_module(r.title, "", cur) for r in taskqueue.open_tasks(Path(root)))
    except Exception:  # noqa: BLE001 closed: any doubt means there is open work
        return False


_BACKUP_NAME = re.compile(r"\d{8}T\d{6}Z-" + re.escape(FILE))


def _unsaved_trees(base) -> list:
    """G-0684c: the task worktrees under the fixed worktree root that hold a change that is not saved (a changed or untracked file
    that is not the loop's own noise). Empty when the root is no git repository. Raises when git cannot say, so the caller refuses."""
    from umwayi import goalgit as gg
    if not gg.is_repo(base):
        return []
    return [p for p in gg.worktrees(base) if not gg.clean_status(base, p)]


def _prune_module_backups(folder, newest) -> None:
    """Delete the oldest main goal backups beyond MODULE_BACKUP_KEEP. Only a file named `<stamp>-main-goal.md` (the stamp form of
    `advance_module`) is counted or deleted, never `newest` (the one just written), never any other file."""
    names = sorted(p.name for p in folder.iterdir() if p.is_file() and not p.is_symlink() and _BACKUP_NAME.fullmatch(p.name))
    for name in names[:-MODULE_BACKUP_KEEP]:
        if name != newest.name:
            (folder / name).unlink(missing_ok=True)


def advance_module(root, when=None, out=print) -> dict:
    """Move `## Current module` of main-goal.md to the next module when the current module is done. Returns {"word", "line"}
    with word `advanced`, `open` (work is left), `final` (no next module) or `refused`. Prints one fixed line. Order (G-0684c):
    a task tree with unsaved changes refuses first; then the file is copied to `.umwayi/backup/<stamp>-main-goal.md` and read
    back, and a copy that cannot be written or differs refuses; then the old tree and grow state are backed up (read back too)
    and cleared, so the next pass grows the new module; then the file is rewritten; last the oldest backups beyond
    MODULE_BACKUP_KEEP go. Any refusal leaves main-goal.md as it was. Never raises."""
    import datetime
    base = Path(root)

    def _say(word, line):
        out(line)
        return {"word": word, "line": line}
    try:
        text = read(base)
        cur = current_module(text)
        nxt = next_module(text, base)
    except MainGoalError as e:
        return _say("refused", ADVANCE_LINES["refused"] % type(e).__name__)
    if nxt is None:
        return _say("final", ADVANCE_LINES["final"] % cur)
    if not _module_done(base, cur):
        return _say("open", ADVANCE_LINES["open"] % cur)
    try:
        from umwayi import goaltree, growtools
        from umwayi.fsutil import atomic_write, file_lock
        if _unsaved_trees(base):
            return _say("refused", ADVANCE_LINES["refused"] % "a task tree holds unsaved changes")
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        folder = base / ".umwayi" / "backup"
        keep = folder / f"{stamp}-{FILE}"
        original = (base / FILE).read_bytes()
        try:
            folder.mkdir(parents=True, exist_ok=True)
            keep.write_bytes(original)
            copied = keep.read_bytes()
        except OSError:
            return _say("refused", ADVANCE_LINES["refused"] % "the backup could not be written")
        if copied != original:
            return _say("refused", ADVANCE_LINES["refused"] % "the backup does not match")
        new = _set_current(text, nxt)
        with file_lock(goaltree.lock_path(base)):
            _where, refusal = growtools.fresh_backup_and_reset(base, when, stamp=stamp)
            if refusal:
                return _say("refused", ADVANCE_LINES["refused"] % "the tree is busy or could not be saved")
            goaltree.record_path(base).unlink(missing_ok=True)  # the next pass makes the tree of the new module
            atomic_write(base / FILE, new.encode("utf-8"))
        _prune_module_backups(folder, keep)
    except Exception as e:  # noqa: BLE001 closed: a move that fails leaves the file as it was
        return _say("refused", ADVANCE_LINES["refused"] % type(e).__name__)
    return _say("advanced", ADVANCE_LINES["advanced"] % (cur, nxt, keep.name))


def _advance_hook(base, today, tree, out):
    """G-0682a: the step every path that grows takes first (`grow_due` and `_grow_due_recorded`). When the module is done the
    marker moves and the result dict is returned (word `advanced`); else None. A module still open prints nothing. A tree of
    another module, or a tree of the module with one node, is not a done module."""
    try:
        if tree is not None and (len(tree.get("nodes", [])) <= 1 or module_root(tree, read(base)) != "same"):
            return None
    except Exception:  # noqa: BLE001 closed: no hook on any doubt
        return None
    def _quiet(line):  # a module still open says nothing; with no tree only a move is said (no marker, no tree, no line)
        if "still has open work" in line or (tree is None and "is done. The current module is now" not in line):
            return
        out(line)
    moved = advance_module(base, today, out=_quiet)
    if moved["word"] != "advanced":
        return None
    return {"ran": False, "word": "advanced", "line": moved["line"], "found": None, "source": ""}


def _dropped_note(dropped) -> str:
    """What the one logbook entry of an ask says about its dropped answer rows: their 1-based places and titles,
    at most MAX_DROPPED_NAMED of them, then how many more were dropped. `none` when nothing was dropped. One
    printable line, so the logbook writer never refuses it."""
    if not dropped:
        return "none"
    parts = []
    for pos, title in list(dropped)[:MAX_DROPPED_NAMED]:
        clean = "".join(c if c.isprintable() else " " for c in " ".join(str(title).split()))
        parts.append("#%d %s" % (pos, " ".join(clean.split())[:_DROPPED_TITLE_MAX]))
    shown = "; ".join(parts)
    if len(dropped) > MAX_DROPPED_NAMED:
        shown += " (+%d more)" % (len(dropped) - MAX_DROPPED_NAMED)
    return shown


def ask(root, guide: str, when: str, run=None, out=print, nonce=lambda: secrets.token_hex(8)) -> Answer | None:
    """Ask the guide once and add what is left as task rows. Returns the answer, or None when there was none. A row
    whose title is already in the queue, open or closed, is not added again; a title or text the queue refuses is
    passed over. The current module is read first: a missing one or one that is not a module of the file raises
    ModuleError before the guide runs. A row of another module is dropped and counted in one line, and named in the
    one logbook entry of the ask (at most MAX_DROPPED_NAMED places and titles, then a count). One logbook
    entry says what was asked and what came of it."""
    from deploy import shadow
    from umwayi import logbook, taskqueue
    from umwayi.errors import UmwayiError
    text = read(root)
    module = current_module(text)  # refused here, before the guide runs, so a bad module spends nothing
    others = [m for m in modules(text) if m.lower() != module.lower()]
    open_t, closed_t = _titles(root)
    n = nonce()
    from deploy import researchstep
    from umwayi import research
    topic, today = _research_topic(text), str(when)[:10]
    researchstep.ensure(root, topic, today, run=run, out=out)  # G-0657: collect before the guide answers
    box = {}

    def _ask(p):
        box["reply"] = (run or shadow._agent_run)(str(root), guide, p)
        return box["reply"]
    base = prompt(text, open_t, closed_t, n)
    if research.enabled(os.environ):
        base = research.put_in(base, research.block(root, topic, today))
    _r, ok, line = research.ask_checked(_ask, base, root, topic, today, os.environ)  # G-0657: no Sources line, no task rows
    if not ok:
        out(f"Main goal: the guide {guide}: {line}. Nothing was added.")
        return None
    if line:
        out(f"Main goal: {line}")
    answer = parse(box.get("reply", ""), n)
    if answer is None:
        out(f"Main goal: the guide {guide} gave no answer that could be read. Nothing was added.")
        return None
    known, added = set(open_t) | set(closed_t), []
    dropped = []
    for pos, (title, what) in enumerate(answer.left, 1):
        if any(_row_of_module(title, what, other) for other in others) \
                and not _row_of_module(title, what, module):
            dropped.append((pos, title))  # a row of another module: dropped, never added, never changed
            continue
        if not _row_of_module(title, what, module):
            title = f"{module}: {title}"  # G-0506: a row for the current module names it, or `goal next` (`goal._row_of_module`) passes it over for ever
        title = (ROW_PREFIX + title)[:taskqueue.MAX_TITLE]
        if title in known:
            continue
        try:
            row, new = taskqueue.add_once(Path(root), "task", title, what[:taskqueue.MAX_RECOMMENDATION], when)
        except UmwayiError:
            continue
        if new:
            added.append(row.id)
            known.add(title)
    try:
        logbook.append(Path(root), logbook.Entry(shadow.log_today(root, when), "umwayi main goal",
                                                 f"The guide {guide} was asked: are we there? Answer: "
                                                 f"{'yes' if answer.there else 'no'}; task rows added: {', '.join(added) or 'none'}; "
                                                 f"dropped outside the current module: {_dropped_note(dropped)}",
                                                 f"{FILE} is in shape; the answer carried this question's nonce",
                                                 "Nothing was approved, closed or built by this entry."))
    except Exception:  # noqa: BLE001  the rows are written; a logbook that cannot be written does not undo them
        pass
    if answer.there:
        out(f"Main goal: the guide {guide} says we are there. Read {FILE}: add what comes next, or the work ends here.")
    else:
        out(f"Main goal: not there yet. {len(added)} task row(s) added ({', '.join(added) or 'none new'}).")
    if dropped:
        out(f"Main goal: {len(dropped)} named row(s) outside the current module were dropped.")
    return answer


def grow(root, guide, judges, when: str, max_asks=32, run=None, out=print, proven_all=False, back_only=False) -> dict:
    """One real grow pass from the main goal to a vetted tree (Muse try 7, integration B).

    root holds the main goal file; guide names the guide agent and judges holds the two judge names;
    when is the day. run(root, agent, prompt) is the helper path; None means shadow._agent_run, the same
    path the talk uses, so the kill switch and the budget checks of that path apply. Helpers run read only
    through the prompts of umwayi/treegrow.py, which also holds the one rule both passes share: the guide
    and the two judges must name three different agents. The named agents must exist in the root's
    agents.yaml: a missing file or name raises the agents error. A bad name set raises ValueError with the
    fixed refusal line. With proven_all every area with files is asked in the proven stage. Returns the grow
    summary; the tree record is saved whenever it changed."""
    from deploy import growresearch, shadow
    from umwayi import agents, fsutil, goaltree, treegrow
    found_agents = agents.load(Path(root))
    agents.find(found_agents, guide)
    for name in judges:
        agents.find(found_agents, name)
    helper = run or shadow._agent_run
    base = str(root)

    def _run(agent, prompt):
        return helper(base, agent, prompt)

    try:
        with fsutil.file_lock(goaltree.lock_path(Path(root))):
            found = treegrow.run_pass(Path(root), guide, list(judges), max_asks=max_asks, run=_run, now=when,
                                      proven_all=proven_all, collect=growresearch.collector(root, out=out), back_only=back_only)
    except fsutil.TreeLocked:
        out(fsutil.LOCK_BUSY_TEXT)
        return {"line": fsutil.LOCK_BUSY_TEXT, "stopped": "locked"}
    for line in str(found.get("line", "")).splitlines() or [""]:
        out(line)
    return found


class _SaveRefused(Exception):
    """A per-round --save-asks folder that cannot be used. Carries the fixed refusal line."""


def _resolve_save_dir(root, dirname: str) -> Path:
    """The save folder as an absolute path. Relative names resolve against the root (the
    command runs with the root as the folder), the same resolution the dir check uses."""
    cand = Path(dirname)
    if cand.is_absolute():
        return cand
    return Path(root).resolve() / dirname


def _check_save_asks(root, today, save_arg, out) -> Path | None:
    """The validated absolute save folder, or None after printing the refusal line."""
    from umwayi import growtools as _gt
    allowed, line = _gt.save_asks_allowed(root, today)
    if not allowed:
        out(line)
        return None
    dest = _resolve_save_dir(root, save_arg)
    error = _gt.check_save_dir(root, str(dest))
    if error is not None:
        out(error)
        return None
    return dest


def _say_unknown(root, out) -> None:
    """Print the fixed unknown line when the root cannot say whether it is behind origin/main. The manual grow
    prints it after the pass, so a usage refusal stays a one line answer."""
    from umwayi import growtools as _gt
    if _gt.behind_count(root) is None and not _gt.behind_known(root):
        out(_gt.BEHIND_UNKNOWN_LINE)


def _print_behind(root, out, say_unknown=True) -> bool:
    """Print the fixed behind line when the root is behind its local origin/main ref.
    True means behind was printed. Manual use only: the caller still runs."""
    from umwayi import growtools as _gt
    count = _gt.behind_count(root)
    if count is None:
        if say_unknown and not _gt.behind_known(root):
            out(_gt.BEHIND_UNKNOWN_LINE)
        return False
    out(_gt.behind_line(count))
    return True


def _do_fresh(root, today, out) -> int:
    """The `grow --fresh` step: back the tree and grow state up and reset them.
    Prints where the backup is. 0 done, 2 refused."""
    from umwayi import growtools as _gt
    try:
        unsaved = _unsaved_trees(Path(root))  # Q-1382: the same saved or clean check as advance_module; any doubt refuses
    except Exception:  # noqa: BLE001 closed
        unsaved = True
    if unsaved:
        out(FRESH_UNSAVED_LINE)
        return 2
    where, error = _gt.fresh_backup_and_reset(root, today)
    if error is not None:
        out(error)
        return 2
    out(f"Main goal: --fresh backed up the tree and grow state to {where}.")
    return 0


def _grow_recorded(root, guide, judges, when: str, max_asks=32, run=None, out=print,
                    proven_all=False, sink=None) -> dict:
    """One real grow pass like grow(), but every helper ask is saved through sink.
    The sink is finalized even when the names or bounds are refused."""
    from deploy import growresearch, shadow
    from umwayi import agents, fsutil, goaltree, growtools
    from umwayi import treegrow
    found_agents = agents.load(Path(root))
    agents.find(found_agents, guide)
    for name in judges:
        agents.find(found_agents, name)
    helper = run or shadow._agent_run
    base = str(root)

    def _run(agent, prompt):
        return helper(base, agent, prompt)

    if sink is None:
        sink = growtools.SaveAsks(_resolve_save_dir(root, "grow-asks"), when)
    try:
        with fsutil.file_lock(goaltree.lock_path(Path(root))):
            found = growtools.run_pass_recorded(Path(root), guide, list(judges), max_asks=max_asks,
                                                 run=_run, now=when, proven_all=proven_all,
                                                 sink=sink, when=when, collect=growresearch.collector(root, out=out))
    except fsutil.TreeLocked:
        out(fsutil.LOCK_BUSY_TEXT)
        return {"line": fsutil.LOCK_BUSY_TEXT, "stopped": "locked"}
    finally:
        from umwayi import growtools as _gtf
        _gtf.finalize_report(sink, out)
    for line in str(found.get("line", "")).splitlines() or [""]:
        out(line)
    return found


def _grow_due_recorded(base, when=None, run=None, out=print, guides=None, panel=None,
                        projects=None, save_dir=None) -> dict:
    """Like grow_due(), but every helper ask of the pass is saved in save_dir.
    A root behind its local origin/main ref runs nothing (word `behind`)."""
    import datetime
    from umwayi import goalgrow, goaltree, growtools, treegrow
    from umwayi.errors import ConfigError, UsageError
    root = Path(base)
    today = when or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")

    def _say(word, text):
        line = f"{text} Nothing was started."
        out(line)
        return {"ran": False, "word": word, "line": line, "found": None, "source": ""}

    dest = _resolve_save_dir(root, save_dir)
    allowed, refused = growtools.save_asks_allowed(root, today)
    if not allowed:
        line = refused
        out(line)
        return {"ran": False, "word": "refused", "line": line, "found": None, "source": ""}
    dir_error = growtools.check_save_dir(root, str(dest))
    if dir_error is not None:
        out(dir_error)
        return {"ran": False, "word": "refused", "line": dir_error, "found": None, "source": ""}
    sink = growtools.SaveAsks(dest, today)
    sink.finalize()  # the folder and an empty index exist even when no pass runs below
    count = growtools.behind_count(root)
    if count is not None:
        line = growtools.behind_line(count)
        out(line)
        return {"ran": False, "word": "behind", "line": line, "found": None, "source": ""}
    try:
        current_module(read(root))
    except MainGoalError as e:
        line = f"No: {e}. Nothing was started."
        out(line)
        return {"ran": False, "word": "refused", "line": line, "found": None, "source": ""}
    try:
        tree = goaltree.read(root)
    except Exception:  # noqa: BLE001 closed: a tree out of shape is no tree to grow
        tree = None
    moved = _advance_hook(root, today, tree, out)  # G-0682a: a done module moves on
    if moved:
        return moved
    if tree is None:
        return _say("no_tree", "Main goal: no goal tree yet.")
    try:
        nodes = tree.get("nodes", [])
        open_leaves = [] if len(nodes) <= 1 else [n for n in goaltree.leaves(tree) if n.get("state") != "done"]
    except Exception:  # noqa: BLE001 closed: a tree that cannot be listed is no tree to grow
        return _say("no_tree", "Main goal: the goal tree could not be read.")
    if open_leaves:
        return _say("open_leaves", "Main goal: the goal tree still has open leaves.")
    try:
        unreadable = goalgrow._state_unreadable(root)
    except Exception:  # noqa: BLE001 closed: any doubt means the cap cannot be trusted
        unreadable = True
    if unreadable:
        line = "Main goal: grow --auto refused: the grow state could not be read. Nothing was started."
        out(line)
        return {"ran": False, "word": "unreadable", "line": line, "found": None}
    try:
        state = goalgrow.load_state(root)
    except Exception:  # noqa: BLE001 closed: the state was just checked readable; any remnant reads as fresh
        state = {"day": "", "asked_today": 0, "calls_today": 0}
    paused = goalgrow.limits_pause(None, today) is not None  # G-0421: the owner pauses the limits while testing: counted, not enforced
    if state.get("day") == today and state.get("asked_today", 0) >= goalgrow.DEFAULT_MAX_PER_DAY \
            and not goalgrow.has_checkpoint(state) and not paused:  # G-0416: a pass that continues a checkpoint still runs, the day cap on calls holds
        return _say("bound", "Main goal: the grow day bound is used.")
    if state.get("day") == today and state.get("calls_today", 0) >= goalgrow.MAX_CALLS_PER_DAY and not paused:
        made = state.get("calls_today", 0)
        line = "Main goal: grow --auto asked %d of %d helper calls today." % (made, goalgrow.MAX_CALLS_PER_DAY)
        out(line)
        return {"ran": False, "word": "calls", "line": line, "found": None}
    guide_list, panel_names, source = _resolve_auto(root, guides, panel, projects)
    guide = next((g for g in guide_list if isinstance(g, str) and g), None)
    judges = None
    if guide is not None and panel_names:
        from deploy import shadow
        seed = hashlib.sha256(f"{today}|grow".encode("utf-8")).hexdigest()[:32]
        try:
            judges = list(shadow.judges_for(guide, shadow.judge_roster(root, panel_names), seed, "grow", root=str(root)).judges)  # G-0713a
        except Exception:  # noqa: BLE001 closed: no seatable pair means no triple
            judges = None
    if guide is None or not judges or not treegrow.distinct(guide, judges):
        return _say("no_triple", "Main goal: no guide and two judges can be taken from the project's panel.")
    collected = []
    try:
        found = _grow_recorded(root, guide, judges, today, run=run, out=collected.append, sink=sink)
    except (UsageError, ConfigError) as e:
        line = f"umwayi: error: {e}"
        out(line)
        return {"ran": True, "word": "error", "line": line, "found": None, "source": source}
    except ValueError as e:
        line = f"{e}"
        out(line)
        return {"ran": True, "word": "refused", "line": line, "found": None, "source": source}
    for line in collected:
        out(line)
    summary = " ".join(str(found.get("line") or "").split())
    stopped = found.get("stopped") or ""
    if stopped == "locked":
        from umwayi import fsutil as _fsutil
        out(_fsutil.LOCK_BUSY_TEXT)
        return {"ran": True, "word": stopped, "line": _fsutil.LOCK_BUSY_TEXT, "found": found, "source": source}
    if stopped in ("", "same"):
        line = (f"Main goal: a grow pass ran (guide {guide}, judges {judges[0]},{judges[1]}) from {source}: "
                f"{summary or 'the tree grew.'}")
        out(line)
        return {"ran": True, "word": "", "line": line, "found": found, "source": source}
    if stopped == "calls":
        try:
            after = goalgrow.load_state(root)
            made = after.get("calls_today", 0) if after.get("day") == today else 0
        except Exception:  # noqa: BLE001 closed: an unreadable state still names the cap
            made = goalgrow.MAX_CALLS_PER_DAY
        line = "Main goal: grow --auto asked %d of %d helper calls today." % (made, goalgrow.MAX_CALLS_PER_DAY)
        out(line)
        return {"ran": True, "word": stopped, "line": line, "found": found}
    line = f"Main goal: the grow pass stopped ({stopped}) from {source}."
    out(line)
    return {"ran": True, "word": stopped, "line": line, "found": found, "source": source}


def _main_grow(args, out=print, today=None, run=None) -> int:
    """The `grow` command: one real grow pass outside the core, with the argument style of the talk command.

    Fixed flags, 64 with the usage line when they are not in shape. With --dry-run, prints the same dry run
    text the core prints and starts nobody. Else the named agents must exist in the root's agents.yaml (64
    with the agents error when not), and a bad name set is refused with the fixed line (2, nothing asked and
    nothing written). --save-asks saves every helper ask of the pass. --fresh backs the tree and grow state
    up and resets them before the pass; manual use only. The root is the current folder."""
    from umwayi.errors import ConfigError, UsageError
    usage = ("usage: python3 -m deploy.maingoal grow (--guide NAME --judges A,B [--max-asks N] "
             "[--proven-all] [--dry-run] [--save-asks DIR] [--fresh] | --auto [--guides A,B] [--panel A,B,C] "
             "[--projects FILE] [--save-asks DIR])")
    guide, judges_arg, max_asks, dry, proven_all, auto = None, None, 32, False, False, False
    guides_arg, panel_arg, projects_arg, save_arg, fresh = None, None, None, None, False
    seen = set()
    i = 0
    while i < len(args):
        flag = args[i]
        if flag in ("--guides", "--panel", "--projects", "--save-asks") and flag not in seen and i + 1 < len(args):
            seen.add(flag)
            value = args[i + 1]
            if flag == "--guides":
                guides_arg = value
            elif flag == "--panel":
                panel_arg = value
            elif flag == "--projects":
                projects_arg = value
            else:
                save_arg = value
            i += 2
        elif flag in ("--guide", "--judges", "--max-asks") and flag not in seen and i + 1 < len(args):
            seen.add(flag)
            value = args[i + 1]
            if flag == "--guide":
                guide = value
            elif flag == "--judges":
                judges_arg = value
            else:
                try:
                    max_asks = int(value, 10)
                except ValueError:
                    out(usage)
                    return 64
            i += 2
        elif flag in ("--dry-run", "--proven-all", "--auto", "--fresh") and flag not in seen:
            seen.add(flag)
            if flag == "--dry-run":
                dry = True
            elif flag == "--proven-all":
                proven_all = True
            elif flag == "--auto":
                auto = True
            else:
                fresh = True
            i += 1
        else:
            out(usage)
            return 64
    root = Path.cwd()
    if auto:
        if guide is not None or judges_arg is not None or max_asks != 32 or dry or proven_all or fresh:
            out(usage)
            return 64
        return _main_auto(out=out, today=today, run=run, guides=guides_arg, panel=panel_arg,
                          projects=projects_arg, save_asks=save_arg)
    if guides_arg is not None or panel_arg is not None or projects_arg is not None:
        out(usage)
        return 64
    if dry:
        if save_arg is not None or fresh:
            out(usage)
            return 64
        from umwayi import goalgrow
        for line in goalgrow.dry_run(root):
            out(line)
        return 0
    if not guide or not judges_arg:
        out(usage)
        return 64
    from umwayi import treegrow
    judges = treegrow.parse_judges(judges_arg)
    if today is None:
        import datetime
        today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    if fresh:
        if _do_fresh(root, today, out) != 0:
            return 2
    _print_behind(root, out, say_unknown=False)
    if save_arg is None:
        try:
            found = grow(root, guide, judges, today, max_asks=max_asks, run=run, out=out,
                         proven_all=proven_all)
        except (UsageError, ConfigError) as e:
            out(f"umwayi: error: {e}")
            return 64
        except ValueError as e:
            out(f"{e}")
            return 2
        _say_unknown(root, out)
        if found.get("stopped") not in ("", "same"):
            return 2
        return 0
    dest = _check_save_asks(root, today, save_arg, out)
    if dest is None:
        return 2
    from umwayi import growtools as _gtsave
    try:
        found = _grow_recorded(root, guide, judges, today, max_asks=max_asks, run=run, out=out,
                               proven_all=proven_all, sink=_gtsave.SaveAsks(dest, today))
    except (UsageError, ConfigError) as e:
        out(f"umwayi: error: {e}")
        return 64
    except ValueError as e:
        out(f"{e}")
        return 2
    _say_unknown(root, out)
    if found.get("stopped") not in ("", "same"):
        return 2
    return 0


def _project_panel(root, path=None) -> tuple:
    """The panel names of the projects file's project whose root is this root, or (). `path` names the file to
    read; None reads the default projects file. Never raises: without a readable projects file, or no project at
    this root, there is no panel to take."""
    try:
        from deploy import projects
        base = Path(root).resolve()
        for p in projects.load(path or projects.FILE):
            if Path(p.root).resolve() == base:
                return tuple(p.panel)
    except Exception:  # noqa: BLE001 closed: no readable project means no panel
        pass
    return ()


def _project_guides(root) -> tuple:
    """The guide names to plan with: the UMWAYI_GUIDES list first (the driver sets it from the project's guides),
    else the guide of the newest goal that names one. Never raises: without either there is no guide to take."""
    try:
        names = [n for n in (os.environ.get("UMWAYI_GUIDES") or "").split(",") if n]
        if names:
            return tuple(names)
    except Exception:  # noqa: BLE001 closed: an unreadable environment names no guide
        pass
    try:
        from umwayi import goalstate as gs
        for name in reversed(gs.list_goals(root)):
            guide = gs.read_goal(root, name).get("guide")
            if isinstance(guide, str) and guide:
                return (guide,)
    except Exception:  # noqa: BLE001 closed: unreadable goal records name no guide
        pass
    return ()


BACK_REVETS = 3  # G-0695a: a leaf sent back is vetted again at most this many times (SQS maxReceiveCount, Job backoffLimit)
BACK_FILE = ".umwayi/back-revets.json"
BACK_PASS_LINE = ("Main goal: %d back leaf(s) go through goal creation now (refine or split, then the judges) while %d other leaf(s) are still "
                  "queued or building (shadow mode, no user).")  # G-0705g (E37-04, E36-14)


def _back_counts(base) -> dict:
    """The re-vet count of each leaf id, from BACK_FILE. Never raises; a bad file reads as no counts."""
    try:
        data = json.loads((Path(base) / BACK_FILE).read_text(encoding="utf-8"))
        return {k: v for k, v in data.items() if isinstance(k, str) and isinstance(v, int)}
    except Exception:  # noqa: BLE001 closed: no readable file means nothing counted yet
        return {}


def _back_bump(base, ids) -> None:
    """Count one more re-vet for each id. Never raises."""
    try:
        from umwayi import fsutil
        counts = _back_counts(base)
        for leaf_id in ids:
            counts[leaf_id] = counts.get(leaf_id, 0) + 1
        fsutil.atomic_write(Path(base) / BACK_FILE, json.dumps(counts, sort_keys=True).encode("utf-8"))
    except Exception:  # noqa: BLE001 closed: a count that cannot be saved only costs one more try
        pass


def _back_gate(base, tree, open_leaves, today, out):
    """G-0695a: in shadow mode no person answers for a leaf sent back, so when every open leaf is done or `back` (none vetted, queued,
    building or draft) the grow pass may run and vet the back leaves again. Returns (open_leaves that still block, ids to count).
    A leaf already vetted BACK_REVETS times is dropped from the tree and a queue task row names it. The old queue rows of the
    others are closed so `treedraw` can draw the re-vetted leaf."""
    backs = [n for n in open_leaves if n.get("state") == "back"]
    others = [n for n in open_leaves if n.get("state") != "back"]
    if not backs:
        return open_leaves, []
    open_leaves = backs  # G-0705g (E37-04, E36-14): the back leaves are handled even while other leaves are queued or building; `others` still block a whole pass
    from umwayi import fsutil, goalgrow, goaltree, taskqueue
    from umwayi.goaldraw import node_of
    counts = _back_counts(base)
    try:
        rows = taskqueue.open_tasks(base)
        with fsutil.file_lock(goaltree.lock_path(base)):
            live = goaltree.read(base)
            keep = []
            for leaf in open_leaves:
                leaf_id = leaf["id"]
                for row in rows:
                    if node_of(row.recommendation) == leaf_id or node_of(row.title) == leaf_id:
                        taskqueue.close(base, row.id, today, reason="leaf_sent_back")
                if counts.get(leaf_id, 0) < BACK_REVETS:
                    keep.append(leaf_id)
                    out(f"Main goal: leaf {leaf_id} was sent back; the grow pass vets it again (try {counts.get(leaf_id, 0) + 1} of {BACK_REVETS}).")
                    continue
                live = goalgrow._drop(live, leaf_id)
                title = " ".join(str(leaf.get("title") or leaf_id).replace("|", " ").split())[:100]
                row, _added = taskqueue.add_once(
                    base, "task", f"Stuck leaf {leaf_id}: {title}",
                    f"The leaf was sent back and vetted again {BACK_REVETS} times and was closed as stuck. Plan it again with a smaller aim.", today)
                out(f"Main goal: leaf {leaf_id} was sent back {BACK_REVETS} times and is closed as stuck (queue row {row.id}).")
            goaltree.write(base, live)
        return others, keep
    except Exception:  # noqa: BLE001 closed: any doubt keeps the wait, as before
        return others + open_leaves, []


def _vetted_again_lines(base, ids, out) -> None:
    """G-0702c (E36-14): one fixed line for each sent back leaf after the grow pass, so the log shows what the pass did with it: it
    left `back` (vetted again, with its count) or it is still back (a later pass tries again). Never raises."""
    if not ids:
        return
    try:
        from umwayi import goaltree
        counts = _back_counts(base)
        states = {n["id"]: n.get("state") for n in goaltree.read(base)["nodes"]}
        for leaf_id in ids:
            n = counts.get(leaf_id, 0)
            if leaf_id not in states:
                out(f"Main goal: leaf {leaf_id} was split or dropped by the pass (vet count {n} of {BACK_REVETS}).")
            elif states[leaf_id] == "back":
                out(f"Main goal: leaf {leaf_id} is still back after the pass (vet count {n} of {BACK_REVETS}); the next pass vets it again.")
            else:
                out(f"Main goal: leaf {leaf_id} vetted again (count {n} of {BACK_REVETS}), now {states[leaf_id]}.")
    except Exception:  # noqa: BLE001 closed: a line that cannot be made costs only the line
        pass


def grow_due(root, when=None, run=None, out=print, guides=None, panel=None, projects=None, make_tree=False) -> dict:
    """Auto-6, step C: decide whether a grow pass runs now, and run it. Prints exactly one line.

    `root` holds the main goal file; the root is the current folder for the command. `when` is the day
    (UTC today when not given); `run(root, agent, prompt)` is the helper path, None meaning the same path the talk
    uses. `guides` and `panel` name the project's guides and panel for a test or for the `--guides` and `--panel`
    flags (a string is split on commas); `projects` names a projects file as `--projects` does. When not given,
    each setting is read from the root itself, first non empty answer wins: the flags, the environment
    (UMWAYI_GUIDES and UMWAYI_PANEL), the projects file named by `--projects` or UMWAYI_PROJECTS, the default
    projects file, then the root's own agents.yaml (see `_resolve_auto`).

    A pass runs only when (a) a tree exists, (b) it has no open leaf (every leaf done, or the tree has only its
    root), (c) the grow day bounds are not used (readable asks and helper calls), and (d) the guide and two judges
    can be taken from the project's panel: three different names the project's rules allow, seated by the panel rules
    (`shadow.judges_for`). The current module is read first: a refused module never starts. Otherwise one line says
    why and nothing runs. The helper call cap refuses with the fixed word `calls` and a line that states the numbers.
    An unreadable grow state file refuses with the word `unreadable`: the cap cannot be trusted, so no pass runs.

    When a pass runs, the printed line names the source of its settings with one fixed word (`flags`, `env`,
    `projects` or `agents`). Returns {"ran": whether a pass ran, "word": the fixed reason when none ran
    ("" when one ran), "line": the printed line, "found": the grow summary or None, "source": the fixed source
    word, "" when no triple was seated}. The two helper call cap lines keep no source word and no "source" key.

    `make_tree` (G-0672q, Q-1316): with no tree yet, the pass still runs, and the grow pass makes the tree's root for the
    current module itself (umwayi/goalgrow.py). Without it a missing tree is `no_tree`, as before. The driver passes it in
    shadow mode, where no owner runs `grow` by hand, so a module becomes goals with no heading written by a person."""
    import datetime
    from umwayi import goalgrow, goaltree, treegrow
    from umwayi.errors import ConfigError, UsageError
    base = Path(root)
    today = when or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")

    def _say(word, text):
        line = f"{text} Nothing was started."
        out(line)
        return {"ran": False, "word": word, "line": line, "found": None, "source": ""}

    try:
        current_module(read(base))  # refused here, before anything runs, so a bad module spends nothing
    except MainGoalError as e:
        line = f"No: {e}. Nothing was started."
        out(line)
        return {"ran": False, "word": "refused", "line": line, "found": None, "source": ""}
    try:
        tree = goaltree.read(base)
    except Exception:  # noqa: BLE001 closed: a tree out of shape is no tree to grow
        tree = None
    moved = _advance_hook(base, today, tree, out)  # G-0682a: a done module moves on
    if moved:
        return moved
    if tree is None and not make_tree:
        return _say("no_tree", "Main goal: no goal tree yet.")
    try:
        nodes = tree.get("nodes", []) if tree is not None else []
        open_leaves = [] if len(nodes) <= 1 else [n for n in goaltree.leaves(tree) if n.get("state") != "done"]
    except Exception:  # noqa: BLE001 closed: a tree that cannot be listed is no tree to grow
        return _say("no_tree", "Main goal: the goal tree could not be read.")
    back_ids = []
    if open_leaves and make_tree:  # G-0695a: shadow mode only; outside it the owner decides for a leaf sent back
        open_leaves, back_ids = _back_gate(base, tree, open_leaves, today, out)
    back_only = bool(open_leaves) and bool(back_ids)  # G-0705g: the gate kept back leaves and other leaves are in flight: only the back leaves are passed
    if open_leaves and not back_only:
        return _say("open_leaves", "Main goal: the goal tree still has open leaves.")
    if back_only:
        out(BACK_PASS_LINE % (len(back_ids), len(open_leaves)))
    try:
        unreadable = goalgrow._state_unreadable(base)
    except Exception:  # noqa: BLE001 closed: any doubt means the cap cannot be trusted
        unreadable = True
    if unreadable:
        line = "Main goal: grow --auto refused: the grow state could not be read. Nothing was started."
        out(line)
        return {"ran": False, "word": "unreadable", "line": line, "found": None}
    try:
        state = goalgrow.load_state(base)
    except Exception:  # noqa: BLE001 closed: the state was just checked readable; any remnant reads as fresh
        state = {"day": "", "asked_today": 0, "calls_today": 0}
    paused = goalgrow.limits_pause(None, today) is not None  # G-0421: the owner pauses the limits while testing: counted, not enforced
    if state.get("day") == today and state.get("asked_today", 0) >= goalgrow.DEFAULT_MAX_PER_DAY and not back_only \
            and not goalgrow.has_checkpoint(state) and not paused:  # G-0416: a pass that continues a checkpoint still runs, the day cap on calls holds
        return _say("bound", "Main goal: the grow day bound is used.")
    if state.get("day") == today and state.get("calls_today", 0) >= goalgrow.MAX_CALLS_PER_DAY and not paused:
        made = state.get("calls_today", 0)
        line = "Main goal: grow --auto asked %d of %d helper calls today." % (made, goalgrow.MAX_CALLS_PER_DAY)
        out(line)
        return {"ran": False, "word": "calls", "line": line, "found": None}
    guide_list, panel_names, source = _resolve_auto(base, guides, panel, projects)
    guide = next((g for g in guide_list if isinstance(g, str) and g), None)
    judges = None
    if guide is not None and panel_names:
        from deploy import shadow
        seed = hashlib.sha256(f"{today}|grow".encode("utf-8")).hexdigest()[:32]
        try:
            judges = list(shadow.judges_for(guide, shadow.judge_roster(base, panel_names), seed, "grow", root=str(base)).judges)  # G-0713a
        except Exception:  # noqa: BLE001 closed: no seatable pair means no triple
            judges = None
    if guide is None or not judges or not treegrow.distinct(guide, judges):
        return _say("no_triple", "Main goal: no guide and two judges can be taken from the project's panel.")
    collected = []
    try:
        found = grow(base, guide, judges, today, run=run, out=collected.append, **({"back_only": True} if back_only else {}))
    except (UsageError, ConfigError) as e:
        line = f"umwayi: error: {e}"
        out(line)
        return {"ran": True, "word": "error", "line": line, "found": None, "source": source}
    except ValueError as e:
        line = f"{e}"
        out(line)
        return {"ran": True, "word": "refused", "line": line, "found": None, "source": source}
    summary = " ".join(str(found.get("line") or "").split())
    stopped = found.get("stopped") or ""
    if stopped == "locked":
        from umwayi import fsutil as _fsutil
        out(_fsutil.LOCK_BUSY_TEXT)
        return {"ran": True, "word": stopped, "line": _fsutil.LOCK_BUSY_TEXT, "found": found, "source": source}
    if stopped in ("", "same"):
        _back_bump(base, back_ids)
        _vetted_again_lines(base, back_ids, out)
        line = (f"Main goal: a grow pass ran (guide {guide}, judges {judges[0]},{judges[1]}) from {source}: "
                f"{summary or 'the tree grew.'}")
        out(line)
        return {"ran": True, "word": "", "line": line, "found": found, "source": source}
    if stopped == "calls":
        try:
            after = goalgrow.load_state(base)
            made = after.get("calls_today", 0) if after.get("day") == today else 0
        except Exception:  # noqa: BLE001 closed: an unreadable state still names the cap
            made = goalgrow.MAX_CALLS_PER_DAY
        line = "Main goal: grow --auto asked %d of %d helper calls today." % (made, goalgrow.MAX_CALLS_PER_DAY)
        out(line)
        return {"ran": True, "word": stopped, "line": line, "found": found}
    line = f"Main goal: the grow pass stopped ({stopped}) from {source}."
    out(line)
    return {"ran": True, "word": stopped, "line": line, "found": found, "source": source}


def _main_auto(out=print, today=None, run=None, guides=None, panel=None, projects=None,
               save_asks=None) -> int:
    """The `grow --auto` command: `grow_due` decides and prints one line; the exit mirrors a named pass (2 when the
    pass was refused or stopped, 64 on an unusable value, else 0, including when nothing was due). The root is the
    current folder. `guides`, `panel` and `projects` carry the `--guides`, `--panel` and `--projects` flags.
    With `save_asks` the pass is recorded and a root behind origin/main runs nothing (word `behind`)."""
    import datetime
    root = Path.cwd()
    if today is None:
        today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    if save_asks is not None:
        result = _grow_due_recorded(root, when=today, run=run, out=out, guides=guides, panel=panel,
                                    projects=projects, save_dir=save_asks)
    else:
        from umwayi import growtools as _gtb
        count = _gtb.behind_count(root)
        if count is not None:
            line = _gtb.behind_line(count)
            out(line)
            return 0
        result = grow_due(root, when=today, run=run, out=out, guides=guides, panel=panel, projects=projects)
    if not result["ran"]:
        return 2 if result["word"] == "refused" else 0
    if result["found"] is None:
        return 2 if result["word"] in ("refused", "error") else 0
    return 0 if result["found"].get("stopped") in ("", "same") else 2


def _split_names(value) -> list:
    """Agent names from a comma string or a sequence: stripped, non empty, in order. Never raises."""
    try:
        parts = value.split(",") if isinstance(value, str) else list(value or ())
    except Exception:  # noqa: BLE001 closed: an unreadable value names nobody
        return []
    return [n.strip() for n in parts if isinstance(n, str) and n.strip()]


def _project_entry(root, path=None):
    """The projects file's project whose root is this root, or None. `path` names the file; None reads the
    default projects file. Never raises."""
    try:
        from deploy import projects
        base = Path(root).resolve()
        for p in projects.load(path or projects.FILE):
            if Path(p.root).resolve() == base:
                return p
    except Exception:  # noqa: BLE001 closed: no readable project means no entry
        pass
    return None


def _project_file_guides(root, path=None) -> tuple:
    """The guide names of the projects file's project at this root, or (). Never raises."""
    try:
        entry = _project_entry(root, path)
        if entry is not None:
            return tuple(n for n in entry.guides if isinstance(n, str) and n)
    except Exception:  # noqa: BLE001 closed: no readable project means no guide
        pass
    return ()


def _agents_fallback(root) -> tuple:
    """(guides, panel) from the root's own agents.yaml, read with the agents module, names only: the panel is
    at most ten agents in file order with at least two platforms (the first agent of each platform in file
    order, then fill in file order to ten), of the panel helpers only, so the panel rules accept it. The
    guides hold the first claude-code agent of the panel, else the first agent of the panel. ((), ()) when
    the file cannot be read or no such panel can be seated. Never raises."""
    try:
        from umwayi import agents
        from umwayi import panel as _panel
        found = agents.load(Path(root))
    except Exception:  # noqa: BLE001 closed: no readable agents file means no fallback
        return (), ()
    try:
        ordered = []
        seen = set()
        for a in found:
            name = getattr(a, "name", None)
            plat = getattr(a, "platform", None)
            if not isinstance(name, str) or not name or name in seen:
                continue
            if plat not in _panel.PANEL_PLATFORMS:
                continue
            try:
                if _panel._NAME.fullmatch(name) is None:
                    continue
            except Exception:  # noqa: BLE001 closed: a name that cannot be checked is not seated
                continue
            ordered.append(a)
            seen.add(name)
        if not ordered:
            return (), ()
        plats_in_order = []
        for a in ordered:
            if a.platform not in plats_in_order:
                plats_in_order.append(a.platform)
        by_first = {}
        for a in ordered:
            if a.platform not in by_first:
                by_first[a.platform] = a
        picked = []
        picked_names = set()
        for plat in plats_in_order:
            a = by_first[plat]
            picked.append(a)
            picked_names.add(a.name)
        for a in ordered:
            if len(picked) >= _panel.MAX_PANEL:
                break
            if a.name in picked_names:
                continue
            picked.append(a)
            picked_names.add(a.name)
        if len({a.platform for a in picked}) < 2:
            return (), ()
        if not (_panel.MIN_PANEL <= len(picked) <= _panel.MAX_PANEL):
            return (), ()
        names = tuple(a.name for a in picked)
        for a in picked:
            if a.platform == "claude-code":
                return (a.name,), names
        return (picked[0].name,), names
    except Exception:  # noqa: BLE001 closed: an odd record means no fallback
        return (), ()


def _goal_record_guide(root) -> tuple:
    """The guide of the newest goal that names one, or (). The kept back-compat tail of `_project_guides`,
    counted as the `projects` source. Never raises."""
    try:
        from umwayi import goalstate as gs
        for name in reversed(gs.list_goals(root)):
            guide = gs.read_goal(root, name).get("guide")
            if isinstance(guide, str) and guide:
                return (guide,)
    except Exception:  # noqa: BLE001 closed: unreadable goal records name no guide
        pass
    return ()


def _resolve_auto(root, guides, panel, projects) -> tuple:
    """(guide_list, panel_list, source) for `grow_due`: each setting from the first source with a non empty
    answer, in order: the flags (the `guides` and `panel` arguments), the environment (UMWAYI_GUIDES and
    UMWAYI_PANEL), the projects file named by `--projects` or UMWAYI_PROJECTS, the default projects file,
    then the root's own agents.yaml. A flags value that splits to nothing falls through like any empty
    answer. The source is one fixed word (`flags`, `env`, `projects`, `agents`): the later of the two
    settings' sources, that is how far down the list the triple had to go to be complete. "" when either
    setting is empty. The guides of a projects file are its project's guides; the goal records' guide is
    kept after them and counts as `projects`. Never raises."""
    try:
        base = Path(root)
        flag_guides = _split_names(guides) if guides is not None else []
        flag_panel = _split_names(panel) if panel is not None else []
        named = None
        if isinstance(projects, os.PathLike):
            projects = os.fspath(projects)
        if isinstance(projects, str) and projects.strip():
            named = projects.strip()
        if named is None:
            env_file = os.environ.get("UMWAYI_PROJECTS") or ""
            if isinstance(env_file, str) and env_file.strip():
                named = env_file.strip()
        env_guides = _split_names(os.environ.get("UMWAYI_GUIDES") or "")
        env_panel = _split_names(os.environ.get("UMWAYI_PANEL") or "")
        if flag_guides:
            guide_list, guide_level = list(flag_guides), 0
        elif env_guides:
            guide_list, guide_level = list(env_guides), 1
        else:
            guide_list, guide_level = [], -1
            if named:
                file_guides = list(_project_file_guides(base, named))
                if file_guides:
                    guide_list, guide_level = file_guides, 2
            if not guide_list:
                file_guides = list(_project_file_guides(base))
                if file_guides:
                    guide_list, guide_level = file_guides, 2
            if not guide_list:
                record = list(_goal_record_guide(base))
                if record:
                    guide_list, guide_level = record, 2
            if not guide_list:
                fell_guides, _fell_panel = _agents_fallback(base)
                if fell_guides:
                    guide_list, guide_level = list(fell_guides), 3
        if flag_panel:
            panel_list, panel_level = list(flag_panel), 0
        elif env_panel:
            panel_list, panel_level = list(env_panel), 1
        else:
            panel_list, panel_level = [], -1
            if named:
                file_panel = list(_project_panel(base, named))
                if file_panel:
                    panel_list, panel_level = file_panel, 2
            if not panel_list:
                file_panel = list(_project_panel(base))
                if file_panel:
                    panel_list, panel_level = file_panel, 2
            if not panel_list:
                _fell_guides, fell_panel = _agents_fallback(base)
                if fell_panel:
                    panel_list, panel_level = list(fell_panel), 3
        try:
            from umwayi import agents as _agents
            from umwayi import units as _units
            import datetime as _dt
            _today = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d")
            try:
                _public = _units.load(base, _today).public is True
            except Exception:  # noqa: BLE001 closed: any doubt reads as not public
                _public = False
            if not _public and guide_list:
                try:
                    _found = _agents.load(base)
                    _by_name = {a.name: a.platform for a in _found}
                    guide_list = [g for g in guide_list
                                  if not (isinstance(g, str) and _by_name.get(g) == "muse")]
                except Exception:  # noqa: BLE001 closed: an unreadable agents file proves no guide absent
                    try:
                        _agents_present = os.path.lexists(
                            os.fspath(_agents.agents_path(base, None)))
                    except Exception:  # noqa: BLE001 closed: any doubt drops
                        _agents_present = True
                    if _agents_present:
                        guide_list = []
                    # absent keeps the old default: seat by name alone, like an
                    # absent project file keeps the excerpt default (G-0302)
        except Exception:  # noqa: BLE001 closed: a seating check that cannot run seats nothing new
            pass
        if not guide_list or not panel_list:
            return guide_list, panel_list, ""
        return guide_list, panel_list, ("flags", "env", "projects", "agents")[max(guide_level, panel_level)]
    except Exception:  # noqa: BLE001 closed: resolution never breaks a due check
        return [], [], ""


GROW_EVERY_S = 900        # `keep`: seconds between two rounds
MIN_GROW_EVERY_S, MAX_GROW_EVERY_S = 60, 86400
GROW_STOP_NAME = "grow-stop"          # `.umwayi/grow-stop`: when set, the runner ends
GROW_LOCK_NAME = "grow-runner.lock"   # `.umwayi/grow-runner.lock`: the runner's pid
MAX_ROUND_FAILS = 20      # failed rounds in a row that end the runner
GROW_BUSY_LINE = "Main goal: a grow runner is already going. Nothing was started."
GROW_FAILS_LINE = "Main goal: the grow runner ends after 20 failed rounds in a row."


def _pid_alive(pid) -> bool:
    """True when a process with this pid exists. Never raises: what cannot be told counts as dead, except a
    process that refuses the signal, which is alive."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except Exception:  # noqa: BLE001 closed: an unusable pid is no live process
        return False
    return True


def _lock_pid(path) -> int | None:
    """The pid the lock file holds, or None when it holds none. Never raises."""
    try:
        text = Path(path).read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return None
    try:
        pid = int(text, 10)
    except ValueError:
        return None
    return pid if pid > 0 else None


def _take_grow_lock(path) -> str:
    """Take the runner lock file: write this process's pid through an atomic write. One fixed word: `fresh`
    (no lock was there), `stale` (a lock with no live pid was taken over, or this process's own leftover),
    `busy` (a live pid holds it) or `denied` (the lock cannot be written, so no runner goes). Never raises."""
    from umwayi.fsutil import atomic_write
    try:
        held = _lock_pid(path)
    except Exception:  # noqa: BLE001 closed: an unreadable lock is taken over
        held = None
    if held is not None and held != os.getpid() and _pid_alive(held):
        return "busy"
    if held is None:
        try:
            word = "stale" if Path(path).exists() else "fresh"
        except OSError:
            word = "fresh"
    else:
        word = "stale"
    try:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        atomic_write(Path(path), ("%d\n" % os.getpid()).encode("ascii"))
    except OSError:
        return "denied"
    return word


def _drop_grow_lock(path) -> None:
    """Remove the runner lock file when it still holds this process's pid. Never raises."""
    try:
        if _lock_pid(path) == os.getpid():
            Path(path).unlink()
    except OSError:
        pass


def keep(root, every=GROW_EVERY_S, rounds=None, out=print, sleep=None, due=None,
         run=None, save_asks=None) -> int:
    """The grow runner: each round calls `grow_due` once and prints its one line, then sleeps `every` seconds,
    until the stop file `.umwayi/grow-stop` is set or `rounds` rounds ran. No idle gate: grow reads files and
    asks helpers; it never touches the loop's worktrees.

    `root` is the project root; `every` is between 60 and 86400 (a ValueError names the bounds); `rounds`
    bounds the run for a test. `sleep` and `due` are seams for a test: `due` is called with no arguments
    each round and defaults to `grow_due` on the root (`run` carries the helper path to that default).
    With `save_asks` each round is recorded in `save_asks/round-N`; a root behind its local origin/main
    ref runs no pass that round. `save_asks` refuses on a private root like the grow command. The stop file
    is checked before each round and every second of the sleep. One runner at a time holds
    `.umwayi/grow-runner.lock`: a second runner refuses with one fixed line and exit 0, a stale lock is
    taken over. A round that raises is printed and the loop goes on; 20 failed rounds in a row end the
    runner with a fixed line. Returns the exit code."""
    import time
    base = Path(root)
    nap = time.sleep if sleep is None else sleep
    if not isinstance(every, int) or isinstance(every, bool) \
            or not MIN_GROW_EVERY_S <= every <= MAX_GROW_EVERY_S:
        raise ValueError(f"--every is a whole number from {MIN_GROW_EVERY_S} to {MAX_GROW_EVERY_S}")
    if rounds is not None and (not isinstance(rounds, int) or isinstance(rounds, bool) or rounds < 1):
        raise ValueError("--rounds is a whole number of at least 1")
    if save_asks is not None:
        import datetime as _dtk
        from umwayi import growtools as _gtk
        _todayk = _dtk.datetime.now(_dtk.timezone.utc).strftime("%Y-%m-%d")
        _k_ok, _k_line = _gtk.save_asks_allowed(base, _todayk)
        if not _k_ok:
            out(_k_line)
            return 2
        _k_err = _gtk.check_save_dir(base, str(_resolve_save_dir(base, save_asks)))
        if _k_err is not None:
            out(_k_err)
            return 2
        try:
            _resolve_save_dir(base, save_asks).mkdir(parents=True, exist_ok=True)
        except OSError:
            out("Main goal: --save-asks is refused: DIR could not be made.")
            return 2
    stop_path = base / ".umwayi" / GROW_STOP_NAME
    lock_path = base / ".umwayi" / GROW_LOCK_NAME
    taken = _take_grow_lock(lock_path)
    if taken == "busy":
        out(GROW_BUSY_LINE)
        return 0
    if taken == "denied":
        out("Main goal: the grow runner lock could not be written. Nothing was started.")
        return 2
    if taken == "stale":
        out("Main goal: the grow runner takes over a stale lock.")
    run_due = due if due is not None else (lambda: grow_due(base, run=run, out=out))
    fails, made = 0, 0
    try:
        while True:
            if stop_path.exists():
                out("Main goal: the grow runner stops: the stop file is set.")
                return 0
            made += 1
            try:
                from umwayi import goalgrow as _gg
                import datetime as _dt
                _today = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%d")
                try:
                    _st = _gg.load_state(base)
                except Exception:  # noqa: BLE001 closed: an unreadable state reads as fresh
                    _st = {}
                if isinstance(_st, dict) and _st.get("day") == _today:
                    _calls, _asks = _st.get("calls_today", 0), _st.get("asked_today", 0)
                else:
                    _calls, _asks = 0, 0
                try:
                    _calls = int(_calls)
                except Exception:  # noqa: BLE001 closed: a bad count reads as zero
                    _calls = 0
                try:
                    _asks = int(_asks)
                except Exception:  # noqa: BLE001 closed: a bad count reads as zero
                    _asks = 0
                out(f"Main goal: grow runner round {made}: calls used {_calls} of "
                    f"{_gg.MAX_CALLS_PER_DAY}, asks used {_asks} of {_gg.DEFAULT_MAX_PER_DAY}.")
            except Exception:  # noqa: BLE001 the round line never stops the runner
                pass
            try:
                _behind_round = None
                from umwayi import growtools as _gtr
                try:
                    _behind_round = _gtr.behind_count(base)
                except Exception:  # noqa: BLE001 a check that cannot run still runs the pass, and says so
                    _behind_round = None
                    out("Main goal: the behind check could not run. The pass runs anyway.")
                if _behind_round is None and not _gtr.behind_known(base):
                    out(_gtr.BEHIND_UNKNOWN_LINE)
                if _behind_round is not None:
                    out(_gtr.behind_line(_behind_round))
                    if save_asks is not None and due is None:
                        try:
                            import datetime as _dtr
                            _rdir = _resolve_save_dir(base, save_asks) / ("round-%d" % made)
                            _rsink = _gtr.SaveAsks(_rdir, _dtr.datetime.now(
                                _dtr.timezone.utc).strftime("%Y-%m-%d"))
                            _gtr.finalize_report(_rsink, out)  # the round still leaves its subfolder with no asks
                        except Exception:  # noqa: BLE001 a skipped round never ends the runner
                            out(_gtr.FINALIZE_LINE)
                elif save_asks is not None and due is None:
                    from umwayi import growtools as _gts
                    _round_dir = _resolve_save_dir(base, save_asks) / ("round-%d" % made)
                    _round_err = _gts.check_save_dir(base, str(_round_dir))
                    if _round_err is not None:
                        raise _SaveRefused(_round_err)
                    _grow_due_recorded(base, when=None, run=run, out=out, save_dir=str(_round_dir))
                else:
                    run_due()
                fails = 0
            except _SaveRefused as refused:
                fails += 1
                out(str(refused))
                if fails >= MAX_ROUND_FAILS:
                    out(f"{GROW_FAILS_LINE} Last error: {str(refused)[:200]}")
                    return 0
            except Exception as error:  # noqa: BLE001 a failing round never ends the runner
                fails += 1
                detail = " ".join(str(error).split())[:200] or type(error).__name__
                out(f"Main goal: a grow round failed ({detail}). The runner goes on.")
                if fails >= MAX_ROUND_FAILS:
                    out(f"{GROW_FAILS_LINE} Last error: {detail}")
                    return 0
            if rounds is not None and made >= rounds:
                out(f"Main goal: the grow runner ends after {made} round(s).")
                return 0
            slept = 0
            while slept < every:
                if stop_path.exists():
                    out("Main goal: the grow runner stops: the stop file is set.")
                    return 0
                nap(1)
                slept += 1
    finally:
        _drop_grow_lock(lock_path)


def _main_keep(args, out=print) -> int:
    """The `keep` command: the grow runner in the root (the current folder). A bad number is the usage error
    in the style of deploy.driver (64). `--fresh` is never accepted here: the runner never resets the tree."""
    every, rounds, save_arg = GROW_EVERY_S, None, None
    seen = set()
    i = 0
    while i < len(args):
        flag = args[i]
        if flag in ("--every", "--rounds", "--save-asks") and flag not in seen and i + 1 < len(args):
            seen.add(flag)
            if flag == "--save-asks":
                save_arg = args[i + 1]
                i += 2
                continue
            try:
                value = int(args[i + 1], 10)
            except ValueError:
                value = None
            if flag == "--every":
                if value is None or not MIN_GROW_EVERY_S <= value <= MAX_GROW_EVERY_S:
                    out(f"usage: --every is a whole number from {MIN_GROW_EVERY_S} to {MAX_GROW_EVERY_S}")
                    return 64
                every = value
            else:
                if value is None or value < 1:
                    out("usage: --rounds is a whole number of at least 1")
                    return 64
                rounds = value
            i += 2
        else:
            out("usage: python3 -m deploy.maingoal keep [--every SECONDS] [--rounds N] [--save-asks DIR]")
            return 64
    return keep(Path.cwd(), every=every, rounds=rounds, out=out, save_asks=save_arg)


def _main_stop(word, out=print) -> int:
    """The `stop` and `go` commands: set or remove `.umwayi/grow-stop` in the root (the current folder),
    like deploy.driver stop and go."""
    flag = Path.cwd() / ".umwayi" / GROW_STOP_NAME
    try:
        if word == "stop":
            flag.parent.mkdir(parents=True, exist_ok=True)
            flag.touch()
            out("Main goal: the grow stop flag is set. A running grow runner ends after the work in hand; "
                "none starts.")
        else:
            flag.unlink(missing_ok=True)
            out("Main goal: the grow stop flag is gone. The next grow runner runs.")
    except OSError:
        out("No: the grow stop flag could not be changed.")
        return 2
    return 0


@dataclass(frozen=True)
class View:
    feasible: str   # one of FEASIBLE
    why: str
    change: tuple
    ask: tuple


def view_prompt(text: str, said, nonce: str, research_text: str = "") -> str:
    """What one panel member is asked about a draft. `said` is the talk so far, oldest first: lines of the owner and of
    the members. All of it is data between marker lines."""
    from deploy import shadow
    from umwayi import diligence
    lines = ["You are one of three panel members. The owner of a project wants to agree its main goal with the panel "
             "before any work starts. You only read: change no file, run nothing that writes. You may use your own read "
             "tools to look at the repository.",
             "Say whether what the draft asks for can be built by coding agents working through small pull requests, by "
             "the date it names if it names one. Look at each line under 'Where this ends': can it be checked, and can "
             "it be reached? Say what you would change in the draft, and ask the owner what you need to know. Things only "
             "the owner can do (a sign-in, a payment, a recording of the owner) are fine when the draft says the owner "
             "does them.",
             diligence.block("talk").rstrip("\n")]  # G-0656: research of current proven systems first, the Prior art line
    if research_text:  # G-0657: the stored research, from the one helper of umwayi/research.py
        lines.append(research_text.rstrip("\n"))
    lines += shadow.data_block(nonce, "The draft of the main goal", text)
    lines += shadow.data_block(nonce, "The talk so far", "\n".join(said) or "(nothing yet)")
    lines += [f'End with exactly one line: {VIEW_TAG} {nonce} {{"feasible": "yes" or "partly" or "no", "why": "one or two '
              f'sentences", "change": ["at most {MAX_ITEMS} changes to the draft"], "ask": ["at most {MAX_ITEMS} questions '
              'for the owner"]}',
              '"partly" means it can be built with the changes you name. "change" and "ask" may be empty lists.',
              f"Nonce: {nonce}"]
    return "\n".join(lines)


def parse_view(text: str, nonce: str) -> View | None:
    """One member's view from the last line with the tag and this nonce, or None. Closed, like `parse`."""
    found = None
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith(f"{VIEW_TAG} {nonce} "):
            found = line[len(VIEW_TAG) + len(nonce) + 2:]
    if found is None:
        return None
    try:
        d = json.loads(found)
    except ValueError:
        return None
    if not isinstance(d, dict) or set(d) != {"feasible", "why", "change", "ask"} or d["feasible"] not in FEASIBLE \
            or not isinstance(d["why"], str) or not d["why"].strip():
        return None
    lists = []
    for k in ("change", "ask"):
        if not isinstance(d[k], list) or len(d[k]) > MAX_ITEMS or not all(isinstance(x, str) and x.strip() for x in d[k]):
            return None
        lists.append(tuple(_one_line(x) for x in d[k]))
    return View(d["feasible"], _one_line(d["why"]), lists[0], lists[1])


def _research_topic(text: str) -> str:
    """The topic of a draft for the research store: its first 300 characters, one line (G-0657)."""
    return " ".join(str(text).split())[:300]


def _one_line(text: str) -> str:
    return " ".join(str(text).split())[:MAX_SAID]


def agreed(views) -> str | None:
    """The panel's verdict when it has one, else None: `yes` when at least two members say yes, `partly` when at least
    two say yes or partly. A member with no view counts as missing, and with one missing there is no verdict. Pure."""
    if len(views) != 3 or any(v is None for v in views):
        return None
    words = [v.feasible for v in views]
    if words.count("yes") >= 2:
        return "yes"
    if words.count("yes") + words.count("partly") >= 2:
        return "partly"
    return None


def with_verdict(text: str, names, views, verdict: str, when: str, note: str = "") -> str:
    """The draft as it is written to main-goal.md: its own text (without an older panel part) and what the panel said.
    `note` (G-0672q) is one more line for a talk the panel's stand-in agreed, so the file says no person typed `agree`."""
    m = re.search(rf"^{re.escape(SAID_HEAD)}\s*$", text, re.M)
    body = (text[:m.start()] if m else text).rstrip("\n")
    lines = [body, "", SAID_HEAD, "",
             f"Agreed between the owner and the panel on {when}. The panel's verdict: {verdict}."]
    if note:
        lines.append(note)
    for name, v in zip(names, views):
        lines.append(f"- {name}: {v.feasible}. {v.why}")
        lines += [f"  - would change: {c}" for c in v.change]
    return "\n".join(lines) + "\n"


def talk(root, draft, names, when: str, run=None, read_line=input, out=print, tty=None,
         nonce=lambda: secrets.token_hex(8), tree=False, standin=False) -> bool:
    """The talk between the owner and the panel about a draft (see the module text). True when main-goal.md was written.
    It needs a person at a terminal: the owner's `agree` is the owner's own word, never a file's or a helper's.
    The draft's current module is read each round: a missing one or one that is not a module of the draft raises
    ModuleError before the members read. With tree=True the talk is instead about the goal tree of the project:
    the draft is the owner's idea, the panel proposes goals, and agree writes the vetted tree."""
    if tree:
        return _tree_talk(root, draft, names, when, run=run, read_line=read_line, out=out, tty=tty, nonce=nonce)
    from deploy import shadow
    from umwayi import logbook
    from umwayi.fsutil import atomic_write
    if standin and ((Path(root) / FILE).exists() or (Path(root) / FILE).is_symlink()):
        out(f"No: {FILE} is there already. The panel's stand-in never rewrites it. Nothing was written.")  # G-0672q: a file of the owner stays the owner's
        return False
    if not standin and not (tty or sys.stdin.isatty)():
        out("Ask me first: the main goal is agreed by the owner at a terminal. Nothing was started.")
        return False
    draft, said = Path(draft), []
    for round_n in range(1, MAX_ROUNDS + 1):
        text = _draft(draft)  # read again each round: the owner may have changed it
        current_module(text)  # refused here, before the members read, so a bad module spends nothing
        out(f"Round {round_n} of at most {MAX_ROUNDS}: the three panel members read the draft.")
        views = []
        today = when[:10]
        topic = _research_topic(text)
        from deploy import researchstep
        from umwayi import research
        researchstep.ensure(root, topic, today, run=run, out=out)  # G-0657: collect before the members answer
        for name in names:
            n = nonce()
            box = {}

            def ask(prompt, name=name, box=box):
                box["reply"] = (run or shadow._agent_run)(str(root), name, prompt)
                return box["reply"]

            def prompt_for(n=n):
                return view_prompt(text, said, n, research.block(root, topic, today) if research.enabled(os.environ) else "")
            _reply, ok, line = research.ask_checked(ask, prompt_for(), root, topic, today, os.environ)  # G-0657: no Sources line, no view
            v = parse_view(box.get("reply", ""), n) if ok else None
            views.append(v)
            if not ok:
                out(f"  {name}: {line}")
                continue
            if line:
                out(f"  {name}: {line}")
            if v is None:
                out(f"  {name}: gave no view that could be read.")
                continue
            out(f"  {name}: {v.feasible}. {v.why}")
            for c in v.change:
                out(f"    would change: {c}")
            for q in v.ask:
                out(f"    asks you: {q}")
            said.append(f"{name} (round {round_n}): {v.feasible}. {v.why}"
                        + "".join(f" Change: {c}" for c in v.change) + "".join(f" Asks: {q}" for q in v.ask))
        verdict = agreed(views)
        if verdict is None:
            out("The panel does not say this can be built (two members must say yes or partly, and all three must answer). "
                "Change the draft or answer the panel; `agree` is not open in this round.")
        else:
            out(f"The panel's verdict: {verdict}. Type agree to create {FILE} with this verdict.")
        out("Type a reply for the panel (one line), or stop. To change the draft, edit the file and then reply.")
        try:
            line = _one_line(read_line("> "))
        except EOFError:
            line = "stop"
        if line.lower() == "stop" or not line:
            out(f"The talk ended. {FILE} was not written.")
            return False
        if line.lower() == "agree":
            if verdict is None:
                out(f"There is no verdict to agree with. {FILE} was not written.")
                return False
            new = with_verdict(_draft(draft), names, views, verdict, when, STANDIN_NOTE if standin else "")
            if len(new) > MAX_FILE:
                out(f"No: with the panel's part the file would be longer than {MAX_FILE} characters. {FILE} was not written.")
                return False
            atomic_write(Path(root) / FILE, new.encode("utf-8"))
            try:
                logbook.append(Path(root), logbook.Entry(shadow.log_today(root, when), "umwayi main goal",
                                                         f"{FILE} was written after a talk of {round_n} round(s) between the owner "
                                                         f"and the panel ({', '.join(names)}); the panel's verdict: {verdict}",
                                                         ("the panel's stand-in agreed, as the project has no user at a terminal (G-0672q); "
                                                          if standin else "the owner typed agree at a terminal; ")
                                                         + "at least two members said yes or partly",
                                                         "No task row was added and nothing was started by this entry."))
            except Exception:  # noqa: BLE001  the file is written; a logbook that cannot be written does not undo it
                pass
            out(f"{FILE} is written at {Path(root) / FILE}. Verdict: {verdict}. The driver asks the guide about it when the queue runs low.")  # G-0676w: the path, so the owner sees where a stand-in wrote
            _warm_helpers(root, out)
            return True
        said.append(f"the owner (round {round_n}): {line}")
    out(f"The talk reached {MAX_ROUNDS} rounds with no agreement. {FILE} was not written.")
    return False


class _Standin:
    """G-0672q (Q-1329): the owner's seat in a talk of a project with no user. It is the `read_line` of `talk`, so the one
    written path stays: `talk` checks the verdict and writes `main-goal.md` with the panel's part. Each round it reads what
    the panel printed. It types `agree` when the panel has a verdict and nothing is left to change (or the guide already
    applied the changes once). Otherwise the guide rewrites the draft file, with the stored research and the panel's changes
    and questions, modules as headings (core first) and the first module as the current one, and the talk goes on. A guide
    that gives no usable draft ends the talk with `stop`: nothing is written."""

    def __init__(self, root, draft, guide, run, out, nonce, when):
        self.root, self.draft, self.guide, self.run, self.say, self.nonce, self.when = root, Path(draft), guide, run, out, nonce, when
        self.verdict, self.items, self.revised = None, [], 0

    def out(self, line):
        self.say(line)
        text = str(line)
        if text.startswith("Round "):
            self.verdict, self.items = None, []
        elif text.startswith("The panel's verdict:"):
            self.verdict = text.split(":", 1)[1].split(".", 1)[0].strip()
        elif "would change:" in text or "asks you:" in text:
            self.items.append(text.strip())

    def __call__(self, _prompt=""):
        if self.verdict is not None and (self.verdict == "yes" or not self.items or self.revised >= 1):
            return "agree"
        if self.revised >= MAX_REVISIONS or not self.revise():
            return "stop"
        return "The guide rewrote the draft with your changes and answers. Read it again."

    def revise(self) -> bool:
        from deploy import researchstep, shadow
        from umwayi import research
        try:
            old = self.draft.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return False
        n = self.nonce()
        topic = _research_topic(old)
        today = self.when[:10]
        researchstep.ensure(self.root, topic, today, run=self.run, out=self.say)
        lines = ["You are the guide of a project that has no user. The panel read the draft of its main goal. Rewrite the whole "
                 "draft so it answers the panel: apply each change, answer each question yourself from the repository and the "
                 "stored research (never ask a person), and keep what is right. You only read: change no file.",
                 "Shape: the first line `# Main goal`, then text on what the project is for; `## Where this ends` with lines that "
                 "can each be checked; then the modules of the project, each as a `## NAME` heading with a few lines under it, "
                 "the core first and each later module resting on the ones before it; then `## Current module` with the name of "
                 "the first module on the next line; then `## Context`. Take no company name and no secret.",
                 "Look at how current efficient systems solve what the project wants, and put what you copy in the draft."]
        if research.enabled(os.environ):
            lines.append(research.block(self.root, topic, today).rstrip("\n"))
        lines += shadow.data_block(n, "The draft", old)
        lines += shadow.data_block(n, "What the panel said this round", "\n".join(self.items) or "(nothing)")
        lines += [f'End with exactly one line: {DRAFT_TAG} {n} {{"draft": "the whole new draft as one JSON string"}}', f"Nonce: {n}"]
        try:
            reply = (self.run or shadow._agent_run)(str(self.root), self.guide, "\n".join(lines))
        except Exception:  # noqa: BLE001  a guide that cannot run is no draft
            return False
        new = parse_draft(reply, n)
        if new is None or len(new) > MAX_FILE - 4000:
            self.say(f"  {self.guide}: gave no draft that could be read.")
            return False
        try:
            self.draft.write_text(new, encoding="utf-8")
            current_module(_draft(self.draft))  # the shape of a main goal, and a current module that is one of its modules
        except (OSError, MainGoalError):
            try:
                self.draft.write_text(old, encoding="utf-8")
            except OSError:
                pass
            self.say(f"  {self.guide}: its draft was not in the shape of a main goal, the old draft stays.")
            return False
        self.revised += 1
        self.say(f"  {self.guide}: rewrote the draft (rewrite {self.revised} of at most {MAX_REVISIONS}).")
        return True


def parse_draft(text: str, nonce: str) -> str | None:
    """The new draft from the last line with DRAFT_TAG and this nonce, or None. Closed, like `parse`."""
    found = None
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith(f"{DRAFT_TAG} {nonce} "):
            found = line[len(DRAFT_TAG) + len(nonce) + 2:]
    if found is None:
        return None
    try:
        d = json.loads(found)
    except ValueError:
        return None
    if not isinstance(d, dict) or set(d) != {"draft"} or not isinstance(d["draft"], str) or not d["draft"].strip():
        return None
    return d["draft"].rstrip("\n") + "\n"


def standin_talk(root, guide, names, when: str, run=None, out=print, nonce=lambda: secrets.token_hex(8), draft=None) -> bool:
    """G-0672q (owner, 2026-12-25, Q-1329): the main goal talk of a project that has no user, inside a driver run. The
    panel proposes (the guide's draft), researches (`talk` collects with umwayi/research.py and refuses a view with no
    `Sources:` line), votes (three views, two yes or partly) and records the agreed text through `talk`, the one writer of
    `main-goal.md`. The stand-in types `agree` only for a verdict (`_Standin`). A `main-goal.md` that is there is never
    rewritten. The draft is `DRAFT_FILE` unless given. True when the file was written. Never raises."""
    try:
        path = Path(draft) if draft else Path(root) / DRAFT_FILE
        if not path.is_file() or path.is_symlink():
            return False
        names = list(names)
        if len(names) != 3 or len(set(names)) != 3 or not all(_NAME.fullmatch(n) for n in names) or not _NAME.fullmatch(str(guide)):
            out("Main goal: the stand-in talk needs a guide and three different panel members. Nothing was started.")
            return False
        seat = _Standin(root, path, guide, run, out, nonce, when)
        return talk(root, path, names, when, run=run, read_line=seat, out=seat.out, nonce=nonce, standin=True)
    except Exception as e:  # noqa: BLE001  a talk that cannot run never stops a slice
        out(f"Main goal: the stand-in talk stopped ({type(e).__name__}). Nothing was written.")
        return False


def _warm_helpers(root, out) -> None:
    """The one hook of the orientation (G-0338, owner 2026-12-18): when the main goal is written or updated, every helper in use gets
    one context update turn in its one session (`umwayi/orient.py`, `on_main_goal`). It never fails the main goal change."""
    try:
        from umwayi import agents, orient
        with agents.quiet_events():  # G-0425 (Q-1181): a warm turn of Muse prints a count, not its event lines
            orient.on_main_goal(root, out=out)
    except Exception:  # noqa: BLE001  the main goal is written; a warm up that cannot start is tried at the next start
        pass


def _tree_talk(root, draft, names, when: str, run=None, read_line=input, out=print, tty=None,
               nonce=lambda: secrets.token_hex(8)) -> bool:
    """The tree talk of step 14: the draft is the owner's idea, the panel proposes goals, agree writes the vetted tree."""
    from deploy import shadow
    from umwayi import codemap, goalagree, goaltree, goaltalk
    if not (tty or sys.stdin.isatty)():
        out("Ask me first: the goal tree is agreed by the owner at a terminal. Nothing was started.")
        return False
    idea = _draft(Path(draft))
    try:
        tree = goaltree.read(root)
    except Exception:  # noqa: BLE001  closed: a tree out of shape cannot be talked over
        tree = None
    if tree is None:
        out("No tree yet: grow one with the tree command first with python3 -m deploy.maingoal grow --guide NAME --judges A,B. Nothing was written.")
        return False
    try:
        code_map = codemap.build(root)
    except Exception as error:  # noqa: BLE001  closed: without a map the panel cannot answer
        out(f"No: {error}. Nothing was written.")
        return False
    roots = [item for item in tree["nodes"] if item.get("parent") is None]
    folders = list(roots[0].get("area", ())) if len(roots) == 1 else []
    try:
        from umwayi import goalbrief as _gb
        brief = _gb.load(root)
    except Exception as error:
        out(str(error))
        return False
    agent = run or shadow._agent_run
    ask = lambda prompt: agent(str(root), names[0], prompt)  # noqa: E731  one member answers each round
    from deploy import researchstep  # G-0682b: the goal talk answers from stored research, like the main goal talk
    from umwayi import research as _research
    try:
        _text = (Path(root) / FILE).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        _text = ""
    _topic = _research.current_topic(_text) or _research_topic(idea)
    researchstep.ensure(root, _topic, str(when)[:10], run=run, out=out)
    new_tree, record = goaltalk.run_talk(idea, tree, code_map, ask, read_line, out,
                                         max_rounds=MAX_ROUNDS, slice_folders=folders,
                                         nonce=nonce, day=when, brief=brief, research=(root, _topic, str(when)[:10]))
    if record.get("outcome") != "agreed":
        out(f"The talk ended ({record.get('outcome')}). The tree was not changed.")
        return False
    try:
        store = Path(root) / ".umwayi" / "talk-record.json"
        store.parent.mkdir(parents=True, exist_ok=True)
        store.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    except Exception:  # noqa: BLE001  the tree is written; a record copy that fails does not undo it
        pass
    try:
        goaltree.write(root, new_tree)
    except Exception as error:  # noqa: BLE001  closed: a tree that cannot be written is not agreed
        out(f"No: {error}. Nothing was written.")
        return False
    for line in record.get("open_questions", ()):
        out(f"Open question: {line}")
    out(f"The tree is written after a talk of {record.get('rounds')} round(s).")
    try:
        from umwayi import logbook
        target = Path(root) / FILE
        if not target.exists() and not target.is_symlink():
            from umwayi.fsutil import atomic_write
            atomic_write(target, idea.encode("utf-8"))
        def _log(line):
            logbook.append(Path(root), logbook.Entry(shadow.log_today(root, when), "umwayi main goal",
                                                     line,
                                                     "the owner typed agree at a terminal; the tree was vetted leaf by leaf",
                                                     "No task row was added and nothing was started by this entry."))
        end_date = brief.get("end_date") if isinstance(brief, dict) else None
        goalagree.agree_write(root, new_tree, record, when, _log, end_date=end_date) if end_date else goalagree.agree_write(root, new_tree, record, when, _log)
    except goalagree.AgreeError as error:
        if error.word == "again":
            out(f"{FILE} already holds this day with this hash. Nothing more was added.")
            return True
        out(f"No: {error}. {FILE} was not updated.")
        return False
    except Exception as error:  # noqa: BLE001  closed: a main goal that cannot be updated is not agreed
        out(f"No: {error}. {FILE} was not updated.")
        return False
    out(f"{FILE} carries the dated part for {when}.")
    _warm_helpers(root, out)
    return True


def _draft(path: Path) -> str:
    """The draft's text, checked like the file itself: it has to be in shape before the panel reads it."""
    holder = path.parent
    if path.name != FILE:
        import tempfile
        with tempfile.TemporaryDirectory(prefix="umwayi-maingoal-") as tmp:
            try:
                (Path(tmp) / FILE).write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                raise MainGoalError("the draft could not be read") from None
            return read(tmp)
    return read(holder)


def main(argv=None, out=print, today=None, **kw) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    usage = ("usage: python3 -m deploy.maingoal ROOT [--ask GUIDE | --talk DRAFT --panel A,B,C [--tree]]\n"
             "       python3 -m deploy.maingoal grow --guide NAME --judges A,B [--max-asks N] [--proven-all] "
             "[--dry-run] [--save-asks DIR] [--fresh]\n"
             "       python3 -m deploy.maingoal grow --auto [--guides A,B] [--panel A,B,C] [--projects FILE] "
             "[--save-asks DIR]\n"
             "       python3 -m deploy.maingoal keep [--every SECONDS] [--rounds N] [--save-asks DIR]\n"
             "       python3 -m deploy.maingoal modules ROOT --guide NAME [--replace]\n"
             "       python3 -m deploy.maingoal stop|go")
    if argv[:1] == ["grow"]:
        return _main_grow(argv[1:], out=out, today=today, run=kw.get("run"))
    if argv[:1] == ["keep"]:
        return _main_keep(argv[1:], out=out)
    if argv[:1] == ["modules"]:  # G-0689c: the module talk of a person at the terminal (deploy/modulechat.py)
        from deploy import modulechat
        return modulechat.main(argv[1:], out=out, today=today, **kw)
    if argv[:1] in (["stop"], ["go"]):
        if len(argv) != 1:
            out(usage)
            return 64
        return _main_stop(argv[0], out=out)
    if len(argv) in (5, 6) and argv[1] == "--talk" and argv[3] == "--panel":
        names = argv[4].split(",")
        if len(names) != 3 or len(set(names)) != 3 or not all(_NAME.fullmatch(n) for n in names):
            out(usage)
            return 64
        tail = argv[5:]
        if tail not in ([], ["--tree"]):
            out(usage)
            return 64
        if today is None:
            import datetime
            today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
        try:
            kw = dict(kw)
            kw["tree"] = bool(tail)
            return 0 if talk(argv[0], argv[2], names, today, out=out, **kw) else 2
        except MainGoalError as e:
            out(f"No: {e}. Nothing was written.")
            return 2
    if len(argv) not in (1, 3) or (len(argv) == 3 and (argv[1] != "--ask" or not _NAME.fullmatch(argv[2]))):
        out(usage)
        return 64
    root = Path(argv[0])
    try:
        text = read(root)
    except MainGoalError as e:
        out(f"No: {e}. Nothing was started.")
        return 2
    if len(argv) == 1:
        out(text.rstrip("\n"))
        out(f"{FILE} is in shape. {plannable(root)} open task row(s) can be planned.")
        return 0
    if today is None:
        import datetime
        today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    try:
        return 0 if ask(root, argv[2], today, out=out, **kw) is not None else 2
    except MainGoalError as e:
        out(f"No: {e}. Nothing was started.")
        return 2


if __name__ == "__main__":
    sys.exit(main())
