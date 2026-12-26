# Research G-0694a: open budget mode never refuses for budget, and the build start floor follows the measured runs

## Purpose

Source: Modal run e2e35 (reader reports S3-01, S3-11, S1-08, S3-12, S1-09). Owner decision 2026-12-26 (binding): in open budget mode no budget limit may stop or refuse a task, a fix try or a start. Limits are set later from the numbers. `per_run`, the paid-route gates, the kill switch and the rules stay. Capped mode is unchanged.

## Current state

- Before this change, open mode still stopped a task in four places. `task_budget_spent` (`umwayi/goalrun.py`) held a task whose spent UU were at or over its budget. The refill (`umwayi/goal.py`, `_next_runnable`) printed "would pass its task budget" for it. The panel allowance (`umwayi/goal.py`, `_grant_allowance`) added nothing until the task could start (`_cannot_start_now`). The two waited on each other: 9 answered tasks never started (S3-01).
- `task_cap_crossed` ended a task after the run that crossed its cap, and `fix_cap_crossed` ended a fix try the same way (`umwayi/goalrun.py`, `step_budget` of the run and of the fix run). e2e35 shows four of 9 failed goals failing only on that stop, with 5185 UU spent of 300 (S3-11, S1-08).
- The start floor `MIN_BUILD_START_S` was 900 s (`umwayi/goalloop.py`). At 864 and 846 s left no build or fix try started while the runs of the slice took 51, 61, 65, 124, 125, 153, 230 and 403 s (log lines 1154 to 1497). Lanes sat idle (S3-12, S1-09). `deploy/driver.py` kept a copy, `BUILD_MIN_S`.

## Decisions log

1. `task_budget_spent`, `task_cap_crossed` and `fix_cap_crossed` return False in every mode (`umwayi/goalrun.py`). The names stay, so the refill, the loop, the driver and the yes check need no second path. Capped mode still stops through `budget_block` and `next_cap`; test `OpenModeNeverRefusesForBudget.test_capped_mode_still_stops_a_spent_task`. Open mode starts a run with the per-run cap through `open_pass_cap`, and `per_run` still caps each run. Source of the pattern: a scheduler admits work against measured limits and does not hold a job for a soft estimate; the owner sets hard limits later. The reader's idea to raise the task budgets was not taken: it adds a limit.
2. The panel allowance is kept as it was for capped mode and for an explicit yes. It no longer gates any start in open mode, so the circular wait is gone (`OpenRefill.test_the_refill_and_the_allowance_do_not_wait_on_each_other`).
3. Start floor: flat `MIN_BUILD_START_S` is 420 s, above the longest measured run (403 s). `SHORT_BUILD_START_S` (docs and tests only tasks) is 240 s. Once three runs ended in this slice, the floor is the median of their times, never below `ADAPT_FLOOR_S` = 120 s (`start_floor`, `median_run_s`, `build_floor`). The median of the e2e35 runs is 124 s. The loop records each real run in `_RUNS`, reset at loop start. The driver copy `BUILD_MIN_S` is 420 s. Source: Slurm backfill starts a job in a gap based on the run times it has, and accurate limits raise the chance of a start: https://slurm.schedmd.com/sched_config.html . A build cut by the drain after a short median is lost work; the median rule accepts that, as the owner chose, and the floor of 120 s bounds it.
4. Tests: `tests/test_g0694a_open_budget.py` (fails on the old code, 5 failures and 13 errors before the fix). Pins moved on purpose, each with a G-0694a comment: g0597, g0648, g0666a, g0684b, g0681c, muse_try_06 (task fully spent), g0501, g0514, g0636, g0652, g0671k, g0615, g0681a (900 to 420 s, and open mode no longer ends a task).

## Open questions

- The goal and day budgets in open mode still reach `open_pass_cap`, which prints one "budget does not hold the run" line per limit. That is not a stop. Leave or silence it later.
- The slice digest still prints "Spent N of M UU, over". It is a report, not a limit. The owner may want it renamed in open mode.
- Fast failed runs (51 s) pull the median down. If cut builds appear in the next run, take the median of runs that ended in review only.
- `rules.yaml` needs no change.
