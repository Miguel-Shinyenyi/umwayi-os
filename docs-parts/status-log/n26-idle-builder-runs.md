date: 2026-12-29
pr: 608
what: Q-1909 a fix try waits (one line, no builder) while its satisfied branch holds the work and the one PR slot is busy. Q-1911 a builder run ends early when the same call is refused 3 times with no progress. Q-1908 found (vibe --approval-policy ask), text in docs/research-n26.md.
tests: test_n26_slot_wait_and_refusal (10) fails on a git archive copy of HEAD (1 fail, 6 errors), passes now; scribe, loop retry, n12, n21 modules pass.
