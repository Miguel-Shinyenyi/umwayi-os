# First scan of umwayi-os for inefficient code

## Purpose

Owner order 2026-12-28: the internal scan (`umwayi scan run`) also sweeps for inefficient code. This note records the four fixed rules, the first real run on this worktree (main eab39950) and how precise each rule was. Linked from [panel.md](panel.md).

## Current state

Fetched 2026-12-28.

1. Python threading, Event objects, https://docs.python.org/3/library/threading.html#event-objects (fetched). Quote: "one thread signals an event and other threads wait for it." Basis of I1: a loop that sleeps a constant to look at state again can wait on an event instead and wake at once.
2. Slurm scheduling configuration, https://slurm.schedmd.com/sched_config.html (fetched). Quote: "Slurm is designed to perform a quick and simple scheduling attempt at events such as job submission or completion". Basis of I1 and I4: act at the event, and do not hold work by a flat number. Not emulated: backfill reservations. Amdahl and parallel for loops (I2): unfetched, named from memory only.

The rules (code only: no helper, no network, no subprocess; Python files of `umwayi/`, `deploy/`, `tools/`; the never lists, secret names and test files are skipped; a line with the comment `scan: ok` is silenced):

- I1 poll: a `while` loop whose body calls `time.sleep(CONST)`, or a bare `.wait(CONST)`. A variable delay is a backoff and is skipped. A file lock try with a deadline (`flock`, a def named lock or held) is skipped: the OS has no timed wait.
- I2 serial slow calls: a `for` loop over data whose body calls one of `urlopen _gh _git _ask ask vote vote_at vote_node` (read from this repo's code), in a def with no `ThreadPoolExecutor`, `concurrent.futures`, `votepool` or `threading`. A loop over a literal list of steps and a loop that breaks or returns (a fallback chain) are skipped.
- I3 repeated read: a read of a loop invariant path inside the loop. Skipped when the loop writes, waits, runs something, or retries in a `try`.
- I4 flat floor: a comparison of a time left against `BUILD_MIN_S`, `MIN_BUILD_START_S`, `*_FLOOR`, `*_FLOOR_S` or `*_MIN_S`, in an `if`, `while`, conditional or `return`. The class of fault of E48-04.

## Decisions log

First run, `python3 -m umwayi scan run` on this worktree, report only (no `scan_fixes`), 26.5 s: 14 inefficient candidates: I1 6, I2 5, I3 0, I4 3. The sweep runs first in the scan so the file cap cannot starve it (an earlier order missed most files).

First 10 findings and judgement:

1. I1 umwayi/agents.py:4090 `_Run._stop_chat` sleep(0.05) polls for the child to end. True: `wait(timeout)` could wake it, but the loop also tracks grandchildren. Minor.
2. I1 umwayi/agents.py:4132 `stop_agent` same shape. True, minor.
3. I1 umwayi/agents.py:4174 `_stop_group_and_seen` same shape. True, minor.
4. I1 umwayi/broker.py:451 `wait_for` polls for a socket file every 0.02 s. True.
5. I1 umwayi/logbook.py:1448 `_view` re-reads files until two looks agree. Noise: a file view has no event.
6. I1 umwayi/telemetry.py:581 `Receiver.drain` polls a counter every 0.05 s. True: a condition variable fits.
7. I2 deploy/judgeprobe.py:118 `step` asks one judge after the other. Borderline: the order and the time budget are the design.
8. I2 deploy/shadow.py:191 `rescope` asks again for each verdict that needs it. True.
9. I2 umwayi/goalci.py:1100 `panel_ci_failure` reads the log of each failed shard one by one. True.
10. I2 umwayi/goalgrow.py:1764 `grow` votes each leaf in turn. Borderline: a shared `seen` set and an ask bound are updated in order.

The rest: I2 umwayi/goalproven.py:405 (true), I4 deploy/driver.py:2987 `build_time_ok` (true, flat 420 s), I4 deploy/driver.py:3377 `idle_vote_due` (true), I4 deploy/seedqueue.py:179 (true, flat 300 s per row).

Precision on these hits: I1 4 true of 6 (1 noise, 1 minor), I2 3 true of 5 (2 borderline), I3 no hit, I4 3 of 3. Tuning made from the first look: a lock try is no poll; a `.wait` whose answer is used is no poll; a literal list of steps is no fan out; a loop that writes, waits, runs or retries is no repeated read (before this, I3 gave 2 hits, both noise: a retry loop in `umwayi/panelbackup.py` and a re-read after a probe run in `deploy/container.py`); an I4 comparison counts only when the other side is a time left (`left`, `remain`, `deadline`, `stop`, `share`, `budget`): `GAP_MIN_S` in `umwayi/askclock.py` and `REFRESH_MIN_S` in `umwayi/goalsync.py` are age checks and were noise.

## Open questions

- I3 has no real hit yet, so its precision is unproven beyond the planted tests.
- The first scan also said `uncalled: git could not be read` on this worktree (not part of this change).
