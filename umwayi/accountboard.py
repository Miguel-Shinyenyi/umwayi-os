"""Users and user accounts, part 5: the task board and the mind map (muse try 8).

Two read models over a user project's work folder. The folder holds a plain
umwayi project: a git checkout with `queue.md`, goal records under
`.umwayi/goals/G-NNNN/`, the goal tree `.umwayi/goal-tree.json` and
`main-goal.md`. Both functions change nothing.

`board` groups the project's tasks by shadow mode step. Tasks come from the
goal records and from the queue rows that are not yet goals (state `queued`,
step 0). `mindmap` returns the part 3 outline with, under each module, the
nodes of the goal tree whose module matches, each node's checks count, and
the queue rows attached to a leaf by the `[node ID]` tail tag.

Pure code: no network, no clock. Every state word and step name is reused
from the existing sources: the steps are `goalpacket.STATES` in order, the
task states are the same words, the queue rows are `taskqueue` rows, the
node ids are `goaldraw` tails, and the goal to row to node mapping is
`treesync`. Nothing new is invented.

Isolation follows part 1 through `accountprojects.project_root`: a user
reads only their own projects' boards, an admin read is audited and visible
to that user, and a bad pid, a path trick or another user's pid is refused
with the part 1 fixed line. A symlink inside the work folder is never
followed: the task that needs it is refused and counted as unreadable.

Missing or corrupt records never crash and are never invented. A task whose
record cannot be read, whose spend is not a whole number, or which is
reached through a link is skipped and counted under `unreadable`. A corrupt
tree fails closed with the fixed line; a missing tree gives the modules
only. At most 500 tasks, newest first; at most 400 nodes.
"""

from __future__ import annotations

import os
import re
from umwayi import accounts
from umwayi import accountprojects as projects
from umwayi import goaldraw
from umwayi import goaldocs
from umwayi import goalpacket as gp
from umwayi import goalstate as gs
from umwayi import goaltree
from umwayi import taskqueue
from umwayi import treesync
from umwayi.errors import UmwayiError

__all__ = [
    "STEPS",
    "MAX_TASKS",
    "MAX_NODES",
    "MAX_TITLE_CHARS",
    "board",
    "mindmap",
]

STEPS = gp.STATES
MAX_TASKS = 500
MAX_NODES = goaltree.MAX_NODES
MAX_TITLE_CHARS = 120
MAX_PART_BYTES = 64 * 1024

_GOAL_RE = re.compile(r"^G-[A-Z]?\d{4,}$")


def _refuse():
    """Refuse with the part 1 fixed line and no detail."""
    raise accounts.AccountsError(accounts.REFUSED)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _short(text) -> str:
    """The first line of a text, cut to the title width."""
    line = text.split("\n")[0] if isinstance(text, str) else ""
    return line[:MAX_TITLE_CHARS]


def _task_title(goal_text, task, rows_by_id) -> str:
    """The title of one goal task: its queue row's title when the goal maps
    to a row (the same mapping `treesync` uses), else the first line of the
    task packet's goal."""
    row_id = treesync.row_of_goal({"text": goal_text}) if isinstance(goal_text, str) else None
    row = rows_by_id.get(row_id) if row_id is not None else None
    if row is not None:
        return row.title
    packet = task.get("packet") if isinstance(task, dict) else None
    goal = packet.get("goal") if isinstance(packet, dict) else None
    return _short(goal)


def _read_rows(work):
    """(rows by id, unreadable count) for the work folder's queue.

    A missing queue is no rows yet. A link at its place or a file that does
    not parse counts one unreadable, never a crash.
    """
    path = work / taskqueue.QUEUE_NAME
    if os.path.islink(path):
        return {}, 1
    if not os.path.lexists(path):
        return {}, 0
    try:
        rows = taskqueue.list_rows(work)
    except (UmwayiError, OSError, ValueError):
        return {}, 1
    return {row.id: row for row in rows}, 0


def _story_and_pr(work, goal, task):
    """(story, pr) for one task: the story flag and the pull request number.

    The story is the builder's status part
    `docs-parts/status-log/<goal>-<task>.md`: True when the file is there as
    a regular file and parses. The number is the part's `pr` header, or None
    when the part is missing, says `none`, or does not parse. A link at the
    part's place raises the part 1 refusal, so it is never followed.
    """
    path = work / "docs-parts" / "status-log" / f"{goal}-{task}.md"
    if not os.path.lexists(path):
        return False, None
    if os.path.islink(path):
        _refuse()
    try:
        if path.stat().st_size > MAX_PART_BYTES:
            return False, None
        raw = path.read_bytes()
    except OSError:
        return False, None
    try:
        part = goaldocs.read_status_part(f"{goal}-{task}.md", raw)
    except (goaldocs.PartError, ValueError, RecursionError):
        return False, None
    if part.pr == "none":
        return True, None
    return True, int(part.pr)


