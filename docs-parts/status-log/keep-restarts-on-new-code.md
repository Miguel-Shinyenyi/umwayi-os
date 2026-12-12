date: 2026-12-12
pr: 380
what: `keep` runs the newest code by itself. Before every round the root is fast forwarded, and when that moved the root off the commit the process started on (self build only), the same command is started again in the same process. Before this a driver started before a merge ran the old code until a restart by hand.
tests: `tests/test_deploy_driver.py`; the real restart call is not run by a test and not yet seen on a real run.
