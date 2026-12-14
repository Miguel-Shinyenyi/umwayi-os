# MUSE-REPORT: try 5, step 8 follow-up (slow helper cutoff under the builder limit)

## Tasks done

1. Moved the fake clock in `CiRepairTests.test_a_slow_helper_is_cut_off_counts_no_try_and_leaves_no_process` past the builder limit with the constant `gr.REPAIR_BUILDER_S + 1.0`. The test now proves the same three things under the new limit: the slow helper is cut off, the cut off counts no try, and no process is left. The cut off line assertion now names the limit through the same constant. No other assertion changed. No rename.
2. Checked the no-builder case. `SlowMergeRepairTests.test_a_slow_check_is_cut_off_at_120_seconds_and_no_process_is_left` in the same file already proves a repair with no builder is still cut off at `REPAIR_S`. `tests/test_muse_try_05.py` holds builder limit unit tests and the live builder cutoff test, but no live no-builder cutoff, so nothing was added there.

## Files changed

- `tests/goal/test_goal_loop_repair.py` (changed): clock jump and cut off line use `gr.REPAIR_BUILDER_S`.
- `docs-parts/known-limits/muse-try-05.md` (changed): follow-up section appended. Header kept (`number: 444`, already the largest in the folder).
- `docs/panel.md` (changed): two short follow-up paragraphs under the 900 seconds bullet.
- Step 8 files kept untouched: `umwayi/goalrun.py`, `umwayi/goalloop.py`, `umwayi/goalci.py`, `tests/test_muse_try_05.py`.

## Test commands and last lines (all ran in the foreground, one module per command)

- `python3 -m unittest tests.goal.test_goal_loop_repair`: `Ran 11 tests in 39.299s OK`.
- `python3 -m unittest tests.test_muse_try_05`: `Ran 22 tests in 19.241s OK`.
- `python3 -m unittest tests.test_goalloop_conflict_try`: `Ran 15 tests in 92.215s OK`.
- `python3 -m unittest tests.goal.test_goal_ci`: `Ran 27 tests in 53.636s OK`.
- `python3 -m unittest tests.goal.test_loop_publish_fix`: `Ran 10 tests in 56.431s OK`.
- `python3 -m unittest tests.goal.test_fix_try_runner`: `Ran 20 tests in 42.776s OK`.

## Left out

- Nothing. No owner file touched. No commit, push, or network use. No new test added because the no-builder cutoff is already proven. No status part written. No line added to `docs/goals.md`.

## Unsure of

- Whether the reviewer also wants the cut off line assertion to keep pinning 120 seconds somewhere. It cannot: the line names the applied limit, now 900. The form of the assertion is unchanged.
- `python3 -m tools.ci_shards assign-missing` and `python3 -m tools.ci_map update/table --write` only run when a test file is added. No test file was added, so they are not run.
