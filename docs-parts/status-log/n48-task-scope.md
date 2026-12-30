date: 2026-12-30
pr: 611
what: n48 (Q-1962, Q-1917, Q-1904). A generated file (docs/status-log.md, tools/ci_map.json) in a builder commit is no scope break; the run builds the generated docs and lists itself before the nearby tests. A first already_done claim with files off main and no work on the branch counts at once. Q-1914 and Q-1909 were already built (n31, n26).
tests: `tests/test_n48_generated_scope.py` (5 tests), plus test_n21_already_done_count, test_g0710a_already_done, test_g0706e_scope_files.
