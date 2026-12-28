# Research n04: the end ask and the start floors

## Purpose

Two faults of Modal run e2e51 (log `once-self-e2e50-1827.txt`). Q-1873: the slice ended with exit 2, "the loop did not end in time and was stopped", because a loop (build-3) was still inside one builder run at the cut. Q-1887: a fix try began with 566 s left, ran 544 s and was killed at the cut, because the start floor was the flat 420 s.

Where in the owner's flow: both sit in the task step, after goals are formed and tasks are built in parallel. Q-1873 sits at the end of a slice (the driver's cut), Q-1887 at the start of a task or fix try. Shadow mode then runs without a person. The fix makes two things automatic: the builder's work is kept at the cut, and a task is not started when its history says it cannot finish.

## Current state

What the code did before this change:

- `goalloop._drain_signal` (SIGUSR1) sets `_DRAIN` and `goalrun.END_ASK`. A running task goes "to its own end". Only a paused build read `END_ASK`.
- `goalrun._Run.watch` polls `e.stop` (SIGTERM, SIGHUP, Ctrl-C), the kill switch, the goal stop and the repair time limit every second. It never read `END_ASK`, so a builder that was still working when the end was asked ran on to the driver's cut.
- `deploy/driver.py` at the cut ended the loops one after the other (`_end`: SIGTERM, 30 s, SIGKILL, per loop). Two loops that both ignore SIGTERM took 60 s, and the log showed no line about the loop that did not answer.
- The SIGTERM handler is installed in the main thread by `goalrun._Signals` (`goalrun.py` around line 7250). Each loop is its own process and runs its tasks in the main thread, so the handler is not lost. Why build-3 gave no line is not shown in the log. This is not proven here.
- Start floors: `goalloop.MIN_BUILD_START_S` = 420, the in-slice median (`start_floor`), the in-slice upper quartile (`goalfix.upper_run`, index 3n/4). With the runs 95, 142, 202, 416, 862 the upper quartile gave 416, so the floor stayed 420.

What this change does:

1. `goalrun.watch`: for a builder, once `END_ASK` is set and the monotonic clock passes `END_CUT[0]`, the builder is stopped (`why == "end_ask"`, SIGTERM then SIGKILL after `STOP_GRACE_S`). `after_stop` commits the builder's files in scope as one WIP commit (`wip_commit_failed_step`, the G-0706e mechanism) and goes through `stop_running("signal_received")`, so the task goes back to queued with its kept work. `goalloop.run_loop` sets `END_CUT` to the loop's start plus its seconds left minus `END_STOP_MARGIN_S` (90 s). With no seconds left known (a run by hand), nothing changes: the drain still lets the work in hand finish.
2. `deploy/driver.py`: `_end_all` sends SIGTERM to every loop at once, waits one shared grace, then SIGKILL. `_say_unended` prints one line per loop that has not ended, with its last output line, before the cut ends them.
3. `goalfix.upper_run`: the longest run when there are fewer than 8 runs, else the p90.
4. History across slices (`goalfix.note_history`, `read_history`, `history_floor`; file `.umwayi/run-history.jsonl`, one line per ended build run or fix try). With at least 3 past runs of the kind, the floor is their p90 held between 420 s and 1500 s (and the raised part never above the slice length less 60 s). With fewer, 420 s. Used by `goalloop.start_floor`, `goalloop.end_floor_s` (fix floor) and `deploy.driver.end_floor`. A task is not started when the floor is above the time left (the existing `build_may_start` gate).

Not changed: `umwayi/logbook.py`, `umwayi/panel.py`, `umwayi/amend.py`, owner files, `.github`. The history file is a new small file under `.umwayi/`, which is not tracked.

## Decisions log

- Stop at the cut, not at the ask. Stopping every builder at SIGUSR1 would waste up to 7 minutes of work that could finish. Stopping `END_STOP_MARGIN_S` before the deadline keeps the G-0501 rule (the work in hand ends) and still leaves time for the stop, the commit and the exit inside the driver's 30 s grace. Kubernetes: SIGTERM, then a grace period, then SIGKILL; the work should end inside the grace (https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/, supplied by the caller as fetched this session). systemd: `TimeoutStopSec` bounds the stop and `EXTEND_TIMEOUT_USEC` lets a unit ask for more time (https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html, same). Celery: warm shutdown lets running tasks finish, with a soft shutdown timeout after which the rest is cut (https://docs.celeryq.dev/en/stable/userguide/workers.html, same). Emulated: the grace and the timeout. Not emulated: `EXTEND_TIMEOUT_USEC` (a builder cannot ask for more time).
- SIGTERM to all loops together, one grace, as a pod's containers are stopped together. Emulated from Kubernetes.
- Floors from sampled latency: Envoy's adaptive concurrency filter samples request latency and uses a p90 (https://www.envoyproxy.io/docs/envoy/latest/configuration/http/http_filters/adaptive_concurrency_filter), Netflix concurrency-limits adapts a limit from measured latency (https://github.com/Netflix/concurrency-limits). Emulated: a percentile of measured durations, with a floor and a cap. Not emulated: a feedback loop that changes the number of lanes. All five sources were supplied in the brief as fetched in the caller's session; this builder did not fetch them again.
- History only raises a floor. The in-slice median can lower the floor to 120 s for fast slices (G-0694a); a history of long runs must not undo that for short docs tasks, and a history under 420 s changes nothing.
- The p90 index for 8 or more runs is `ceil(0.9 n) - 1`. Under 8 runs the longest is used (the coordinator's audit: 5 runs gave 416 with the 3/4 index).
- Fix-try and build runs are kept apart in the history (`k` is `build` or `fix`). The driver does not know which task comes next, so it reads both kinds together.

Changed assertions in existing tests (all because `start_floor` is now the larger of the median and the longest run when fewer than 8 runs ended, the coordinator's order for Q-1887):

- `tests/test_g0716p_loop_gaps.py` `test_a_build_needs_the_upper_quartile_of_the_runs_of_the_slice`: `start_floor()` for runs 200, 220, 240, 599 was 230 (median), now 599. The docs task floor `min(240, start_floor())` was 230, now 240.
- `tests/test_g0694a_open_budget.py` `test_the_median_of_the_slice_sets_the_floor_with_a_minimum`: `start_floor()` for the 8 e2e35 runs was 124 (median), now 403 (p90 of 8 runs); for runs 700, 800, 900 was 800, now 900 (longest of fewer than 8).
- `tests/test_g0703c_loop_caps.py` `test_a_slow_slice_does_not_raise_the_floor_of_a_fix_try_above_the_drivers_hold`: `start_floor()` for runs 700, 720, 740 was 720, now 740.

## Open questions

- Why build-3 printed nothing between 16:00:44 and the cut is not shown in the log. With `_say_unended` the next run prints its last line. Recommendation: read that line in the next Modal run before changing more.
- `END_STOP_MARGIN_S` is 90 s. If builders need longer to commit, raise it. Recommendation: keep 90 s until a run shows a `kept in one WIP commit` line that arrives after the cut.
- The history file grows without a limit on disk (only the last 400 lines are read). Recommendation: trim it when the driver clears its measure files, in a later task.
- A loop run by hand (no seconds left known) never stops a builder at the end ask. Recommendation: keep it, since no cut exists there.
