"""Goal merge, the refusal only (docs/github-access-design.md step 3; blocker B5 of G-0149). umwayi-os never merges a pull request: the
merge word stays with the owner. This module builds the rules action `goal_merge`, asks the rules once and writes the answer to the
logbook, and then refuses, whatever the answer was. It has no `gh`, no git and no network.

    {"type": "goal_merge", "goal": "G-0002", "task": "T-01", "repo": "owner/name", "pr": 42}

Why build a refusal: so the question exists, is logged and is tested before any merge is built, and so a later pull request that adds a
real merge must change `refuse` on purpose (its test names this). `goal_merge` is on the never list of graded autonomy (umwayi/rules.py).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from umwayi import rules

TYPE = "goal_merge"
REFUSAL = ("refused: umwayi-os does not merge. The merge is the owner's word, at the owner's terminal "
           "(docs/github-access-design.md, step 3 is designed, not built). Allowed next: ask the owner to review and merge.")
_GOAL = re.compile(r"^G-[A-Z]?[0-9]{4,6}$")
_TASK = re.compile(r"^T-[0-9]{2,4}$")
_REPO = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9._-]{1,100}$")


class MergeRefused(ValueError):
    """A name is not in its fixed shape. The message never carries the text it refused."""


def action(goal: str, task: str, repo: str, pr: int) -> dict:
    """The rules action for merging one pull request of a goal task. Every field is checked against a fixed shape first."""
    if not isinstance(goal, str) or not _GOAL.match(goal):
        raise MergeRefused("the goal id is not in the shape G-0001")
    if not isinstance(task, str) or not _TASK.match(task):
        raise MergeRefused("the task id is not in the shape T-01")
    if not isinstance(repo, str) or not _REPO.match(repo) or repo.endswith(".git"):
        raise MergeRefused("the repo is not in the shape owner/name")
    if not isinstance(pr, int) or isinstance(pr, bool) or not 0 < pr < 10_000_000:
        raise MergeRefused("the pull request number is not a whole number above 0")
    return {"type": TYPE, "goal": goal, "task": task, "repo": repo, "pr": pr}


def refuse(root, act: dict, when: str, kill_state: str | None = None) -> tuple:
    """Ask the rules and log the answer, then refuse. Returns ("refused", the rules' answer word: "yes", "no", "ask" or "unlogged").
    The first word is always "refused": even a Yes rule does not make umwayi merge (B5 builds the question and the refusal only)."""
    decision, logged = rules.check_and_log(json.dumps(act), Path(root) / "rules.yaml", Path(root), when, kill_state=kill_state)
    if not logged:
        return "refused", "unlogged"
    if decision.answer == rules.NO:
        return "refused", "no"
    if decision.answer == rules.YES and decision.autonomy is None:
        return "refused", "yes"
    return "refused", "ask"
