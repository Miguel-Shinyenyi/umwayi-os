"""Muse try 7, step 15: the dated part added to the main goal file on agree.

On agree one dated part is added at the end of the main goal file. The
owner text is never rewritten: the new file text holds the old text byte
for byte, then one blank line, then the part. One logbook line goes out
with the hash before and after. The module writes nothing itself; the one
write lives in agree_write through a temp file and rename.

A dated part holds only fixed lines: the heading with the day, the module
line, one line per leaf of the agreed tree as "- id title (area)", and one
line per open question as "? line". Counts and line lengths are capped.

Only the standard library and umwayi are used. No path of any one project
is named here: each root, module name and claim arrives as an argument.
"""

from __future__ import annotations

import hashlib
import re
from datetime import date as _date
from pathlib import Path

from umwayi import fsutil
from umwayi import goaltree

FILE = "main-goal.md"
LIMIT = 60000
MAX_LINE = 300
MAX_LEAVES = 100
MAX_QUESTIONS = 32

LINES = {
    "shape": "refused: the agree data is out of shape.",
    "missing": "refused: the main goal file is not there.",
    "again": "refused: again, this day with this hash already ends the file.",
    "big": "refused: big, the file would grow over the limit.",
}

_DAY_RE = re.compile(r"^## Agreed (\d{4}-\d{2}-\d{2})\s*$")
_HEAD_RE = re.compile(r"^## Agreed \d{4}-\d{2}-\d{2}\s*$")


class AgreeError(Exception):
    """A dated part that cannot be built or added. One fixed word."""

    def __init__(self, word):
        super().__init__(LINES[word])
        self.word = word


def _refuse(word):
    raise AgreeError(word)


def _one_line(text) -> str:
    """One line of at most MAX_LINE characters, no control characters."""
    return " ".join(str(text).split())[:MAX_LINE]


def _day_ok(value) -> bool:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        _date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _day_of(part) -> str | None:
    for line in str(part).splitlines():
        m = _DAY_RE.match(line.strip())
        if m and _day_ok(m.group(1)):
            return m.group(1)
    return None


def _module_of(tree) -> str:
    try:
        name = tree.get("module") if isinstance(tree, dict) else None
    except Exception:
        name = None
    if not isinstance(name, str) or not name.strip():
        _refuse("shape")
    return _one_line(name)


def _leaves_of(tree) -> list:
    try:
        return list(goaltree.leaves(tree))
    except AgreeError:
        raise
    except Exception:
        _refuse("shape")


def _questions_of(record) -> list:
    try:
        if isinstance(record, dict):
            items = record.get("open_questions", ())
        elif isinstance(record, (list, tuple)):
            items = record
        else:
            items = ()
        out = []
        for item in items or ():
            if isinstance(item, str) and item.strip():
                out.append(_one_line(item))
        return out
    except Exception:
        return []


def _leaf_line(node) -> str:
    try:
        node_id = str(node.get("id", "")).strip()
        title = _one_line(node.get("title", ""))
        area = node.get("area", [])
        claims = [_one_line(c)[:200] for c in (area or []) if isinstance(c, str) and c.strip()]
        line = "- %s %s (%s)" % (node_id, title, ", ".join(claims))
        return line[:MAX_LINE]
    except Exception:
        _refuse("shape")


def dated_part(day, tree, record, end_date=None) -> str:
    """The text of one dated part for the day.

    Heading "## Agreed YYYY-MM-DD", then the module line, one "- id title
    (area)" line per leaf of the tree, and one "? line" per open question
    of the record. Bounded in count and in line length. No helper text.
    With an end date one fixed line names it.
    """
    if not _day_ok(day):
        _refuse("shape")
    module = _module_of(tree)
    leaves = _leaves_of(tree)
    questions = _questions_of(record)
    lines = ["## Agreed %s" % day, "", "Module: %s" % module, ""]
    if end_date is not None:
        if not _day_ok(str(end_date)):
            _refuse("shape")
        lines.append("Ends: %s" % str(end_date))
        lines.append("")
    for node in leaves[:MAX_LEAVES]:
        lines.append(_leaf_line(node))
    for asked in questions[:MAX_QUESTIONS]:
        lines.append("? %s" % asked[: MAX_LINE - 2])
    return "\n".join(lines) + "\n"


def with_part(text, part, limit=LIMIT) -> str:
    """The file text with the part added after the whole old text.

    The new text holds the old text byte for byte, then one blank line,
    then the part. Refuses with "again" when a part for the same day with
    the same hash already ends the file, and with "big" over the limit.
    """
    if not isinstance(text, str) or not isinstance(part, str):
        _refuse("shape")
    day = _day_of(part)
    if day is None:
        _refuse("shape")
    try:
        cap = int(limit)
    except Exception:
        _refuse("shape")
    if not part.endswith("\n"):
        part = part + "\n"
    if text.endswith(part) or (text and text.rstrip("\n").endswith(part.rstrip("\n"))):
        _refuse("again")
    tail_at = text.rfind("## Agreed %s" % day)
    if tail_at >= 0:
        tail = text[tail_at:]
        if tail.rstrip("\n") == part.rstrip("\n"):
            _refuse("again")
        if hashlib.sha256(tail.rstrip("\n").encode("utf-8")).hexdigest() == hashlib.sha256(
            part.rstrip("\n").encode("utf-8")
        ).hexdigest():
            _refuse("again")
    if text == "":
        new = part
    elif text.endswith("\n"):
        new = text + "\n" + part
    else:
        new = text + "\n\n" + part
    if len(new) > cap:
        _refuse("big")
    return new


def hashes(before, after) -> tuple:
    """The sha256 hex of each file text, first 16 characters each."""

    def _one(value) -> str:
        if isinstance(value, bytes):
            data = value
        else:
            data = str(value).encode("utf-8")
        return hashlib.sha256(data).hexdigest()[:16]

    return (_one(before), _one(after))


def log_line(day, before_hash, after_hash, added) -> str:
    """One fixed logbook line for the agree: the day, both hashes, the count."""
    count = added
    try:
        count = int(added)
    except Exception:
        count = 0
    return "agreed %s: %s -> %s, %d added." % (str(day), str(before_hash), str(after_hash), count)


def agree_write(root_path, tree, record, day, log, end_date=None) -> str:
    """Add the dated part for the agree to the main goal file.

    Reads the file, builds the part, checks the new text holds the old
    text byte for byte as its prefix, writes through a temp file and
    rename, then calls log once with the logbook line. When any step
    fails nothing is written and no log line goes out.
    """
    if not callable(log):
        _refuse("shape")
    base = Path(root_path)
    target = base if base.name == FILE else base / FILE
    try:
        if target.is_symlink():
            _refuse("shape")
        old_bytes = target.read_bytes()
    except AgreeError:
        raise
    except Exception:
        _refuse("missing")
    try:
        old_text = old_bytes.decode("utf-8")
    except Exception:
        _refuse("shape")
    part = dated_part(day, tree, record, end_date) if end_date else dated_part(day, tree, record)
    new_text = with_part(old_text, part)
    new_bytes = new_text.encode("utf-8")
    if new_bytes[: len(old_bytes)] != old_bytes:
        _refuse("shape")
    try:
        leaves = _leaves_of(tree)
        added = len(leaves[:MAX_LEAVES])
    except Exception:
        added = 0
    before_hash, after_hash = hashes(old_text, new_text)
    line = log_line(day, before_hash, after_hash, added)
    fsutil.atomic_write(target, new_bytes)
    log(line)
    return new_text
