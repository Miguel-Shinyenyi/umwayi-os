"""Muse try 7, step 8: what went wrong since the last ask, per area.

The questions that ask what would make a goal flawless do not run on
opinion alone. This module gathers, per area of the code map, what went
wrong since the last ask: refused records and why, waits for the owner,
fix tries, conflicts, tasks the run gave up on, and findings of a scan.
That list goes to the panel with the judge slice and the order, so the
ask starts from the failures the project really had.

Pure: the standard library only, no helper, nothing read from disk.
Every event, the map and the tree arrive as arguments; the caller reads
the files. Every root, claim and limit arrives as an argument too, so no
path of any one project is named here. An event is a plain dict:

  {"kind": word, "area": [paths], "day": "YYYY-MM-DD", "word": reason word}

kind is one of KINDS, area holds the task file paths the failure
touched, day is the calendar day it was recorded, and word is the fixed
reason word (the refusal word, the state reason, the fix result, the
scan finding). `gather` counts them per map area, `evidence_lines`
renders the prompt lines, and `ask_key` with `should_ask` keys one ask
so the same state is never asked twice, with a bound on asks per day.
`events_from_goal_records` turns goal records into those dicts.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone

OUTSIDE = "outside"

KINDS = ("refused", "failed", "stopped", "owner", "fix", "conflict", "scan")

FIX_RESULTS = ("failed", "passed")

_FALLBACK_DAY = "1970-01-01"

_DAY_RE = re.compile(r"\d{4}-\d{2}-\d{2}")


def _day_ok(value) -> bool:
    """True for a real calendar day in YYYY-MM-DD shape."""
    if not isinstance(value, str) or _DAY_RE.fullmatch(value) is None:
        return False
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        return False
    return True


def _area_names(code_map) -> list:
    """The area names of a code map record, in map order."""
    areas = code_map.get("areas") if isinstance(code_map, dict) else None
    out = []
    if not isinstance(areas, list):
        return out
    for entry in areas:
        name = entry.get("area") if isinstance(entry, dict) else None
        if isinstance(name, str) and name and name not in out:
            out.append(name)
    return out


def _holds(area: str, path: str) -> bool:
    """True when the map area holds the path: equal, below, or the root."""
    if area == ".":
        return True
    return path == area or path.startswith(area + "/")


def _longest(areas: list, path: str) -> str:
    """The longest map area that holds the path, else the outside word."""
    best = ""
    for name in areas:
        if _holds(name, path) and len(name) > len(best):
            best = name
    return best if best else OUTSIDE


def _counts() -> dict:
    return {"total": 0, "kinds": {}, "words": {}}


def _tally(found: dict, name: str, kind: str, word: str) -> None:
    rec = found.get(name)
    if rec is None:
        rec = {"area": name, "total": 0, "kinds": {}, "words": {}}
        found[name] = rec
    rec["total"] += 1
    rec["kinds"][kind] = rec["kinds"].get(kind, 0) + 1
    rec["words"][word] = rec["words"].get(word, 0) + 1


def gather(events, code_map, since):
    """Count the events per area of the map since the day `since`.

    Each path of an event maps to the longest map area that holds it;
    an event with no area, or with paths no area holds, counts under
    the fixed name outside. An event that touches several areas counts
    once in each. Only events on or after `since` count. Returns a list
    of {"area", "total", "kinds", "words"} records, most events first,
    then area name. An event with a bad kind, word or day is left out.
    """
    if since is not None and not _day_ok(since):
        raise ValueError("refused: since is not a calendar day.")
    areas = _area_names(code_map)
    found: dict = {}
    for event in events or ():
        if not isinstance(event, dict):
            continue
        kind = event.get("kind")
        word = event.get("word")
        day = event.get("day")
        if kind not in KINDS:
            continue
        if not isinstance(word, str) or not word:
            continue
        if not _day_ok(day):
            continue
        if since is not None and day < since:
            continue
        raw = event.get("area")
        paths = [p for p in raw if isinstance(p, str) and p] if isinstance(raw, list) else []
        names = {_longest(areas, p) for p in paths} or {OUTSIDE}
        for name in names:
            _tally(found, name, kind, word)
    return sorted(found.values(), key=lambda rec: (-rec["total"], rec["area"]))


def _ranked(counts: dict) -> list:
    """The (word, count) pairs, most first, then word order."""
    return sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))


def evidence_lines(gathered, limit):
    """The text lines for a prompt: fixed words and counts only.

    One line per area record: the area, the event count, the counts per
    kind and the counts per reason word. No title and no task text path
    ever appear: only map area names, fixed kind words and numbers. The
    lines are cut to `limit` lines.
    """
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 0:
        raise ValueError("refused: the limit is not a whole number.")
    lines = []
    for rec in gathered or ():
        if not isinstance(rec, dict):
            continue
        area = rec.get("area")
        total = rec.get("total")
        kinds = rec.get("kinds")
        words = rec.get("words")
        if not isinstance(area, str) or not area:
            continue
        if not isinstance(total, int) or isinstance(total, bool) or total < 0:
            continue
        if not isinstance(kinds, dict) or not isinstance(words, dict):
            continue
        kind_part = ", ".join(f"{kind} {count}" for kind, count in _ranked(kinds))
        word_part = ", ".join(f"{word} {count}" for word, count in _ranked(words))
        line = f"{area}: {total} events ({kind_part}; words: {word_part})"
        lines.append(line)
    return lines[:limit]


def ask_key(main_goal_text, tree, gathered, version="") -> str:
    """The sha256 hex that keys one ask: stable for equal state.

    `version` is the caller code version: a changed prompt template
    gives a new key for the same inputs, so the ask runs again. An
    empty version keys exactly as before.
    """
    payload = {"text": main_goal_text, "tree": tree, "gathered": gathered}
    if version:
        payload["version"] = version
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def should_ask(key, asked_keys, today, asked_today, max_per_day):
    """Whether the ask keyed by `key` runs now, with the fixed word.

    `asked_keys` holds the keys asked before, `asked_today` how many
    asks ran today, `max_per_day` the bound. A key seen before gives
    (False, "same"), a day at its bound gives (False, "limit"), else
    (True, "new").
    """
    if not _day_ok(today):
        raise ValueError("refused: today is not a calendar day.")
    if not isinstance(asked_today, int) or isinstance(asked_today, bool) or asked_today < 0:
        raise ValueError("refused: the count for today is not a whole number.")
    if not isinstance(max_per_day, int) or isinstance(max_per_day, bool) or max_per_day < 1:
        raise ValueError("refused: the daily bound is not a whole number.")
    seen = set(asked_keys) if asked_keys is not None else set()
    if key in seen:
        return (False, "same")
    if asked_today >= max_per_day:
        return (False, "limit")
    return (True, "new")


def _record_day(explicit, goal, fallback):
    """The valid day for an event: the task day, the goal day, the goal
    creation day, the caller fallback, else the first day of 1970."""
    for candidate in (explicit, (goal or {}).get("day") if isinstance(goal, dict) else None):
        if _day_ok(candidate):
            return candidate
    created = goal.get("created") if isinstance(goal, dict) else None
    if isinstance(created, int) and not isinstance(created, bool) and created >= 0:
        try:
            return datetime.fromtimestamp(created, tz=timezone.utc).date().isoformat()
        except (ValueError, OverflowError, OSError):
            pass
    if _day_ok(fallback):
        return fallback
    return _FALLBACK_DAY


def _packet_files(task) -> list:
    """The sorted file paths of a task packet, or [] when unreadable."""
    packet = task.get("packet") if isinstance(task, dict) else None
    files = packet.get("files") if isinstance(packet, dict) else None
    if not isinstance(files, (list, tuple)):
        return []
    return sorted({f for f in files if isinstance(f, str) and f})


def _fix_events(task, files: list, day: str) -> list:
    """One fix event per well formed fix try event of the task."""
    raw = task.get("events") if isinstance(task, dict) else None
    if not isinstance(raw, list):
        return []
    out = []
    for entry in raw:
        if not isinstance(entry, dict) or entry.get("kind") != "fix_try":
            continue
        data = entry.get("data")
        if not isinstance(data, dict):
            continue
        result = data.get("result")
        if result not in FIX_RESULTS:
            continue
        out.append({"kind": "fix", "area": list(files), "day": day, "word": result})
    return out


def events_from_goal_records(records, day=None) -> list:
    """The evidence dicts of goal records: refused goals by their refusal
    word, stopped or failed tasks, tasks that need the owner, and fix
    tries from well formed fix try events of each task. Nothing else.

    `records` holds (goal, tasks) pairs, or {"goal", "tasks"} dicts, in
    the shape the goal state files use: the goal holds `refused`,
    `created` and an optional `day`; each task holds `state`, `reason`,
    `dropped`, its `packet` with `files`, an optional `day` and optional
    `events`. A dropped task gives nothing. Days fall back from the task
    to the goal to the goal creation day to `day`, else 1970-01-01.
    """
    out = []
    for item in records or ():
        if isinstance(item, dict):
            goal, tasks = item.get("goal"), item.get("tasks")
        elif isinstance(item, (list, tuple)) and len(item) == 2:
            goal, tasks = item
        else:
            continue
        if not isinstance(goal, dict):
            continue
        goal_day = _record_day(None, goal, day)
        refused = goal.get("refused")
        kept = [t for t in tasks if isinstance(t, dict) and not t.get("dropped")] \
            if isinstance(tasks, (list, tuple)) else []
        if isinstance(refused, str) and refused:
            files = sorted({f for t in kept for f in _packet_files(t)})
            out.append({"kind": "refused", "area": files, "day": goal_day, "word": refused})
        for task in kept:
            state = task.get("state")
            reason = task.get("reason")
            files = _packet_files(task)
            task_day = _record_day(task.get("day"), goal, day)
            if state in ("failed", "stopped"):
                out.append({"kind": state, "area": files, "day": task_day,
                            "word": reason if isinstance(reason, str) and reason else "unknown"})
            elif state == "needs owner":
                out.append({"kind": "owner", "area": files, "day": task_day,
                            "word": reason if isinstance(reason, str) and reason else "unknown"})
            out.extend(_fix_events(task, files, task_day))
    return out
