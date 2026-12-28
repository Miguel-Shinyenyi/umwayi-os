date: 2026-12-28
pr: 588
what: G-0719c, guide review G-0413 notes 5 and 6. Note 5: tests.test_g0716u_g0410 N5 used the fixed date 2026-12-27; the logbook refuses a date before its last entry (the fixture writes today), so it failed from 2026-12-28 and passed in CI the day before. It now uses self.when. Note 6: tests.test_g0538_plan_skip Wired raced two plan votes (UMWAYI_VOTE_PARALLEL default 2); it now pins one worker. Queue row Q-1780.
tests: tests/test_g0716u_g0410.py (15 ok); tests/test_g0538_plan_skip.py failed 7 of 25 runs before, 40 of 40 ok after.
