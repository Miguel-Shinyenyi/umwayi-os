"""Muse try 7, step 0.2: the project's own name for pull request text.

Every pull request the goal flow opens used to name this repository:
the header points at its logo, and the body says umwayi-os built and
opened it. A planted project that is not this repository must open a
pull request that names nothing of this repository.

The values live in the project's own files. The root file umwayi.json
may hold two optional keys: `project_name` (the name the text uses
where it used to say umwayi-os) and `pr_header` (the full first line of
the body, which replaces the logo line). A missing file, an unreadable
file, or a value outside its shape falls back to today's values for
this repository, so this repository's own text stays byte for byte.
Nothing here starts a process, uses the network, reads a secret, or
writes a file. Standard library only.

Muse try 7, step 0.4 (decouple): the flow reads what a project
requires from the same file. New optional keys, each bounded and
validated, unknown keys ignored, a bad file falling back to today's
values like the brand does:

* `own_files`: the files a task writes by right, as path templates
  with `{goal}` and `{task}` in each. At most 4; an empty list means
  none. The default is today's two docs parts.
* `test_command`: the command a task's tests run; one line, at most
  500 characters. The default is `python3 -m unittest`.
* `tools`: which repo tools the flow may use, as booleans named
  `merge_main`, `pr_number` and `generated_files`. Each defaults to
  true, which is today's behaviour: use the tool when the worktree
  holds it. An absent tool means skip, never an error.
* `commit_author`: who the supervisor's commits say wrote them, as
  `{"name": ..., "email": ...}`. The default is today's pair.
* `excerpts`: whether the goal helpers may read the first lines of
  the project source files into their prompts. False means off for
  all, and the prompts read byte for byte what they read today; true
  means on for all helpers, Muse included, on any root; a list of
  agent names means on for those only. Absent, a missing file or a
  value outside its shape reads as absent: on for every known helper
  on a root the owner marked public, off otherwise.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

PROJECT_NAME = "umwayi-os"
LOGO_URL = ("https://raw.githubusercontent.com/Miguel-Shinyenyi/umwayi-os"
            "/main/ui/assets/amwayi-logo-512.png")
HEADER = ('<img src="' + LOGO_URL + '" '
          'alt="umwayi-os logo" width="20" height="20"> Made with umwayi-os')

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,100}")
MAX_HEADER = 300

MAX_OWN = 4
MAX_TEMPLATE = 200
MAX_TEST_COMMAND = 500
DEFAULT_TEST_COMMAND = "python3 -m unittest"
DEFAULT_OWN = ("docs-parts/status-log/{goal}-{task}.md",
               "docs-parts/known-limits/{goal}-{task}.md")
TOOL_NAMES = ("merge_main", "pr_number", "generated_files")
DEFAULT_TOOLS = {"merge_main": True, "pr_number": True,
                 "generated_files": True}
DEFAULT_COMMIT_AUTHOR = ("umwayi-os supervisor", "umwayi-os@invalid")
_GOAL = re.compile(r"G-[0-9]{4,}$")
_TASK = re.compile(r"T-[0-9]{2}$")


def valid_name(value) -> bool:
    """True when value is a usable project name. Pure."""
    return isinstance(value, str) and _NAME.fullmatch(value) is not None


def valid_header(value) -> bool:
    """True when value is a usable header line: one line, no table or code
    marks, short enough for a pull request body. Pure."""
    return (isinstance(value, str) and 0 < len(value.strip()) <= MAX_HEADER
            and "\n" not in value and "\r" not in value
            and "|" not in value and "`" not in value)


def brand(root) -> dict:
    """The pull request brand of the project at root: {"name", "header"}.

    `name` is root/umwayi.json `project_name`, or "umwayi-os". `header`
    is its `pr_header`, or None meaning the default header line for the
    name. Never raises: any doubt gives the defaults for this
    repository, so old callers keep today's text byte for byte.
    """
    name, header = PROJECT_NAME, None
    try:
        raw = json.loads(Path(root, "umwayi.json").read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        return {"name": name, "header": header}
    if not isinstance(raw, dict):
        return {"name": name, "header": header}
    if valid_name(raw.get("project_name")):
        name = raw["project_name"]
    if valid_header(raw.get("pr_header")):
        header = raw["pr_header"].strip()
    return {"name": name, "header": header}


def header_for(name: str, header=None) -> str:
    """The first line of a pull request body for the named project.

    An explicit header wins when it is usable. The default name keeps
    today's logo line; any other name gets a plain "Made with" line
    that points at nothing of this repository. Pure. A wrong shape is
    a ValueError.
    """
    if header is not None:
        if not valid_header(header):
            raise ValueError("bad header")
        return header.strip()
    if not valid_name(name):
        raise ValueError("bad project")
    if name == PROJECT_NAME:
        return HEADER
    return f"Made with {name}"


def say(name: str, text: str) -> str:
    """The fixed sentence for the named project. Pure.

    Today's sentences name umwayi-os; any other project name takes its
    place. The default name returns the text unchanged, byte for byte.
    A wrong shape is a ValueError.
    """
    if not valid_name(name):
        raise ValueError("bad project")
    if not isinstance(text, str):
        raise ValueError("bad text")
    if name == PROJECT_NAME:
        return text
    return text.replace(PROJECT_NAME, name)


def _config(root) -> dict:
    """The project's own file as a dict, or {} on any doubt. Never raises."""
    try:
        raw = json.loads(Path(root, "umwayi.json").read_bytes().decode("utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def valid_own_template(value) -> bool:
    """True when value is a usable own-files template: one line with
    `{goal}` and `{task}` in it, a plain relative path otherwise. Pure."""
    if not isinstance(value, str):
        return False
    if not 0 < len(value) <= MAX_TEMPLATE:
        return False
    if "{goal}" not in value or "{task}" not in value:
        return False
    if "\n" in value or "\r" in value or "\x00" in value or "\\" in value:
        return False
    if value.startswith("/"):
        return False
    if any(seg == ".." or not seg for seg in value.split("/")):
        return False
    return True


def own_templates(root) -> list:
    """The project's own-files templates: at most MAX_OWN, possibly none.
    A missing key, a bad list, or a bad entry falls back to today's two,
    so this repository reads byte for byte what it always did. An empty
    list means the project wants none. Never raises."""
    raw = _config(root).get("own_files")
    if raw is None:
        return list(DEFAULT_OWN)
    if not isinstance(raw, list) or len(raw) > MAX_OWN:
        return list(DEFAULT_OWN)
    if not all(valid_own_template(v) for v in raw):
        return list(DEFAULT_OWN)
    return list(raw)


def _rendered_ok(path) -> bool:
    """True when a rendered own file is a plain relative path. Pure."""
    if not isinstance(path, str) or not path or len(path) > MAX_TEMPLATE:
        return False
    if "\x00" in path or "\\" in path or path.startswith("/"):
        return False
    if any(ord(c) < 32 or ord(c) == 127 for c in path):
        return False
    parts = [p for p in path.split("/") if p not in ("", ".")]
    if not parts or ".." in parts:
        return False
    return True


def own_files_for(root, goal, task) -> tuple:
    """The own files of one task for the project at root, by right.

    The default is today's two docs parts, so callers that never set
    the key keep today's behaviour byte for byte. An empty tuple means
    the project wants none: the plan check must not require them, the
    builder card must not tell the builder to write them, the tester
    scope must not name them, and the pull request text must not
    mention a docs part. A bad goal or task id is a ValueError; a bad
    file falls back to the default, never raises."""
    if not (isinstance(goal, str) and isinstance(task, str)
            and _GOAL.fullmatch(goal) and _TASK.fullmatch(task)):
        raise ValueError("bad goal or task")
    default = tuple(t.format(goal=goal, task=task) for t in DEFAULT_OWN)
    try:
        found = tuple(t.format(goal=goal, task=task)
                      for t in own_templates(root))
    except (KeyError, ValueError, IndexError):
        return default
    if len(set(found)) != len(found):
        return default
    if not all(_rendered_ok(p) for p in found):
        return default
    return found


def valid_test_command(value) -> bool:
    """True when value is a usable test command: one printable line of
    1 to MAX_TEST_COMMAND characters. Pure."""
    return (isinstance(value, str) and 0 < len(value) <= MAX_TEST_COMMAND
            and "\n" not in value and "\r" not in value
            and value.isprintable())


def test_command(root) -> str:
    """The command a task's tests run for the project at root. The
    default is today's `python3 -m unittest`, so this repository keeps
    today's words byte for byte. A bad file or value falls back to the
    default. Never raises."""
    raw = _config(root).get("test_command")
    if raw is None:
        return DEFAULT_TEST_COMMAND
    if not valid_test_command(raw):
        return DEFAULT_TEST_COMMAND
    return raw


def project_tools(root) -> dict:
    """Which repo tools the project at root uses: `merge_main`,
    `pr_number` and `generated_files`, each a bool defaulting to true.
    True is today's behaviour: use the tool when the worktree holds
    it. Unknown keys are ignored, a bad entry keeps its default, and
    a bad file keeps all defaults. Never raises."""
    out = dict(DEFAULT_TOOLS)
    raw = _config(root).get("tools")
    if not isinstance(raw, dict):
        return out
    for name in TOOL_NAMES:
        if name in raw and isinstance(raw[name], bool):
            out[name] = raw[name]
    return out


def tool_enabled(root, name) -> bool:
    """True when the project at root uses the named repo tool. Unknown
    names read as false. A bad file reads as today's behaviour, which
    is enabled. Never raises."""
    if name not in TOOL_NAMES:
        return False
    try:
        return project_tools(root).get(name, True) is True
    except Exception:  # noqa: BLE001  any doubt keeps today's behaviour
        return True


def commit_author(root) -> tuple:
    """(name, email) the supervisor's commits name for the project at
    root. The default is today's pair, so this repository keeps today's
    commits byte for byte. A bad file or value falls back to the
    default. Never raises."""
    default = DEFAULT_COMMIT_AUTHOR
    raw = _config(root).get("commit_author")
    if not isinstance(raw, dict):
        return default
    name, email = raw.get("name"), raw.get("email")
    if not (isinstance(name, str) and 0 < len(name) <= 100
            and "\n" not in name and "\r" not in name and name.isprintable()):
        return default
    if not (isinstance(email, str) and 0 < len(email) <= 200 and "@" in email
            and " " not in email and "\n" not in email and "\r" not in email):
        return default
    return (name, email)


def excerpts(root):
    """The excerpt allowance of the project at root: False, True, a
    list of agent names, or None when the key is absent.

    False means off for all helpers; True means on for all helpers,
    Muse included, on any root, public or not; a list means on for
    those agents only. A missing file, a missing key or a value
    outside its shape reads as None, which keeps the default: on for
    every known helper on a root the owner marked public, off
    otherwise. Never raises."""
    raw = _config(root).get("excerpts")
    if raw is None:
        return None
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, list) and all(isinstance(name, str) and name
                                    for name in raw):
        return list(raw)
    return None
