date: 2026-12-13
pr: 396
what: This repo's `umwayi.json` says `"open_pull_requests": 2` (the owner's yes, 2026-12-13), so umwayi may hold two of its own pull requests open at once, one per goal. It reaches every place the repo runs. Not run with real helpers and two pull requests open (Q-0390).
tests: `tests/goal/test_open_limit.py` (25): `RepoSettingTests` pins the number.
