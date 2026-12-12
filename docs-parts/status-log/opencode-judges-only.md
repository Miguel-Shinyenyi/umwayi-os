date: 2026-12-12
pr: 382
what: OpenCode takes no heavy task. An OpenCode agent judges on the panel and holds no goal role: `goal approve` and `goal show` refuse it as builder, tester or guide. Before this it could hold each role (W9.13), and a builder turn of the panel could go to it.
tests: `tests/goal/test_opencode_roles.py`, `tests/test_panel_approves.py`, `tests/test_whole_system.py` (case 30b; the old cases 30b and 30c of an OpenCode tester are gone with the role).
