"""What the files of a plan hold, read by code for the judges of the plan (the owner, 2026-12-14).

Seen live on 2026-12-14: three plans in a row listed files that do not hold the code their tasks name. G-0204 T-01
was to change the judge prompt and listed only `umwayi/panel.py`; `judge_prompt` is in `deploy/shadow.py`. G-0197 T-02
and T-03 named the merge asked marker and the panel work and listed neither file that holds them. Each such task cost a
builder, a tester and three fix tries (399 UU on G-0197 T-01) before it reached the owner. The judges of a plan read
only its text and use no tool, so they could not see it.

This module reads the tree and gives the judges two facts for a task: the names each listed file defines, and the
names of the task that are defined only in files it does not list. It decides nothing. Measured on sixteen real plans,
a rule made of the second fact alone flagged three of five tasks known to be wrong and six that were sound, so it is
evidence for a judge and not a gate.

Everything here reads only. A file that cannot be read gives nothing.
"""
import os
import re

MAX_FILES = 3000  # Python files read for the index of one root
MAX_NAMES = 40  # names shown for one listed file
MAX_FOUND = 6  # names shown as defined elsewhere, for one task
MIN_NAME = 8  # shorter names match too much by chance (`state_of`, `one_line` were kept out only partly by this)
MAX_HOMES = 2  # a name defined in more files than this is a common one, not a place
MAX_PRE_ROUNDS = 2  # plans sent back before the vote for omitted files, whatever files they named (G-0541); then the vote goes ahead
MAX_SUGGESTED = 6  # paths in one suggested Files line
FAULT_MAX_FILES = 6  # missing files named for one task; past it the rest are left out
SKIP_DIRS = ("tests", "test", "node_modules", "dist", "build")
_DEF = re.compile(r"^[ \t]*(?:async[ \t]+def|def|class)[ \t]+([A-Za-z_][A-Za-z0-9_]*)|^([A-Z][A-Z0-9_]{3,})[ \t]*(?::[^=\n]*)?=", re.M)
_SNAKE = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:_[A-Za-z0-9]+)+")
_TICKED = re.compile(r"`([A-Za-z_][A-Za-z0-9_]*)`")
_CAMEL = re.compile(r"\b[A-Z][a-z0-9]+(?:[A-Z][A-Za-z0-9]*)+\b")
_DOTTED = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)+\b")
_PATH = re.compile(r"[A-Za-z0-9_./-]{1,200}")


def names_in(text: str) -> list:
    """The names a Python text defines: functions, classes and constants in capitals, in order, each once."""
    seen = []
    for m in _DEF.finditer(text if isinstance(text, str) else ""):
        name = m.group(1) or m.group(2)
        if name not in seen:
            seen.append(name)
    return seen


def _read(root, rel):
    try:
        with open(os.path.join(str(root), rel), encoding="utf-8") as f:
            return f.read(2_000_000)
    except (OSError, UnicodeDecodeError, ValueError):
        return None


def index(root) -> dict:
    """{name in lower case: the set of files that define it}, for the Python files of the root outside its tests and
    hidden folders. At most MAX_FILES files, in sorted order, so the same tree gives the same index."""
    found, count = {}, 0
    for folder, dirs, files in os.walk(str(root)):
        dirs[:] = sorted(d for d in dirs if not d.startswith((".", "__")) and d not in SKIP_DIRS)
        for name in sorted(files):
            if not name.endswith(".py"):
                continue
            count += 1
            if count > MAX_FILES:
                return found
            rel = os.path.relpath(os.path.join(folder, name), str(root)).replace(os.sep, "/")
            for defined in names_in(_read(root, rel) or ""):
                found.setdefault(defined.lower().strip("_"), set()).add(rel)
    return found


def mentioned(text: str) -> set:
    """The names a task's words write as code (G-0540): a name with `_` (`judge_prompt`), a name in backticks, a CamelCase name
    (`GoalState`) and each part of a dotted name (`planfiles.omitted`). Lower case. Plain words are never joined into a name:
    `helper text` in a check sentence is not `helper_text` (Modal run e2e17: that made `files_omitted` for a phrase)."""
    text = text if isinstance(text, str) else ""
    out = {m.group(0).lower() for m in _SNAKE.finditer(text)}
    out.update(m.group(1).lower() for m in _TICKED.finditer(text))
    out.update(m.group(0).lower() for m in _CAMEL.finditer(text))
    for m in _DOTTED.finditer(text):
        out.update(part.lower() for part in m.group(0).split(".") if len(part) >= MIN_NAME)
    return out


