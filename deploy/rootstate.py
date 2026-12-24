"""What a project's root says now, as ids and counts only (G-0256 T-05, T-06). Read through umwayi's own readers; nothing
is written and no helper text, path or secret is ever part of the result.

A part that cannot be read is left as None, and the caller treats None as "not known": it never counts as good news.
"""
from __future__ import annotations

import datetime
from dataclasses import dataclass, field
from pathlib import Path

from umwayi import budget, goalpr, goalstate as gs, guardask, kill, taskqueue, units
from umwayi.errors import UmwayiError


@dataclass(frozen=True)
class RootState:
    kill: bool | None = None  # the kill switch is on (or cannot be read: True)
    spent_uu: int | None = None  # used plus still reserved today, whole UU rounded up
    owner_rows: tuple | None = None  # ids of the open decision rows of the queue
    tasks: dict | None = None  # (goal, task) -> state
    plans: tuple | None = None  # goals whose plan waits for approval
    pulls: dict = field(default_factory=dict)  # (goal, task) -> pull request number, for tasks in review
    task_reasons: dict = field(default_factory=dict)  # (goal, task) -> reason word
    plan_reasons: dict = field(default_factory=dict)  # goal -> fixed reason word of a waiting plan
    handled: tuple = ()  # G-0527: (goal, task) of a task that needs the owner whose gap row is open: nobody needs to tell the owner


def spent_today_uu(root, day: str) -> int | None:
    """UU used or reserved on `day`, rounded up; 0 for a root with no logbook yet; None when the ledger cannot be read."""
    root = Path(root)
    if not (root / "LOGBOOK.md").exists():
        return 0
    try:
        d = budget.day_totals(budget.read_ledger(root), day)
    except (UmwayiError, OSError):
        return None
    return -(-(d.used + d.reserved) // units.MICROS_PER_UU)


def spent_breakdown(root, day: str) -> str | None:
    """G-0426 (Q-1182): the words that explain the spent figure: used and still open (a reservation without a settle counts
    in full, at the per run cap), and how much of used is measured, declared or unknown (a run with no usage reading counts at
    limits.unknown_worst_case, never zero). Numbers only; None when the ledger cannot be read."""
    root = Path(root)
    if not (root / "LOGBOOK.md").exists():
        return None
    try:
        d = budget.day_totals(budget.read_ledger(root), day)
    except (UmwayiError, OSError):
        return None
    uu = lambda m: -(-m // units.MICROS_PER_UU)  # noqa: E731
    return (f"used {uu(d.used)} UU (measured {uu(d.by_tag['measured'])}, declared {uu(d.by_tag['declared'])}, "
            f"unknown {uu(d.by_tag['unknown'])}), open reservations {uu(d.reserved)} UU")


def created_day(root, goal: str) -> datetime.date | None:
    """The UTC day a goal was created, from its goal file; None when it cannot be read."""
    try:
        created = gs.read_goal(root, goal)["created"]
        if type(created) is not int:
            return None
        return datetime.datetime.fromtimestamp(created, datetime.timezone.utc).date()
    except (UmwayiError, OSError, KeyError, TypeError, ValueError, OverflowError):
        return None


def _inside_root(root, path: str) -> bool:
    """G-0497 (guide review G-0368, point 3): True only when `path` is a plain relative path whose real path (every link
    followed) lies inside the real root. A path outside the root, a `..` path and a link that points out of the root are
    all False, so the plan keeps the old message and nothing outside the root is judged or read. Nothing is opened."""
    try:
        if not path or path.startswith("/") or "\\" in path or "\x00" in path or ".." in Path(path).parts:
            return False
        real_root = Path(root).resolve()
        real = (real_root / path).resolve()
        return real == real_root or real_root in real.parents
    except (OSError, ValueError, RuntimeError):
        return False


def _plan_guard_file(root, goal: str) -> bool:
    """True when the waiting plan of `goal` lists a file that is guarded. A plan file that is missing, unreadable or
    has the wrong shape is simply not known to name a guard file."""
    try:
        plan = gs._read_json(gs.goal_dir(root, goal) / "plan.json", gs.MAX_TASK_FILE, "plan")
        tasks = plan.get("tasks")
        if not isinstance(tasks, list):
            return False
        for task in tasks:
            files = task.get("files") if isinstance(task, dict) else None
            if not isinstance(files, list):
                continue
            for path in files:
                if not isinstance(path, str):
                    continue
                try:
                    if not _inside_root(root, path):  # G-0497: a path that leaves the root is not read as a guard file
                        continue
                    if guardask.is_guarded(root, path) is not None:
                        return True
                except Exception:  # noqa: BLE001  one unclear file never makes the plan unreadable
                    continue
    except (UmwayiError, OSError, KeyError, TypeError, ValueError):
        return False
    return False


def _handled(root, goal, task, reason) -> bool:
    """G-0527: True when the gap row of this wait is open (`goal.handled_gap`), so the panel and goal creation act."""
    try:
        from umwayi import goal as gl
        return gl.handled_gap(root, goal, task, reason) is not None or gl.waiting_gap(root, goal, task, reason) is not None  # G-0556
    except Exception:  # noqa: BLE001  an unread row is a wait the owner is told
        return False


def read(root, day: str) -> RootState:
    root = Path(root)
    try:
        killed = kill.stopped(kill.state(root))
    except (UmwayiError, OSError):
        killed = True
    try:
        rows = tuple(r.id for r in taskqueue.list_rows(root, status="open", kind="decision"))
    except (UmwayiError, OSError):
        rows = None if (root / "queue.md").exists() else ()
    tasks, plans, pulls, task_reasons, plan_reasons, handled = {}, [], {}, {}, {}, []
    try:
        for goal in gs.list_goals(root):
            g = gs.read_goal(root, goal)
            if g.get("stopped"):
                continue
            if g.get("plan") is not None and not g.get("approved") and not g.get("refused"):
                plans.append(goal)
                if _plan_guard_file(root, goal):
                    plan_reasons[goal] = "guard file"
            for task in gs.list_tasks(root, goal):
                got = gs.read_task(root, goal, task)
                state = got["state"]
                tasks[(goal, task)] = state
                reason = got.get("reason")
                if isinstance(reason, str) and reason:
                    task_reasons[(goal, task)] = reason
                    if state == "needs owner" and _handled(root, goal, task, reason):
                        handled.append((goal, task))
                if state == "in review":
                    try:
                        number = goalpr.own_number(root, goal, task)
                    except (UmwayiError, OSError):
                        number = None
                    if isinstance(number, int) and number > 0:
                        pulls[(goal, task)] = number
    except (UmwayiError, OSError, KeyError, TypeError):
        tasks, plans, task_reasons, plan_reasons = None, None, {}, {}
    return RootState(killed, spent_today_uu(root, day), rows, tasks, None if plans is None else tuple(plans), pulls,
                     task_reasons, plan_reasons, tuple(handled))
