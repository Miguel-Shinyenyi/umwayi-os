date: 2026-12-28
pr: 598
what: h03b: driver time wasting code. One `gh pr list` per poll for the checks of all open pull requests (`deploy/ghbatch.py`), pull requests judged two at a time through the vote pool, a stat keyed snapshot of `rootstate.read`, repeated log lines printed once (`deploy/quietlog.py`), a progress line in the CI wait.
tests: tests.test_h03b_driver_time (18 new); the driver, panel and merge path modules one at a time; GitHub CI for 3.10 to 3.13
