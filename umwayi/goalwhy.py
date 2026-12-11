"""The reason a tester or the guide gave, kept for the owner (owner, 2026-12-11: no failure without its why).

The state files, the logbook, the queue, the status and the report hold fixed words only (G-0014), because a helper's
text is not trusted. Its one line is kept apart, in `.umwayi/goals/G-0007/T-02.why.log`: owner only (0600), every line
redacted and printable, the file capped. umwayi never reads it back and never puts it in a prompt. A line that cannot be
written is said, not dropped in silence, and changes no outcome.
"""
from __future__ import annotations

import os

from umwayi import feedback, goalstate as gs
from umwayi.errors import UmwayiError

MAX_BYTES = 64 * 1024
MAX_LINE = 400


def path(root, goal, task):
    return gs.events_path(root, goal, task).with_name(f"{task}.why.log")  # events_path checks both ids


def shown(goal, task) -> str:
    """The path as it is said to the owner, relative to the root."""
    return f".umwayi/goals/{goal}/{task}.why.log"


def write(root, goal, task, when, lines) -> bool:
    """Append one line for each of `lines`. True when all were written."""
    home = os.path.expanduser("~")
    clean = []
    for line in lines:
        text = feedback.redact(line, home=home, root=str(root))[0]
        text = "".join(c if c.isprintable() else " " for c in text)[:MAX_LINE]
        clean.append(f"{when} {text}\n")
    data = "".join(clean).encode("utf-8", "replace")
    try:
        flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(path(root, goal, task), flags, 0o600)
        try:
            if os.fstat(fd).st_size + len(data) > MAX_BYTES:
                return False
            return os.write(fd, data) == len(data)
        finally:
            os.close(fd)
    except (OSError, UmwayiError, ValueError):
        return False


def there(root, goal, task) -> bool:
    try:
        return path(root, goal, task).is_file()
    except (OSError, UmwayiError, ValueError):
        return False
