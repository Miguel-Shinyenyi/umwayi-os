"""The main goal of a project (the owner, 2026-12-12): where the work is headed, and the question asked again and again.

The owner writes one file in the project's root, `main-goal.md`: what the project is for, where it ends (the
eventuality), and context that may grow. That is the owner's job; building is umwayi's. When the queue runs low, the
guide is asked one question about that file: are we there, and if not, what is left? What it names as left becomes
task rows of `queue.md`, which `goal next` then plans and the loop builds. When the owner adds to the file, the
question is asked again, so the queue grows as the main goal grows. A hackathon project and the self build work the
same way.

    python3 -m deploy.maingoal ROOT                   print the main goal and whether its shape is right; start nothing
    python3 -m deploy.maingoal ROOT --ask GUIDE       ask the guide once and add what is left as task rows

What this is not. The guide's answer is a helper's text: it can be wrong, and it can miss something. So it only ever
adds task rows, at most MAX_NEW a time, through the queue's one writer. It closes nothing, approves nothing and
changes no file but `queue.md` and the logbook. Every row it adds still needs a plan, the plan's approval and every
gate of a task. `main-goal.md` itself is the owner's: a plan or a pull request that changes it goes to the owner
(`umwayi/panel.py`, the never list). Cooperative: nothing here stops a helper; the gates of a task do.

Exit codes: 0 done, 2 the file is missing or not in shape or the guide gave no answer, 64 usage. Standard library only.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import sys
from dataclasses import dataclass
from pathlib import Path

FILE = "main-goal.md"
TAG = "UMWAYI-MAIN-GOAL"
MAX_FILE = 60_000     # characters of main-goal.md: it may grow, but it is read whole into one prompt
MAX_NEW = 5           # task rows one answer may add
MAX_TITLES = 60       # row titles shown to the guide, of each kind
LOW_ROWS = 2          # the question is asked when fewer open task rows than this can be planned
MAX_ASKS_A_DAY = 6    # a bound on what the question may spend in one day
ROW_PREFIX = "Main goal: "
_END = re.compile(r"^##\s+Where this ends\s*$", re.I | re.M)
_HEAD = re.compile(r"^#\s+\S", re.M)
_NEXT = re.compile(r"^##\s", re.M)
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")


class MainGoalError(Exception):
    """main-goal.md is missing or not in shape. One fixed line, never the file's text."""


@dataclass(frozen=True)
class Answer:
    there: bool
    left: tuple  # of (title, what)


def read(root) -> str:
    """The text of ROOT/main-goal.md. It needs a first heading, and a `## Where this ends` part that says something:
    without an end to look towards, "are we there" has no answer."""
    path = Path(root) / FILE
    if path.is_symlink() or not path.is_file():
        raise MainGoalError(f"{FILE} is not there")
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise MainGoalError(f"{FILE} could not be read") from None
    if len(text) > MAX_FILE:
        raise MainGoalError(f"{FILE} is longer than {MAX_FILE} characters")
    if not _HEAD.search(text):
        raise MainGoalError(f"{FILE} has no first heading (# Main goal)")
    m = _END.search(text)
    if not m:
        raise MainGoalError(f"{FILE} has no part '## Where this ends'")
    rest = text[m.end():]
    nxt = _NEXT.search(rest)
    if not (rest[:nxt.start()] if nxt else rest).strip():
        raise MainGoalError(f"{FILE} says nothing under '## Where this ends'")
    return text


def prompt(text: str, open_titles, closed_titles, nonce: str) -> str:
    """The whole question. The file and the row titles are data between marker lines; the answer is one tagged line."""
    from deploy import shadow
    lines = ["You are the guide of this project. You only read: change no file, run nothing that writes. You may use your "
             "own read tools to look at the repository.",
             "The owner wrote the project's main goal and where it ends. Answer one question: are we there? If not, what "
             f"is left to do? Name at most {MAX_NEW} next tasks, the most needed first. Each must be small enough for one "
             "pull request, must be something the repository does not do yet, and must not repeat a task row that is "
             "already open or closed. A gap or an error you see on the way is a task too. Name nothing that only the "
             "owner can do (a sign-in, a payment, a submission, a recording of the owner)."]
    lines += shadow.data_block(nonce, "The main goal", text)
    lines += shadow.data_block(nonce, "Task rows that are open", "\n".join(list(open_titles)[:MAX_TITLES]) or "(none)")
    lines += shadow.data_block(nonce, "Task rows that are closed", "\n".join(list(closed_titles)[-MAX_TITLES:]) or "(none)")
    lines += [f'End with exactly one line: {TAG} {nonce} {{"there": true or false, "left": [{{"title": "at most 150 '
              'characters", "what": "what to build and how to check it, at most 400 characters"}}]}}',
              '"there" is true only when everything under "Where this ends" is true today; then "left" is empty.',
              f"Nonce: {nonce}"]
    return "\n".join(lines)


