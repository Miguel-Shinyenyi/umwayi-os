"""Muse try 7, integration B: sync the tree with the recorded goals.

The root recorded goals and tasks say what happened: a merged task,
a task refused twice, or a conflict. Each goal maps to its tree node
through the [node ID] tail of the queue row it was planned from. Each
mapped event runs through goalback.apply_event and the tree is saved.
Idempotent: the same event twice gives the same tree. The loop itself
is never touched here. Pure except for the tree write: the standard
library and the sibling record modules only.
"""

from __future__ import annotations

import re
from pathlib import Path

from umwayi import fsutil
from umwayi import goalback
from umwayi import goaldraw
from umwayi import goallog
from umwayi import goalstate
from umwayi import goaltree
from umwayi import taskqueue

HALT_COUNT = 2  # G-0702c (E36-03): the refusal count that sends a leaf back (`goalback.apply_event`); a halted goal needs no second try

ROW_OF = re.compile(r"Plan the queue task (Q-[A-Z]?\d{4,}):")


def row_of_goal(goal) -> str | None:
    """The queue row id the goal text was planned from, or None."""
    text = goal.get("text") if isinstance(goal, dict) else ""
    found = ROW_OF.match(text) if isinstance(text, str) else None
    return found.group(1) if found else None


def node_of_row(row) -> str | None:
    """The node id from the tail of a queue row, or None."""
    if row is None:
        return None
    for text in (getattr(row, "recommendation", None),
                 getattr(row, "title", None)):
        node = goaldraw.node_of(text)
        if node is not None:
            return node
    return None


def fix_failed_count(root, goal_id, task_id) -> int:
    """How many failed fix tries the task event log holds, else 0."""
    try:
        path = goalstate.events_path(Path(root), goal_id, task_id)
        data = path.read_bytes()
    except (OSError, ValueError):
        return 0
    try:
        events, _skipped = goallog.read(data)
    except Exception:
        return 0
    count = 0
    for event in events:
        if not isinstance(event, dict) or event.get("kind") != "fix_try":
            continue
        data = event.get("data")
        if isinstance(data, dict) and data.get("result") == "failed":
            count += 1
    return count


def conflict_set(root) -> set:
    """The (goal, task) pairs with an open conflict row."""
    try:
        rows = taskqueue.conflict_rows(Path(root))
    except Exception:
        return set()
    return {(goal, task) for _row, goal, task in rows}


def _all_merged(base, goal_id, tasks) -> bool:
    """G-0694f: True when every task of the goal that is not dropped is merged. A task that cannot be read counts as not merged."""
    for task_id in tasks:
        try:
            task = goalstate.read_task(base, goal_id, task_id)
        except Exception:
            return False
        if isinstance(task, dict) and not task.get("dropped") and task.get("state") != "merged":
            return False
    return True


def one_word(value) -> str:
    """G-0702c: a goal stop reason as one word (the tree reason is one word), or "stopped"."""
    words = str(value).split() if isinstance(value, str) else []
    return words[0] if words else "stopped"


