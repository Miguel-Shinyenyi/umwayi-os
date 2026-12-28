date: 2026-12-28
pr: 597
what: h03a, a lane idle when it could work (Q-1796, Q-1797, Q-1822, Q-1792). The idle wait wakes when a goal record or queue.md changes (5 s floor, 60 s ceiling); a long pass shortens the wait; a plan start that did not begin takes the same goal id on retry; each lane writes its own loop-measure file and the end floor joins them.
tests: `tests/goal/test_loop_wake_and_ids.py` (18 tests, fake clock, fails on the old code); loop, plan and g0721b modules unchanged.
