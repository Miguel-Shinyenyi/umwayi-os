"""G-0677s (RB5, e2e 32): goal creation takes every waiting row of a pass, up to a cap, not one row.

In e2e 32 goal creation made 2 goals in 9 minutes while 12 gap rows waited. The idea is the one of a Kubernetes controller work queue
with several workers (`MaxConcurrentReconciles`): workers take different keys at the same time, and one key is never held by two
workers. Here a key is a set of files. Rows that share a file are never taken in the same pass (the older one goes first, as
`goal._next_row` orders them). The cap is the plan lane's own limit (`goalloop._max_ready_plans`), passed in by the caller: this module
adds no rate limit of its own. A fixed pass line says how many rows were taken and how many wait.

Pure and standard library only. There is no parallel planner here (G-0679b): one planning run per root holds the plan lock (G-0120) and
the helper lock `.umwayi/run.lock`, so the rows of a pass are planned one after the other by `goalloop._fill_ready`. See docs/research-g0679b.md.
"""
from __future__ import annotations

LINE_PASS = "Goal creation pass: took %d row(s), %d waiting."


def _covers(a, b) -> bool:
    """The same rule as `goalrun._covers`: a path names itself, and a folder entry (a trailing slash) names what is under it."""
    return a == b or (a.endswith("/") and b.startswith(a)) or (b.endswith("/") and a.startswith(b))


def batch(rows, files_of, cap, busy=()) -> tuple:
    """(taken, waiting) from `rows` (row ids in priority order). A row is taken when fewer than `cap` rows are taken and none of its
    files is in `busy` or in a row taken before it (a folder entry covers the files under it, both ways). A row with no known files shares nothing and is taken. `files_of(row)` gives the
    files of a row (an iterable of paths). A row that cannot be read waits. Order is kept."""
    taken, waiting, held = [], [], set(busy)
    cap = cap if isinstance(cap, int) and not isinstance(cap, bool) and cap >= 1 else 1
    for row in rows:
        try:
            files = set(files_of(row) or ())
        except Exception:  # noqa: BLE001  a row that cannot be read waits for a later pass
            waiting.append(row)
            continue
        if len(taken) >= cap or any(_covers(f, h) for f in files for h in held):
            waiting.append(row)
            continue
        taken.append(row)
        held |= files
    return taken, waiting


def pass_line(taken, waiting) -> str:
    return LINE_PASS % (len(taken), len(waiting))


LINE_HELD = "Goal creation pass: held, %d row(s) wait, no goal is planned now: %s."  # G-0702c (E36-15)


def held_line(taken, waiting, reason) -> str:
    """G-0702c (E36-15, e2e36: "took 5 row(s), 20 waiting" three times, the waiting count grew to 22, no goal was made): the line a pass says
    when the rows were looked at but no plan will be made, with the one reason. A state, not a count of rows "taken". As journald says a
    state once and drops the repeats, the caller says it once for each reason."""
    return LINE_HELD % (len(taken) + len(waiting), " ".join(str(reason).split()))

