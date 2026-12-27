date: 2026-12-27
pr: 586
what: G-0718c (E44-16). The 2 h wait and the 6 h panel window of an ask in shadow mode are counted over the time slices ran, not over the wall clock. The driver marks each slice in `.umwayi/goals/ask-clock.json`; a stop longer than 1 h is subtracted. The plan ask pauses the same way (`plan_now`). No logbook change. Slice start line `Ask clock: no slice ran for ...`.
tests: `tests/test_g0718c_ask_clock.py`, `tests/test_g0644_unanswered_ask.py`, `tests/test_g0681c_gaps.py`, `tests/test_g0703d_ask_renewal.py`.
