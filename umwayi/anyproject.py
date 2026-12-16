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
