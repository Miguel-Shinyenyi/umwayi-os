# Research G-0718c: the ask clock (E44-16)

## Purpose

In e2e44 the Modal app was stopped for hours. Asks aged by the wall clock, so 11 goals halted unanswered and one ask stopped at `deadline_passed` in the same pass that gave other asks a 6 h panel window. Where in the flow: the panel's gate (approve or deny a task that needs an answer), the step between goal tasks and the goal PR. The fix makes one thing automatic: the 2 h wait and the 6 h panel window are counted only over time when slices ran, so the panel always has its full windows. Owner order 2026-12-27 (chat); guide answer G-0412: yes, count over slices that ran. The owner has also agreed to the parser question: it was not needed (see Decisions).

## Current state

- Before: `goalstate.deny_expired`, `with_panel` and `answer_approval` compared the wall `now` with `deadline` and `deadline + PANEL_GRACE_S`. A stopped app made `now` jump.
- Now: `umwayi/askclock.py` keeps `.umwayi/goals/ask-clock.json`. The driver marks the clock at the start of a slice and at its end (`Driver.ask_clock_mark`). A stretch longer than 3600 s between two marks is a stop. `goalstate.ask_now` (shadow mode only) is `now` less the stops since the ask began (`deadline` less its wait). With no file it is the wall clock.
- The slice start line `Ask clock: no slice ran for H h M min (from to), so the waits of the asks are held for that time.` names each stop once.
- `umwayi/logbook.py` is NOT changed: the deadline stays in the existing `Approval requested` and `Approval renewed` entries, and the clock lives beside the goal state. The second renewal is still refused (`tests/test_g0703d_ask_renewal.py`).
- Plan asks (`plan_hours`, 168 h by default) use the same clock in shadow mode: `goalstate.plan_now` is `now` less the stops since the plan was asked. It is used at plan approval, `answer_approval`, `deny_expired` and the status lines in `goal.py`. Same file, no new write.

## Decisions log

Options:
1. Shift the deadline in the logbook at each restart (a new entry kind). Exact, but needs a logbook format change (a guard file, an owner stop) and one entry per ask per stop.
2. Count slice durations: store each slice's start and end and sum the slices inside the wait. Same result as 3, but needs more storage and a rule for a killed slice.
3. Store the stops (gaps between marks) and subtract them from the wall clock. Chosen: a few numbers, no logbook change, a killed slice only makes the stop a little longer (the ask waits longer, never shorter).
4. Count the wait in whole slices (a counter per ask). Needs per ask state and a write for every slice.

Why 3: it matches Kubernetes (a suspended Job stops its timer) and needs no change to the parser. A gap up to 3600 s (the longest `keep` pause) is not a stop, so a normal pause between rounds counts.

Research (fetched 2026-12-27):
- Kubernetes Jobs, https://kubernetes.io/docs/concepts/workloads/controllers/job/ : "When a Job is resumed from suspension, its `.status.startTime` field will be reset to the current time. This means that the `.spec.activeDeadlineSeconds` timer will be stopped and reset when a Job is suspended and resumed." Emulated: the timer stops while the worker does not run. Not emulated: the reset to zero (an ask keeps the time it already waited).
- Temporal activity timeouts, https://docs.temporal.io/encyclopedia/detecting-activity-failures : "A Schedule-To-Start Timeout is the maximum amount of time that is allowed from when an Activity Task is scheduled". The clock runs while no worker is available. Not emulated: that is the failure we remove, and Temporal recommends the metric `temporal_activity_schedule_to_start_latency` instead of relying on it.
- Airflow sensor timeouts: unfetched, named from memory; not used for the design.

Proof: `tests/test_g0718c_ask_clock.py` (10 tests). Fail first: a copy of `HEAD` with the new `askclock.py` and the new test fails 2 tests (`test_eight_hours_with_no_slice...`, `test_the_wait_and_the_window...`). Pins: the wall clock tests of shadow and non shadow mode did not need a new text; they pass as written.

Live line for the next Modal run: `Project <id>: Ask clock: no slice ran for H h M min (...), so the waits of the asks are held for that time.` at the first slice after a stop, and no `deadline_passed` for an ask whose waits had no slice.

Owner answers (2026-12-27, via the coordinator): plan asks pause over a stop too (done: `plan_now`); no heartbeat per tick; the 3600 s stop threshold stays. Condition: only while it keeps the process fast, so no second file, no new write per tick and no extra loop. The change reuses `askclock.py` and one small helper. Proof: `PlanAskTests` in `tests/test_g0718c_ask_clock.py` (a plan ask with an 8 hour stop is not expired; it still ends after its hours over slices that ran; outside shadow mode the wall clock stays). Fail first: against `HEAD` without the change, the 8 hour stop test fails.

## Open questions

- None open. A slice killed with no end mark counts its own time as a stop (its asks wait longer, never shorter); the owner chose no heartbeat.
