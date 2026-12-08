date: 2026-12-08
pr: none
what: git can start under the Seatbelt profile: the profile allows `/dev/null`, `/dev/zero` and `/dev/tty`, and the Xcode git shim's `xcrun_db` cache in the user's own temp folder, nothing wider; a confined start gives the helper `GIT_CONFIG_GLOBAL=/dev/null` and `GIT_CONFIG_NOSYSTEM=1`. Found by the first enforced run, where the builder could not commit. Still open: a worktree's git folder is inside the root, which a confined helper may not read (Q-r4). Code: owner stop.
tests: `tests/test_seatbelt_git.py` (the profile lines and nothing wider, the start's git names, and on a Mac git init and status under the profile) and the Seatbelt tests.
