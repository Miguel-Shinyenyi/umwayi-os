# Research n34: a short docs or tests task starts after the drain (Q-1930, e2e56)

## Purpose

In e2e56 the drain (a quarter of the loop, at most 1800 s, the driver's `drain_at`, then SIGUSR1) came at 09:03 with 1240 s of loop time left. `goalloop.build_may_start` refused every new build after it (`NO_NEW_LINE`) and `_pass_steps` ended the loop at the signal. Only a fix try could go on (Q-1442 `_drain_hold`, `held_fix`). Queued docs and tests tasks need 240 s (`SHORT_BUILD_START_S`), so 1240 s of paid slice time went unused.

## Current state

- `goalloop.short_after_drain(files, left)` answers for a task whose files are all docs or tests: its `build_floor`, the loop's own `_build_left()` (never the slice reserve) and `goalfix.END_MARGIN_S` (60 s). It is true when left is at least floor plus margin.
- `build_may_start(emit, what, floor, files=None)` has a second exception beside `held_fix`: `held_short`, for `what == "build"` with files named. A caller that names no files, or any code file, keeps the old refusal. The picked task build in `_pass_steps` is the only caller that names files.
- `_drain_short` lets the pass go on after SIGUSR1 when no fix try was held. It reads the pick with `_guarded_pick`, which keeps the file overlap lock, so a task that shares a file with a running one is not picked. Three passes in a row with no run beginning end it. A drained pass with no pick ends the loop at once.
- One line per task: `Short build after drain: goal G task T starts, floor 240 s, left 1240 s, margin 60 s (a docs or tests task fits the time the drain left)`.
- The veto window (`driver.veto_hold`) and the driver's drain are untouched. Fixture: `tests/test_n34_short_build_after_drain.py` (a drained pass, one queued docs task, 1240 s left). It fails on a `git archive` copy of HEAD (the run mock is called 0 times) and passes now.

Place in the flow: tasks of a goal are built in parallel by build lanes and merged in order. The step is the end of a slice. The change makes automatic the start of a short task in the gap between the drain and the loop deadline.

## Decisions log

- The margin is `goalfix.END_MARGIN_S`, the margin the fix floor already uses, so one number governs both late starts.
- Only docs and tests files qualify. A code task needs the p90 floor and would be cut.
- The loop's own deadline is the measure. The slice reserve (the vote and panel steps) is not counted.
- Slurm backfill: https://slurm.schedmd.com/sched_config.html (fetched 2026-12-29). Finding: backfill "...will start lower priority jobs if doing so does not delay the expected start time of any higher priority jobs." (the fetch tool trimmed the start of the sentence) and "...reasonably accurate time limits are important for backfill scheduling to work well." Emulated: a short job starts in a gap if its known time limit fits before the deadline. Not emulated: priority and reservation of start times for large jobs. Here the margin and the file lock stand in for "does not delay", and the floor is the time limit estimate.

## Open questions

- Should the driver's `hold_drain` also hold the drain for a ready short task, so SIGUSR1 comes later? Recommendation: no. The loop already lives on after the signal, and the driver change adds a second place to keep in step.
- Live line for the next Modal run: `Short build after drain:` in the build lane log after `asked to end after the work in hand`.
