date: 2026-12-19
pr: none
what: CI shards rebalanced from measured seconds
tests: tests.test_ci_shards

CI had grown to 17 minutes on the longest shard while the shortest took 10, because the stored seconds in the assignment file were placeholders: a new test file got the average and several were set by hand. The owner asked for a rebalance. The measured seconds of 507 test files came from the six Python 3.10 shard reports of the last green run on main (run 50515653030) through the times command, and the balance command spread them over six shards: each now carries about 13.5 minutes of tests. The two merge tests of main take 11 and 7 minutes alone, so no split can go below the longest single file; splitting those two is a later task. Only tools/ci_shards.json changed. Nothing else was touched, and no test code changed.
