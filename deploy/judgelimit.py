"""G-0446 point 5 (the owner, 2026-12-22): a judge whose run ended with the usage limit class is out for the day.

`.umwayi/judges-at-limit.json` (0600) holds the day and the agent names that hit their usage limit that day. A judge on the list is
not asked again that day: its seat is silent at once, so the reserve sits in with no second ask, and the draw of the next votes
leaves it out. The record of another day reads as empty. Names and one day only, never text. Nothing here starts a program."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

FILE = ".umwayi/judges-at-limit.json"
LINE = "Panel: judge %s is at its usage limit today, the reserve sits in."
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
MAX_NAMES = 32


def today() -> str:
    return time.strftime("%Y-%m-%d", time.gmtime())


def out_today(root, day=None) -> set:
    """The names at their limit today. Unreadable or another day: none."""
    try:
        data = json.loads((Path(root) / FILE).read_text(encoding="utf-8"))
        if data.get("day") != (day or today()):
            return set()
        return {n for n in data.get("names", []) if isinstance(n, str) and _NAME.fullmatch(n)}
    except (OSError, ValueError, AttributeError, TypeError):
        return set()


def mark(root, name, day=None) -> bool:
    """Add `name` to today's list. False when it cannot be written."""
    try:
        day = day or today()
        if not isinstance(name, str) or not _NAME.fullmatch(name):
            return False
        names = sorted(out_today(root, day) | {name})[:MAX_NAMES]
        path = Path(root) / FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            os.write(fd, (json.dumps({"day": day, "names": names}, sort_keys=True) + "\n").encode("utf-8"))
        finally:
            os.close(fd)
        os.replace(tmp, path)
        return True
    except OSError:
        return False
