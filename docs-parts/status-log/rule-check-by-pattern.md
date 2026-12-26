date: 2026-12-26
pr: none
what: G-0690i (guide row G-0396 asks 2 and 3). A tester answer with no `checks` key, or an empty list, is the named failed try `tester_no_checks` (failed, tester; counted, bounded by the fix cap) and no longer waits as `result_unparsed`. The scenario helper names the tester step for it. A test loads the real rules engine on the planted rules and the layouts the helper pattern misses are listed in KNOWN-LIMITS. Code: owner stop.
tests: `tests/test_g0690i_tester_rules_engine.py`.
