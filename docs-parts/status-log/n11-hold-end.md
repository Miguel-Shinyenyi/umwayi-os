date: 2026-12-29
pr: 605
what: n11: the slice end is held (at most 15 minutes) while an accepted pull request is inside its veto window, and the CI wait cap follows the p90 of the last 10 CI times (Q-1898). Tests show the WIP commit at the end cut keeps the work.
tests: tests/test_n11_slice_hold.py (17), tests/test_n11_end_cut_keeps_work.py (3); the slice hold tests fail on the old code.