def _has_video(work, pr):
    """True when the clip of pull request number `pr` is stored.

    Clips land as `videos/pr-<number>.mp4`, the file name `deploy.storyclip`
    writes. No number means no clip. A link at the clip's place raises the
    part 1 refusal, so it is never followed.
    """
    if pr is None:
        return False
    path = work / "videos" / f"pr-{pr}.mp4"
    if not os.path.lexists(path):
        return False
    if os.path.islink(path):
        _refuse()
    return path.is_file()


def _goal_tasks(work, rows_by_id):
    """(entries, unreadable) for every goal record, oldest goals first.

    Each entry holds goal, task, title, state, step, step_name, pr,
    spent_uu, story and video. A goal whose file cannot be read counts one
    unreadable, but its task files are still tried. A task whose file is a
    link, cannot be read, or holds a spend that is not a whole number counts
    one unreadable and is skipped.
    """
    try:
        goals_path = gs.goals_dir(work)
    except gs.GoalError:
        _refuse()
    try:
        names = sorted(
            entry.name
            for entry in os.scandir(goals_path)
            if entry.is_dir() and not entry.is_symlink() and _GOAL_RE.fullmatch(entry.name)
        )
    except FileNotFoundError:
        return [], 0
    except OSError:
        _refuse()
    unreadable = 0
    try:
        for entry in os.scandir(goals_path):
            if entry.is_symlink() and _GOAL_RE.fullmatch(entry.name):
                unreadable += 1
    except OSError:
        pass
    entries = []
    for goal in names:
        try:
            record = gs.read_goal(work, goal)
        except (gs.GoalError, OSError, ValueError, KeyError, TypeError):
            unreadable += 1
            record = None
        goal_text = record.get("text") if isinstance(record, dict) else None
        try:
            tasks = gs.list_tasks(work, goal)
        except (gs.GoalError, OSError, ValueError):
            unreadable += 1
            continue
        for task_id in tasks:
            path = goals_path / goal / f"{task_id}.json"
            if os.path.islink(path):
                unreadable += 1
                continue
            try:
                task = gs.read_task(work, goal, task_id)
            except (gs.GoalError, OSError, ValueError, KeyError, TypeError):
                unreadable += 1
                continue
            spent = task.get("spent_uu")
            if not _is_int(spent) or spent < 0:
                unreadable += 1
                continue
            state = task.get("state")
            step = STEPS.index(state) if state in STEPS else None
            try:
                story, pr = _story_and_pr(work, goal, task_id)
            except accounts.AccountsError:
                unreadable += 1
                continue
            try:
                video = _has_video(work, pr)
            except accounts.AccountsError:
                unreadable += 1
                continue
            entries.append(
                {
                    "goal": goal,
                    "task": task_id,
                    "title": _task_title(goal_text, task, rows_by_id),
                    "state": state,
                    "step": step,
                    "step_name": STEPS[step] if step is not None else None,
                    "pr": pr,
                    "spent_uu": spent,
                    "story": story,
                    "video": video,
                }
            )
    return entries, unreadable


def _queued_rows(rows_by_id, mapped_rows):
    """The open queue rows no goal was planned from, newest first.

    Each entry holds goal None, the row id as task, the row title, state
    `queued`, step 0, and empty story, video, pr and spend.
    """
    wanted = [
        row
        for row in rows_by_id.values()
        if row.status == "open" and row.id not in mapped_rows
    ]
    wanted.sort(key=lambda row: int(row.id[2:]), reverse=True)
    return [
        {
            "goal": None,
            "task": row.id,
            "title": row.title,
            "state": "queued",
            "step": 0,
            "step_name": STEPS[0],
            "pr": None,
            "spent_uu": None,
            "story": False,
            "video": False,
        }
        for row in wanted
    ]


def board(store: accounts.Store, session_user, pid) -> dict:
    """The task board of one project: its name, the ordered step names, the
    tasks newest first (at most 500), and the counts per step.

    The steps are the shadow mode state words of `goalpacket.STATES` in
    order. Queued rows come first (row number, newest first), then goal
    tasks (goal, then task, newest first). A corrupt queue counts one
    unreadable; unreadable goal or task records are skipped and counted.
    """
    record = projects.get_project(store, session_user, pid, None)
    work = projects.project_root(store, session_user, pid)
    return board_of_root(work, record["name"])


def board_of_root(work, name) -> dict:
    """The board of a plain umwayi work folder (Q-0806 reuses this for the self project): the same read model as
    `board`, with no store and no owner check, which the caller has already made."""
    rows_by_id, queue_unreadable = _read_rows(work)
    tasks, tasks_unreadable = _goal_tasks(work, rows_by_id)
    mapped_rows = set()
    for goal in sorted({entry["goal"] for entry in tasks}):
        try:
            record_goal = gs.read_goal(work, goal)
        except (gs.GoalError, OSError, ValueError, KeyError, TypeError):
            continue
        row_id = treesync.row_of_goal(record_goal)
        if row_id is not None:
            mapped_rows.add(row_id)
    queued = _queued_rows(rows_by_id, mapped_rows)
    tasks.sort(key=lambda entry: (entry["goal"], entry["task"]), reverse=True)
    combined = (queued + tasks)[:MAX_TASKS]
    counts = {name: 0 for name in STEPS}
    for entry in combined:
        if entry["step_name"] in counts:
            counts[entry["step_name"]] += 1
    counts["unreadable"] = queue_unreadable + tasks_unreadable
    return {
        "project": name,
        "steps": list(STEPS),
        "tasks": combined,
        "counts": counts,
    }


