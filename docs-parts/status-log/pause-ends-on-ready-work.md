date: 2026-12-13
pr: 392
what: The driver's wait between two rounds ends as soon as the root's tasks, plans or open questions changed or the panel got work (Q-0326). A refused panel approval says the command's own line (Q-0324). The builder prompts say one shell command at a time (Q-0315).
tests: `tests/test_deploy_driver.py` (5 wait tests), `tests/test_panel_approves.py` (the refusal line), `tests/goal/test_test_scope_prompts.py`; no real run yet.
