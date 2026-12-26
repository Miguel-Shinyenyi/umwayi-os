# Research G-0686b: gap rows and waits that never clear in shadow mode

## Purpose

Run e2e34 (shadow mode, no person) held five gap rows in all five slots for 19 passes. Thirteen tasks waited for a row. No held row used its rounds, because goal creation never ran. This file records what each fix does, the proven system it copies, and what is left open. Ids R1-15 to R3-14 are those of the reader reports of e2e34.

## Current state

- Parking by clock only. `gapfeed.stale_rounds` counted a round per `ROUND_S` (600 s) and a lease of `LEASE_S` 3600 s (umwayi/gapfeed.py, `LEASE_S`). A slice is about 2500 s, so neither ended inside one slice. A plan made for any other row changed the state text (`planned N`, umwayi/goal.py `_stale_state`) and reset the rounds.
- The line said `no change for 3 rounds` when the lease had ended on a row born in an earlier slice (R1-17).
- `Blocked, the panel cannot free it` (deploy/panelstep.py `_settle_gap`) and `Gap not queued` (`gapfeed._say_full_once`, a set in memory of one process) were said again every pass.
- A slot freed by a park was kept for the oldest waiter (`gapfeed.older_waiter`), but the oldest waiter was served only in its own call, so the younger goals said `4 of 5 open ... when a slot frees`.
- `gapfeed.feed` made a row for `leftover` that the loop's sweep (`goalloop._clear_leftover_task`) cleared 40 s later (R1-16).
- `fix_cap` was answered yes up to `MAX_RECHECKS` (5) times; each yes starts 3 fix tries (R1-25, R2-03). The cap line said `the task needs you` (umwayi/goal.py fix run).
- The ask grace was 24 h more (`goalstate.PANEL_GRACE_S`) (R2-06).
- `deploy/notify.py` `SHADOW_ROUTED` lacked `stale`; the handled block printed `(config)` with no words and cut the list at 12 (R1-26, R2-33, R3-13).

## Decisions log

1. Park by passes (R1-15, R1-17, R3-03). `gapfeed.stale_rounds` takes `psig`, the row's own state without `planned N`. One pass is at least `PASS_S` (60 s) of the same `psig`; `PASSES_BEFORE_PARK` (8) passes count as the 3 rounds. The old round and lease paths stay. The park line now says minutes and passes (`LINE_PARKED`, `stale_age`). Source: SQS counts deliveries, not clock time, to move a message to the dead-letter queue: https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html
2. Serve the freed slot at once (R3-03). `panelstep.serve_waiters` hands freed slots to waiting tasks, oldest first, right after the sweep in the same pass. Source: a controller work queue requeues a key itself when its state allows: https://pkg.go.dev/github.com/openmcp-project/controller-utils@v0.23.2/pkg/controller/smartrequeue
3. No row for a cause the sweep clears (R1-16). `gapfeed.sweep_clears` runs the read-only half of `_clear_leftover_task`; `feed` makes no row for `leftover` when it is true. Same source as 2.
4. One line per state change (R2-04, R3-14). `gapfeed.said_change` keeps `.umwayi/gap-said.json` (400 keys, oldest dropped). `Blocked` is said again only when the holders change; `Gap not queued` likewise. Source: controllers act on a state change, not on each reconcile: https://www.golinuxcloud.com/requeue-requeueafter-error-handling-controller-runtime/
5. Fix cap in shadow (R1-25, R2-03, R2-05). `needsyou.recheck_limit` gives `fix_cap` 2 answers in shadow mode (it was 5). The task is a gap row first; the retry runs only when its row is closed. The cap line in shadow mode (`goal.LINE_CAP_SHADOW`) asks no person, which also ends the clash of `needs you` with `Handled by the panel` (R2-05). Source: a max receive count bounds retries across passes (SQS page of decision 1).
6. Grace (R2-06). The 24 h wait for an answer stays: it is the deadline of an ask and many pins use it. The extra panel time after it is now 6 h (`PANEL_GRACE_S`), and the loop line says so. A wait the panel works on is still not denied (`gapfeed.panel_holds`). Pin changed: tests/test_g0644_unanswered_ask.py uses a time inside the grace. Owner decision left open below.
7. Words for the handled block (R1-26, R2-33). `goalloop._grouped_items` groups by cause with a plain sentence and lists every id (8 per group, then `and N more` for that group only). A `config` wait with no gap row is tagged `config_no_row`.
8. Stale (R3-13). `notify.SHADOW_ROUTED` has `stale` and `busy`. `panelstep.owner_why_of` names the retry in words. `umwayi/panel.py` is a guard file and is not edited.
9. R2-19 (`took 3 row(s), 15 waiting` never drops). The waiting count is rows that wait behind rows that hold slots; it falls when parks free slots. The pass line text is pinned and is unchanged. Test: the waiting count falls to 0 after the parks.

Tests: tests/test_g0686b_gap_waits.py.

## Open questions

- Owner decision (R2-06): in shadow mode remove the 24 h ask deadline itself, or count it in passes? Proposed rule text for rules.yaml or units.yaml (not edited by me): `shadow ask deadline: 2 h`. Today the deadline is 24 h from the `--wait-hours` default (umwayi/cli.py) and the extra panel time is 6 h.
- `worktree_cap` still files a gap row under `leftover` (`gapfeed.SHADOW_CAUSES`, pinned by G-0681b). A row does not free a worktree. Owner decision: drop `worktree_cap` from `SHADOW_CAUSES` and let the loop's reclaim retry it. Not done here.
- `goalci.py` lines 957 and 1038 and `goal.py` ~2900 still say `the task needs you (cause fix_cap)`. Not changed (other code paths, not seen in e2e34).
- `PASSES_BEFORE_PARK` 8 and `SHADOW_FIX_CAP_RETRIES` 2 are my choices.
- The `driver.py` line `Panel answers left to the owner, why:` still names the owner in shadow mode.
