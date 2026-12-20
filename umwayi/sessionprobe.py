"""G-0370: the session probe of the Modal slice. Pure rules and fixed lines; it starts no program and reads no network.

The owner's order (2026-12-20): before anything else in a slice, every installed helper opens its ONE project session (resumes
it when the project holds an id, creates it when not), answers the probe prompt as that session's turn, and the answer filters
which helpers are used. Then each NEWLY created session that answered gets the context and the code map as its next turn. A
resumed session already holds them. A helper that did not answer gets nothing. `deploy/container.py` runs the turns; this file
keeps the day record (`.umwayi/session-probe.json`: per helper the UTC day, the tries and whether it worked) and the lines."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

ENV = "UMWAYI_SESSION_PROBE"  # `0` off, `1` on; with no word it is on inside a Modal container only
FILE = ".umwayi/session-probe.json"
TRIES_PER_DAY = 2
CREATED_LINE = "Session probe: %s created (works), context and code map given (%.1f KB)"
CREATED_BARE_LINE = "Session probe: %s created (works), context and code map not given (%s)"
RESUMED_LINE = "Session probe: %s resumed (works)"
NO_FLAG_LINE = "Session probe: %s created, no session flag in its CLI, probed in a fresh turn (%s)"
FAILED_LINE = "Session probe: %s did not work (%s)"
ONLY_LINE = "Session probe only: the seed pushes, Boot and the goal loop were not started"
SKIP_LINE = "Session probe: %s skipped (%s)"


def on(environ) -> bool:
    word = (environ or {}).get(ENV)
    if word is not None:
        return word == "1"
    return (environ or {}).get("MODAL_IS_REMOTE") == "1"


def today(now=None) -> str:
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() if now is None else now))


def load(root) -> dict:
    try:
        data = json.loads((Path(root) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def due(record, cli, day, only=False) -> str:
    """'' when the helper is probed now, else the fixed reason word: `tried twice today`, or `worked today`."""
    row = record.get(cli) if isinstance(record, dict) else None
    if not isinstance(row, dict) or row.get("day") != day:
        return ""
    tries = row.get("tries")
    if isinstance(tries, int) and not isinstance(tries, bool) and tries >= TRIES_PER_DAY:
        return "tried twice today"
    if row.get("ok") is True and not only:
        return "worked today"
    return ""


def note(root, cli, day, ok) -> bool:
    """Count one try of the helper today. False when the file could not be written (never an error)."""
    record = load(root)
    row = record.get(cli) if isinstance(record.get(cli), dict) else {}
    tries = row.get("tries", 0) if row.get("day") == day and isinstance(row.get("tries"), int) else 0
    record[cli] = {"day": day, "tries": tries + 1, "ok": bool(ok)}
    try:
        path = Path(root) / FILE
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(record, sort_keys=True), encoding="utf-8")
        os.replace(tmp, path)
        return True
    except OSError:
        return False


def summary(created, resumed, failed, no_flag, given) -> str:
    return (f"Session probes: {created} created, {resumed} resumed, {failed} failed, {no_flag} without a session flag; "
            f"context and code map given to {given}")
