# Research g0707a: one bench decider, route pause is no usage limit

## Purpose

Close E37-13 (a platform at its usage limit was still drawn by `pool()` and the first judge seating), E37 queue rows that went to the owner in shadow mode when the logbook write failed, and L1 (a Bedrock route pause read as a usage limit). Flow: draw step, between the seat tables and the vote. The fix makes the bench automatic in every draw.

## Current state

- `roleseats.draw_gone(root, kind, now)` is the one decider: usage limits, platform limits, cooling, unproven guides (guide only), route pause.
- `eligible`, `pool`, `pool_counts`, the first judge seating (`shadow.judges_for`), `_limit_names` (reseat), `judges_fallback`, the swap draw (`goalrun.redraw_benched`, `_pick_rotated_builder`) and `needsyou` read it.
- `roleseats.out_today` is a usage limit only. `judgelimit.out_today` and `panelstep._defer_cause` therefore never see a route pause.
- A queue vote whose logbook write fails is deferred in shadow mode with the cause `logbook_failed` and asked first in the next slice. Outside shadow mode the old owner line stays.
- Tests: `tests/test_g0707a_one_bench.py` (8 tests; 7 fail on the old code, the 8th pins that the bench ends with the limit).
- Live line for the next Modal run: `Queue decision Q-xxxx: no seat is free to finish the vote (the vote could not be written to the logbook)` only on a logbook fault, never `Queue decision ... owner`; no `Panel seat` line seats a judge of a platform at its limit; no `judge_at_limit` deferral while only the Bedrock route is paused.

## Decisions log

- One function, many readers: fetched https://kubernetes.io/docs/concepts/scheduling-eviction/kube-scheduler/ : "The filtering step finds the set of Nodes where it's feasible to schedule the Pod." One filter step gives one feasible set, so every placement sees the same bench. Emulated: `draw_gone`.
- A route pause leaves agents out of placement only and is never reported as exhaustion. This taint comparison is unfetched (the page fetched had no taint sentence); it is an analogy, not a source.
- No new cap or limit. The deferral reuses `shadow.defer_vote`.

## Open questions

- The taint analogy is unfetched.
- `pool_counts` still counts a paused Bedrock agent under the word `out_today`. A separate word (`route_paused`) would read better; it is left to avoid changing the fixed line format.
