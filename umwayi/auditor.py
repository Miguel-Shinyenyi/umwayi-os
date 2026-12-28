"""G-0687h (Q-1378, owner 2026-12-25 and 2026-12-26): a standing auditor. The supervisor catches a single failure. Nothing checked that a whole
list of open work is finished, finished in line with the rules, and that every free lane has work. This module reads the queue rows, the goals
and the tasks once per slice and grades each open item:

  DONE     a goal whose tasks are all merged.
  PARTIAL  a task in review with no check recorded, a merged task with no merge record, or a goal whose tasks are all settled (merged,
           failed or stopped) and not all merged: nothing moves it, and it is not done.
  IDLE     runnable goals while a build lane is free, or an open queue row that no goal was planned from while the plan lane is free.
  BLOCKED  a task that waits with a named cause (`needs owner`, `failed`). The gap feed already carries it, so it only counts here.

Method copied from the Chromium sheriff rotation and Zuul's pipeline watch (a person or a monitor reads the whole board, not one failing
job), from `umwayi/mainwatch.py` (one gap row per finding, never twice, one fixed line, a finding must be seen at more than one read before
it is queued) and from a work queue stuck job detector (a job that waits while a worker is free for more than N polls is reported once).

What it does NOT do: it starts no helper, reads no network, runs no process and imports no `deploy`. It never merges, pushes, edits an owner
file or answers an ask. Its rows go through `taskqueue.add_row` as `Shadow: audit: ...` rows, so goal creation plans them: the gap goes
through the flow from goal creation, never around it. The gap row cap (`gapfeed.MAX_OPEN`) holds. It never raises.
"""

from __future__ import annotations

import json
import re

from umwayi import fsutil, gapfeed, taskqueue

FILE = ".umwayi/auditor.json"
MAX_FILE = 64 * 1024
PREFIX = "Shadow: audit:"
PARTIAL_READS = 2  # a partial item is queued when it was seen at this many reads in a row (a record that is about to change is not a gap)
IDLE_READS = 3  # an idle item is queued when it was seen at this many reads in a row (lanes fill within a pass or two)
MAX_NAMES = 8  # the summary line never lists more names than this
MAX_NEW = 3  # new rows of one read
KEEP = 200  # finding keys remembered
DONE, PARTIAL, IDLE, BLOCKED = "done", "partial", "idle", "blocked"
LINE = "Audit: done %d, partial %d%s, idle %d%s, blocked with cause %d. Gaps queued: %s."
LINE_WAITING = " (%d waiting in %s: queued oldest first when a slot frees)"  # G-0700a, shadow mode
LINE_FAILED = "Audit: the read failed, so no finding is queued. The next slice reads again."
_ROW_OF = re.compile(r"Plan the queue task (Q-[A-Z]?\d{4,}):")
_SETTLED = ("merged", "failed", "stopped")
_MERGE_REASONS = ("observed", "declared")


def _names(items) -> str:
    items = list(items)
    if not items:
        return ""
    shown = ", ".join(items[:MAX_NAMES])
    return " (%s%s)" % (shown, " and %d more" % (len(items) - MAX_NAMES) if len(items) > MAX_NAMES else "")


def grade(views):
    """(done, partial, blocked): done = goal ids; partial = {key: title}; blocked = ["G T", ...]. Reads the derived views only. Pure."""
    done, partial, blocked = [], {}, []
    for goal in sorted(views):
        v = views[goal]
        if not getattr(v, "approved", False) or getattr(v, "stopped", None):
            continue
        tasks = sorted(v.tasks.items())
        if not tasks:
            continue
        for tid, t in tasks:
            if t.state == "in review" and t.reason != "checked":
                partial["task %s %s" % (goal, tid)] = "%s goal %s task %s is in review with no check recorded: record the checks, or plan them" % (PREFIX, goal, tid)
            elif t.state == "merged" and t.reason not in _MERGE_REASONS:
                partial["task %s %s" % (goal, tid)] = "%s goal %s task %s is merged with no merge record: record the merge" % (PREFIX, goal, tid)
            elif t.state in ("needs owner", "failed") and t.cause:
                blocked.append("%s %s" % (goal, tid))
        if all(t.state == "merged" for _tid, t in tasks):
            done.append(goal)
        elif all(t.state in _SETTLED for _tid, t in tasks):
            bad = []
            for tid, t in tasks:
                if t.state != "merged":
                    cause = t.cause or t.reason
                    if cause:
                        bad.append("%s %s, %s" % (tid, t.state, cause))
                    else:
                        bad.append("%s %s" % (tid, t.state))
            partial["goal %s" % goal] = "%s goal %s is not done (%s): plan the missing work" % (PREFIX, goal, ", ".join(bad[:4]) if bad else "no tasks left to do")
    return done, partial, blocked


def _planned_rows(root) -> set:
    """The queue row ids that some goal was planned from. Reads only."""
    from umwayi import goalstate as gs
    found = set()
    for name in gs.list_goals(root):
        text = gs.read_goal(root, name).get("text")
        m = _ROW_OF.match(text) if isinstance(text, str) else None
        if m:
            found.add(m.group(1))
    return found


