date: 2026-12-29
pr: 608
what: Gap rows no longer park while the run waits for the checks of its own pull request (Q-1905, `gapfeed.stale_wait`, `goal._in_review`). A doc or test read as context only is no prerequisite for order (Q-1910, `goalfiles.reference_only`); code imports still order.
tests: `tests/test_n25_gap_park_read_order.py` (7 tests, fail-first on a git archive copy); order and park modules re-run.
