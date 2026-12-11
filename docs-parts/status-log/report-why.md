date: 2026-12-11
pr: none
what: A failed task says why. The tester and guide lines are kept in an owner only why file, a failed task gets a queue row with its cause, and a fix try is told why when no check failed.
tests: tests/goal/test_goal_why.py new; test_queue_gap counts its gap rows apart from the new failed row.

Built outside umwayi-os (owner, 2026-12-11).
