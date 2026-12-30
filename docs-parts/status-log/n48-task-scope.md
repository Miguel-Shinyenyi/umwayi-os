date: 2026-12-30
pr: 611
what: n48 (Q-1962, Q-1917, Q-1904): a generated file in a builder commit is no scope break; the run rebuilds generated docs before checks; a first already_done with files off main counts at once.
tests: `tests/test_n48_generated_scope.py` (5 tests), plus test_n21_already_done_count, test_g0710a_already_done, test_g0706e_scope_files.
