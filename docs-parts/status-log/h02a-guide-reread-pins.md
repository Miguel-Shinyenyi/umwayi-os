date: 2026-12-28
pr: 597
what: The guide's check answer that cannot be read is asked once more when the worktree holds a clean commit in scope (Q-1833). The main revert gate waives a file only when the plan names its delete (Q-1834). Pin checker `unpinned_installs` in `deploy/imagecmds.py` (Q-1817). Q-1829 needed no ledger change.
tests: `tests/test_g0724d_task_retries.py`, `tests/test_g0724d_pin_checker.py`, `tests/goal/test_review_beside.py`, `tests/goal/test_check_answer_limits.py`.
