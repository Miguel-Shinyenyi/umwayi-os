"""G-0483 C (Q-1221): the models an agent names in agents.yaml against the list the helper prints itself.

Droid prints its list of built in models when it is given a model it does not know (`droid exec -m zzz hi` exits 1 at once, before
any network use). This module reads that text. It starts nothing and edits nothing: `unknown` returns the names the helper does not
list, and the caller only logs them. Pure."""
from __future__ import annotations

import re

# platform -> (argv words after the program that make the helper print its list, the parser)
PROBE_ARGV = {"droid": ("exec", "-m", "zzz", "hi")}
_HEADER = re.compile(r"^\s*Available built-in models:\s*$", re.IGNORECASE | re.MULTILINE)
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/+-]{0,79}")


def parse_droid(text) -> list:
    """The model names of the list after the line `Available built-in models:` (comma separated, up to the next blank line).
    An empty list when the text holds no such list (the helper did not print one)."""
    if not isinstance(text, str):
        return []
    m = _HEADER.search(text)
    if m is None:
        return []
    names = []
    for line in text[m.end():].splitlines():
        if not line.strip():
            if names:
                break
            continue
        for part in line.split(","):
            part = part.strip()
            if _NAME.fullmatch(part):
                names.append(part)
    return names


PARSERS = {"droid": parse_droid}


def unknown(models, listed) -> list:
    """The names in `models` that `listed` does not hold, in order, compared without case. `default` is never named. With an empty
    `listed` (no list was read) nothing is called unknown."""
    have = {str(x).lower() for x in listed}
    if not have:
        return []
    return [m for m in models if isinstance(m, str) and m != "default" and m.lower() not in have]


def line(agent, platform, name) -> str:
    return f"Models: {agent} lists {name}, {platform} does not know it"
