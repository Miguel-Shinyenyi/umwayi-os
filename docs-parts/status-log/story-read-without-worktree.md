date: 2026-12-12
pr: none
what: The builder's story is read also when the task's worktree is gone. Pull request 381 told the fixed carpenter story although the builder had written its own: a task in review has no worktree when its pull request opens. `goalpr.builder_story` now makes the worktree again for the read (`goalworktree.ensure`) and removes the one it made.
tests: `tests/test_goalpr.py`; the builder's real text of 381 passes `story_of` and the story check by hand.