def parse(text: str, nonce: str) -> Answer | None:
    """The answer on the last line that carries the tag and this nonce, or None. Closed: any other shape is no answer."""
    found = None
    for line in (text or "").splitlines():
        line = line.strip()
        if line.startswith(f"{TAG} {nonce} "):
            found = line[len(TAG) + len(nonce) + 2:]
    if found is None:
        return None
    try:
        d = json.loads(found)
    except ValueError:
        return None
    if not isinstance(d, dict) or set(d) != {"there", "left"} or not isinstance(d["there"], bool) \
            or not isinstance(d["left"], list) or len(d["left"]) > MAX_NEW or (d["there"] and d["left"]):
        return None
    left = []
    for item in d["left"]:
        if not isinstance(item, dict) or set(item) != {"title", "what"} \
                or not all(isinstance(item[k], str) and item[k].strip() for k in ("title", "what")):
            return None
        left.append((" ".join(item["title"].split()), " ".join(item["what"].split())))
    return Answer(d["there"], tuple(left))


def _titles(root) -> tuple:
    from umwayi import taskqueue
    if not (Path(root) / "queue.md").exists():  # a new project: the first answer creates the queue
        return [], []
    rows = taskqueue.list_rows(Path(root), kind="task")
    return [r.title for r in rows if r.status == "open"], [r.title for r in rows if r.status != "open"]


def key(root) -> str | None:
    """One value for "what the question would be asked about": the file and the task rows. The same key means the same
    question, which is not asked twice. None when the file is not in shape."""
    try:
        text = read(root)
        open_t, closed_t = _titles(root)
    except Exception:  # noqa: BLE001
        return None
    return hashlib.sha256(json.dumps([text, open_t, closed_t]).encode("utf-8")).hexdigest()[:16]


def plannable(root) -> int:
    """How many open task rows `goal next` could plan from: the rows that do not ask the owner to decide."""
    from umwayi import taskqueue
    if not (Path(root) / "queue.md").exists():
        return 0
    return sum(not taskqueue.asks_the_owner(r.title) for r in taskqueue.open_tasks(Path(root)))


def ask(root, guide: str, when: str, run=None, out=print, nonce=lambda: secrets.token_hex(8)) -> Answer | None:
    """Ask the guide once and add what is left as task rows. Returns the answer, or None when there was none. A row
    whose title is already in the queue, open or closed, is not added again; a title or text the queue refuses is
    passed over. One logbook entry says what was asked and what came of it."""
    from deploy import shadow
    from umwayi import logbook, taskqueue
    from umwayi.errors import UmwayiError
    text = read(root)
    open_t, closed_t = _titles(root)
    n = nonce()
    answer = parse((run or shadow._agent_run)(str(root), guide, prompt(text, open_t, closed_t, n)), n)
    if answer is None:
        out(f"Main goal: the guide {guide} gave no answer that could be read. Nothing was added.")
        return None
    known, added = set(open_t) | set(closed_t), []
    for title, what in answer.left:
        title = (ROW_PREFIX + title)[:taskqueue.MAX_TITLE]
        if title in known:
            continue
        try:
            row, new = taskqueue.add_once(Path(root), "task", title, what[:taskqueue.MAX_RECOMMENDATION], when)
        except UmwayiError:
            continue
        if new:
            added.append(row.id)
            known.add(title)
    try:
        logbook.append(Path(root), logbook.Entry(when, "umwayi main goal",
                                                 f"The guide {guide} was asked: are we there? Answer: "
                                                 f"{'yes' if answer.there else 'no'}; task rows added: {', '.join(added) or 'none'}",
                                                 f"{FILE} is in shape; the answer carried this question's nonce",
                                                 "Nothing was approved, closed or built by this entry."))
    except Exception:  # noqa: BLE001  the rows are written; a logbook that cannot be written does not undo them
        pass
    if answer.there:
        out(f"Main goal: the guide {guide} says we are there. Read {FILE}: add what comes next, or the work ends here.")
    else:
        out(f"Main goal: not there yet. {len(added)} task row(s) added ({', '.join(added) or 'none new'}).")
    return answer


def main(argv=None, out=print, today=None, **kw) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if len(argv) not in (1, 3) or (len(argv) == 3 and (argv[1] != "--ask" or not _NAME.fullmatch(argv[2]))):
        out("usage: python3 -m deploy.maingoal ROOT [--ask GUIDE]")
        return 64
    root = Path(argv[0])
    try:
        text = read(root)
    except MainGoalError as e:
        out(f"No: {e}. Nothing was started.")
        return 2
    if len(argv) == 1:
        out(text.rstrip("\n"))
        out(f"{FILE} is in shape. {plannable(root)} open task row(s) can be planned.")
        return 0
    if today is None:
        import datetime
        today = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    try:
        return 0 if ask(root, argv[2], today, out=out, **kw) is not None else 2
    except MainGoalError as e:
        out(f"No: {e}. Nothing was started.")
        return 2


if __name__ == "__main__":
    sys.exit(main())
