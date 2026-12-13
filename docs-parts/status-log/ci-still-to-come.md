date: 2026-12-13
pr: 386
what: A draft pull request, or one whose workflow jobs were all skipped, counts as CI still running and never as green, so the panel judges and merges only after the tests ran. Pull request 385 was voted on as a draft.
tests: `tests/test_panel.py` (the real `ci_running` and the facts of a draft), `tests/test_deploy_driver.py` (the lists); not yet seen on a real pull request.
