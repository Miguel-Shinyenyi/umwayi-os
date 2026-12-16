date: 2026-12-16
pr: none
what: Fail closed excerpts, cap helper calls, log stale requeues and dead helpers, refuse root reports (muse try 7, G-0299)
tests: python3 -m unittest tests.test_muse_try_07_excerpt tests.test_muse_try_07_g299 tests.test_no_root_reports

The grow pass now gives excerpts only on proven public plus proven non-Muse, counts every helper call toward a daily cap of 60, logs each stale requeue with root_current, logs each dead helper with agent role and count, and refuses report leftovers at the root.

It is like a kitchen that plates only for seated guests with a clean ticket, counts every plate against the daily stock, leaves one ticket per returned dish and per silent cook, and sweeps stray notes off the pass.
