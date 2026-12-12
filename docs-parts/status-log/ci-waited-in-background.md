date: 2026-12-12
pr: 376
what: CI is waited for in the background. After a slice the driver asks GitHub whether a pull request's checks still run; while they do it is passed over with one line, no helper run is spent on it, and the next pull request is looked at. It is looked at again after the next slice. Before this it was judged early and held up the ones behind it.
tests: `tests/test_deploy_driver.py`; GitHub is made up in every test.
