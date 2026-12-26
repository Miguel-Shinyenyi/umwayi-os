"""G-0484 (guide review G-0365, point 2): the cost of the goal pull requests of one day, on one line.

    Goal PR cost: G-M0011 T-01 624 of 772 UU, G-M0033 T-01 137 of 120 UU (over); total of these tasks 761 UU

The tasks are those that reached review or merged on `day` (UTC): the task's state is `in review` or `merged` and its newest
event in the task's log carries that date. `spent_uu` and the packet's `budget_uu` come from the task file, as the goal report
reads them. The total of these tasks is the sum of the spent figures of the listed tasks (it is not the ledger's day spend, which also
holds planning and judging runs). Reads only; a goal or task that cannot be read is left out, and nothing here raises.
"""

from umwayi import fsutil, goallog, goalstate as gs
from umwayi.errors import UmwayiError

STATES = ("in review", "merged")
MAX_SHOWN = 20


def _last_day(root, goal: str, task: str):
    """The date (YYYY-MM-DD) of the newest event of the task's log, or None."""
    try:
        data = fsutil.read_regular(gs.events_path(root, goal, task), goallog.MAX_LOG + goallog.MAX_LINE + 1)
        events = goallog.read(data)[0] or ()
    except (OSError, UmwayiError, ValueError):
        return None
    for e in reversed(list(events)):
        at = e.get("at") if isinstance(e, dict) else None
        if isinstance(at, str) and len(at) >= 10:
            return at[:10]
    return None


def entries(root, day: str) -> list:
    """[(goal, task, spent_uu, budget_uu)] of the tasks that reached review or merged on `day`."""
    out = []
    try:
        goals = gs.list_goals(root)
    except (OSError, UmwayiError, ValueError):
        return out
    for goal in goals:
        try:
            tasks = gs.list_tasks(root, goal)
        except (OSError, UmwayiError, ValueError):
            continue
        for task in tasks:
            try:
                t = gs.read_task(root, goal, task)
                budget = t["packet"].get("budget_uu")
                if t["dropped"] or t["state"] not in STATES or not isinstance(budget, int):
                    continue
                spent = int(t.get("spent_uu") or 0)
            except (OSError, UmwayiError, ValueError, TypeError, KeyError, AttributeError):
                continue
            if _last_day(root, goal, task) == day:
                out.append((goal, task, spent, budget))
    return out


def cost_line(root, day: str):
    """The fixed line, or None when no task reached review or merged on `day`."""
    try:
        rows = entries(root, day)
    except Exception:  # noqa: BLE001  a report line never stops a slice
        return None
    if not rows:
        return None
    opened = _open_mode(root, day)
    cap = _per_run(root, day) if opened else None  # G-0686e (R3-08): in open mode a task may pass its budget on purpose, so `(over)` marks only a task over the per-run cap too
    over = lambda s, b: s > b and (cap is None or s > cap)  # noqa: E731
    shown = ", ".join(f"{g} {t} {s} of {b} UU" + (" (over)" if over(s, b) else "") for g, t, s, b in rows[:MAX_SHOWN])  # G-0643
    line = f"Goal PR cost: {shown}; total of these tasks {sum(r[2] for r in rows)} UU"
    if any(over(s, b) for _g, _t, s, b in rows[:MAX_SHOWN]) and opened:
        line += OPEN_REASON  # G-0677r (e2e32: `440 of 120 UU (over)` said nothing of why runs went on): the reason is the mode, which is the owner's choice and is not changed here
    return line


def feed_over(root, day: str, when) -> list:
    """G-0677r (RC19): one gap row (`gapfeed.feed_cost`) for each listed task that is over its budget; only in shadow mode. Returns the row ids. Never raises."""
    ids = []
    if _open_mode(root, day):
        return ids  # G-0681f (e2e33 C18): open mode lifts the cap on purpose, so an over figure is no fault and takes no gap slot; the cost line still says so
    try:
        from umwayi import gapfeed
        for goal, task, spent, budget in entries(root, day)[:MAX_SHOWN]:
            if spent > budget and (rid := gapfeed.feed_cost(root, goal, task, when)) is not None:
                ids.append(rid)
    except Exception:  # noqa: BLE001
        pass
    return ids


OPEN_REASON = "; over because the budget mode is open (a run starts with the per-run cap)"


def _per_run(root, day):
    """G-0686e: the per-run cap in UU from units.yaml, or None when it cannot be read. Reads only; never raises."""
    try:
        from umwayi import units
        return int(units.load(root, day).limits["per_run"])
    except Exception:  # noqa: BLE001
        return None


def _open_mode(root, day) -> bool:
    """True when the owner's units.yaml turns the budget mode open. An unreadable file is not open. Reads only."""
    try:
        from umwayi import budget, units
        return not budget.limited(units.load(root, day))
    except Exception:  # noqa: BLE001
        return False
