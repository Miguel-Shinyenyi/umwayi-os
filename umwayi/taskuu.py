"""G-0509 (owner, 2026-12-23): the panel decides the UU limit of each task, from what past tasks measurably cost.

Copied from a vertical autoscaler: the request is a percentile of the observed use. Here the request is the 75th percentile of
the measured spend of the finished tasks of the same size class (the number of files the plan lists: 1 to 3, 4 to 8, more). Only a
measured reading counts (the task file's `measured_uu`, never a declared one). Fewer than MIN_SAMPLE such tasks give the
floor (the approval template's value; G-0643: or, when finished tasks of other size classes exist, their highest cost, or their median from five). The result never goes above the per-run cap CEILING_UU, unless the floor itself is higher.

Reads goal state files and nothing else: no network, no process, no write. `suggest` is the one function that reads.
"""
from __future__ import annotations

from umwayi import goalstate as gs
from umwayi.errors import UmwayiError

PERCENTILE = 75
MIN_SAMPLE = 5  # G-0511 (guide review G-0371): fewer than five measured tasks keep the template value
SHOWN = 5
CEILING_UU = 600
STATES = ("in review", "merged")
CLASSES = ("1-3", "4-8", "9+")
SIZE_FALLBACK_UU = {"1-3": 150, "4-8": 300, "9+": 500}  # G-0681f (RB-28; e2e33: 149 UU for any size from one past task): the budget by size class when no finished task of any class exists yet


def size_class(files_count) -> str:
    """`1-3`, `4-8` or `9+` files (a plan that lists none counts as the first class)."""
    n = files_count if isinstance(files_count, int) and not isinstance(files_count, bool) else 0
    return CLASSES[0] if n <= 3 else CLASSES[1] if n <= 8 else CLASSES[2]