def _read(root):
    try:
        d = json.loads(fsutil.read_regular(root / FILE, MAX_FILE).decode("utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, UnicodeDecodeError, RecursionError, AttributeError):
        return {}


def _save(root, d):
    try:
        (root / FILE).parent.mkdir(parents=True, exist_ok=True)
        fsutil.atomic_write(root / FILE, json.dumps(d, sort_keys=True).encode("utf-8"), 0o600)
    except OSError:
        pass


def audit(root, when, say=gapfeed.say, views=None, runnable=0, plan_free=False, limit=None, planned=None, runnable_goals=None):
    """One audit. Returns the finding keys it queued a row for. `runnable` is the loop's count of goals with a runnable task
    (`goalloop._runnable_goal_count`), `plan_free` says the plan lane has room, `limit(root, goal)` is the window of a goal (a build lane
    each), `runnable_goals` (M0306, optional) names the goals that hold runnable work: the audit then reports idle only when one of them has a free
    window of its own (without it, the summed lanes decide as before), `views` and `planned` stand in for the logbook view and the goal texts. Says one line. Never raises."""
    try:
        from pathlib import Path
        root = Path(str(root))
        if views is None:
            from umwayi import goalstate as gs
            views = gs.view(root)
        if limit is None:
            from umwayi import goalwindow
            limit = goalwindow.limit
        done, partial, blocked = grade(views)
        live = [g for g in views if getattr(views[g], "approved", False) and not getattr(views[g], "stopped", None)]
        running = sum(1 for g in live for t in views[g].tasks.values() if t.state == "running")
        lanes = sum(max(0, int(limit(root, g))) for g in live)
        found = {}  # key -> (title, reads needed)
        for key, text in partial.items():
            found[key] = (text, PARTIAL_READS)
        if runnable_goals is not None:
            # M0306: a free lane of ANOTHER goal does not take work of a goal whose own window is full, so the lane must be the goal's own.
            idle = any(
                g in views and g in live and sum(1 for t in views[g].tasks.values() if t.state == "running") < max(0, int(limit(root, g)))
                for g in runnable_goals)
        else:
            idle = runnable > 0 and running < lanes
        if idle:
            found["idle goals"] = ("%s runnable work waits while a build lane is free: find why no lane takes it" % PREFIX, IDLE_READS)
        idle_goals = 1 if "idle goals" in found else 0
        if plan_free:
            have = planned if planned is not None else _planned_rows(root)
            for r in taskqueue.open_tasks(root):
                if not r.title.startswith(PREFIX) and r.id not in have:
                    found["row %s" % r.id] = ("%s queue row %s was not planned while the plan lane is free: plan it" % (PREFIX, r.id), IDLE_READS)
        idle_rows = [k[4:] for k in found if k.startswith("row ")]
        st = _read(root)
        seen = {k: v for k, v in (st.get("seen") or {}).items() if isinstance(k, str) and isinstance(v, int) and k in found}
        fed = [x for x in st.get("fed", []) if isinstance(x, str)][-KEEP:]
        seen = {k: seen.get(k, 0) + 1 for k in found}
        queued, held = [], 0
        # G-0700a (owner order 2026-12-26: umwayi-os must not be limited to do its work): in shadow mode a finding the cap holds is not dropped, it waits
        # in this file, and the oldest waiting finding gets the next free slot (a ticket queue serves the oldest ticket first). Outside shadow mode: as before.
        shadow = gapfeed.shadow_on_root(root)
        before = [x for x in st.get("waiting", []) if isinstance(x, str)] if shadow else []
        waiting = []
        for key in sorted(found, key=lambda k: (before.index(k), k) if k in before else (len(before), k)):
            text, need = found[key]
            if seen[key] < need or key in fed or len(text) > taskqueue.MAX_TITLE or "|" in text:
                continue
            own = sum(1 for r in taskqueue.open_tasks(root) if r.title.startswith(PREFIX))
            if len(queued) >= MAX_NEW or own >= gapfeed.MAX_OPEN or gapfeed.is_full(root):
                held += 1
                waiting.append(key)
                continue
            if gapfeed.closed_gap(root, text):
                fed.append(key)
                continue
            row, _added = taskqueue.add_row(root, "task", text, "Plan this gap as a task. Answering this queue item starts nothing.", when, True)
            fed.append(key)
            queued.append(row.id)
        _save(root, dict({"seen": seen, "fed": fed[-KEEP:]}, **({"waiting": waiting[-KEEP:]} if shadow else {})))
        say(LINE % (len(done), len(partial), _names(k.split(" ", 1)[1] for k in sorted(partial)), idle_goals + len(idle_rows),
                    _names(idle_rows), len(blocked), (", ".join(queued) if queued else "none") + ((LINE_WAITING % (held, FILE) if shadow else " (%d held back by the cap)" % held) if held else "")))
        return queued
    except Exception:  # noqa: BLE001  an audit never stops a slice
        try:
            say(LINE_FAILED)
        except Exception:  # noqa: BLE001
            pass
        return []
