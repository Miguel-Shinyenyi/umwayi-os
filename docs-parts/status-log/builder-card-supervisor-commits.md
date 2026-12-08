date: 2026-12-08
pr: none
what: A builder whose work the supervisor commits (confined, under enforced mode, PR 298) is told so in its prompt: it may read git but not write it, it must not run git add or git commit, and umwayi commits after it stops. In enforced run 3 the builder tried a chained git commit, the rule builder-no-chain refused it, and the task stopped as needs owner. Any other builder is still told to commit its own work. Code: owner stop.
tests: `tests/goal/test_supervisor_commit.py` (the confined builder's prompt says umwayi commits and not to run git add or commit; any other builder's prompt is unchanged).
