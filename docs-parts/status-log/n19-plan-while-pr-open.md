date: 2026-12-29
pr: 607
what: Goal creation plans while a pull request is open (Q-1864, owner decision 2026-12-29). `_fill_hold` and `_waiting_plan_hold` in `umwayi/goalloop.py` no longer hold on an open pull request; one line per pull request says so. Publish keeps the one open pull request rule; the cap of 3 ready plans stays.
tests: `tests/test_n19_plan_while_pr_open.py` (plans, publish waits, cap of 3, line once); `tests/test_g0702c_goal_creation.py` updated.
