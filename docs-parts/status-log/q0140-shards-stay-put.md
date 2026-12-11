date: 2026-12-11
pr: none
what: The shard assignment moves files only when the heaviest shard holds more than 1.12 times the mean, so a change no longer moves about 150 entries it never touched.
tests: tests/test_ci_shards.py, two new cases; the pin on the exact balance is replaced by the limit.

Built outside umwayi-os (owner, 2026-12-11: one outside pull request beside its own). Goals are told not to edit the tools folder.
