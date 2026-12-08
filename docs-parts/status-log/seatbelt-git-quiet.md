date: 2026-12-08
pr: none
what: A confined start tells git to read no ignore file (`core.excludesFile=/dev/null`, through git's own environment settings), so `git status` under Seatbelt no longer prints two refused-access warnings about `~/.config/git/ignore`. In enforced run 2 the tester read those warnings as a doubt and called the two git checks unclear, although the supervisor's commit and the files were right. Code: owner stop.
tests: `tests/test_seatbelt_git.py` (the start sets the three names; on a Mac git status under the profile prints no access warning).
