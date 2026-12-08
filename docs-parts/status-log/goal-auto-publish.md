date: 2026-12-08
pr: none
what: Auto publish: after `goal run`, every task of the goal that reached review and has no opened draft pull request in the logbook is pushed and opened as a draft pull request with no command (`auto_publish` in `umwayi/goal.py`, `origin_repo` in `umwayi/goalpush.py`). Only for one GitHub origin; the `goal_publish` rule is still asked, and with no Yes rule nothing is pushed and one line says why. Never merges or marks ready. Code: owner stop.
tests: `tests/test_goal_auto_publish.py` (origin forms, published with no command, no GitHub origin is silent, no Yes rule says why, once per task, nothing in review) and the push, publish and guard tests.
