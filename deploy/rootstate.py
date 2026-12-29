"""What a project's root says now, as ids and counts only (G-0256 T-05, T-06). Read through umwayi's own readers; nothing
is written and no helper text, path or secret is ever part of the result.

A part that cannot be read is left as None, and the caller treats None as "not known": it never counts as good news.
"""
from __future__ import annotations

import copy
import datetime
import os
import time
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
    owner_pulls: tuple = ()  # G-0639: numbers of the pull requests of `pulls` that the panel handed to the owner: no `is open` notice for them
    shadow: bool = False  # G-0666b: shadow mode has no user: plans and queue decisions are the panel's, so no notice tells the owner to act on them
    waiting_pulls: tuple = ()  # Q-1899: numbers of the pull requests of `pulls` that both judges accepted and that wait for the end of the veto window (`merge-wait.json` of the home)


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
    text = (f"used {uu(d.used)} UU (measured {uu(d.by_tag['measured'])}, declared {uu(d.by_tag['declared'])}, "
            f"unknown {uu(d.by_tag['unknown'])}), open reservations {uu(d.reserved)} UU")
    return text + unknown_holders(root, day)


def unknown_holders(root, day: str, top=4) -> str:
    """Q-1259: `; unknown held by u-droid (droid) 400 UU, ...; no platforms row in units.yaml for: droid`. The agents and platforms
    whose settled runs of the day are tagged unknown, largest first, and which of those platforms the owner's units.yaml has no row
    for (a row would make the reading declared). Empty text when nothing is unknown or the ledger cannot be read."""
    try:
        led = budget.read_ledger(Path(root))
        if led is None or not getattr(led, "reserves", None):
            return ""
        held = {}
        for run, r in led.reserves.items():
            s = led.settles.get(run)
            if r.date == day and s is not None and s.tag == "unknown" and s.micros:
                held[(r.agent, r.platform)] = held.get((r.agent, r.platform), 0) + s.micros
        if not held:
            return ""
        have = set(units.load(Path(root), day).platforms)
        ranked = sorted(held.items(), key=lambda kv: (-kv[1], kv[0]))
        words = ", ".join(f"{a} ({p}) {uu_of(m)} UU" for (a, p), m in ranked[:top]) + (f" and {len(ranked) - top} more" if len(ranked) > top else "")
        lacking = sorted({p for (_a, p) in held if p not in have})
        return f"; unknown held by {words}" + (missing_rows(led, day, lacking, units.load(Path(root), day)) if lacking else "")
    except (UmwayiError, OSError, ValueError, AttributeError):
        return ""


def missing_rows(led, day: str, lacking, loaded) -> str:
    """G-0567 (Q-1272): `; no platforms row in units.yaml for: droid (measured 0 UU, unknown 400 UU), ...; the owner can add: platforms: droid:
    reading: runs, run_micros: 1000000`. Every platform with a settled run of the day and no row, with what that platform spent measured and
    unknown, and the one line of the shape of the existing rows that would make its runs declared. The figure of the line is the per run limit of
    this root (a number the owner can change). Code never writes units.yaml: the owner approves a row."""
    sums = {p: [0, 0] for p in lacking}
    for run, r in led.reserves.items():
        s = led.settles.get(run)
        if r.date == day and s is not None and r.platform in sums and s.tag in ("measured", "unknown"):
            sums[r.platform][0 if s.tag == "measured" else 1] += s.micros or 0
    per_run = int(loaded.limits.get("per_run", units.PLACEHOLDERS["per_run"])) * units.MICROS_PER_UU
    seen = ", ".join(f"{p} (measured {uu_of(m)} UU, unknown {uu_of(u)} UU)" for p, (m, u) in sorted(sums.items()))
    add = "; ".join(f"platforms: {p}: reading: runs, run_micros: {per_run}" for p in sorted(sums))
    return f"; no platforms row in units.yaml for: {seen}; the owner can add: {add}"


