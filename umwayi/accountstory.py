"""Users and user accounts, part 6: stories, videos and the project bible (muse try 8).

The builder's story per task is the free text of the builder's status part
`docs-parts/status-log/<goal>-<task>.md`, read with the existing
`goaldocs.read_status_part` reader. There is no second store: part 5 reads the
same parts for its story flag, and `goalpr.builder_story` reads the same text
for the pull request body. The video record is the clip file
`videos/pr-<number>.mp4` the status part's `pr` header names, the file name
`deploy.storyclip` writes. The project bible is built from the stories alone
with fixed code: no model call, no network, no clock.

Isolation follows part 1 through `accountprojects.project_root`: a user reads
only their own projects' stories, an admin read is audited and visible to that
user, and a bad pid, a path trick or another user's pid is refused with the
part 1 fixed line. A link at a story part's place or at a clip's place is
never followed: the read is refused with the same line.

`story` returns one task's story with its text (at most 8 KiB, cut with a
fixed marker) and its video flag. A missing story returns None. A corrupt or
oversize record fails closed with the part 1 fixed line. `stories` lists the
tasks that hold a story, newest first, each with the same fields minus the
text plus a first line (at most 160 chars); unreadable entries are skipped,
like part 5, never crashed on. `bible` returns the deterministic project
bible text with no timestamps inside.
"""

from __future__ import annotations

import os
import re
from umwayi import accounts
from umwayi import accountprojects as projects
from umwayi import errors
from umwayi import goaldocs
from umwayi import goalstate as gs
from umwayi import taskqueue
from umwayi import treesync

__all__ = [
    "MAX_STORY_BYTES",
    "MAX_FIRST_LINE_CHARS",
    "MAX_BIBLE_PROBLEMS",
    "CUT_MARK",
    "CUES",
    "story",
    "stories",
    "bible",
]

MAX_STORY_BYTES = 8 * 1024
MAX_PART_BYTES = 64 * 1024
MAX_FIRST_LINE_CHARS = 160
MAX_BIBLE_PROBLEMS = 12
CUT_MARK = "\n[cut: the story is longer than 8 KiB]"
MERGED = "merged"
_GOAL_RE = re.compile(r"^G-[A-Z]?\d{4,}$")
_TASK_RE = re.compile(r"^T-\d{2}$")
_SENT_END = re.compile(r"[.!?](\s|$)")
CUES = (
    "problem",
    "could not",
    "no way",
    "failed",
    "now",
    "before",
    "missing",
    "broken",
    "used to",
    "never",
)


def _refuse():
    """Refuse with the part 1 fixed line and no detail."""
    raise accounts.AccountsError(accounts.REFUSED)


def _check_goal_id(goal) -> str:
    """The goal id when it has the goal shape, else a refusal."""
    if not isinstance(goal, str) or _GOAL_RE.fullmatch(goal) is None:
        _refuse()
    return goal


def _check_task_id(task) -> str:
    """The task id when it has the task shape, else a refusal."""
    if not isinstance(task, str) or _TASK_RE.fullmatch(task) is None:
        _refuse()
    return task


def _part_path(work, goal, task):
    """The status part path, kept inside the work folder.

    The goal and task ids passed their shape checks, so no user text reaches
    the path. A link at the part's place is refused, never followed, and a
    resolved path outside the work folder is refused too.
    """
    _check_goal_id(goal)
    _check_task_id(task)
    path = work / "docs-parts" / "status-log" / f"{goal}-{task}.md"
    if os.path.islink(path):
        _refuse()
    if not os.path.lexists(path):
        return None
    try:
        inside = os.path.realpath(path).startswith(os.path.realpath(work) + os.sep)
    except OSError:
        _refuse()
    if not inside or not path.is_file():
        _refuse()
    return path


def _read_story_text(work, goal, task):
    """(text, pr) of one task's status part, or None when it holds no story.

    A missing file or an empty free text reads as no story. A file over the
    part cap, an unreadable file, or a file that does not parse as a status
    part fails closed with the part 1 fixed line.
    """
    path = _part_path(work, goal, task)
    if path is None:
        return None
    try:
        if path.stat().st_size > MAX_PART_BYTES:
            _refuse()
        raw = path.read_bytes()
    except OSError:
        _refuse()
    try:
        part = goaldocs.read_status_part(f"{goal}-{task}.md", raw)
    except (goaldocs.PartError, ValueError, RecursionError):
        _refuse()
    if not part.text.strip():
        return None
    pr = None if part.pr == "none" else int(part.pr)
    return part.text, pr