def percentile(values, pct=PERCENTILE) -> int:
    """Nearest rank percentile of a non empty list of whole numbers."""
    s = sorted(values)
    rank = -(-len(s) * pct // 100)  # ceil without floats
    return s[max(rank, 1) - 1]


def measured_spend(task, role="task"):
    """The measured UU of one task file, or None. `role` is builder, tester or check for that role alone, or `task` for the
    sum of its roles. None when the task is dropped, not finished, or any counted reading is missing or declared."""
    if not isinstance(task, dict) or task.get("dropped") or task.get("state") not in STATES:
        return None
    m = task.get(gs.MEASURED_KEY)
    if not isinstance(m, dict) or not m:
        return None
    if role != "task":
        v = m.get(role)
        return v if isinstance(v, int) and not isinstance(v, bool) else None
    # G-0511: an unmeasured check (None) counts as 0, the check is the cheapest role; a builder or tester reading must be measured
    vals = [0 if (k == "check" and v is None) else v for k, v in m.items()]
    if any(not isinstance(v, int) or isinstance(v, bool) for v in vals) or not any(k != "check" for k in m):
        return None
    return sum(vals)


def samples(root, files_count, role="task") -> list:
    """The measured spends of the past tasks of the root whose plan lists a number of files of the same size class."""
    want = size_class(files_count)
    out = []
    try:
        goals = gs.list_goals(root)
    except (OSError, UmwayiError, ValueError):
        return out
    for goal in goals:
        try:
            names = gs.list_tasks(root, goal)
        except (OSError, UmwayiError, ValueError):
            continue
        for name in names:
            try:
                t = gs.read_task(root, goal, name)
                spent = measured_spend(t, role)
                files = (t.get("packet") or {}).get("files") or ()
            except (OSError, UmwayiError, ValueError, TypeError, KeyError, AttributeError):
                continue
            if spent is not None and size_class(len(files)) == want:
                out.append(spent)
    return out


def pool(root) -> list:
    """G-0643: the measured spends of finished tasks of ANY size class, for a size class that has too few samples. A declared `spent_uu` never
    counts (G-0509: only a measured reading does). Empty when no finished task was measured."""
    measured = []
    try:
        goals = gs.list_goals(root)
    except (OSError, UmwayiError, ValueError):
        return []
    for goal in goals:
        try:
            names = gs.list_tasks(root, goal)
        except (OSError, UmwayiError, ValueError):
            continue
        for name in names:
            try:
                t = gs.read_task(root, goal, name)
                m = measured_spend(t)
            except (OSError, UmwayiError, ValueError, TypeError, KeyError, AttributeError):
                continue
            if m is not None:
                measured.append(m)
    return measured


def fallback(values, floor, ceiling=CEILING_UU) -> int:
    """G-0643 (e2e29: a fixed 120 UU template, a real task cost 440): the budget when the size class has fewer than MIN_SAMPLE tasks, from the pool
    of every size class. Fewer than MIN_SAMPLE in the pool: the HIGHEST observed cost (one cheap task says little; the highest is the safe bound while
    the data is thin). MIN_SAMPLE or more: the median. Never under the floor, never over the ceiling (the floor wins over a lower ceiling)."""
    if not values:
        return floor
    pick = max(values) if len(values) < MIN_SAMPLE else percentile(values, 50)
    return max(floor, min(pick, ceiling))


def choose(values, floor, ceiling=CEILING_UU, min_sample=MIN_SAMPLE) -> int:
    """The budget from the sample: the floor when the sample is short, else the percentile, at least the floor and at most
    the ceiling (the floor wins over a lower ceiling)."""
    if len(values) < min_sample:
        return floor
    return max(floor, min(percentile(values), ceiling))


def suggest(root, files_count, role="task", floor=1, ceiling=CEILING_UU) -> tuple:
    """(uu, sample size, size class, the sample) for one task."""
    vals = samples(root, files_count, role)
    if len(vals) < MIN_SAMPLE and role == "task":
        every = pool(root)
        if every:
            return fallback(every, floor, ceiling), len(vals), size_class(files_count), every
    cls = size_class(files_count)
    if not vals and role == "task":  # G-0681f: no history at all; the size class table, never under the floor, never over the ceiling (the floor wins over a lower ceiling)
        return max(floor, min(SIZE_FALLBACK_UU[cls], ceiling)), 0, cls, []
    return choose(vals, floor, ceiling), len(vals), cls, vals


OPEN_NOTE = " In open mode this budget is not a limit: a run is capped by the per run cap only."  # G-0713d (E39-21)


def log_line(goal, task, uu, n, cls, floor, vals=(), open_mode=False) -> str:
    """The logbook line of one task budget the panel set. With `open_mode` the same line says that the figure is not a limit (G-0713d, E39-21)."""
    line = _log_line(goal, task, uu, n, cls, floor, vals)
    return line + OPEN_NOTE if open_mode else line


def _log_line(goal, task, uu, n, cls, floor, vals=()) -> str:
    if n < MIN_SAMPLE and vals:  # G-0643: the pool of every size class gave the figure
        how = "highest" if len(vals) < MIN_SAMPLE else "median"
        return (f"Panel: task budget {goal} {task} {uu} UU (the {how} of {len(vals)} past tasks of any size class; "
                f"{n} of size class {cls}, {MIN_SAMPLE} are needed)")
    if n < MIN_SAMPLE and n == 0 and uu == max(floor, min(SIZE_FALLBACK_UU.get(cls, 0), CEILING_UU)) and uu != floor:  # G-0681f
        return f"Panel: task budget {goal} {task} {uu} UU (the size class table: no past task has a measured cost yet, class {cls})"
    if n < MIN_SAMPLE:
        return (f"Panel: task budget {goal} {task} {uu} UU (the approval template's value: {n} past tasks of size class "
                f"{cls}, {MIN_SAMPLE} are needed)")
    shown = ", ".join(str(v) for v in list(vals)[:SHOWN])
    more = ", ..." if len(vals) > SHOWN else ""
    tail = f": {shown}{more}" if shown else ""
    return f"Panel: task budget {goal} {task} {uu} UU (percentile {PERCENTILE} of {n} past tasks of size class {cls}{tail})"
