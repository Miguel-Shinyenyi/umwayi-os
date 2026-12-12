date: 2026-12-11
pr: 366
what: A goal helper that stops at its usage limit is a logged pause and not a failed try. The supervisor writes one `umwayi goal pause` entry with the times, waits (30 minutes, or to the named reset time) and starts the same helper again, at most 8 times. goals.md also says where the model of each role is set.
tests: tests.goal.test_usage_pause, 11 tests