def uu_of(micros: int) -> int:
    return -(-micros // units.MICROS_PER_UU)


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


def _shadow(root) -> bool:
    """G-0666b: True in shadow mode (`panelbackup.shadow_on`); an unreadable file is not shadow mode."""
    try:
        from umwayi import panelbackup
        return panelbackup.shadow_on(root) is True
    except Exception:  # noqa: BLE001
        return False


MERGE_WAITS = "merge-wait.json"  # the driver's file (`deploy.driver.MERGE_WAITS`) in the project's home, the folder above the root


def _waiting(root, numbers) -> tuple:
    """Q-1899: the numbers of `numbers` that stand in the veto window file (`{number: {"head": ..., "at": epoch}}`). A file that cannot be read says none."""
    try:
        import json
        data = json.loads((Path(root).parent / MERGE_WAITS).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return ()
        return tuple(sorted(n for n in set(numbers) if isinstance(data.get(str(n)), dict)))
    except (OSError, ValueError):
        return ()


def _read_now(root, day: str) -> RootState:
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
                     task_reasons, plan_reasons, tuple(handled),
                     owner_pulls=tuple(sorted(n for n in set(pulls.values()) if goalpr.panel_gave_to_owner(root, n))),
                     shadow=_shadow(root), waiting_pulls=_waiting(root, set(pulls.values())))


# Q-1800 (Sweep-04): a second read in the same pass costs a few `stat` calls, not 30 file parses and a logbook read per task in review.
# Method copied from git's index: an entry is trusted while the file's stat data (mtime in ns, size, inode) is the same, and a file changed
# within RACY_S of now may have changed again inside the same clock tick, so it is never trusted ("racy git").
SNAPSHOT_ENV = "UMWAYI_ROOTSTATE_SNAPSHOT"  # 0 turns the snapshot off: every read parses the files again
RACY_S = 2.0
MAX_STATS = 5000  # a root with more files than this is read fresh each time
_TOP = ("LOGBOOK.md", "queue.md", "main-goal.md", "units.yaml", "rules.yaml")
_SKIP_DIRS = frozenset({"worktrees", ".git", "cache", "__pycache__"})
_SNAP: dict = {}  # (root, day) -> (fingerprint, RootState)


def _fingerprint(root: Path, now: float | None = None):
    """A tuple of the stat data of the files `read` depends on, or None when it cannot be trusted (a file changed within RACY_S, too many
    files, or a stat fault)."""
    now = time.time() if now is None else now
    seen, racy = [], False
    try:
        for name in _TOP:
            try:
                st = os.lstat(root / name)
            except FileNotFoundError:
                seen.append((name, None))
                continue
            seen.append((name, st.st_mtime_ns, st.st_size, st.st_ino))
            racy = racy or now - st.st_mtime < RACY_S
        try:  # Q-1899: the veto window file lies in the home, not in the root; a change of it changes the answer
            st = os.lstat(root.parent / MERGE_WAITS)
            seen.append((MERGE_WAITS, st.st_mtime_ns, st.st_size, st.st_ino))
            racy = racy or now - st.st_mtime < RACY_S
        except FileNotFoundError:
            seen.append((MERGE_WAITS, None))
        base = root / ".umwayi"
        for top, dirs, files in os.walk(base):
            dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS)
            for name in sorted(files):
                st = os.lstat(os.path.join(top, name))
                seen.append((os.path.join(top, name), st.st_mtime_ns, st.st_size, st.st_ino))
                racy = racy or now - st.st_mtime < RACY_S
            if len(seen) > MAX_STATS:
                return None
            st = os.lstat(top)
            seen.append((top, st.st_mtime_ns))  # a file added or taken out
            racy = racy or now - st.st_mtime < RACY_S
    except OSError:
        return None
    return None if racy else tuple(seen)


def read(root, day: str) -> RootState:
    """What the root says now. The same answer as `_read_now`, kept while no file it reads has changed (`_fingerprint`)."""
    if str(os.environ.get(SNAPSHOT_ENV, "1")).strip() in ("0", "false", "off", "no"):
        return _read_now(root, day)
    root = Path(root)
    key = (str(root), day)
    fp = _fingerprint(root)
    got = _SNAP.get(key)
    if fp is not None and got is not None and got[0] == fp:
        return copy.deepcopy(got[1])
    state = _read_now(root, day)
    if fp is not None and _fingerprint(root) == fp:  # nothing changed while it was read
        if len(_SNAP) >= 8:
            _SNAP.clear()
        _SNAP[key] = (fp, copy.deepcopy(state))
    else:
        _SNAP.pop(key, None)
    return state
