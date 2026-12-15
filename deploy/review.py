"""The end review of a project (G-0256 T-09): one read-only page of what was done and what waits.

    python3 -m deploy.review ROOT [--cap UU] [--day YYYY-MM-DD]

It prints, from the root's own records and nothing else: the logbook chain check, the tasks by state (and why each
stopped, failed or waiting task is so, as its fixed reason word), the open pull requests umwayi recorded, the UU spent on
the day against the cap, one Muse credits line (the age of the reading on that day, whether the weekly notice is due, and
the day the credits ended), the usage limit pauses seen, the queue first order, and what waits for the owner. Ids, counts, dates and fixed words
only: no helper output, no other file content, no secret. It writes nothing and starts nothing.

Exit codes: 0 the page was printed and the chain is whole; 2 the logbook does not pass its check (the page still says
what could be read); 64 usage. Standard library only.
"""
from __future__ import annotations

import os
import sys
import time
from datetime import date
from pathlib import Path

from deploy import rootstate
from umwayi import credits, goalstate as gs, logbook, muse, taskqueue, usagepause
from umwayi.errors import UmwayiError

ORDER = ("merged", "in review", "running", "queued", "needs owner", "failed", "stopped")


def chain(root) -> tuple:
    """(True, number of entries) when the logbook passes its check; (False, 0) when it does not; (True, 0) with no logbook."""
    if not (Path(root) / "LOGBOOK.md").exists():
        return True, 0
    try:
        return True, len(logbook.read_checked_chain(root)[0])
    except (UmwayiError, OSError):
        return False, 0


def pauses(root) -> int | None:
    if not (Path(root) / "LOGBOOK.md").exists():
        return 0
    try:
        return sum(1 for e in logbook.read_checked(root) if e.source == usagepause.SOURCE)
    except (UmwayiError, OSError):
        return None


def unmatched(root, day: str) -> tuple | None:
    """(entries of `umwayi check` and `umwayi agent run` on `day` that name no supervised run, all of them), or None when
    the logbook cannot be read. An entry with no run id counts against every run whose window holds it (known limit
    397): this number says how often that happens."""
    if not (Path(root) / "LOGBOOK.md").exists():
        return 0, 0
    try:
        mine = [e for e in logbook.read_checked(root) if e.date == day and e.source in ("umwayi check", "umwayi agent run")]
    except (UmwayiError, OSError):
        return None
    return sum(1 for e in mine if logbook.supervised_run_of(e.checked) is None), len(mine)


def reasons(root, tasks) -> dict:
    """(goal, task) -> the reason word of its state, for the tasks that are not merged, queued or in review."""
    out = {}
    for (goal, task), state in (tasks or {}).items():
        if state in ("failed", "stopped", "needs owner"):
            try:
                out[(goal, task)] = gs.read_task(root, goal, task)["reason"]
            except (UmwayiError, OSError, KeyError):
                out[(goal, task)] = "unknown"
    return out


def reading_words(root, day: str) -> str:
    """The age of the Muse reading on `day` and whether the weekly notice is due, as numbers and fixed words."""
    try:
        reading = credits.read(root).get(muse.PROVIDER)
    except credits.CreditsError:
        return "the reading cannot be read"
    if reading is None:
        return "there is no Muse reading"
    # --day may be written without leading zeros, which `credits.age_days` does not take
    today = date(*time.strptime(day, "%Y-%m-%d")[:3]).isoformat()
    age = credits.age_days(reading, today)
    if age < 0:
        return "the reading is dated in the future and is not used"
    due = "is due" if credits.is_stale(reading, today) else "is not due"
    return f"the reading is {age} day{'' if age == 1 else 's'} old, the weekly notice {due}"


def ended_words(root) -> str:
    """The day written in the muse-no-credits file of the root, or fixed words. A file that holds no real day is not good news."""
    try:
        ended = muse.no_credits_day(root)
        if ended is not None:
            return f"the credits ended on {date.fromisoformat(ended).isoformat()}"
    except ValueError:  # not UTF-8, or not a real day
        pass
    if os.path.lexists(Path(root) / muse.NO_CREDITS_FILE):
        return "the day the credits ended cannot be read"
    return "no day of ended credits is recorded"


