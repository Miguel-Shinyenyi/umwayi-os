date: 2026-12-13
pr: 392
what: A plan is refused before any vote when a new file is at the top of the repo or in no existing folder (`place`), a code task names nothing to read (`nocontext`), a new code file is used by nothing (`unused`), or a test task lists code (`testonly`). The guide's prompt holds a map of the repo and why the last plan of the same text was not taken.
tests: `tests/goal/test_plan_layout.py` (15 tests: the three words, the map, the prompt, the feedback through the commands); fake guides only, no real planning run yet.
