# Research for G-0698a (CI shards rebalanced from measured file times)

## Purpose

Make the slowest CI shard shorter without losing a test. Evidence: CI run 51911342509 of PR 572, 14 test jobs, job wall from 10.5 minutes (3.13 shard 2) to 19 minutes (3.13 shard 1). Tests: `tests/test_g0698a_ci_shard_count.py`.

## Current state

- `tools/ci_shards.json` held 7 shards. Its file seconds were a flat estimate for most files, so `check-balance` said balanced (every shard about 873 s) while real times differed (`tools/ci_shards.py` `check-balance`).
- The shard reports of the run (artifacts `report-VERSION-SHARD`) do carry per file seconds (key `seconds`, 90 files per report, plus `duration`). `times --reports DIR` gave the mean of 909 files over 14 reports, 5582.8 s in total.
- Real time per shard under the old assignment, summed from those means: 960, 726, 897, 793, 755, 788, 664 s. Slowest 960 s, plus about 60 s setup per job gives 1020 s. The per report `duration` ranged from 601 s to 1104 s (the 3.13 shard 1 report), so one Python version ran slower than the mean.
- The workflow does not hard code a shard count: `.github/workflows/ci.yml` reads `matrix.shard` and `matrix.of` from the plan, and `tools/ci_plan.py:210-211` builds `of` from `assign["shards"]`. No edit of `.github` was needed.
- Longest test modules (mean seconds): `tests/test_merge_main_files.py` 566.6, `tests/test_merge_main.py` 434.2, `tests/test_merge_main_b.py` 334.7, `tests/test_merge_main_c.py` 214.2, `tests/agents/test_agents_claude_acp_chat.py` 186.1, `tests/test_whole_system.py` 159.1, `tests/agents/test_agents_chat.py` 129.0.

### Predicted slowest shard from the measured times (`balance`, longest first)

| Shards | Slowest shard (s) | With 60 s setup (s) |
|---|---|---|
| 7 | 798 | 858 |
| 8 | 698 | 758 |
| 9 | 620 | 680 |
| 10 | 567 | 627 |

Before (7 shards, old assignment): 960 s, 1020 s with setup. After (10 shards): 567 s, 627 s with setup. The mean per shard at 10 is 557 s, so the single file `test_merge_main_files.py` (566.6 s) is the floor.

## Decisions log

1. Apply the measured times with `apply-times`. All 909 entries now carry the mean seconds from the reports; none is marked `estimated`. Source of the method: the pytest-split plugin balances by stored per test durations (`--durations-path`, algorithm `least_duration`), which is the same idea as `balance`: https://github.com/jerry-git/pytest-split
2. Rebalance to 10 shards with `balance --shards 10`. 10 has the smallest predicted wall of the three asked (8, 9, 10), and more shards would not help because one file is 567 s. Cost: 20 test jobs on a pull request instead of 14, each with its own setup, so more runner minutes in total (about 10 x 2 x 60 s of setup against 7 x 2 x 60 s).
3. Update the pin `tests/test_ci_shards.py` `test_there_are_two_to_ten_shards` from seven to ten as the highest allowed count. It guarded only the number, not behaviour.
4. Do not split a module. The best split would be `test_merge_main_files.py` (2 classes, 7 tests): it could lower the 10 shard slowest from 567 s to about 557 s, a gain of 10 s, for the risk of changing test ids (`MergeMainBase` is imported from `tests/test_merge_main.py`). Not worth it.
5. New test files enter the shards as `estimated` (average of the others) through `assign-missing`; so a test that every file is measured would fail for any new file. It was left out. The test asserts what matters: each file in exactly one shard, no empty shard, and the plan matrix `of` equals the shard count.

## Open questions

- The per job durations vary by Python version (3.13 shard 1 took 1104 s against 897 s on 3.10). The file seconds are a mean over versions. If 3.13 stays slower, a per version times file is the next step; this needs a design.
- Re-run `times` on the next main run and `check-balance`, then check the slowest job is near 11 minutes.
- Running 20 jobs per pull request uses more runner minutes. If that cost matters, 9 shards is 680 s with setup against 627 s.
