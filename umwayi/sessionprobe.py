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

ENV = "UMWAYI_SESSION_PROBE"  # `1` on; `0` or no word is off (G-0375, G-0376: every step that spends requests waits for the owner)
FILE = ".umwayi/session-probe.json"
TRIES_PER_DAY = 2
CREATED_LINE = "Session probe: %s created (works), context and code map given (%.1f KB)"
CREATED_BARE_LINE = "Session probe: %s created (works), context and code map not given (%s)"
RESUMED_LINE = "Session probe: %s resumed (works)"
NO_FLAG_LINE = "Session probe: %s created, no session flag in its CLI, probed in a fresh turn (%s)"
FAILED_LINE = "Session probe: %s did not work (%s)"
ONLY_LINE = "Session probe only: the seed pushes, Boot and the goal loop were not started"
SKIP_LINE = "Session probe: %s skipped (%s)"
OVER_LINE = "Session probe: %s skipped (the probe time is used)"  # G-0405: a helper the probe time did not reach is never silently lost
TURN_S = 45  # G-0405: wall seconds of ONE probe turn of a route CLI (run 9: the answering ones took 4 to 9 s; a helper that waits for a login hangs)
HEAVY_TURN_S = {"claude": 90, "muse": 90}  # the two helpers whose turns run a model with tools: their turns may be longer
ONLY_SHARE = (2, 3)  # an only-this run gives the session probe two thirds of the slice; the model rows have the rest (G-0378)


def turn_seconds(cli) -> int:
    """G-0405: the wall time a probe turn of `cli` may take. A turn that is not answered by then is a failed turn."""
    return HEAVY_TURN_S.get(cli, TURN_S)
CLEARED_LINE = "Session probe only: day record cleared, every helper and model row is tried again (the daily cap of 2 tries is for runs that are not only-this)"


def on(environ) -> bool:
    return (environ or {}).get(ENV) == "1"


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


def note(root, cli, day, ok, run=None) -> bool:
    """Count one try of the helper today. False when the file could not be written (never an error). G-0377 (Q-1062): with a
    `run` id, every turn of ONE run is one try (a create turn and its fresh fallback turn no longer use both daily tries), and
    a worked turn of the run stays worked. Without a run id every call counts, as before."""
    record = load(root)
    row = record.get(cli) if isinstance(record.get(cli), dict) else {}
    same_day = row.get("day") == day
    tries = row.get("tries", 0) if same_day and isinstance(row.get("tries"), int) else 0
    if run is not None and same_day and row.get("run") == run and tries:
        record[cli] = {"day": day, "tries": tries, "ok": bool(ok) or row.get("ok") is True, "run": run}
    else:
        record[cli] = {"day": day, "tries": tries + 1, "ok": bool(ok)}
        if run is not None:
            record[cli]["run"] = run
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


def clear(root) -> bool:
    """G-0377 (Q-1062): the owner's `session-probe-now PROJECT --again`: drop the day record so the next only-this run probes
    every helper again. True when there is no record afterwards (also when there was none)."""
    try:
        (Path(root) / FILE).unlink()
    except FileNotFoundError:
        return True
    except OSError:
        return False
    return True
