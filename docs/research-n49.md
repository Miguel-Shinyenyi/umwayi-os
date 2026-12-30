# Research n49: lanes that sit idle while work could run (Q-1936, Q-1942, Q-1947, Q-1948; Q-1930 and Q-1934 were built in n34 and n36)

## Purpose

Find each wait that holds a lane while other work could run, and remove the ones that are not needed. Evidence: `~/Documents/once-self-e2e50-0616.txt` (the e2e55 run), `once-self-e2e50-0442.txt` (e2e56 gaps) and `once-self-e2e58-2237.txt`. The e2e56 and e2e57 logs are not in `~/Documents`.

## Current state

- Q-1936: `open_pull_numbers` (deploy/driver.py) now also holds `ask:G:T` for a task that needs an answer and has no `answer:G:T` vote row. `pull_waits_in_lane` then ends the queue step, and the next round votes the answers first.
- Q-1942: the gap of 23 to 26 s between a fix try and the next one in build-1 (e2e50-0442 lines 170 to 174, 250 to 267) had two parts. A free restart (an uncounted end) slept 10, 20 or 40 s inside `run_fix_try` (`FREE_WAIT_S`), so the lane stood still. The pass after a try also ran observe, audit, adopt, publish, combine and ready before `_retry_failed`. The back-off is now a not-before time of the task (`goalrun.free_wait_left`), read by `_retry_failed_claimed`, which passes the task over and starts other work. The pass after a try asks for the next try first (`_fast_fix`). A line `Loop: lane gap: ...` says gaps of 10 s or more, so the next run measures what is left.
- Q-1948: a task at a usage limit holds no file line (n36), so a goal that shares its files may start. `_wake_wait` (goalrun) runs after the pause, with the marker removed, and waits up to `goalfiles.WAKE_WAIT_S` (600 s) while `goalfiles.wake_conflict` names a RUNNING task of another goal with shared plan files. A swap that ends the pause is checked the same way.
- Q-1947 and Q-1907: the e2e55 case is G-M0200 (line 286 of e2e50-0616): it waited about 34 min for G-M0203, whose PR 606 was in CI, because it only read `docs/enforce-audit-design.md`. n25 (Q-1910, in 609) removed that order wait for docs and tests read as context. The other lanes had no approved task (plans waited for the panel, answers waited). A test pins that an unrelated docs task has no file blocker while another goal is in review. The 34 min of CI itself is in `.github`, an owner file, and is not changed.
- Q-1930 (after the drain a short task starts: `short_after_drain`, n34) and Q-1934 (swap retried every 60 s: `RETRY_SWAP_S`, n36) were already on main. Their queue rows are stale.

## Decisions log

- The free restart back-off stays, as the task's own delay, because G-0702a (e2e36) showed a hot restart loop. Only the lane no longer waits.
- Wake guard is capped at 600 s. Two paused goals that wait for each other end after the cap. A strict order by goal id would let the lower goal write beside the higher one, which is the case to prevent.
- The fast pass is used once after a try. A try that left the task in review is published by the next normal pass.

## Research

Slurm, scheduling configuration, fetched 2026-12-30, https://slurm.schedmd.com/sched_config.html : "Backfill scheduling will start lower priority jobs if doing so does not delay the expected start time..." Emulated: other ready work starts while one job waits. Not emulated: expected start times.

Kubernetes Job back-off, https://kubernetes.io/docs/concepts/workloads/controllers/job/ (page fetched in part; the back-off text was not in the part read, so this source is unfetched for the quote): the delay belongs to the failed pod. Emulated: the back-off belongs to the task, not to the worker.

## Open questions

- Is the 25 s gap now gone? Look for `Loop: lane gap:` lines in the next run. Recommendation: if lines of 10 s or more remain, time each pre-retry step (`_adopt`, `_publish`, `_ready`) with a line.
- Should a PR in CI let the loop start docs tasks from queue.md rows directly? Recommendation: no; goal creation and the panel decide, and the idle was a lack of approved tasks.
