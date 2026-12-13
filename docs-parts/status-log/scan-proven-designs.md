date: 2026-12-13
pr: 395
what: Sixteen home-made mechanisms found by a scan (Q-0368 to Q-0383) now copy a proven design: backoff, a watchdog, a write ahead intent, worktree reclaim, a writer preferring lock, a narrower gate.
tests: `tests/goal/test_loop_one_waiting.py` (33), `test_worktree_cleanup.py` (13), `test_run_lock_wanted.py` (8), `tests/test_queue_intent.py` (7), `test_logbook_busy.py` (5), `test_deploy_driver.py` (83).
