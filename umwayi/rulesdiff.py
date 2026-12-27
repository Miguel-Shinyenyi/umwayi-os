"""G-0716n (guide G-0409 note 4): which rules exist only in the owner's copy of rules.yaml.

The owner's copy is the file on the root (the Mac copy, placed by the seed). The template is the tracked rules.yaml of the repo. Only the rule
ids and titles are read, by line, and only ids and titles are ever returned or printed: never a rule text, a cause or a matcher. A file that
cannot be read gives an empty answer, never an error. This module does not write any file."""
from __future__ import annotations

import re
from pathlib import Path

_ID = re.compile(r"^\s*-\s+id:\s*['\"]?([A-Za-z0-9][A-Za-z0-9_.-]{0,80})['\"]?\s*$")
_TITLE = re.compile(r"^\s{2,}title:\s*(.*?)\s*$")
LINE_RULES = "Rules: %d rules, %d only in the owner copy"
LINE_RULES_NO_TEMPLATE = "Rules: %d rules, %d only in the owner copy (the repo template could not be read, so none is counted)"
MAX_BYTES = 512 * 1024


def read_text(path) -> str:
    """The text of a regular file of at most MAX_BYTES, or an empty string. A link or a missing file gives an empty string."""
    try:
        p = Path(path)
        if p.is_symlink() or not p.is_file() or p.stat().st_size > MAX_BYTES:
            return ""
        return p.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""


def rule_titles(text: str) -> dict:
    """{rule id: title} in file order. The title is the `title:` line that follows the id line of the same rule ("" when the rule has none)."""
    found: dict = {}
    current = None
    for line in (text or "").splitlines():
        m = _ID.match(line)
        if m:
            current = m.group(1)
            found.setdefault(current, "")
            continue
        t = _TITLE.match(line)
        if t and current is not None and not found[current]:
            found[current] = t.group(1).strip().strip("'\"")
    return found


def only_in_owner(owner_text: str, template_text: str) -> list:
    """[(id, title)] of the rules of the owner's copy whose id is not in the template, in file order."""
    base = rule_titles(template_text)
    return [(rid, title) for rid, title in rule_titles(owner_text).items() if rid not in base]


def boot_line(owner_text: str, template_text) -> str:
    """The slice boot line: the number of rules of the owner's copy and how many of them are only there. `template_text` None: the template could
    not be read. Never a rule text."""
    owner = rule_titles(owner_text)
    if template_text is None:
        return LINE_RULES_NO_TEMPLATE % (len(owner), 0)
    return LINE_RULES % (len(owner), len(only_in_owner(owner_text, template_text)))