def _read_tree(work):
    """The validated goal tree, or None when no tree file exists yet.

    A link at the file's place or a file that does not validate fails
    closed with the part 1 fixed line.
    """
    path = goaltree.record_path(work)
    if not os.path.lexists(path):
        return None
    if os.path.islink(path):
        _refuse()
    try:
        return goaltree.read(work)
    except (goaltree.TreeError, OSError, ValueError):
        _refuse()


def _nest(nodes):
    """The nodes nested under their parents, in number order.

    Unknown parents read as roots, so a validated tree always draws. Only
    the first 400 nodes are kept.
    """
    ordered = sorted(nodes[:MAX_NODES], key=lambda node: tuple(int(part) for part in node["id"].split(".")))
    made = {}
    for node in ordered:
        made[node["id"]] = {
            "id": node["id"],
            "title": node["title"],
            "state": node["state"],
            "checks": len(node["checks"]),
            "tasks": [],
            "rows": [],
            "children": [],
        }
    roots = []
    for node in ordered:
        parent = node["parent"]
        if parent is None or parent not in made:
            roots.append(made[node["id"]])
        else:
            made[parent]["children"].append(made[node["id"]])
    return roots, made


def _attach(work, roots, made, rows_by_id):
    """Attach goal tasks and open queue rows to the leaf nodes.

    A goal attaches through its queue row (`treesync`: the row the goal text
    names, the node the row's tail names). An open row with no goal attaches
    through its own tail. Inner nodes keep empty lists.
    """
    try:
        goals = gs.list_goals(work)
    except (gs.GoalError, OSError):
        goals = []
    leaf_ids = {node_id for node_id, node in made.items() if not node["children"]}
    for goal in goals:
        try:
            record = gs.read_goal(work, goal)
        except (gs.GoalError, OSError, ValueError, KeyError, TypeError):
            continue
        node_id = treesync.node_of_row(rows_by_id.get(treesync.row_of_goal(record)))
        if node_id not in leaf_ids:
            continue
        try:
            tasks = gs.list_tasks(work, goal)
        except (gs.GoalError, OSError, ValueError):
            continue
        for task_id in tasks:
            if os.path.islink(work / gs.GOALS_REL / goal / f"{task_id}.json"):
                continue
            try:
                task = gs.read_task(work, goal, task_id)
            except (gs.GoalError, OSError, ValueError, KeyError, TypeError):
                continue
            made[node_id]["tasks"].append(
                {
                    "goal": goal,
                    "task": task_id,
                    "title": _task_title(record.get("text"), task, rows_by_id),
                    "state": task.get("state"),
                }
            )
    for row in rows_by_id.values():
        if row.status != "open":
            continue
        node_id = goaldraw.node_of(row.recommendation) or goaldraw.node_of(row.title)
        if node_id not in leaf_ids:
            continue
        made[node_id]["rows"].append(
            {"row": row.id, "title": row.title, "status": row.status}
        )
    for node in made.values():
        node["tasks"].sort(key=lambda entry: (entry["goal"], entry["task"]))
        node["rows"].sort(key=lambda entry: entry["row"])


def mindmap(store: accounts.Store, session_user, pid) -> dict:
    """The project as a tree for a page: the part 3 outline, with the goal
    tree nodes under the module they name.

    Each module holds the part 3 fields plus `nodes`: the nested tree nodes
    (id, title, state, checks count, attached tasks and rows, children) when
    the tree's module names the module's id or name, else no nodes. No tree
    file means the modules only. A tree that does not validate fails closed.
    """
    outline = projects.project_outline(store, session_user, pid, None)
    work = projects.project_root(store, session_user, pid)
    return mindmap_of_root(work, outline["project"], outline["modules"])


def mindmap_of_root(work, name, outline_modules) -> dict:
    """The mind map of a plain umwayi work folder for the given outline modules (Q-0806 reuses this): the same read
    model as `mindmap`, with no store and no owner check, which the caller has already made."""
    tree = _read_tree(work)
    rows_by_id, _ignored = _read_rows(work)
    modules = []
    for module in outline_modules:
        nodes = []
        if tree is not None and tree["module"] in (module["id"], module["name"]):
            roots, made = _nest(tree["nodes"])
            _attach(work, roots, made, rows_by_id)
            nodes = roots
        modules.append(
            {
                "id": module["id"],
                "name": module["name"],
                "state": module["state"],
                "main_goal_first_line": module["main_goal_first_line"],
                "nodes": nodes,
            }
        )
    return {"project": name, "modules": modules}
