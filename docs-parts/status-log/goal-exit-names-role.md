date: 2026-12-08
pr: none
what: A goal task whose tester or guide check exits with a code that is not 0 is now `failed (tester)` or `failed (check)`, with the causes `tester_exit_2`, `tester_exit_nonzero`, `check_exit_2` and `check_exit_nonzero`. Before, every such exit was `failed (builder: agent_exit_2)`, which blamed the builder (finding F2 of G-0012). The builder's causes, a timeout, a budget stop and a config exit are unchanged. Code: owner stop.
tests: `tests/goal/test_exit_role.py` (the role names, the unchanged causes, the wiring) and `tests/goal/test_goalrun.py` (a tester that exits 2 is now failed, tester).
