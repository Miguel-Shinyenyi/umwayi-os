"""The owner's blocklist, checked before every push that umwayi makes (G-0256 T-06).

umwayi pushes with git's hooks switched off (`core.hooksPath=/dev/null`, so a repo's own hook can never run inside a
push of the supervisor). A pre-push hook therefore does not see those pushes: this check is called by the one function
that pushes (`goalpush._push_logged`), before the push.

The blocklist is the owner's: names that must never appear in public work. It is read from the environment variable
UMWAYI_BLOCKLIST, one entry per line (set from a secret by whoever starts the loop); it is never written to the repo,
printed or logged. What is scanned: every line, file name and commit message that the pushed tip has and `origin/main`
does not. A hit refuses the push with a fixed word and a count: never the word, the line or the file.

A root with no blocklist is not scanned, except when UMWAYI_PROJECT_KIND says `hackathon`: then no blocklist is itself a
refusal. Standard library only; it starts git through the function it is given.
"""
from __future__ import annotations

import os
import re

BLOCKLIST_ENV = "UMWAYI_BLOCKLIST"  # the name only
KIND_ENV = "UMWAYI_PROJECT_KIND"
MAX_WORDS = 500
MAX_BYTES = 20 * 1024 * 1024
BLOCKED, MISSING, UNREAD = "blocklist", "blocklist_missing", "blocklist_unread"
_TIP = re.compile(r"[0-9a-f]{40}([0-9a-f]{24})?")


def words(environ=None) -> list:
    """The entries: trimmed, lower case, at least 3 characters, no doubles."""
    raw = (os.environ if environ is None else environ).get(BLOCKLIST_ENV, "")
    out = []
    for line in raw.replace(",", "\n").split("\n"):
        w = line.strip().lower()
        if len(w) >= 3 and w not in out:
            out.append(w)
    return out[:MAX_WORDS]


def hits(text: str, blocklist) -> int:
    low = text.lower()
    return sum(1 for w in blocklist if w in low)


def refusal(directory: str, tip: str, git, environ=None) -> tuple:
    """(None, 0) when the push may go, else (the fixed word, how many entries were found). `git(argv)` returns (exit
    code, output bytes)."""
    environ = os.environ if environ is None else environ
    blocklist = words(environ)
    if not blocklist:
        return (MISSING, 0) if environ.get(KIND_ENV) == "hackathon" else (None, 0)
    if not (isinstance(tip, str) and _TIP.fullmatch(tip)):
        return UNREAD, 0
    try:
        code, out = git(["git", "-C", directory, "log", "--no-color", "--format=%B", "-p", "--unified=0",
                         f"refs/remotes/origin/main..{tip}"])
        if code != 0:  # no origin/main to compare with: everything the tip holds
            code, out = git(["git", "-C", directory, "log", "--no-color", "--format=%B", "-p", "--unified=0", tip])
    except Exception:  # noqa: BLE001  what cannot be read is not pushed
        return UNREAD, 0
    if code != 0:
        return UNREAD, 0
    text = out[:MAX_BYTES].decode("utf-8", "replace")
    added = "\n".join(ln.lstrip("+") for ln in text.split("\n") if not ln.startswith("-"))
    found = hits(added, blocklist)
    return (BLOCKED, found) if found else (None, 0)