def _has_video(work, pr) -> bool:
    """True when the clip of pull request number `pr` is stored.

    Clips land as `videos/pr-<number>.mp4`, the file name `deploy.storyclip`
    writes. No number means no clip. A link at the clip's place is refused,
    never followed, like part 5.
    """
    if pr is None:
        return False
    path = work / "videos" / f"pr-{pr}.mp4"
    if os.path.islink(path):
        _refuse()
    if not os.path.lexists(path):
        return False
    try:
        inside = os.path.realpath(path).startswith(os.path.realpath(work) + os.sep)
    except OSError:
        _refuse()
    if not inside:
        _refuse()
    return path.is_file()


def _cut(text) -> str:
    """The story text capped at 8 KiB with the fixed cut marker."""
    if len(text.encode("utf-8")) <= MAX_STORY_BYTES:
        return text
    budget = MAX_STORY_BYTES - len(CUT_MARK.encode("utf-8"))
    return text.encode("utf-8")[:budget].decode("utf-8", errors="ignore") + CUT_MARK


def _rows_by_id(work) -> dict:
    """The queue rows by id, or no rows when the queue is missing or unreadable."""
    path = work / taskqueue.QUEUE_NAME
    if os.path.islink(path) or not os.path.lexists(path):
        return {}
    try:
        return {row.id: row for row in taskqueue.list_rows(work)}
    except (errors.UmwayiError, OSError, ValueError):
        return {}


def _task_title(goal_text, task, rows_by_id) -> str:
    """The title of one goal task, the same rule part 5 uses.

    The mapped queue row's title when the goal maps to a row (the same
    mapping `treesync` uses), else the first line of the task packet's goal.
    """
    row_id = treesync.row_of_goal({"text": goal_text}) if isinstance(goal_text, str) else None
    row = rows_by_id.get(row_id) if row_id is not None else None
    if row is not None:
        return row.title
    line = ""
    packet = task.get("packet") if isinstance(task, dict) else None
    goal = packet.get("goal") if isinstance(packet, dict) else None
    if isinstance(goal, str):
        line = goal.split("\n")[0]
    return line[:120]


def _walk(work):
    """(stories, open_tasks) of the work folder, oldest goals first.

    Each story entry holds goal, task, title, state, text and video. A goal or
    task that cannot be read, a spend that is not a whole number, or a link
    where a task or story file lives is skipped. A corrupt story part is
    skipped here; the single `story` read fails closed on it instead.
    """
    rows_by_id = _rows_by_id(work)
    try:
        goals = gs.list_goals(work)
    except (gs.GoalError, OSError, ValueError):
        return [], []
    stories_found = []
    open_tasks = []
    for goal in goals:
        try:
            record = gs.read_goal(work, goal)
        except (gs.GoalError, OSError, ValueError, KeyError, TypeError):
            continue
        goal_text = record.get("text") if isinstance(record, dict) else None
        try:
            task_ids = gs.list_tasks(work, goal)
        except (gs.GoalError, OSError, ValueError):
            continue
        for task_id in task_ids:
            path = gs.goal_dir(work, goal) / f"{task_id}.json"
            if os.path.islink(path):
                continue
            try:
                task = gs.read_task(work, goal, task_id)
            except (gs.GoalError, OSError, ValueError, KeyError, TypeError):
                continue
            spent = task.get("spent_uu")
            if not isinstance(spent, int) or isinstance(spent, bool) or spent < 0:
                continue
            title = _task_title(goal_text, task, rows_by_id)
            state = task.get("state")
            try:
                found = _read_story_text(work, goal, task_id)
            except accounts.AccountsError:
                continue
            if found is None:
                if state != MERGED:
                    open_tasks.append({"goal": goal, "task": task_id, "title": title})
                continue
            text, pr = found
            try:
                video = _has_video(work, pr)
            except accounts.AccountsError:
                continue
            entry = {
                "goal": goal,
                "task": task_id,
                "title": title,
                "state": state,
                "text": text,
                "video": video,
            }
            stories_found.append(entry)
            if state != MERGED:
                open_tasks.append({"goal": goal, "task": task_id, "title": title})
    return stories_found, open_tasks