def collect(root):
    """The mapped events and the unmapped goals.

    Returns (events, unmapped). Each event is a goalback event dict
    with node, text, kind, count and reason. Unmapped holds
    {"goal": id, "task": id or None, "why": word} for goals that name
    no queue row, rows with no tail, or tasks with no event.
    """
    base = Path(root)
    try:
        goals = goalstate.list_goals(base)
    except Exception:
        return [], []
    try:
        rows = {row.id: row for row in taskqueue.list_rows(base)}
    except Exception:
        rows = {}
    conflicts = conflict_set(base)
    events, unmapped = [], []
    for goal_id in sorted(goals):
        try:
            goal = goalstate.read_goal(base, goal_id)
        except Exception:
            continue
        row_id = row_of_goal(goal)
        if row_id is None:
            unmapped.append({"goal": goal_id, "task": None,
                             "why": "no-row"})
            continue
        row = rows.get(row_id)
        node_id = node_of_row(row)
        if node_id is None:
            unmapped.append({"goal": goal_id, "task": None,
                             "why": "no-node"})
            continue
        text = row.recommendation if row is not None else ""
        try:
            tasks = goalstate.list_tasks(base, goal_id)
        except Exception:
            continue
        if isinstance(goal, dict) and goal.get("stopped") and not (row is not None and row.status == "closed") \
                and not _all_merged(base, goal_id, tasks):  # G-0702c (E36-03): a stopped goal (budget, owner, panel close) never finishes: its leaf goes back
            events.append({"node": node_id, "text": text, "kind": "refused", "count": HALT_COUNT,
                           "reason": one_word(goal.get("stopped"))})
            continue
        for task_id in sorted(tasks):
            try:
                task = goalstate.read_task(base, goal_id, task_id)
            except Exception:
                continue
            state = task.get("state") if isinstance(task, dict) else None
            reason = task.get("reason") if isinstance(task, dict) else ""
            if not isinstance(reason, str):
                reason = ""
            if state == "merged":
                if not _all_merged(base, goal_id, tasks):  # G-0694f: a leaf is done when its WHOLE goal is merged, not at the first merged task
                    continue
                events.append({"node": node_id, "text": text,
                               "kind": "merged", "count": 0,
                               "reason": reason or "observed"})
            elif row is not None and row.status == "closed":  # G-0695a: a closed row is finished: an old refusal must not send a re-vetted leaf back
                continue
            elif (goal_id, task_id) in conflicts:
                events.append({"node": node_id, "text": text,
                               "kind": "conflict", "count": 0,
                               "reason": reason or "conflict"})
            elif state == "failed":
                count = fix_failed_count(base, goal_id, task_id)
                if count < 1:
                    count = 1
                events.append({"node": node_id, "text": text,
                               "kind": "refused", "count": count,
                               "reason": reason or "failed"})
            elif state == "stopped":  # G-0702c (E36-03): a stopped task halts its goal for good (e2e36: 6 goals `stopped (unanswered)`); its leaf must not stay open
                events.append({"node": node_id, "text": text,
                               "kind": "refused", "count": HALT_COUNT,
                               "reason": reason or "stopped"})
            else:
                continue
    return events, unmapped


def run(root, dry_run=False) -> dict:
    """Apply the recorded events to the tree and save it.

    Returns {"applied": [...], "unmapped": [...], "words": [...],
    "next": "are_we_there" or "more"}. A dry run reads everything
    but writes nothing. The read-modify-write runs under the tree
    lock, so a grow pass and a loop step cannot lose each other's
    change.
    """
    base = Path(root)
    try:
        with fsutil.file_lock(goaltree.lock_path(base)):
            tree = goaltree.read(base)
            if tree is None:
                return {"applied": [], "unmapped": [], "words": [],
                        "next": "more"}
            events, unmapped = collect(base)
            words = []
            if dry_run:
                for event in events:
                    words.append("%s %s" % (event["kind"], event["node"]))
                return {"applied": [], "unmapped": unmapped, "words": words,
                        "next": goalback.next_step(tree)}
            made = tree
            applied = []
            for event in events:
                try:
                    before = made
                    made, result = goalback.apply_event(made, event)
                except Exception:
                    continue
                if made == before:  # G-0702c (E36-14): a leaf already sent back is no new change (the line said "1 sent back" each pass)
                    continue
                applied.append({"node": event["node"],
                                "kind": event["kind"],
                                "word": result.get("word")})
                words.append("%s %s: %s" % (event["kind"], event["node"],
                                            result.get("word")))
            if applied:
                goaltree.write(base, made)
                tree = made
            return {"applied": applied, "unmapped": unmapped, "words": words,
                    "next": goalback.next_step(tree)}
    except fsutil.TreeLocked:
        return {"applied": [], "unmapped": [], "words": [],
                "next": "more", "locked": True}
