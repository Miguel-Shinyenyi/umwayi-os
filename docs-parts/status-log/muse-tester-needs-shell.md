date: 2026-12-13
pr: none
what: `goal approve` refuses a Muse tester without `writes: true`: its shell is off, so it could run no test and every check ended unclear (G-0171 T-01). The panel then takes the next tester of the list.
tests: `tests/test_panel_approves.py` (new case: panel and owner approval); no real task tested by a writing Muse agent has run yet.
