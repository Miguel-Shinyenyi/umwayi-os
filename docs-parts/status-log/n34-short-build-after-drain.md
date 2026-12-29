date: 2026-12-29
pr: 609
what: Q-1930. After the drain a short docs or tests task still starts while the loop has its floor plus 60 s left (goalloop.build_may_start files argument, _drain_short). One line: Short build after drain.
tests: test_n34_short_build_after_drain (10) fails on a git archive copy of HEAD, passes now; pinning modules pass.
