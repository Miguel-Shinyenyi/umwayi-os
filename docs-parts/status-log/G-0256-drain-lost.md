date: 2026-12-11
pr: 366
what: SIGUSR1 asks `goal loop` to end after the work in hand (exit 0, one line, nothing cut). A task whose supervisor ended is marked stopped as before and now also gets an open `lost` task row, so its work returns to the queue.
tests: tests.goal.test_loop_drain, 6 tests
