date: 2026-12-13
pr: 392
what: After the panel's reject word `tests_missing`, a fix try may add a new test file or add lines to one. A removed line, a deleted test file or an added skip still fails the try, and without the word test files stay closed.
tests: `tests/goal/test_rejects_reach_builder.py` class `TestsOpenTests` (10 tests, through real fix tries with fake helpers).
