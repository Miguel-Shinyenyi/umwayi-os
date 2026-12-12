date: 2026-12-12
pr: 376
what: `python3 -m deploy.driver keep PROJECT` is started once and starts every next round of slices itself after a wait, so no slice is started or restarted by hand. It ends on the stop flag, on a project not enabled or past its deadline, or after six failed rounds in a row. It runs only while its terminal runs.
tests: `tests/test_deploy_driver.py`; made up rounds, no real run yet.
