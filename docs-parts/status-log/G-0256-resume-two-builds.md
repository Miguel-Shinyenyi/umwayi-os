date: 2026-12-11
pr: 366
what: True resume and L-02, L-03. A task whose supervisor ended goes back to `queued (resumed)`, at most three times, and its next start goes on from the kept work: no second builder run when the builder had ended, the builder again in its own worktree when it was cut. `goal run` takes goal.run.lock as a reader and the lock of its task alone, so two task runs of different tasks go at once; a task is lost only when its own lock is free; another run's fresh worktree is not swept; the update of main also waits for a planning run. W9.R6, W9.R1.9, W9.R19.3 and W9.R19.5 say so (owner, 2026-12-11).
tests: tests.goal.test_resume_lost, tests.goal.test_two_builds, tests.goal.test_loop_drain
