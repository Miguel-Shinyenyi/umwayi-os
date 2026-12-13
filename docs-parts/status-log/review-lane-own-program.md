date: 2026-12-13
pr: 388
what: The review lane is a program of its own (`deploy.driver review`), not a thread: in a thread every logbook write of the panel failed and an accepted plan (G-0173) was never approved. An accepted plan that still waits is approved later with no new vote.
tests: `tests/test_deploy_driver.py` (the review command, the later approval), `tests/test_panel_approves.py` (`approve_voted`); the fault was seen in a real run, the fix not yet.
