# Research for G-0684b (guide review G-0395, asks 4 and 5)

## Purpose

Ask 4: a task with no history now gets 150, 300 or 500 UU by size class. What is the worst case of that, per task and per slice, and do the Bedrock 5 percent stop and the per-run cap still end work first? Ask 5: a silent judge is an abstention. Can a panel of silent judges ever approve a plan, answer a task, accept a queue row, or merge a goal or a change? Line numbers are those of this branch, read on 2026-12-26.

## Current state

### Ask 4: the size class budgets and their worst case

- The table is `taskuu.SIZE_FALLBACK_UU = {"1-3": 150, "4-8": 300, "9+": 500}` (`umwayi/taskuu.py:21`). `suggest` uses it only with no finished measured task of any class (`umwayi/taskuu.py:130`) and never above `CEILING_UU` 600.
- One run never gets more than `limits.per_run`: `goalbudget.next_cap` is the smallest of task left, goal left, per run and day left (`umwayi/goalbudget.py:69`, `umwayi/goalbudget.py:77`). Open mode only replaces a smaller cap by the per-run cap (`umwayi/goalrun.py:7818`).
- Open mode ends a task after the run that crossed its budget (`task_cap_crossed`, `umwayi/goalrun.py:7792`). So one allowance ends at most at `budget - 1 + per_run` (the last run starts with 1 UU left and spends the cap).
- A panel renewal grants the first allowance again, `spent + original` (`umwayi/goal.py:1698`, `base` at the allowance line), at most `needsyou.MAX_RECHECKS` = 5 times (`umwayi/needsyou.py:42`). So an open task has 6 allowances.
- Capped mode: every limit stops a run, so a task ends at its budget and a plan at the sum of its budgets, never past the day limit. A plan has at most `goalpacket.MAX_TASKS` = 8 tasks (`umwayi/goalpacket.py:21`).
- Functions: `budget.task_worst_case_uu` and `budget.slice_worst_case_uu` (`umwayi/budget.py:287`, `umwayi/budget.py:299`). The old `renewal_worst_case_uu` (`umwayi/budget.py:281`) multiplies the per-run cap by 5 and leaves the budget itself out. The open `Budget mode:` line no longer uses it: it prints the true figure of a 9+ file task (6594 and 32970 UU at per run 600).
- Fix tries: `goalfix.MAX_TRIES` = 3 (`umwayi/goalfix.py:34`), each with its own budget of the task budget (`umwayi/goalrun.py:5888`) and ended the same way (`fix_cap_crossed`, `umwayi/goalrun.py:7783`). The bound counts `1 + 3` runs of the task budget in every allowance (it assumes a renewal gives the tries again), and in capped mode the day limit.
- Log: `Driver.worst_case_line` (`deploy/driver.py:1457`) is printed by `print_budget_mode` (`deploy/driver.py:1469`) once per slice, in both modes.

Worst case in UU, every task of a plan a 9+ file task (budget 500), 8 tasks, 5 renewals. Capped column: the day limit holds. The second table adds the 3 fix tries.

| Limits | Mode | Per task (budget 500) | Per plan of 8 tasks |
| --- | --- | --- | --- |
| per run 100, per day 500 (the placeholders, `umwayi/units.py:109`) | open | 3594 | 28752 |
| per run 100, per day 500 | capped | 500 | 500 |
| per run 600, per day 3000 (example) | open | 6594 | 52752 |
| per run 600, per day 3000 (example) | capped | 500 | 3000 |

The same at the other size classes with per run 100, open: 1-3 files 1494 per task and 11952 per plan, 4-8 files 2394 and 19152.

With 3 fix tries (budget 500, 8 tasks, 5 renewals):

| Limits | Mode | Per task | Per plan of 8 tasks |
| --- | --- | --- | --- |
| per run 100, per day 500 | open | 14376 | 115008 |
| per run 100, per day 500 | capped | 500 | 500 |
| per run 600, per day 3000 | open | 26376 | 211008 |
| per run 600, per day 3000 | capped | 2000 | 3000 |

- Bedrock: `bedrockgate.check` runs for every Bedrock start before the reservation (`umwayi/agents.py:3253`) and refuses at or under 5 percent (`umwayi/bedrockgate.py:111`). It does not read a task budget. Pinned with the real `_reserve` and a real ledger: from 650 UU left, one run of 100 passes, the next start is refused with nothing reserved; a 500 UU task in runs of 100 from 1000 UU left is ended by the stop after 400 UU. The work ends past the stop by at most one per-run cap, never by a size class budget.
- Race fixed: two starts side by side both passed the check before either reserved. `_reserve_entry` now checks the stop again under the ledger lock (`umwayi/agents.py:3359`, `_bedrock_stop`) and refuses with the same line (exit 2). Pinned with a start whose first check is forced to pass: the second start reserves nothing, and the test fails with the new check turned off.

### Ask 5: silent judges

- A reply with no text is silent (`panel.parse_lenient`, `umwayi/panel.py:402`). A reply with text and no verdict word is `unclear`, and `_finish` returns `None` for it (`deploy/panelstep.py:901`). `panel.decide` gives the owner word for any missing verdict (`umwayi/panel.py:423`), and `queuedecide.meaning` gives `None` (`umwayi/queuedecide.py:235`).
- Plan: two silent judges end as `wait` with `auto` (`deploy/panelstep.py:1715`), as `owner` without it. Neither approves.
- Task answer: no `answered_*` word and no answer is given. Queue row: the row waits with `LINE_SILENT_WAITS`, nothing is answered or closed. Task and goal pull request: `REFUSED`, never the veto window, `do_merge` never called. Guard file change: refused by the never list before any vote, with silent or accepting judges.
- Tests ran with every gate open (a Yes rule, 20 shadow rows, no shadow need) and a control of two accepts that does approve, answer, accept and reach the veto window. All paths already held. Nothing needed a fix.
- Not an abstention by design: a reply with text and no verdict line that ends or starts with `accept`, `approve` or `yes` is read as that verdict (G-0440, `umwayi/panel.py:402`). The real runner `judgelog` re-asks first (`deploy/judgelog.py:319`).

Tests: `tests/test_g0684b_budget_abstain.py`.

## Decisions log

- 2026-12-26: add `task_worst_case_uu` and `slice_worst_case_uu` and one fixed line, and leave the G-0676v line unchanged. Source of a proven system: Kubernetes ResourceQuota is checked when a request arrives and a limit is stated apart from a request, which is the split between the per-run cap and the budget: [Resource Quotas](https://kubernetes.io/docs/concepts/policy/resource-quotas/).
- 2026-12-26: the Bedrock stop is checked again under the ledger lock at reserve time, so a check and a reserve are one step. A stop checked before every start, with a state kept in the ledger, is the circuit breaker: [Circuit Breaker](https://martinfowler.com/bliki/CircuitBreaker.html).
- 2026-12-26 (coordinator): the G-0676v line prints the true figure (task budget included) and fix tries are in the table and the fixed line.
- 2026-12-26 (coordinator): a reply with text that starts or ends with accept, approve or yes counts as that verdict (G-0440). Accepted as by design.
- 2026-12-26: no change to the vote paths; a judge that gives no verdict counts for nothing, as a member that does not answer does not count toward quorum: [etcd FAQ](https://etcd.io/docs/v3.3/faq/).

## Open questions

- The fix try bound assumes a renewal gives the 3 tries again. If a renewal does not, the figure is high by that factor. Is the code (`umwayi/goalfix.py`) meant to reset them?
