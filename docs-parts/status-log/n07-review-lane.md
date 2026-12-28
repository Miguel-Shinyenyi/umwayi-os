date: 2026-12-29
pr: 603
what: n07: the review lane no longer blocks on CI. A side thread polls the checks; an answer or plan that arrives in the wait ends it (Q-1885, Q-1874, Q-1863). The 600 s cap ends the wait only while other work can start, else it runs to the slice end (Q-1898).
tests: tests/test_n07_review_lane.py: 7 tests, 5 fail on the old code; test_g0686c_start_publish cap test updated.
