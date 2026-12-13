date: 2026-12-13
pr: 401
what: The number of pull requests umwayi keeps open is easy to change: a root's own file `.umwayi/open_pull_requests` (one number, 1 to 4) wins over `umwayi.json`, is read at every ask and is not in git. This repo's `umwayi.json` says 1 again (the owner, 2026-12-13)
tests: `tests/goal/test_open_limit.py` (31): `LocalFileTests` (6), `RepoSettingTests` reads `umwayi.json` alone.

Before this change the number lived only in `umwayi.json`, a file of the repo. To change it the owner needed a pull request, a merge and a pull of the root, and a test pinned the number so that two files had to change together. On 2026-12-13 a third pull request was opened from outside while two were open, the repair steps of the loop stopped for all three, and the owner asked to go back to one at a time and to make the number easy to change.

It is like the dial on a tap beside the main valve in the cellar. The valve sets what the house gets by default, and the dial at the sink changes it for that sink at once, with no plumber. The picture stops being true in one place: the dial is not locked, so anything that can write in the root's `.umwayi` folder can turn it, and no entry records the turn.

This change does not close a pull request that is already open, does not make the repair steps work above the number, and does not change the range of 1 to 4.
