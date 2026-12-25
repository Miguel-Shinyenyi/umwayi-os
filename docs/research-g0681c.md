# Research G-0681c: gap rows, goal creation pass, lease

## Purpose

Why five gap rows sat at `round 1 of 6` for a whole slice in e2e 33, why the cap read `7 of 5`, and why no `Goal creation pass` line was said. Which proven systems solve each part.

## Current state

| Problem | Proven system | Source | What was copied |
| --- | --- | --- | --- |
| A planning start that never ran (`worktree_cap`) used up a round and reset the rounds of the row | Kubernetes workqueue: a failed item is requeued with rate limiting, and `Forget` clears the failure count when it works | https://dev.to/jamesli/client-go-deep-dive-workqueue-the-reliable-task-queue-for-kubernetes-controllers-3pjc | A start that made no plan (a ghost goal, `goal.is_ghost`) is no round and no progress; it is bounded (at most 6 per row) |
| Five rows at round 1 for ever | Kubernetes Lease: a holder must renew; after `renewTime + leaseDurationSeconds` the lease is free | https://kubernetes.io/docs/concepts/architecture/leases/ | `gapfeed.LEASE_S` (6 rounds): a stalled row is parked whatever else changed; a row that works clears its record (`stale_clear`) |
| `7 of 5 gap rows are open` | Work queue with bounded concurrency and a pending list | https://alivedise.github.io/backend-engineering-essentials/concurrency/producer-consumer-and-worker-pool-patterns | The oldest MAX_OPEN rows hold the slots, the others wait in line, so count, holders and cap agree |
| Four rows queued for four tasks of one jam | Kubernetes workqueue: one key is never queued twice | https://dev.to/jamesli/client-go-deep-dive-workqueue-the-reliable-task-queue-for-kubernetes-controllers-3pjc | One open `gap_rows_blocked` row per jam |
| No pass line when no plan was made | Controller loop that reports every reconcile pass | https://kubernetes.io/docs/concepts/architecture/leases/ | `goalloop._fill_ready` runs the row batch first, whatever `_keep_ready` returned |

## Decisions log

- 2026-12-25: a ghost goal is a goal with no plan, no refusal, no approval, no stop and an age of at least 300 s. Younger ones are runs in work.
- 2026-12-25: the lease is 3600 s (2 times 3 rounds of 600 s). A row that works clears its record.
- 2026-12-25: B9 (`Refill: ... would pass its task budget` in open mode) is by design (G-0666a, `goalrun.task_budget_spent`): a task whose budget is spent ends at once in open mode (`task_cap_crossed`). Not changed.

- 2026-12-26 RB-26: `take` stamps `since`; `gapfeed.older_waiter` keeps a freed slot for the oldest waiting task (a ticket queue serves its oldest ticket; a work queue ages items so none starves). A waiting task whose task no longer needs the owner or failed is ignored.
- 2026-12-26 RB-06: the 24 h wait then denial in shadow mode ended tasks that only waited for a gap slot (`goalstate.deny_expired`, `answer_approval`). `gapfeed.panel_holds` (open row, or a recorded wait of at most MAX_FULL_PASSES passes) now stops the denial. Bounded, so it is never held for ever.
- 2026-12-26 RC-15: `gapfeed.cannot_move` is read before the vote in `deploy/driver.py`; one line `Vote skipped: ...` per task, no judge run.
- 2026-12-26 RB-09 (`Waiting for a merge` with no PR open): left to builder A.

## Open questions

- The hold line for a spent task says `would pass its task budget`; a clearer line would help (`goal.py`, other builder).
- Parallel build in e2e 33: see the report of the builder.
