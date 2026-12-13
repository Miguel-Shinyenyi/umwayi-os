date: 2026-12-13
pr: 398
what: A task with a file the owner's rules refuse the builder no longer spends a build (G-0180 T-01 spent 431 units on one): the plan is refused as `ruled`, no builder starts, a refused builder that left a file unmade waits for the owner, and no fix try starts (Q-0399 to Q-0401, `umwayi/goalrefuse.py`). The publish of a passed fix try no longer waits for another open pull request inside the open limit (seen on pull request 394). New tool `tools/fixed_date_tests.py` (Q-0222) with the tests the builder of G-0180 wrote. Not run with real helpers.
tests: `tests/goal/test_rules_refuse.py` (11), `tests/goal/test_fix_published_after_main_merge.py` (8), `tests/test_fixed_date_tests.py` (9).
