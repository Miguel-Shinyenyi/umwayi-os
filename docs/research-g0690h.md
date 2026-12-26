# Research for G-0690h (the 900 of 420 UU overrun, the capped worst case line, the measured shard time)

## Purpose

Answer the guide's rows G-0396 ask 1 (which cap let G-M0090 T-01 spend 900 of 420 UU, with numbers), G-0396 ask 4 (the shard time 7.5 s is typed, not measured) and G-0397 ask 1 (the capped worst case line, the day cap and the Bedrock stop, and whether a panel renewal gives the free fix tries again). Tests: `tests/test_g0690h_overrun_and_shards.py`.

## Current state

### Ask 1: the 900 of 420 UU, from the e2e34 log

The goal record of G-M0090 is not in the live root (`goal show G-M0090` says there is no such goal). `LOGBOOK.md` of `~/workspace/umwayi-self` is readable but holds no per task spend line for it. The numbers come from `e2e34.log` (line numbers are those of that file).

| Fact | Figure | Source |
|---|---|---|
| goal budget of G-M0090 | 140 UU, 0 left | log 178, 219, 314, 473, 601, 618 (six starts) |
| mode | open (`limits.mode: open`), `per_run` 600 | units.yaml lines 60 to 69, same log lines |
| spent on the task before the panel's yes of 23:36:11 | 600 UU | log 449: `0 of 420 UU left (600 UU already spent)` |
| task budget after the yes | 420 UU (the yes added 120 UU) | log 448 |
| spent at the end | 900 UU of 420 | log 808: `G-M0090 T-01 900 of 420 UU (over)` |
| spent after the yes | 300 UU, all in fix try 2 (started 23:37:18, passed 23:45:48) | log 470 to 631 |

Which cap let it run, in order:

1. Size class floor: a task of 9+ files budgets 500 UU when no finished task exists (`taskuu.SIZE_FALLBACK_UU`, `umwayi/taskuu.py:21`). It is a budget, not a stop, in open mode.
2. Open mode: every counted limit (task, goal, day) is lifted and a run starts with the per run cap of 600 UU (`goalrun.open_pass_cap`; the log says so six times for this task). The only limit that stays is `per_run`.
3. A build ends after the run that crossed the task cap (`goalrun.task_cap_crossed`, G-0597). That held: the build was at 600 of 420 and no further build started.
4. A fix try is a separate run with its own budget, the task budget again (`_FixRun.__init__` in `goalrun.py`: `fix_budget = packet.budget_uu`) and its own end check (`fix_cap_crossed`, G-0648). It does not subtract what the task already spent. Fix try 2 started with 420 UU of its own although the task was at 600, and spent 300 inside it. Total 600 + 300 = 900.
5. Renewals: the panel's yes (`goal._panel_renews`) renews the allowance. One renewal happened (log 448).

A capped run of the same planted task stops earlier. `goalbudget.Account.next_cap` returns (0, "goal") at the first start (goal budget 140 minus 600 spent is below zero) and (0, "task") when the goal is roomy (420 minus 600 is -180). With runs of 100 UU a capped build ends at exactly 420 (four runs, the fifth capped at 20). An open build ends at 500 (the fifth run crosses 420, no sixth starts). Pinned by `Overrun` in the test module. These tests pass on the old code too: they describe the behaviour and fix nothing.

Is there a bug? One finding, not changed. A fix try gets the task budget fresh, in capped mode too (`_FixRun.step_budget`: `try_left = fix_budget - spent of this try`). In capped mode the goal budget or the day limit still stops it (that ended the planted case at 140), but with a roomy goal budget a capped task can spend its budget in the build and again in each of the 3 fix tries. `budget.task_worst_case_uu` already states this on purpose (`task * (1 + fix_tries)`). The 900 is not a cap that open mode lifts by mistake: `per_run` held every run at 600 or less. Whether a fix try should be held to what the task has left is a design choice of `docs/goal-fix-loop-design.md` (line 28: "--fix-budget-uu N per try (recommend the task budget)"), so it is an owner question below.

The cost of each try cannot be split from the log: the Budget lines (log 304 to 465) name run ids, not tasks. A declared subscription run is 100 UU (10 UU for some routes), so the 300 UU of fix try 2 are three runs at 100 UU.