def elsewhere(task_text: str, listed, names: dict) -> list:
    """The names of the task that are defined in the root and only in files the task does not list: sorted
    (name, files) pairs, at most MAX_FOUND. A short name, and one that many files define, is left out."""
    listed = {f for f in listed or () if isinstance(f, str)}
    found = []
    for name in sorted(mentioned(task_text)):
        homes = names.get(name)
        if homes and len(name) >= MIN_NAME and len(homes) <= MAX_HOMES and not (homes & listed):
            found.append((name, sorted(homes)))
    return found[:MAX_FOUND]


def places(root, text, names=None) -> list:
    """Fixed lines for the planner's prompt: the names in the goal text that the tree defines, and the files that
    define them. `names` is `index(root)` when left out. At most MAX_FOUND names, each in at most MAX_HOMES files,
    so the same tree gives the same short list. Reads only; a tree that cannot be read gives no lines."""
    found = elsewhere(text if isinstance(text, str) else "", (), names if names is not None else index(root))
    lines = []
    for name, homes in found:
        shown = ", ".join(h for h in homes if isinstance(h, str) and h.isprintable())
        line = f"The name {name} from the owner's text is defined in: {shown}."
        if shown and line.isprintable() and len(line) <= 300:
            lines.append(line)
    return lines


def marked_new(path) -> bool:
    """True when the facts mark a listed file as made: a Python file outside the tests, so `facts` says the task
    makes it when it is not there. Anything else a task lists to change is either there or unmarked."""
    return (isinstance(path, str) and bool(_PATH.fullmatch(path)) and path.endswith(".py")
            and "/tests/" not in "/" + path)


def task_made(path) -> bool:
    """True when a listed file that is not in the tree is one the task makes new: under `docs-parts/`, or a test
    file (under `tests/` or named `test_*`). Tasks make limit and status parts and new tests; the plan check
    (`goalpacket.layout_problem`) already refused a file in no existing folder, so a missing one here is a file to
    make, not a wrong path. Wider than `marked_new`: any path, not only a Python file outside the tests."""
    if not (isinstance(path, str) and bool(_PATH.fullmatch(path))) or path.endswith("/"):
        return False
    if path.startswith("docs-parts/"):
        return True
    return path.split("/", 1)[0] == "tests" or path.rsplit("/", 1)[-1].startswith("test_")


def unmarked_missing(root, files) -> list:
    """The files entries of one task that are not in the tree and that the facts do not mark as made: entries the
    facts stay silent about (not a Python file outside the tests) that cannot be read. At most FAULT_MAX_FILES."""
    out = []
    for f in files or ():
        if not (isinstance(f, str) and _PATH.fullmatch(f)) or f.endswith("/"):
            continue  # refused by the plan check, or a folder entry it leaves alone
        if marked_new(f) or _read(root, f) is not None:
            continue  # the facts mark it as made, or it is there
        out.append(f)
        if len(out) >= FAULT_MAX_FILES:
            break
    return out


def missing_faults(root, tasks, names=None) -> dict:
    """For each task `(id, text, files, context)`: the hard fault lines, or nothing. One line for each listed file
    to change that is not in the tree and nothing marks as new. A missing file the task makes (`task_made`) is no
    fault. Only these lines send a plan back to the planner. Reads only."""
    names = index(root) if names is None else names
    out = {}
    for task_id, text, files, context in tasks:
        if not (isinstance(task_id, str) and task_id.isprintable() and len(task_id) <= 16):
            continue
        lines = []
        for f in unmarked_missing(root, files):
            if task_made(f):
                continue  # the task makes it new: a missing docs part or test is no fault
            lines.append(f"{task_id} lists {f} to change, but it is not in the tree and nothing marks it as new: "
                         "correct the path to a file that is there.")
        if lines:
            out[task_id] = lines
    return out


