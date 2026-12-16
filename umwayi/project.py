"""Muse try 7, integration C: thin project start and lessons.

`start` builds the argv of projectstart from the current root and runs
it only after a recorded agree that carries an agreement id. The talk
record lives at the talk record file under the dot folder of the root.
The aim is read from the main goal file of the root. A real run needs
a terminal, prints what it will create, and waits for the person to
type the repository name. A dry run calls nothing and writes nothing.
`run_gh` is the real hosting service runner; it reaches the gh runner
of goalpr, the one module that may start it, so tests pass a fake instead.

`lessons` prints the lesson rows of one project, and with filing it
writes them into the queue of the current root through goallessons.

Standard library and umwayi only.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from umwayi import goallessons, projectstart
from umwayi import goal as _goalmod

_DOT = ".umwayi"
_TALK = "talk-record.json"
_MAIN = "main-goal.md"
_LIST = "projects.json"
_DEPLOY = "deploy"

NO_TERMINAL = ("refused: project start is the owner's, at the owner's "
               "terminal. Nothing was started.")
MISMATCH = ("refused: the typed name is not the repository name. "
            "Nothing was started.")


def _today() -> str:
    return date.today().isoformat()


def _is_terminal() -> bool:
    try:
        return bool(_goalmod._is_terminal())
    except Exception:
        return False


def talk_record_path(root) -> Path:
    return Path(root) / _DOT / _TALK


def main_goal_path(root) -> Path:
    return Path(root) / _MAIN


def registry_path(root) -> Path:
    base = Path(root)
    direct = base / _LIST
    try:
        if direct.exists():
            return direct
    except Exception:
        pass
    nested = base / _DEPLOY / _LIST
    try:
        if nested.exists():
            return nested
    except Exception:
        pass
    return direct


def read_record_text(root) -> str:
    try:
        return talk_record_path(root).read_text(encoding="utf-8")
    except Exception:
        return ""


def record_ok(text) -> bool:
    try:
        record = json.loads(text)
    except ValueError:
        return False
    if not isinstance(record, dict):
        return False
    if record.get("outcome") != "agreed":
        return False
    aid = record.get("agreement_id")
    return isinstance(aid, str) and bool(re.fullmatch(r"[A-Za-z0-9_.:-]{1,200}", aid))


def aim_of(root) -> str:
    try:
        text = main_goal_path(root).read_text(encoding="utf-8")
    except Exception:
        return ""
    mark = re.search(r"^##\s+Where this ends\s*$", text, re.I | re.M)
    if not mark:
        return ""
    rest = text[mark.end():]
    nxt = re.search(r"^##\s", rest, re.M)
    body = rest[:nxt.start()] if nxt else rest
    return " ".join(body.split())


def run_gh(args):
    """The real hosting service runner: gh with args, through goalpr."""
    from umwayi import goalpr as _goalpr
    try:
        code, out = _goalpr._gh(["gh"] + list(args))
    except Exception as error:
        return (1, "gh could not start: %s" % type(error).__name__)
    if isinstance(out, (bytes, bytearray)):
        text = bytes(out).decode("utf-8", "replace")
    else:
        text = str(out or "")
    return (code, text)


def start(root, name, owner, licence="MIT", dry_run=False, gh=None,
          read_line=None, out=None, tty=None, day=None) -> int:
    """Start a project from the recorded agree of this root.

    `out` takes one line. Returns 0 started or already started, 1 a
    refusal or a stop, 2 not the owner terminal, 64 usage.
    """
    emit = out if callable(out) else (lambda line: None)
    name = str(name)
    owner = str(owner)
    licence = str(licence or "MIT")
    when = str(day or _today())
    record_text = read_record_text(root)
    if not record_text or not record_ok(record_text):
        emit(projectstart.NO_AGREE)
        return 0
    aim = aim_of(root)
    if not aim:
        emit(projectstart.USAGE)
        return 64
    if dry_run:
        emit("would create public repository %s/%s with licence %s." % (owner, name, licence))
        emit("would write root %s with main goal, rules, queue, autonomy, units." % name)
        emit("would add registry entry %s off." % name)
        emit("dry run: nothing was written.")
        return 0
    is_tty = tty if callable(tty) else _is_terminal
    try:
        terminal = bool(is_tty())
    except Exception:
        terminal = False
    if not terminal:
        emit(NO_TERMINAL)
        return 2
    emit("Will create public repository %s/%s with licence %s." % (owner, name, licence))
    emit("Type the repository name to create it.")
    ask = read_line if callable(read_line) else input
    try:
        typed = ask("> ")
    except Exception:
        typed = None
    if not isinstance(typed, str) or typed.strip() != name:
        emit(MISMATCH)
        return 1
    registry = registry_path(root)
    argv = ["--owner", owner, "--name", name,
            "--folder", str(Path(root)), "--registry", str(registry),
            "--record", record_text, "--aim", aim,
            "--licence", licence, "--day", when]
    runner = gh if callable(gh) else run_gh
    return projectstart.main(argv, emit, runner, str(Path(root)))


def lesson_lines(project_path, project_id) -> list:
    """The printable lines of the lesson rows of one project."""
    rows = goallessons.lessons(project_path, project_id)
    return ["%s" % row.get("title", "") for row in rows if isinstance(row, dict)]


def show_lessons(project_path, project_id, out=None) -> int:
    """Print the lesson rows of one project. Returns 0."""
    emit = out if callable(out) else (lambda line: None)
    rows = goallessons.lessons(project_path, project_id)
    if not rows:
        emit("No lessons.")
        return 0
    for row in rows:
        emit("%s" % row.get("title", ""))
    return 0


def file_lessons(home_root, rows, out=None):
    """File lesson rows into the queue of the home root."""
    emit = out if callable(out) else (lambda line: None)
    result = goallessons.file_lessons(home_root, rows)
    try:
        added = list(result[0])
        existing = list(result[1])
    except Exception:
        added, existing = [], []
    emit("filed %d row(s), %d already open." % (len(added), len(existing)))
    return result
