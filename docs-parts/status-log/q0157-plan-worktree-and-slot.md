date: 2026-12-11
pr: none
what: A planning run removes its worktree as soon as the plan is recorded, and a pull request from outside no longer holds the publish slot of umwayi-os.
tests: tests/goal/test_pr_slot.py new; test_goalrun and test_cli changed for the earlier removal.

Built outside umwayi-os (owner, 2026-12-11: two pull requests at once, one of them from outside).
