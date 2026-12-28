"""G-0723a (owner order 2026-12-28): finish mode. A second owner flag, `FINISH`, beside `STOP`: no new work is taken in, and
everything already in the pipeline runs to its end and is merged. `STOP` keeps its meaning (the hard stop) and wins.

This module is pure apart from one file test (`asked`). The driver (`deploy/driver.py`) and the goal loop (`umwayi/goalloop.py`)
read it. It imports no network library and starts no process.

A task is IN the pipeline when its goal has an approved plan and a task of the goal was started (any state but queued). Work not
yet started (a queued task of a goal with no started task, a plan that waits, a queue row) is NOT taken in.
"""
from __future__ import annotations

import os
from dataclasses import dataclass

FLAG = "FINISH"
FILE_ENV = "UMWAYI_FINISH_FILE"  # the driver gives each loop the path of the flag file; the loop looks at it in every pass
MAX_HOURS_ENV = "UMWAYI_FINISH_MAX_HOURS"
DEFAULT_HOURS = 6
OWNER_GRACE_S = 1800  # a task that waits on an owner answer counts as waiting for this long, then as left over

EMPTY_LINE = "Finish: the pipeline is empty, nothing new was taken in. The run ends in order."
LINE_STATUS = "Finish: new work is not taken in; {n} item(s) in the pipeline: {ids}."
LINE_DONE = "Finish: {id} is finished ({word})."
LINE_CAP = "Finish: the cap of {hours} hours was reached with {k} item(s) left: {ids}. The run stops as with STOP."
LINE_LOOP = "Loop: finish mode: no new work is taken in ({what}); the work already in the pipeline goes on."

ACTIVE_STATES = ("running", "in review")
GONE_STATES = ("merged", "stopped", "dropped", "failed", "plan")


def asked(environ=None) -> bool:
    """True when the flag file named by UMWAYI_FINISH_FILE exists. No variable, no file: False (today's behaviour)."""
    path = str((os.environ if environ is None else environ).get(FILE_ENV, "") or "")
    return bool(path) and os.path.exists(path)


def max_hours(environ=None) -> float:
    """The cap in hours: UMWAYI_FINISH_MAX_HOURS when it is a positive number, else 6."""
    raw = str((os.environ if environ is None else environ).get(MAX_HOURS_ENV, "") or "").strip()
    try:
        value = float(raw)
    except ValueError:
        return float(DEFAULT_HOURS)
    return value if value > 0 else float(DEFAULT_HOURS)


def cap_reached(since, now, hours) -> bool:
    return since is not None and now - since >= hours * 3600


def hours_text(hours) -> str:
    return str(int(hours)) if float(hours).is_integer() else str(hours)


def started_goals(tasks) -> set:
    """Goals with a task in any state but queued (a goal whose every task is queued has started nothing)."""
    return {g for (g, _t), s in (tasks or {}).items() if s not in ("queued", "plan")}


def ident(key) -> str:
    return f"goal {key[0]} task {key[1]}"


@dataclass(frozen=True)
class Pipeline:
    active: tuple = ()  # ids of items that still run to their end
    left_over: tuple = ()  # ids of items that wait on an owner answer past the grace
    not_taken: tuple = ()  # ids of queued tasks of goals that started nothing: new work, not taken in

    @property
    def empty(self) -> bool:
        return not self.active


def pipeline(tasks, *, fix_ready=(), open_prs=(), owner_waited=None) -> Pipeline:
    """The pipeline of an approved goal's tasks, as ids. `tasks`: (goal, task) -> state. `fix_ready`: keys whose fix try can start
    (a failed task, or a stopped one with a pull request, with tries left). `open_prs`: numbers of open own pull requests not tied
    to a task in `tasks` shown as `pull request #N`. `owner_waited`: key -> seconds a needs owner task waited.

    running, in review: active. queued: active only when its goal started a task. failed or stopped: active while a fix try is ready,
    else finished. merged, dropped, plan: finished. needs owner: active within OWNER_GRACE_S, then left over. A closed pull request is
    not in `open_prs`, so it counts as finished."""
    tasks = tasks or {}
    started = started_goals(tasks)
    fix = set(fix_ready)
    waited = owner_waited or {}
    active, left, fresh = [], [], []
    for key in sorted(tasks):
        state = tasks[key]
        if state in ACTIVE_STATES:
            active.append(ident(key))
        elif state == "queued":
            (active if key[0] in started else fresh).append(ident(key))
        elif state in ("failed", "stopped"):
            if key in fix:
                active.append(ident(key))
        elif state == "needs owner":
            (active if waited.get(key, 0) < OWNER_GRACE_S else left).append(ident(key))
    active.extend(f"pull request #{n}" for n in sorted(set(open_prs)))
    return Pipeline(tuple(active), tuple(left), tuple(fresh))


def ids_text(ids, shown=8) -> str:
    ids = list(ids)
    return ", ".join(ids[:shown]) + (f" and {len(ids) - shown} more" if len(ids) > shown else "") if ids else "none"