def story(store: accounts.Store, session_user, pid, goal, task) -> dict | None:
    """One task's story: goal, task, title, text (at most 8 KiB) and video.

    A missing story returns None. A corrupt or oversize record, a link, or a
    task that cannot be read fails closed with the part 1 fixed line.
    """
    work = projects.project_root(store, session_user, pid)
    found = _read_story_text(work, goal, task)
    if found is None:
        return None
    text, pr = found
    rows_by_id = _rows_by_id(work)
    _check_goal_id(goal)
    _check_task_id(task)
    path = gs.goal_dir(work, goal) / f"{task}.json"
    if os.path.islink(path):
        _refuse()
    try:
        record = gs.read_task(work, goal, task)
    except (gs.GoalError, OSError, ValueError, KeyError, TypeError):
        _refuse()
    goal_text = None
    try:
        goal_record = gs.read_goal(work, goal)
        goal_text = goal_record.get("text") if isinstance(goal_record, dict) else None
    except (gs.GoalError, OSError, ValueError, KeyError, TypeError):
        _refuse()
    return {
        "goal": goal,
        "task": task,
        "title": _task_title(goal_text, record, rows_by_id),
        "text": _cut(text),
        "video": _has_video(work, pr),
    }


def stories(store: accounts.Store, session_user, pid, limit=100) -> list:
    """The tasks that hold a story, newest first, at most `limit`.

    Each entry holds goal, task, title, first_line (at most 160 chars) and
    video. Unreadable entries are skipped, like part 5, never crashed on.
    """
    if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
        _refuse()
    work = projects.project_root(store, session_user, pid)
    found, _open = _walk(work)
    found.sort(key=lambda entry: (entry["goal"], entry["task"]), reverse=True)
    out = []
    for entry in found[:limit]:
        out.append(
            {
                "goal": entry["goal"],
                "task": entry["task"],
                "title": entry["title"],
                "first_line": entry["text"].split("\n")[0][:MAX_FIRST_LINE_CHARS],
                "video": entry["video"],
            }
        )
    return out


def _first_sentence(text) -> str:
    """The first sentence of a text, on one line."""
    flat = " ".join(text.split())
    match = _SENT_END.search(flat)
    if match is None:
        return flat
    return flat[: match.start() + 1].strip()


def _sentences(text) -> list:
    """The sentences of a text, in order."""
    return [piece.strip() for piece in re.split(r"(?<=[.!?])\s+", text.strip()) if piece.strip()]


def bible(store: accounts.Store, session_user, pid) -> str:
    """The deterministic project bible text: no model call, no timestamps.

    Four sections: why the project exists (the first sentence of the main
    goal text from part 3 `current_goal`), what was built (one line per
    merged task story: title and its first sentence, in task order), problems
    solved (the story sentences that start with a cue word from `CUES`, at
    most 12 lines, in order), and still open (tasks not merged, titles only).
    The same stories give the same bytes: entries are sorted in task order
    before they are written.
    """
    record = projects.get_project(store, session_user, pid, None)
    work = projects.project_root(store, session_user, pid)
    try:
        current = projects.current_goal(store, session_user, pid, None)
    except accounts.AccountsError:
        _refuse()
    goal_text = current["text"] if isinstance(current, dict) and current else None
    found, open_tasks = _walk(work)
    found.sort(key=lambda entry: (entry["goal"], entry["task"]))
    open_tasks.sort(key=lambda entry: (entry["goal"], entry["task"]))
    why = _first_sentence(goal_text) if isinstance(goal_text, str) and goal_text.strip() else "(no main goal yet)"
    built = [
        f"- {entry['title']}: {_first_sentence(entry['text'])}"
        for entry in found
        if entry["state"] == MERGED
    ] or ["(nothing merged yet)"]
    problems = []
    for entry in found:
        if entry["state"] != MERGED:
            continue
        for sentence in _sentences(entry["text"]):
            lowered = sentence.lower()
            if any(lowered.startswith(cue) for cue in CUES):
                problems.append(f"- {' '.join(sentence.split())}")
                if len(problems) >= MAX_BIBLE_PROBLEMS:
                    break
        if len(problems) >= MAX_BIBLE_PROBLEMS:
            break
    problems = problems or ["(no problems recorded yet)"]
    still = [f"- {entry['title']}" for entry in open_tasks] or ["(nothing open)"]
    return "\n".join(
        [
            f"# Project bible: {record['name']}",
            "",
            "## Why this project exists",
            "",
            why,
            "",
            "## What was built",
            "",
            *built,
            "",
            "## Problems solved",
            "",
            *problems,
            "",
            "## Still open",
            "",
            *still,
            "",
        ]
    )