_REFUSED_TITLES = re.compile(r"change these tasks: (.*?)(?:\. (?:Add these files|Suggested Files)|\.?$)", re.S)
_TITLE_KEY = 60  # characters of a task sentence that must differ from a refused one: the record cuts titles, so the head decides


def _sentence_key(text) -> str:
    return " ".join(str(text).split()).casefold()[:_TITLE_KEY]


def repeated_refused(goal_text, tasks) -> dict:
    """Q-1323: for a replan, the task ids whose sentence is still one the judges asked to change. `goal_text` is the replan goal text, which
    holds `change these tasks: A; B.` (`needsyou.replan_block`); `tasks` are `(id, text, files, context)` as in `faults`, `text` leading
    with the task sentence. Returns {task id: one fixed line}. Empty for a first plan or a text with no such list. Reads nothing."""
    m = _REFUSED_TITLES.search(goal_text) if isinstance(goal_text, str) else None
    if not m:
        return {}
    refused = {_sentence_key(t) for t in m.group(1).split("; ") if t.strip()}
    refused.discard("")
    out = {}
    for task_id, text, _files, _context in tasks:
        if isinstance(task_id, str) and task_id.isprintable() and len(task_id) <= 16 and _sentence_key(text) in refused:
            out[task_id] = (f"{task_id} still has the sentence the judges asked to change: write the change they asked for in this task, "
                            "not the same task again.")
    return out


def faults(root, tasks, names=None) -> dict:
    """For each task `(id, text, files, context)`: the fixed fault lines, or nothing. The hard missing-file lines
    (`missing_faults`) send the plan back to the planner once; the `elsewhere` line of each name of the task that
    is defined only in a file the task lists nowhere never sends it back by itself. It rides along as data when a
    hard line sends the plan back, and it reaches the judges through `facts` in every case. A missing file
    the task makes (`task_made`) is no fault. Reads only."""
    names = index(root) if names is None else names
    out = {}
    for task_id, text, files, context in tasks:
        if not (isinstance(task_id, str) and task_id.isprintable() and len(task_id) <= 16):
            continue
        lines = []
        for f in unmarked_missing(root, files):
            if task_made(f):
                continue  # the task makes it new: a missing docs part or test is no fault
            lines.append(f"{task_id} lists {f} to change, but it is not in the tree and nothing marks it as new: "
                         "correct the path to a file that is there.")
        text = text if isinstance(text, str) else ""
        for name, homes in elsewhere(text, list(files or ()) + list(context or ()), names):
            shown = ", ".join(h for h in homes if isinstance(h, str) and h.isprintable())
            line = (f"The task's words match the name {name}, which is defined in {shown}: a file the task "
                    f"{task_id} does not list. List the file the change needs.")
            if shown and line.isprintable() and len(line) <= 300:
                lines.append(line)
        if lines:
            out[task_id] = lines
    return out


NEAR_MAX = 5


def _near_names(defined, text) -> str:
    """G-0671 (B38): a big file told the planner nothing but a count. Add the few names of the file that the task's words match (a name
    written as code, or a part of the name the words use), so the planner has a place to start. "" when none match. Pure."""
    text = text if isinstance(text, str) else ""
    written = mentioned(text)
    words = {w for w in re.findall(r"[a-z][a-z0-9]{4,}", text.lower())}
    near = [n for n in defined
            if n.lower() in written or any(part in words for part in n.lower().split("_") if len(part) >= 5)]
    near = [n for n in near if isinstance(n, str) and n.isprintable()][:NEAR_MAX]
    return f" The task's words match: {', '.join(near)}." if near else ""


