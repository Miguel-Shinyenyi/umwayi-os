"""G-0677s (RB5, e2e 32): goal creation takes every waiting row of a pass, up to a cap, not one row.

In e2e 32 goal creation made 2 goals in 9 minutes while 12 gap rows waited. The idea is the one of a Kubernetes controller work queue
with several workers (`MaxConcurrentReconciles`): workers take different keys at the same time, and one key is never held by two
workers. Here a key is a set of files. Rows that share a file are never taken in the same pass (the older one goes first, as
`goal._next_row` orders them). The cap is the plan lane's own limit (`goalloop._max_ready_plans`), passed in by the caller: this module
adds no rate limit of its own. A fixed pass line says how many rows were taken and how many wait.

Pure and standard library only. `run_batch` runs the planning calls with a bounded pool through a seam, so a test needs no model.
"""
from __future__ import annotations

LINE_PASS = "Goal creation pass: took %d row(s), %d waiting."


def batch(rows, files_of, cap, busy=()) -> tuple:
    """(taken, waiting) from `rows` (row ids in priority order). A row is taken when fewer than `cap` rows are taken and none of its
    files is in `busy` or in a row taken before it. A row with no known files shares nothing and is taken. `files_of(row)` gives the
    files of a row (an iterable of paths). A row that cannot be read waits. Order is kept."""
    taken, waiting, held = [], [], set(busy)
    cap = cap if isinstance(cap, int) and not isinstance(cap, bool) and cap >= 1 else 1
    for row in rows:
        try:
            files = set(files_of(row) or ())
        except Exception:  # noqa: BLE001  a row that cannot be read waits for a later pass
            waiting.append(row)
            continue
        if len(taken) >= cap or files & held:
            waiting.append(row)
            continue
        taken.append(row)
        held |= files
    return taken, waiting


def pass_line(taken, waiting) -> str:
    return LINE_PASS % (len(taken), len(waiting))


def run_batch(taken, work, workers) -> list:
    """Run `work(row)` for each taken row with at most `workers` at once. Returns [(row, result, error_word)] in the order of `taken`;
    an exception gives result None and its type name, never its text. One row failing never stops the others."""
    from concurrent.futures import ThreadPoolExecutor
    rows = list(taken)
    if not rows:
        return []
    size = max(1, min(int(workers) if isinstance(workers, int) and not isinstance(workers, bool) else 1, len(rows)))

    def one(row):
        try:
            return row, work(row), ""
        except Exception as e:  # noqa: BLE001
            return row, None, type(e).__name__

    with ThreadPoolExecutor(max_workers=size) as pool:
        return list(pool.map(one, rows))
