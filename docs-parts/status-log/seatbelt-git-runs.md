date: 2026-12-08
pr: none
what: Enforced runs can use git (Q-r4, owner option A). The Seatbelt profile allows the null and terminal devices and the Xcode shim's `xcrun_db` cache; a confined start sets `GIT_CONFIG_GLOBAL=/dev/null`, `GIT_CONFIG_NOSYSTEM=1` and `GIT_OPTIONAL_LOCKS=0`; a helper in a task worktree may READ the root's `.git` (never hooks, never write: `confine.git_reads`); and the supervisor commits a confined builder's work (`umwayi/goalcommit.py`) before the scope check. Found by the first enforced run. Code: owner stop.
tests: `tests/test_seatbelt_git.py` and `tests/goal/test_supervisor_commit.py` (profile lines, read paths, the commit lists, who commits, scope still refuses) and the Seatbelt and confine tests.
