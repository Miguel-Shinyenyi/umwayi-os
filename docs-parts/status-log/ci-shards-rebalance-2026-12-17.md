date: 2026-12-17
pr: none
what: The CI shards are balanced again from measured times
tests: python3 -m unittest tests.test_ci_shards

Runs took up to 16 minutes because the six test shards had drifted apart. The balance check passed, but it counts every test file added after the last timing at a flat 19.5 seconds, and many files were added since. The measured sums of the six Python 3.10 shards of the last green pull request run were 943, 720, 598, 636, 807 and 573 seconds. This change takes the measured seconds of every test file from the six shard reports of that run and assigns the files again, so each shard sums to about 713 seconds. The slowest shard drops from about 15.7 to about 11.9 minutes.

Think of six checkout lanes. The old lanes had the same number of carts in each, but some carts were nearly empty and some were full, so one lane stayed busy long after the rest had closed. Now each lane holds the same weighed load. The picture stops being true for the waiting line outside: when the runner pool is full, a lane still waits for a free till, and no assignment of carts changes that.

This change does not add shards, does not drop a Python version, and does not touch the workflow. The measured times come from one run on Python 3.10, so they will drift again as files are added.
