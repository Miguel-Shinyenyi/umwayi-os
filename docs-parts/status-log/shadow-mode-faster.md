date: 2026-12-13
pr: 395
what: Less waiting in shadow mode: judges vote while CI runs, one vote per head is kept and reused, rejects go back at once, the task holding the open pull request runs first, six CI shards.
tests: `tests/test_panel_votes_kept.py` (25), `tests/goal/test_loop_one_waiting.py` (15), `tests/goal/test_rejects_reach_builder.py` (28), `tests/test_deploy_driver.py` (80), `tests/test_ci_shards.py` (84).
