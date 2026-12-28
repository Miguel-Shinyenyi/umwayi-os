date: 2026-12-28
pr: 589
what: G-0719c, guide review G-0413 notes 5 and 6, causes found. Both test fixes (N5 used the fixed date 2026-12-27, a date bomb after the logbook last entry of 2026-12-28; test_g0538_plan_skip ran its two plan votes on two threads) merged to main with PR 588 as e08b6914. This pull request adds no change to those files; it records the causes and files the sweep row Q-1781.
tests: tests/test_g0716u_g0410.py 15 ok and tests/test_g0538_plan_skip.py 40 of 40 runs ok, both already on main.
