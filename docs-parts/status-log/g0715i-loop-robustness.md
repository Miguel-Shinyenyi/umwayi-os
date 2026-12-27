date: 2026-12-27
pr: 581
what: G-0715i (e2e41). An odd task exit (running, unlogged, record) is a task fault: the task goes back to the queue, a gap row names the cause, the lane and the slice exit 0 go on. An uncounted fix try gives its retry key back, a waiting task names a reason word, every record failure prints a cause, a rule block names the entry run and platform, runs keep their own seconds, a gap row is tried twice.
tests: `tests/test_g0715i_loop_robustness.py`, `tests/test_taskqueue_gap.py`, `tests/test_g0714c_body_hold_ci.py`, `tests/goal/test_goal_loop.py`.
