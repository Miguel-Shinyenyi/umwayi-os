date: 2026-12-30
pr: 611
what: A snapshot leaves out session folders the session store holds. A grown logbook is read with a seek, not hashed again. Plan file imports are parsed once per change. Learner names read the roster once. Failed warm turns (needs_rule, usage_limit) are not repeated until rules or 6 h change.
tests: `tests/test_n50_time_costs.py`.