### Ask 4: the shard time

The 7.5 s of `tests/test_shadow_person_scenario.py` in `tools/ci_shards.json` was a placeholder: `tools.ci_shards assign-missing` gives a new file the average seconds of the others. CI measures the real time in every shard report (`seconds` per file). Measured in run 51886078765 (PR 570, green, 14 shard reports, Python 3.10 and 3.13): 0.201 s on 3.10 shard 1, 0.159 s on 3.13 shard 1, mean 0.2 s. The value is now 0.2.

Shard job durations of the same run in seconds (3.10 / 3.13, job time includes set up): shard 1 1127 / 825, shard 2 891 / 616, shard 3 710 / 947, shard 4 754 / 1005, shard 5 948 / 856, shard 6 909 / 875, shard 7 891 / 720.

Tool change: `assign-missing` writes `"estimated": true` on a placeholder entry. The new command `python -m tools.ci_shards apply-times --times FILE [--only-estimated]` writes measured seconds (the file `times` makes from the reports) into the assignment and removes the mark. Shards do not move. Tests pin the mark, the replacement and the value of this file; they fail on the old code (no mark, no command, 7.5).

### G-0397 ask 1

(a) The capped `Budget mode:` line prints its worst case from the same function as the open one (`deploy/driver.py`, `print_budget_mode`): one 9+ file task of 500 UU ends at 500 UU capped, with 3 fix tries up to the day cap, and the open figure 6594 for comparison. The open line now also prints the figure with fix tries.

(b) The day cap and the Bedrock 5 percent stop end work first in capped mode. `task_worst_case_uu(500, 600, 5, False, 500)` is 500, below 6594. With credits of 6000 UU, 5700 UU of Bedrock work leaves 300 (5 percent) and `bedrockgate.check` refuses, before 6594 UU. Test `EndsFirst`.

(c) Does a panel renewal reset the free fix tries? Corrected by Q-1410 (2026-12-26): No. A yes does not give the counted fix tries again (`tests/test_g0698c_open_chain.py`, `test_a_panel_renewal_does_not_give_the_counted_fix_tries_again`), and the figure below is a paper bound only. The first reading, kept for the record: Yes. After a yes the loop says "Fix try 1 of 3" again: the e2e34 log counts `Fix tries: 1` for G-M0090 at 23:21 and at 23:37 after the yes, and never shows more than `3 (3 failed)`. `needsyou.recheck_limit` states it: "each yes starts 3 more fix tries". So 6594 (6 allowances of 499 + 600) is the figure without the fix tries. With 3 fix tries in each allowance the bound is 6594 x 4 = 26376 UU for one 500 UU task. `task_worst_case_uu(..., fix_tries=3)` computes it and the open line prints it. In shadow mode a `fix_cap` task gets 2 retries, not 5 (`SHADOW_FIX_CAP_RETRIES`), so its bound is (499 + 600) x 4 x 3 = 13188 UU. In practice the goal budget holds capped mode and only `per_run` holds open mode.

## Decisions log

- 2026-12-26: no change to the fix try budget. The finding is stated with numbers and left to the owner. A proven system that sums over the whole group: Kubernetes ResourceQuota counts the total of a namespace, not each pod (https://kubernetes.io/docs/concepts/policy/resource-quotas/). Source named from memory, not fetched in this run.
- 2026-12-26: shard seconds come from the CI reports, as pytest-split stores measured durations in a file (`--store-durations`) and splits by them (https://github.com/jerry-git/pytest-split). A placeholder is marked `estimated` so a reader can tell it from a measurement. Source named from memory, not fetched in this run.
- 2026-12-26: the capped worst case line uses `budget.task_worst_case_uu`, the function of the open line. No second copy of the rule.

## Open questions

- Owner: should a fix try be held to the smaller of the task budget and what the task has left, in capped mode? Today a capped task can spend its budget in the build and again in each fix try. A change touches `_FixRun` and the pins in `tests/test_g0648_task_cap.py`.
- Every new test file is marked `estimated` until someone runs `apply-times --only-estimated` on fresh CI reports. Should CI do it by itself after a merge? Not built: it changes a workflow.
