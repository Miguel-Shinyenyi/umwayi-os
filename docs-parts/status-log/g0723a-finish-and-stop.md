date: 2026-12-28
pr: 596
what: G-0723a, owner order 2026-12-28. A second flag FINISH (beside STOP, STOP wins): no new work is taken in, everything in the pipeline runs to its end and is merged, an empty pipeline ends the run in order, a cap (UMWAYI_FINISH_MAX_HOURS, 6) falls back to STOP. Live lines: Finish: new work is not taken in; N item(s) in the pipeline; Finish: ... is finished; Finish: the pipeline is empty, nothing new was taken in. The run ends in order.; Finish: the cap of N hours was reached.
tests: tests/test_g0723a_finish_mode.py fails on main (no umwayi/finish.py); test_deploy_driver, test_g0702f_driver_budget, test_loop_drain run one at a time.
