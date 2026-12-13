date: 2026-12-13
pr: 386
what: The panel's approval gives each task of a goal the next builder and tester of the project's lists, kept in the task file (`roles`). Before, one helper built every task of a goal (385 and 387, both Muse).
tests: `tests/test_panel_approves.py` (TaskTurnTests, six cases: turns, words, fall back, the run's own builder, the record check); not yet seen in a real run.
