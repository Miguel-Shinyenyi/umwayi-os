date: 2026-12-28
pr: 590
what: G-0720a, guide review G-0414 notes 1, 3 and 6. Behaviour tests run the real merge step for each stop (head_moved, kill switch, never list, goal_merge rule, veto file, one reject, checks red or running) plus a merging control; the doc line pin is dropped. The Owner stop line of a goal PR body is relabelled as a note for the guide (the CI story check reads it, so it stays). deploy/prune.py removes .umwayi/crashes files older than 30 days (UMWAYI_PRUNE_CRASH_DAYS).
tests: test_g0719a_stops (11 behaviour tests, each fails when its stop is removed), test_g0714e_cost_prune crash test, test_goalpr pin.
