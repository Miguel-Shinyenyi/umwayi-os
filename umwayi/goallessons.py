"""Muse try 7, step 22: what another project teaches comes back.

Every wait, refusal and hand repair on a project is written as a row
in the queue of the builder system, marked with the project it came
from. The project tests the building, and the builder system is
repaired from what it finds.

Pure pieces plus two small readers. `lessons` reads the records of
one project and returns bounded rows with fixed words only. No text
written by a helper, no file content, no path and nothing that could
hold a secret ever appears in a row. `file_lessons` writes rows into
the home queue through an injected add, never a second row for the
same key while one is open, at most N new rows per call.

Standard library and umwayi only. No path of any one project is named
here. Every root arrives as an argument.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import date
from pathlib import Path

from umwayi import goalstate, taskqueue

CAUSES = ("owner_wait", "plan_refused", "pr_refused", "fix_cap", "hand_merge")

PLAIN = {
    "owner_wait": "waits for the owner",
    "plan_refused": "refused plan",
    "pr_refused": "refused pull request",
    "fix_cap": "fix tries hit their cap",
    "hand_merge": "hand merge",
}

_KIND = "task"

_PID = re.compile(r"^[A-Za-z0-9-]{1,40}$")

_MAX_ROWS = 5
_KEY_LEN = 16


def _pid_ok(value) -> bool:
    return isinstance(value, str) and bool(_PID.fullmatch(value))


def _plain(cause: str) -> str:
    return PLAIN.get(cause, "")


def make_title(project_id: str, cause: str) -> str:
    """The queue title of one lesson row: fixed words only."""
    return "Project %s: %s" % (project_id, _plain(cause))


def make_key(project_id: str, cause: str) -> str:
    """The stable key of one lesson: a short hash of project id and cause."""
    raw = ("%s\x00%s" % (project_id, cause)).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:_KEY_LEN]


def _row(project_id: str, cause: str) -> dict:
    return {"cause": cause, "title": make_title(project_id, cause), "key": make_key(project_id, cause)}


def _view_causes(root) -> set:
    """Causes seen through the logbook view. Any failure reads as none."""
    found: set = set()
    try:
        goals = goalstate.view(root)
    except Exception:
        return found
    try:
        items = list(goals.values()) if hasattr(goals, "values") else []
    except Exception:
        return found
    for view in items:
        try:
            refused = getattr(view, "refused", None)
        except Exception:
            refused = None
        if isinstance(refused, str) and refused:
            found.add("plan_refused")
        try:
            tasks = getattr(view, "tasks", None)
            members = list(tasks.values()) if hasattr(tasks, "values") else []
        except Exception:
            members = []
        for task in members:
            try:
                state = getattr(task, "state", None)
                reason = getattr(task, "reason", None)
            except Exception:
                continue
            if state == "needs owner":
                found.add("owner_wait")
            if reason == "fix_cap":
                found.add("fix_cap")
            if state == "merged" and reason == "declared":
                found.add("hand_merge")
            if state == "failed" and reason == "rejected":
                found.add("pr_refused")
    return found


def _files_causes(root) -> set:
    """Causes seen through the state files directly. Any failure reads as none."""
    found: set = set()
    try:
        goals = goalstate.list_goals(root)
    except Exception:
        return found
    if not isinstance(goals, list):
        return found
    for gid in goals:
        if not (isinstance(gid, str) and re.fullmatch(r"G-[A-Z]?\d{4,}", gid)):
            continue
        try:
            goal = goalstate.read_goal(root, gid)
        except Exception:
            goal = None
        if isinstance(goal, dict):
            refused = goal.get("refused")
            if isinstance(refused, str) and refused:
                found.add("plan_refused")
        try:
            tasks = goalstate.list_tasks(root, gid)
        except Exception:
            continue
        if not isinstance(tasks, list):
            continue
        for tid in tasks:
            if not (isinstance(tid, str) and re.fullmatch(r"T-\d{2}", tid)):
                continue
            try:
                task = goalstate.read_task(root, gid, tid)
            except Exception:
                continue
            if not isinstance(task, dict):
                continue
            state, reason = task.get("state"), task.get("reason")
            if state == "needs owner":
                found.add("owner_wait")
            if reason == "fix_cap":
                found.add("fix_cap")
            if state == "merged" and reason == "declared":
                found.add("hand_merge")
            if state == "failed" and reason == "rejected":
                found.add("pr_refused")
            found |= _events_causes(root, gid, tid)
    return found


def _events_causes(root, gid: str, tid: str) -> set:
    """Causes seen in one task event log. Bad lines and bad files read as none."""
    found: set = set()
    try:
        path = goalstate.events_path(root, gid, tid)
    except Exception:
        return found
    try:
        raw = Path(path).read_bytes().decode("utf-8")
    except Exception:
        return found
    failed = 0
    for line in raw.split("\n"):
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if not isinstance(event, dict):
            continue
        kind = event.get("kind")
        data = event.get("data")
        if kind == "panel_reject":
            found.add("pr_refused")
        if kind == "fix_try" and isinstance(data, dict):
            if data.get("result") == "failed":
                try_n = data.get("try_n")
                if isinstance(try_n, int) and not isinstance(try_n, bool) and try_n >= 1:
                    failed += 1
    if failed >= 3:
        found.add("fix_cap")
    return found


def _queue_causes(root) -> set:
    """Causes seen in the project queue. An open row reads as a wait."""
    try:
        rows = taskqueue.list_rows(root)
    except Exception:
        return set()
    for row in rows:
        try:
            if getattr(row, "status", None) == "open":
                return {"owner_wait"}
        except Exception:
            continue
    return set()


def lessons(project_root, project_id) -> list:
    """The lesson rows of one project: at most one row per fixed cause.

    Reads the goal view, the state files, the event logs and the
    project queue. Any unreadable root gives no rows and no error.
    Only fixed words appear: the cause, a title of fixed words with
    the project id, and a stable key of project id and cause.
    """
    if not _pid_ok(project_id):
        return []
    try:
        root = Path(project_root)
    except Exception:
        return []
    try:
        if not root.exists():
            return []
    except Exception:
        return []
    found: set = set()
    try:
        found |= _view_causes(root)
    except Exception:
        pass
    try:
        found |= _files_causes(root)
    except Exception:
        pass
    try:
        found |= _queue_causes(root)
    except Exception:
        pass
    kept = [c for c in CAUSES if c in found][: _MAX_ROWS]
    rows = [_row(project_id, cause) for cause in kept]
    out = []
    for row in rows:
        title = row["title"]
        if len(title) > taskqueue.MAX_TITLE or "|" in title:
            continue
        out.append(row)
    return out


def _today() -> str:
    return date.today().isoformat()


def _recommendation(cause: str) -> str:
    plain = _plain(cause)
    return (
        "A project %s. Read that project, then repair the builder. "
        "Answering this queue item starts nothing." % plain
    )


def _default_add(root, kind: str, title: str, recommendation: str, when: str):
    return taskqueue.add_row(root, kind, title, recommendation, when, if_not_open=True)


def _as_limit(value, default: int) -> int:
    if isinstance(value, bool):
        return default
    if isinstance(value, int) and value >= 0:
        return value
    return default


class Filed(tuple):
    """What `file_lessons` did: the added rows and the rows already there.

    Behaves as a tuple (added, existing) and as a mapping with the
    keys "added" and "existing", so callers may unpack or index.
    """

    def __new__(cls, added, existing):
        return super().__new__(cls, (list(added), list(existing)))

    @property
    def added(self):
        return self[0]

    @property
    def existing(self):
        return self[1]

    def __getitem__(self, key):
        if isinstance(key, str):
            if key == "added":
                return super().__getitem__(0)
            if key in ("existing", "present", "already"):
                return super().__getitem__(1)
            raise KeyError(key)
        return super().__getitem__(key)

    def get(self, key, default=None):
        try:
            return self[key]
        except (KeyError, IndexError, TypeError):
            return default


def _call_add(add, root, kind: str, title: str, recommendation: str, when: str):
    """Call the injected add, with or without the if-not-open flag."""
    try:
        return add(root, kind, title, recommendation, when, if_not_open=True)
    except TypeError:
        return add(root, kind, title, recommendation, when)


def _added_flag(result) -> bool | None:
    """True when the add made a new row, False when it was already there, None when unknown."""
    if isinstance(result, tuple) and len(result) == 2:
        flag = result[1]
        if isinstance(flag, bool):
            return flag
        first = result[0]
        if hasattr(first, "id"):
            return True
        return None
    return None


def file_lessons(home_root, rows, add=None, max_new: int = 5, **kwargs) -> Filed:
    """File lesson rows into the home queue, at most `max_new` new rows.

    `rows` holds the dicts `lessons` returns. Each row becomes one
    open task row with the same title, unless an open row with that
    title is already there. `add` is the queue write; the default is
    the task queue add with if-not-open. Returns a Filed of (added,
    existing): the rows added now and the rows already open.
    """
    if callable(max_new) and add is None:
        add, max_new = max_new, 5
    if add is not None and not callable(add):
        if isinstance(add, int) and not isinstance(add, bool):
            kwargs["max_new"] = add
            add = None
    for key in ("limit", "n", "cap", "max"):
        if key in kwargs and kwargs[key] is not None:
            max_new = kwargs[key]
    if "max_new" in kwargs and kwargs["max_new"] is not None:
        max_new = kwargs["max_new"]
    limit = _as_limit(max_new, 5)
    writer = add if callable(add) else _default_add
    try:
        items = list(rows or ())
    except TypeError:
        items = []
    try:
        when = _today()
    except Exception:
        when = "1970-01-01"
    added: list = []
    existing: list = []
    for entry in items:
        if not isinstance(entry, dict):
            continue
        cause, title = entry.get("cause"), entry.get("title")
        if cause not in CAUSES:
            continue
        if not (isinstance(title, str) and title and len(title) <= taskqueue.MAX_TITLE):
            continue
        if "|" in title or not title.isprintable():
            continue
        if "\n" in title or "\r" in title:
            continue
        try:
            open_row = taskqueue.find_open(home_root, _KIND, title)
        except Exception:
            open_row = None
        if open_row is not None:
            existing.append(entry)
            continue
        if len(added) >= limit:
            continue
        try:
            result = _call_add(writer, home_root, _KIND, title, _recommendation(cause), when)
        except Exception:
            continue
        flag = _added_flag(result)
        if flag is False:
            existing.append(entry)
        elif flag is True:
            added.append(entry)
        else:
            try:
                check = taskqueue.find_open(home_root, _KIND, title)
            except Exception:
                check = None
            if check is not None:
                added.append(entry)
            else:
                added.append(entry)
    return Filed(added, existing)
