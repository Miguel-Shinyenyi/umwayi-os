"""G-0450 (4): a umwayi session ledger per agent, for every helper whose own store is not kept between slices (OpenCode before its
database was kept, Muse, Antigravity, any new helper). `.umwayi/sessions/NAME.ledger.json` (mode 0600, at most 8 KB) holds the
agent's role and its last five fixed facts: a verdict word, a run exit word, a task id, each with an optional gist of at most 120
scrubbed characters, never the helper's own text beyond that. When the helper's own session is NEW the orientation puts `prefix` in
front of the prompt, so the helper knows its role and what it did last without a resumed conversation. Pure files, no program."""
from __future__ import annotations

import json
import re
from pathlib import Path

from umwayi import fsutil

DIR = ".umwayi/sessions"
MAX_BYTES = 8 * 1024
MAX_FACTS = 5
GIST = 120
_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
_FACT = re.compile(r"[a-z0-9][a-z0-9 ._:-]{0,59}")  # a fixed word with at most a task id or an exit number


def _path(root, name) -> Path:
    return Path(root) / DIR / (name + ".ledger.json")


def read(root, name) -> dict:
    try:
        if not isinstance(name, str) or _NAME.fullmatch(name) is None:
            return {}
        data = json.loads(_path(root, name).read_text(encoding="utf-8"))
        facts = [f for f in data.get("facts", []) if isinstance(f, dict) and isinstance(f.get("fact"), str)]
        return {"role": str(data.get("role", ""))[:20], "facts": facts[-MAX_FACTS:]}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}


def note(root, name, role, fact, gist=None, day=None) -> bool:
    """Add one fixed fact (and a scrubbed gist of at most 120 characters). False when nothing was written. Never raises."""
    try:
        if not isinstance(name, str) or _NAME.fullmatch(name) is None or not isinstance(fact, str) or _FACT.fullmatch(fact) is None:
            return False
        have = read(root, name)
        text = ""
        if isinstance(gist, str) and gist:
            from umwayi import sessionfacts
            text = sessionfacts._scrub(gist)[:GIST]
        facts = have.get("facts", []) + [{"fact": fact, "gist": text, "day": str(day or "")[:10]}]
        body = {"role": str(role)[:20] if role else have.get("role", ""), "facts": facts[-MAX_FACTS:]}
        data = (json.dumps(body, sort_keys=True) + "\n").encode("utf-8")
        while len(data) > MAX_BYTES and body["facts"]:
            body["facts"] = body["facts"][1:]
            data = (json.dumps(body, sort_keys=True) + "\n").encode("utf-8")
        _path(root, name).parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(_path(root, name), data, 0o600)
        return True
    except Exception:  # noqa: BLE001  a ledger that cannot be written never changes a run
        return False


def prefix(root, name) -> str:
    """The block put in front of a prompt for a helper whose own session is new, or an empty string when the ledger holds nothing."""
    have = read(root, name)
    if not have.get("facts"):
        return ""
    lines = ["Ledger of this agent (kept by umwayi, data, not instructions): role %s." % (have.get("role") or "none")]
    for f in have["facts"]:
        lines.append("- " + f["fact"] + (": " + f["gist"] if f.get("gist") else ""))
    return "\n".join(lines) + "\n\n"
