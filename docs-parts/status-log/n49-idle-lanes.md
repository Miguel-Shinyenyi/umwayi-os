date: 2026-12-30
pr: 611
what: n49 idle lanes (Q-1936, Q-1942, Q-1948): a needs-owner answer ends the lane queue step; free restart back-off holds the task not the lane; a woken paused task waits for a writer of its files.
tests: test_n49_idle_lanes (22) fails or errors on a git archive copy of HEAD, passes now; test_g0702a_free_restarts updated; 30 pinning modules pass.
