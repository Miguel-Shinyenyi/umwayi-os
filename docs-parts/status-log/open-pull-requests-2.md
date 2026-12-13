date: 2026-12-13
pr: 396
what: This repo's `umwayi.json` says `"open_pull_requests": 2` (the owner's yes, 2026-12-13), so umwayi may hold two of its own pull requests open at once, one per goal. It reaches every place the repo runs. A test root keeps the default of 1 (`copy_config` in `tests/goal/fakeroot.py`). Also a fault seen live on pull request 394: a fix try that passed after the head had its main merge try was never pushed, because the CI step ended first; it is now looked at first (`umwayi/goalci.py`). Not run with real helpers and two pull requests open (Q-0390).
tests: `tests/goal/test_open_limit.py` (25): `RepoSettingTests` pins the number. `tests/goal/test_fix_published_after_main_merge.py` (3).
