date: 2026-12-29
pr: 607
what: Q-1893 to Q-1897 and Q-1848, date bomb sweep slices 5 to 9 (110 modules) and 58 clock readers, 5 clocks each. Two bombs fixed in tests: serve.test_goal_map_route (token 90 days) and the rm rule group (60 day lapse). Result in docs/research-n22.md.
tests: 168 files at 2026-12-29, 12-31, 2027-01-02, 02-15, 07-01 with tools.runclock; six changed modules pass plain; old tests fail at the first bomb day in a git archive copy, new pass.