def facts(root, tasks, names=None) -> dict:
    """For each task `(id, text, files, context)`: the lines a judge is given, or none. A listed Python file that is
    there: the names it defines. A listed file that is not there: that it is new. Then the names of the task that are
    defined only in files it lists neither as a file nor as context."""
    names = index(root) if names is None else names
    out = {}
    for task_id, text, files, context in tasks:
        lines = []
        for f in files or ():
            if not (isinstance(f, str) and _PATH.fullmatch(f)) or not f.endswith(".py") or "/tests/" in "/" + f:
                continue
            body = _read(root, f)
            if body is None:
                lines.append(f"{f} is not in the tree: the task makes it.")
                continue
            defined = names_in(body)
            if len(defined) > MAX_NAMES:  # Q-1301: a cut list of a big file told nothing; the count says the file is large
                lines.append(f"{f} defines {len(defined)} names: too many to list." + _near_names(defined, text))
                continue
            lines.append(f"{f} defines: {', '.join(defined) or 'nothing'}.")
        for name, homes in elsewhere(text, list(files or ()) + list(context or ()), names):
            lines.append(f"The task's words match the name {name}, which is defined in {', '.join(homes)}: a file the "
                         "task does not list.")
        if lines:
            out[task_id] = lines
    return out


def omitted(tasks, names=None, root=None) -> list:
    """The pre-vote check (G-0500): for each task `(id, text, files, context)`, the files umwayi names as holding a name of
    the task that no file of the task covers: `(file, name)` pairs, each file once, in task order, at most FAULT_MAX_FILES.
    It is the `elsewhere` fact of `facts`, decided by code. A name with several homes gives its first (sorted) home, and
    listing any home clears it. A home the task makes or reads by right (a test file, a docs part) is never asked for.
    `names` is `index(root)` when left out. Reads only; nothing to read gives []."""
    if names is None:
        names = index(root) if root is not None else {}
    out, seen = [], set()
    for _task_id, text, files, context in tasks:
        for name, homes in elsewhere(text, list(files or ()) + list(context or ()), names):
            homes = [h for h in homes if isinstance(h, str) and h.isprintable() and not task_made(h)]
            if homes and homes[0] not in seen:
                seen.add(homes[0])
                out.append((homes[0], name))
    return out[:FAULT_MAX_FILES]


def omitted_line(pairs) -> str:
    """The one fixed reason line of the pre-vote check (G-0540): the exact files and the names found, or "" for none. It names
    both ways out: list the files, or take the word out of the checks (a plain phrase the check sentence shares with a name)."""
    pairs = [(f, n) for f, n in pairs or () if isinstance(f, str) and isinstance(n, str)]
    if not pairs:
        return ""
    names = ", ".join(dict.fromkeys(n for _f, n in pairs))
    paths = ", ".join(dict.fromkeys(f for f, _n in pairs))
    return f"Add these files to Files, or remove the word {names} from the checks: {paths}"[:400]


def suggested_files(listed, missing, earlier=()) -> list:
    """G-0541: the Files line umwayi suggests from the second pre-vote refusal on: the files the plan lists, then the paths of this
    and of the earlier refusals, each once, in that order, at most MAX_SUGGESTED. Paths only: a text that is no plain path is left out."""
    out = []
    for path in [*listed, *missing, *earlier]:
        if isinstance(path, str) and _PATH.fullmatch(path) and path not in out:
            out.append(path)
    return out[:MAX_SUGGESTED]


_TEST_PATH = re.compile(r"\btests/[A-Za-z0-9_/.-]{1,160}\.py\b")
_NAMED = re.compile(r"`([A-Za-z_][A-Za-z0-9_]{5,})`|\b([A-Z][A-Z0-9]*(?:_[A-Z0-9]+){1,})\b")


def already_done(root, text, names=None) -> str:
    """Q-1301: a fixed reason when the work a queue row names is already in the tree, else an empty string. The row must name at least
    one test file and one symbol (a name in backticks or a constant in capitals with an underscore); it counts as done only when EVERY
    named test file exists and EVERY named symbol is defined in the tree. A row that names no test file or no symbol is never judged
    here, and a name that is missing means the work is still to do. Reads only."""
    text = text if isinstance(text, str) else ""
    tests = sorted(set(_TEST_PATH.findall(text)))
    symbols = sorted({(m.group(1) or m.group(2)) for m in _NAMED.finditer(text)} - {"README", "TODO"})
    if not tests or not symbols:
        return ""
    for rel in tests:
        if _read(root, rel) is None:
            return ""
    names = index(root) if names is None else names
    if any(sym.lower().strip("_") not in names for sym in symbols):
        return ""
    return f"the tree already has {', '.join(tests[:2])} and {len(symbols)} named name(s)"
