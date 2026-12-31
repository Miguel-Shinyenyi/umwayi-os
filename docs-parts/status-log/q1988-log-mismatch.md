date: 2026-12-31
pr: 614
what: Q-1988, a state entry the logbook cannot follow is refused. `goalstate.change_state` checks the task file state against the logbook state (`logbook_task_state`, `LogMismatch`); `mark_lost` leaves a mismatched task alone and `goal` says so; `driver.stop_refused_plan` says why a stop failed. Stops for the owner.
tests: `tests/goal/test_q1988_log_mismatch.py` (4), `tests/test_deploy_driver.py` one test; sibling goal modules run one at a time.
