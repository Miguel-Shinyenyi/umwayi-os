"""One JSONL shadow run record per task run: task id, pull request, checks, merge result and stop cause.

A value that is not known is written as an explicit empty value (an empty text, or null for the pull request), never
as a missing key, so every row has the same keys and a reader never has to guess.
"""
from __future__ import annotations

import json

RUN_KEYS = ("task_id", "pr", "checks", "merge_result", "stop_cause")
MERGED, NOT_MERGED = "merged", "not_merged"


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def checks_word(checks) -> str:
    """Pure: one fixed word for GitHub's check list: `green`, `red`, `pending`, or the empty text when there is none.
    A word given as text is kept when it is one of those; anything else reads as empty."""
    if isinstance(checks, str):
        return checks.strip() if checks.strip() in ("green", "red", "pending") else ""
    if not isinstance(checks, (list, tuple)) or not checks:
        return ""
    from deploy import shadow  # late: shadow.py imports this module
    if shadow.checks_failed(checks):
        return "red"
    if shadow.checks_running(checks) or shadow.checks_not_started(checks):
        return "pending"
    return "green" if shadow.checks_green(checks) else "red"


def run_record(task_id, pr, checks=None, merged=None, stop_cause=None) -> dict:
    """Pure: the row of one run. Always the five keys of `RUN_KEYS`. `merged` is True, False or None (unknown)."""
    number = pr if isinstance(pr, int) and not isinstance(pr, bool) and pr > 0 else None
    result = MERGED if merged is True else NOT_MERGED if merged is False else ""
    return {"task_id": _text(task_id), "pr": number, "checks": checks_word(checks), "merge_result": result,
            "stop_cause": _text(stop_cause)}


def append_run_record(file, task_id, pr, checks=None, merged=None, stop_cause=None) -> dict:
    """Append one row to the JSONL `file` and return it."""
    row = run_record(task_id, pr, checks, merged, stop_cause)
    with open(file, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")
    return row
