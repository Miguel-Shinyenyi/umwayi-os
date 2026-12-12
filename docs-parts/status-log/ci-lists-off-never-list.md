date: 2026-12-12
pr: 376
what: The three CI lists a new test file changes (`tools/ci_map.json`, `tools/ci_map_table.md`, `tools/ci_shards.json`) no longer send a pull request to the owner. Pull request 375 was green with two accepts and was held for them alone. CI itself proves the three files. Every other file under `tools/` stays on the never list.
tests: `tests/test_deploy_maingoal.py`, `tests/test_panel.py`.
