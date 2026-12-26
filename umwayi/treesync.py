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


REPLAN_TITLE = "Replan stopped goal %s task %s (%s): plan its aim again as a smaller goal"
REPLAN_LINE = "Replan row %s filed: goal %s task %s stopped (%s) and its goal has no leaf in the goal tree; goal creation plans it again."
REPLAN_TEXT = "The task stopped and its goal has no leaf in the goal tree. Plan its aim again as a smaller goal. Answering this queue item starts nothing."


def leaf_of_goal(base, goal_id) -> str | None:
    """G-0705g (E37-04): the tree node id the goal was drawn from, or None when it was not drawn from a leaf. Never raises."""
    try:
        goal = goalstate.read_goal(Path(base), goal_id)
        row_id = row_of_goal(goal)
        if row_id is None:
            return None
        rows = {row.id: row for row in taskqueue.list_rows(Path(base))}
        node_id = node_of_row(rows.get(row_id))
        tree = goaltree.read(Path(base))
        return node_id if node_id is not None and tree is not None and goaltree.node(tree, node_id) is not None else None
    except Exception:  # noqa: BLE001  closed: no leaf is named
        return None


def replan_row(base, goal_id, task_id, reason):
    """G-0705g (E37-04): the queue row (open or closed) that replans a stopped task whose goal has no leaf, or None. Never raises."""
    try:
        title = REPLAN_TITLE % (goal_id, task_id, one_word(reason))
        for row in taskqueue.list_rows(Path(base)):
            if row.kind == "task" and row.title == title:
                return row
    except Exception:  # noqa: BLE001  closed: no row is named
        pass
    return None


def file_replan_rows(base, when) -> list:
    """G-0705g (E37-04, emulates a Kubernetes Job controller that replaces a terminal Job by a new one): a stopped task whose goal has
    no tree leaf has no exit through the tree, so it becomes one queue row that goal creation plans again. A row filed once, open or
    closed, is never filed again. The kill switch (`kill`) is the owner's and files nothing. Returns the new row ids. Never raises."""
    made = []
    try:
        for goal_id in sorted(goalstate.list_goals(Path(base))):
            if leaf_of_goal(base, goal_id) is not None:
                continue  # the tree sync sends its leaf back and the grow pass refines or splits it
            for task_id in sorted(goalstate.list_tasks(Path(base), goal_id)):
                task = goalstate.read_task(Path(base), goal_id, task_id)
                if task.get("state") != "stopped" or task.get("dropped") or one_word(task.get("reason")) == "kill":
                    continue
                if replan_row(base, goal_id, task_id, task.get("reason")) is not None:
                    continue
                row, added = taskqueue.add_once(Path(base), "task", REPLAN_TITLE % (goal_id, task_id, one_word(task.get("reason"))), REPLAN_TEXT, when)
                if added:
                    made.append(row.id)
                    from umwayi import gapfeed  # the one log writer of the loop's fixed lines
                    gapfeed.say(REPLAN_LINE % (row.id, goal_id, task_id, one_word(task.get("reason"))))
    except Exception:  # noqa: BLE001  closed: a row that cannot be filed is filed on the next pass
        pass
    return made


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


def _today() -> str:
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")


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
            when = _today()
            replanned = file_replan_rows(base, when)  # G-0705g (E37-04): a stopped task with no leaf gets its exit as a queue row
            for event in events:
                try:
                    before = made
                    made, result = goalback.apply_event(made, event)
                except Exception:
                    continue
                if (event["node"], result.get("word")) in {(a["node"], a["word"]) for a in applied}:
                    made = before  # G-0705g: a leaf is listed once per word (a stopped goal and its stopped task are one leaf, not two)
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
                    "next": goalback.next_step(tree), "replanned": replanned}
    except fsutil.TreeLocked:
        return {"applied": [], "unmapped": [], "words": [],
                "next": "more", "locked": True}
