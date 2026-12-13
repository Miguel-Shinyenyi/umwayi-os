date: 2026-12-13
pr: 391
what: With lanes, when the only approved goal left is halted, the plan lane still plans the next work and the build lane ends with exit 0, not as a failed loop. Before, nothing was planned or built and the driver's rounds ended as failed.
tests: `tests/goal/test_loop_lanes.py` (HaltedGoalTests, 3 tests; two fail without the change); the fault was seen in a real run, the fix not yet.
