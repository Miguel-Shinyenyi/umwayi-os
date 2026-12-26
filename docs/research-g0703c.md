# Research g0703c: refine stopped goals, cap ends, plan caps, fix try floor

## Purpose

Four faults of lane C of round g0703. Flow place: modules to goals (the grow pass is the goal creation loop), then tasks. A stopped goal must come back as a better goal when the judges agree. The panel, not a person, ends a cap wait in shadow mode.

## Current state

- Owner decision 2026-12-26: a stopped goal can be refined into something acceptable in the project through the goal creation loop as long as the judges agree. Before, `umwayi/treesync.py` sent the leaf back and the grow pass vetted the same text again. The stop reason was never used.
- Q-1435: `goalloop._requeue_capped` retried a worktree cap task up to `needsyou.recheck_limit` times, then left it `needs owner` for ever.
- Q-1438: the owner plan cap (5) and ready plan cap (3) were not confirmed by a fixture for shadow mode.
- Q-1442: the driver holds the slice end while a fix try is ready (`hold_drain`), but the loop used the measured build floor for the fix try, which can be above the driver's number.

## Decisions log

1. New `umwayi/goalrefine.py` and a refine step in `goalgrow` before split, vet and vote. Each `back` leaf whose reason is not `conflict` gets one guide ask with the stop reason. The refined title and aim replace the leaf text. The same vet and the same two judge vote then decide. Two accepts keep it (vetted, drawn as a new queue row, so a new goal). Anything else drops it, and `maingoal._back_gate` closes the leaf stuck with a queue row after `BACK_REVETS` (3). The stopped goal is never changed: test `test_the_owners_stop_is_never_undone...`. Emulated: a merge queue that re-tests a changed proposal, and a Kubernetes Job that makes a new Pod and leaves the failed one as it is (unfetched, named from memory). No source was fetched in this lane.
2. Q-1435: after the retries the panel answers no through the same state move `answer_approval` makes (`Approval answered` entry, stopped, reason owner), says one line `Panel answer: ... answered no (shadow mode, not the owner)`, and adds a queue row that plans the work again. The stopped task sends its leaf back, so decision 1 refines it. The old test `test_the_retries_are_bounded` changed on purpose.
3. Q-1438: fixtures confirm that seven plans for the owner hold no plan in shadow mode (`_owner_cap_count` is 0), that `_keep_ready` says `capped` only outside shadow mode, and that the ready cap hold text names builds and the panel, not a person. No code fault was found, so no code changed for this item.
4. Q-1442: `goalloop.fix_floor()` is `min(start_floor(), MIN_BUILD_START_S)` and `_retry_failed` uses it. `driver.BUILD_MIN_S` equals `MIN_BUILD_START_S` (pinned by a test). The panel already runs beside the loops in lane mode (`review_beside`): while the drain is held the elif chain falls through to it. Without lanes the driver still ends the loop for panel work.
5. From builder BB (G-0703b): the cause `worktree_cap_wait` parks a task queued. `goalloop.IDLE_WORDS` now holds it, so the loop waits and does not pick the parked task again at once.

## Open questions

- The refine ask counts as a grow ask (`max_asks`, day caps). A pass with many back leaves may stop with `bound`.
- A leaf refined twice in one pass after a resume asks again (no marker on the node).
- Live lines for the next Modal run: `refined N leaf(s) of stopped goals (...)` in the grow summary, `Panel answer: goal G task T waited for a free worktree (worktree_cap) and all 5 retries were used`, no `no fix try starts ... a build needs at least` line while `Loop: slice end held` is said.
