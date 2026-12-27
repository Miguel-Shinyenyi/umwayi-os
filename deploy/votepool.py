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
import os
import queue
import threading

ENV = "UMWAYI_VOTE_PARALLEL"
DEFAULT = 2  # asks voted at the same time (each ask already runs two judges at the same time)
MAX_WORKERS = 4  # four asks are eight helper runs at once: the cap keeps a usage limit from being hit by speed alone
HOP_ENV = "UMWAYI_HOP_TIMEOUT_S"  # G-0714e (Q-1615): seconds a worker waits for the main thread to take its logbook write
HOP_DEFAULT_S = 60
SKIPPED = object()
FAULT = object()  # G-0697b: a job that raised


def workers(environ=None) -> int:
    """How many asks are voted at the same time: `UMWAYI_VOTE_PARALLEL` (1 to MAX_WORKERS), else DEFAULT. A word that is no number is the default."""
    word = str((environ or {}).get(ENV, "")).strip()
    try:
        return max(1, min(MAX_WORKERS, int(word))) if word else DEFAULT
    except ValueError:
        return DEFAULT


class HopTimeout(RuntimeError):
    """G-0714e (Q-1615): the main thread did not take a logbook write of a worker in time. `log_fault` marks it for the driver: the vote is not counted and
    starts again in the next pass, as a fix try that met a log fault restarts free."""
    log_fault = True


def hop_timeout_s(environ=None) -> float:
    """`UMWAYI_HOP_TIMEOUT_S` (1 to 3600 seconds), else HOP_DEFAULT_S. A word that is no number is the default."""
    word = str((os.environ if environ is None else environ).get(HOP_ENV, "")).strip()
    try:
        return float(max(1, min(3600, int(word)))) if word else float(HOP_DEFAULT_S)
    except ValueError:
        return float(HOP_DEFAULT_S)


class _Hop:
    """E39-36: one call a worker thread asks the main thread to make, and the answer."""

    def __init__(self, fn):
        self.fn, self.done, self.value, self.error = fn, threading.Event(), None, None
        self.gate, self.started, self.cancelled = threading.Lock(), False, False

    def run(self):
        with self.gate:
            if self.cancelled:  # the worker gave up: the write is not made late
                self.done.set()
                return
            self.started = True
        try:
            self.value = self.fn()
        except BaseException as e:  # noqa: BLE001  given back to the worker that asked
            self.error = e
        self.done.set()


def _hop(hops, fn, timeout=None):
    """Called in a worker: the main thread runs `fn` (it waits for the workers in `run`) and its value or error comes back here.
    G-0714e (Q-1615): when the main thread has not taken the call within `timeout` seconds (default `hop_timeout_s()`), the worker gets a HopTimeout
    with a named line and the call is cancelled. A call the main thread already started is waited for: it is not stalled, it is working."""
    limit = hop_timeout_s() if timeout is None else timeout
    item = _Hop(fn)
    hops.put(item)
    if not item.done.wait(limit):
        with item.gate:
            if not item.started:
                item.cancelled = True
                raise HopTimeout(f"logbook hop timed out after {int(limit)} s (the main thread was busy)")
        item.done.wait()
    if item.error is not None:
        raise item.error
    return item.value


def run(jobs, n_workers, out, ok=None, faults=None) -> list:
    """Run each job (a callable that takes its own `out`) and return the results in the order of the jobs. A job that has not started when
    `ok()` is false gives SKIPPED. G-0697b: the lines of the first unfinished job go out at once; the lines of a later job are kept and go out
    when every job before it has ended (ask order, as an ordered log of a build farm), so a hard kill loses at most the lines of jobs behind a
    running one. A job fault gives FAULT in its place. With a `faults` list the fault is appended there and not raised (the caller finishes its
    counts and says it); without one the first fault is raised after every job has ended, as before."""
    jobs = list(jobs)
    if n_workers <= 1 or len(jobs) <= 1:
        res = []
        for job in jobs:
            if ok is not None and not ok():
                res.append(SKIPPED)
                continue
            res.append(job(out))
        return res
    lock = threading.Lock()
    buffers = [[] for _ in jobs]
    ended = [False] * len(jobs)
    head = [0]

    def emit(i, line):
        with lock:
            if i == head[0]:
                out(line)
            else:
                buffers[i].append(line)

    def finish(i):
        with lock:
            ended[i] = True
            while head[0] < len(jobs) and ended[head[0]]:
                head[0] += 1
                if head[0] < len(jobs):
                    for line in buffers[head[0]]:  # the new head: what it kept goes out now, and its next lines go out directly
                        out(line)
                    buffers[head[0]] = []

    def one(i):
        try:
            if ok is not None and not ok():
                return SKIPPED
            return jobs[i](lambda line="", _i=i: emit(_i, line))
        finally:
            finish(i)

    results, fault = [], None
    hops: queue.Queue = queue.Queue()
    in_main = threading.current_thread() is threading.main_thread()
    from umwayi import logbook
    saved = logbook.MAIN_HOP
    if in_main:
        logbook.MAIN_HOP = lambda fn: _hop(hops, fn)  # E39-36: a logbook write of a worker is run by this thread (the signal handling allows only it)
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(n_workers, len(jobs))) as pool:
            futures = [pool.submit(one, i) for i in range(len(jobs))]
            if in_main:
                while not all(f.done() for f in futures) or not hops.empty():
                    try:
                        item = hops.get(timeout=0.02)
                    except queue.Empty:
                        continue
                    item.run()
            for f in futures:
                try:
                    results.append(f.result())
                except Exception as e:  # noqa: BLE001  kept; the other jobs end first
                    results.append(FAULT)
                    if faults is not None:
                        faults.append(e)
                    fault = fault or e
    finally:
        logbook.MAIN_HOP = saved
    if fault is not None and faults is None:
        raise fault
    return results
