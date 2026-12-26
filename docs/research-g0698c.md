# Research g0698c: what ends a stuck task in open budget mode

## Purpose

The guide's row G-0399 (asks 2, 3, 5, 6) asks what still ends work in open budget mode: the stops, the numbers, a stuck task chain, a parallel vote pass at a usage limit, and the size class cap in the docs. This note gives the numbers from the code and the live `units.yaml` (read only), and says plainly where the code does not match the guide's list of remaining stops.

## Current state

### The numbers (from the code and the live files)

- `limits.per_run` 600 UU, `limits.per_day` 24000 UU, `limits.mode: open` (`~/workspace/umwayi-self/units.yaml`, read only; `tests/test_g0698c_open_chain.py` `test_the_live_units_file_holds_the_same_limits`).
- Credits: `credits.yaml` bedrock `total_uu` 12000 (US$120). `bedrockgate.STOP_PERCENT` 5, so the stop is at 600 UU left, after 11400 UU spent (`umwayi/bedrockgate.py:111-120`). A chain of 600 UU Bedrock runs is refused at the 20th run: 19 runs, 11400 UU (test `test_the_bedrock_stop_ends_a_bedrock_chain_before_the_paper_bound_and_the_day_cap`).
- The paper bound for one 500 UU task: `budget.task_worst_case_uu(500, 600, needsyou.MAX_RECHECKS=5, True, None, goalfix.MAX_TRIES=3)` is 26376 UU (6594 x 4; `umwayi/budget.py:292`).

### What ends the chain (the answer to ask 3)

1. The Bedrock stop ends Bedrock runs only. It is `bedrockgate.check` at `umwayi/agents.py:3267`; it counts platforms `bedrock`, `bedrock-aider` and OpenCode on `amazon-bedrock` (`umwayi/bedrockgate.py:66-76`). A chain on any other helper is never ended by it (test `test_a_chain_of_other_helpers_is_never_ended_by_the_bedrock_stop`).
2. The day cap does NOT end a chain in open mode. `Driver.over_cap` returns False when the mode is open, whatever the spend (`deploy/driver.py:322-352`, the owner's G-0593). The guide's list of remaining stops names the day cap; the code lifts it. Test `test_the_day_cap_does_not_end_a_chain_in_open_mode_but_does_in_capped_mode`: spend 26376 closes nothing in open mode and closes with the named cause `spend over cap` in capped mode.
3. The per run cap holds each run (600 UU), so it bounds one run, not the chain.
4. A panel renewal does NOT give the three counted fix tries again in the code. The fix try events of the task stay in its log and `goalfix.failed_tries` counts them all (`umwayi/goalfix.py:321`). After a yes the task is queued and rebuilds from its packet; if that fails, `run_fix_try` is refused at the cap (`exit 3, fix_cap`, no helper starts) and the capped `failed` task is a gap row for goal creation (`umwayi/goalloop.py:1810-1821`). Test `test_a_panel_renewal_does_not_give_the_counted_fix_tries_again`. So the paper bound of 26376 UU (and the figure in `docs/research-g0690h.md` (c), which read a log line as a reset) is an over count for one task id. The e2e34 lines "Fix try 1 of 3" after a yes are not explained by this code path; they may belong to a new task id from a gap row. This is stated as not reproduced.
5. The real chain, driven in `test_the_full_chain_ends_by_a_named_cause_under_the_credit_stop_and_the_day_cap`: real supervisor, real git, fake clock, fake runs at 600 UU each: first build and failing tester (1200), three free no change tries and three counted tries (3600), `needs owner (fix_cap)`, one panel yes, a rebuild and a failing tester (1200), the next fix try refused with `fix_cap`. Booked 6000 UU. The end is named: `fix_cap`. No code change was needed for a named cause.
6. What ends a chain of non Bedrock helpers on a long slice is the slice end (`slice_end` in `deploy/driver.py:884`, line `Loop end asked (SIGUSR1): reason slice_end`). Nothing else counts UU for them in open mode.

### Parallel votes at a usage limit (ask 5)

`votepool.run` runs asks side by side; each ask has its own `JudgeLog`. A judge that ends with a limit class is marked out for the day (`JudgeLog._mark_limit`, `deploy/judgelog.py:379`, file `deploy/judgelimit.py`); the outcome of its run is read from the thread's own `shadow._PerThread` (`deploy/shadow.py:340-367`). Later asks read the mark first (`deploy/judgelog.py:275-282`) and start nothing: the line says the judge is out and the reserve sits in. `tests/test_g0698c_vote_limit.py`: four asks, two workers, one shared judge: one helper run ended at the limit, three asks started nothing, a healthy judge of another thread was not marked. Two asks that are already inside a run of the shared judge at the same moment each burn one run (the race cannot be closed without a lock over the whole run); neither asks again. No code change.

### Size class cap in the docs (ask 6)

`docs/budget-governor.md` (the paragraph of the `Budget mode:` lines, where the size class budgets are documented) now says in one sentence that a size class cap on a docs only task is kept in capped mode only. No docs only size class cap exists in `umwayi/` or `deploy/` today (grep for it found none), so the sentence states the rule for when it is built.

## Decisions log

- 2026-12-26: no change to `Driver.over_cap` or `units.yaml`. The owner's G-0593 lifts the day cap in open mode; the guide's row asks for it to remain. This is the owner's call (see Open questions). Proven system: a quota that is only advisory is not a quota, as a Kubernetes ResourceQuota rejects over quota requests at admission (https://kubernetes.io/docs/concepts/policy/resource-quotas/). Source named from memory, not fetched in this run.
- 2026-12-26: the chain test uses the real fix try runner and the real ledger, not a model of them, so a change of a counter fails it. Method: a build farm replays a failing job against the real scheduler with a fake clock (https://martinfowler.com/articles/nonDeterminism.html, on controlling time in tests). Source named from memory, not fetched in this run.
- 2026-12-26: ask 5 needed no code. The test is kept because the guide asked for proof and because a shared outcome dict (before G-0697b) would have made the healthy judge read the limit of the other thread. Method: one value per thread, Python `threading.local` (https://docs.python.org/3/library/threading.html#thread-local-data).
- 2026-12-26: the Bedrock stop is read, not copied: the test builds a fake ledger of the shape `bedrockgate.spent_uu_since` reads, so the number 19 runs follows the code.

## Open questions

- Owner: the day cap is lifted in open mode (`deploy/driver.py:322-352`, G-0593), so for a non Bedrock chain only the slice end stops spend. If the owner wants the day cap to stay in open mode (the guide's wording), the line to change is the `if mode: return False` branch of `Driver.over_cap` (`deploy/driver.py:341-342`), plus the same lift in `deploy/driver.py:1477` (`push_seeded_queue`). That is a code change and an owner stop. A softer option that needs no code: set `limits.per_day` as the owner wants and keep the mode open; it still stops nothing. Not done here.
- Owner: whether a panel renewal should give the fix tries again. The code says no and one yes leads to a gap row. The guide and `docs/research-g0690h.md` assumed yes. The paper figure of the `Budget mode: open` line (`deploy/driver.py:1551`, fix tries in each allowance) is therefore an upper bound that this code does not reach; the figure is left in place until the owner decides.
- No docs only size class cap exists in code. Should one be built for capped mode, or should the sentence in `docs/budget-governor.md` be removed until it is?
