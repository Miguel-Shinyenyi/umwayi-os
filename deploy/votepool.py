"""G-0696b (e2e35 S3-19): the votes of one panel pass run at the same time, as a build farm runs independent jobs side by side.

Method copied from the Kubernetes controller work queue: a fixed number of workers take independent items in order, and one item is never
worked by two workers. A vote on one ask (a plan, an answer) reads files and asks helpers; the votes of two asks share no state but the
shadow file (one appended line each) and the judge cache (`deploy/judgecache.py`, locked). The two judges of one ask already run at the
same time (G-0654); this module runs several asks at the same time too.

Each job gets its own `out` that keeps its lines. The lines of a job are printed in the order of the jobs, each as soon as that job and the
jobs before it have ended, so a log never mixes the lines of two asks. A job that has not started when `ok()` turns false is not run (the
vote time is used up) and its result is `SKIPPED`. With one worker the jobs run in the calling thread, in order, as before.
Standard library only. Starts no program itself."""
from __future__ import annotations

import concurrent.futures

ENV = "UMWAYI_VOTE_PARALLEL"
DEFAULT = 2  # asks voted at the same time (each ask already runs two judges at the same time)
MAX_WORKERS = 4  # four asks are eight helper runs at once: the cap keeps a usage limit from being hit by speed alone
SKIPPED = object()


def workers(environ=None) -> int:
    """How many asks are voted at the same time: `UMWAYI_VOTE_PARALLEL` (1 to MAX_WORKERS), else DEFAULT. A word that is no number is the default."""
    word = str((environ or {}).get(ENV, "")).strip()
    try:
        return max(1, min(MAX_WORKERS, int(word))) if word else DEFAULT
    except ValueError:
        return DEFAULT


def run(jobs, n_workers, out, ok=None) -> list:
    """Run each job (a callable that takes its own `out`) and return the results in the order of the jobs. A job that has not started when
    `ok()` is false gives SKIPPED. The first fault of a job is raised after every job has ended."""
    jobs = list(jobs)
    if n_workers <= 1 or len(jobs) <= 1:
        res = []
        for job in jobs:
            if ok is not None and not ok():
                res.append(SKIPPED)
                continue
            res.append(job(out))
        return res
    buffers = [[] for _ in jobs]

    def one(i):
        if ok is not None and not ok():
            return SKIPPED
        return jobs[i](lambda line="", _b=buffers[i]: _b.append(line))

    results, fault = [], None
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(n_workers, len(jobs))) as pool:
        futures = [pool.submit(one, i) for i in range(len(jobs))]
        for i, f in enumerate(futures):
            try:
                results.append(f.result())
            except Exception as e:  # noqa: BLE001  kept; the other jobs end first
                results.append(SKIPPED)
                fault = fault or e
            for line in buffers[i]:
                out(line)
    if fault is not None:
        raise fault
    return results