def queue_first_ids(root) -> list | None:
    """Ids of the open task rows the owner put first, in the order `taskqueue.open_tasks` takes them.

    None when the queue cannot be read; [] when no row is put first or the queue first file is missing
    or unreadable. Read only: it writes nothing."""
    try:
        ordered = taskqueue.open_tasks(root)
    except (UmwayiError, OSError):
        return None
    try:
        first = taskqueue.first_ids(root)
    except (UmwayiError, OSError):
        first = []
    wanted = set(first or [])
    return [r.id for r in ordered if r.id in wanted]


def page(root, day: str, cap_uu: int | None = None) -> tuple:
    """(lines, chain is whole)."""
    root = Path(root)
    ok, entries = chain(root)
    s = rootstate.read(root, day)
    lines = [f"End review on {day} (read only; every run is cooperative)",
             f"Logbook chain: {'whole' if ok else 'NOT whole: the logbook does not pass its check'}"
             + (f", {entries} entries" if ok else "")]
    if s.tasks is None:
        lines.append("Tasks: the goal records cannot be read.")
    else:
        count = {state: sum(1 for v in s.tasks.values() if v == state) for state in ORDER}
        lines.append("Tasks: " + ", ".join(f"{state} {count[state]}" for state in ORDER) + f" (of {len(s.tasks)})")
        why = reasons(root, s.tasks)
        for (goal, task), reason in sorted(why.items()):
            lines.append(f"  {goal} {task}: {s.tasks[(goal, task)]} ({reason})")
    for (goal, task), number in sorted(s.pulls.items()):
        lines.append(f"Pull request #{number}: {goal} {task}, in review")
    if not s.pulls:
        lines.append("Pull requests recorded as open: none")
    spent = "not known (the ledger cannot be read)" if s.spent_uu is None else f"{s.spent_uu} UU"
    lines.append(f"Spent on {day}: {spent}" + (f" of a daily cap of {cap_uu} UU" if cap_uu else "")
                 + ". Modal's own charges are not counted here.")
    lines.append(f"Muse credits: {reading_words(root, day)}; {ended_words(root)}")
    n = pauses(root)
    lines.append(f"Usage limit pauses seen: {'not known' if n is None else n}")
    un = unmatched(root, day)
    lines.append("Check and run entries on the day that name no run: "
                 + ("not known" if un is None else f"{un[0]} of {un[1]}"))
    first_ids = queue_first_ids(root)
    if first_ids is None:
        lines.append("Queue first: the queue cannot be read")
    elif first_ids:
        lines.append(f"Queue first: {', '.join(first_ids)}")
    else:
        lines.append("Queue first: none")
    waiting = []
    if s.kill:
        waiting.append("the kill switch is on")
    if s.owner_rows:
        waiting.append(f"{len(s.owner_rows)} queue decision(s): {', '.join(s.owner_rows[:10])}")
    if s.owner_rows is None:
        waiting.append("the queue cannot be read")
    if s.plans:
        waiting.append(f"{len(s.plans)} plan(s) to approve: {', '.join(s.plans[:10])}")
    lines.append("Waiting for the owner: " + ("; ".join(waiting) if waiting else "nothing"))
    return lines, ok


def main(argv=None, out=print) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    cap, day, rest = None, time.strftime("%Y-%m-%d", time.gmtime()), []
    try:
        it = iter(argv)
        for a in it:
            if a == "--cap":
                cap = int(next(it))
            elif a == "--day":
                day = next(it)
                time.strptime(day, "%Y-%m-%d")
            else:
                rest.append(a)
        if len(rest) != 1 or rest[0].startswith("-") or (cap is not None and cap < 1) or not Path(rest[0]).is_dir():
            raise ValueError
    except (ValueError, StopIteration):
        out("usage: python3 -m deploy.review ROOT [--cap UU] [--day YYYY-MM-DD]")
        return 64
    lines, ok = page(rest[0], day, cap)
    for line in lines:
        out(line)
    return 0 if ok else 2


if __name__ == "__main__":
    sys.exit(main())
