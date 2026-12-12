date: 2026-12-12
pr: 378
what: A passed commit status counts as green. GitHub lists a deploy preview as a commit status with a `state` and no `conclusion`; only the conclusion was read, so a pull request with one was never green and the panel could never merge it. Pull request 375 had every check passed and was not green. `shadow.checks_green` reads both kinds.
tests: `tests/test_deploy_driver.py`; and pull request 375's real check list reads as green.
