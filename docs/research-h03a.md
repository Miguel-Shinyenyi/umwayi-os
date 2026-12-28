# Research h03a: a lane idle when it could work

## Purpose

An idle build lane starts its next task in the pass after its blocker ends, not up to a minute later. A failed plan start takes no second goal id. The end floor counts the runs of every lane. Linked from [panel.md](panel.md). Evidence: Modal run e2e49 (Q-1796, Q-1797, Q-1822, Q-1823, Q-1792).

## Current state

Fetched 2026-12-28.

1. Zuul gating, https://zuul-ci.org/docs/zuul/latest/gating.html (fetched). Quote: "Since C failed, Zuul will report its failure and drop C from the queue, keeping D and E." Emulated: the change behind a failed or merged one moves at the event, not at the next full cycle. Not emulated: speculative builds of the queue behind.
2. Kubernetes API watch, https://kubernetes.io/docs/reference/using-api/api-concepts/ (fetched). Quote: "watch is a verb that is used to track changes to an object in Kubernetes as a stream. It is used for the efficient detection of changes." Emulated: a waiting lane holds the mark it saw (as a client holds a resource version) and wakes when the mark changes. Not emulated: a push stream. The lanes are processes, so the mark is the modification time of the goal folders and queue.md.
3. cron and controller resync (unfetched, from memory): a fixed rate period counts from the start of a run. Used for the long pass rule.

Findings in the code (e2e49):
- Each build lane is its own process (`UMWAYI_LOOP`). The idle wait slept 60 s in slices of 1 s and looked only for a stop. A task that ended in another lane started the waiting lane's next pass up to 60 s later. Fixture: the blocker ends at second 9, the old wait starts the task at second 60, the new one at second 9.
- A pass that took 50 s (a plan, a fill) was followed by the whole 60 s wait.
- The readiness checks (`_guarded_pick`) already read the busy files again after a fix try or a publish in the same pass. No stale read was found there.
- `start` made a goal id before the planning run decided `main_behind_origin`. Eight ids went to four rows (G-M0177 to G-M0184). A refused plan is a real record and keeps its id. The plan_value row was refused three times with a real guide run each time (G-M0176, 186, 189): that is not an unstarted run, and is left (open question).
- `goalfix.write_measure` kept one file for all lanes, so the last lane to write hid the runs of the others and the driver's end floor stayed at the flat 420 s while one lane had 448 s runs.

## Decisions log

- `goalloop.wake_mark` and `_wait(..., mark)`: a change of the mark after `WAKE_FLOOR_S` (5 s) ends the wait. The 60 s stays the ceiling. A mark is taken after the pass's own writes. Appends to event files change no folder time, so a running task does not wake anyone.
- A pass that took long leaves `wait - pass seconds`, never below 5 s.
- `goal._unstarted_goal`: a retry with the same text, guide, budget, model and effort takes the goal that has only goal.json (no plan, refusal, stop or run file). The plan lock is held, so no run is in flight.
- `goalfix.write_measure(..., lane)` writes `.umwayi/loop-measure-NAME.json`; `read_measure` joins them; `clear_measure` (driver, one line) removes them all.
- Flow: the wake sits in goals from the core up, tasks in parallel: the lane that waits on a files overlap starts when the blocker's record changes. The id rule sits in the plan lane (main goal to goals). The floor sits in fix try and slice end.

## Open questions

- A merge on GitHub changes no local file until some lane observes it. Recommendation: leave it; the lane that observes writes the record and wakes the rest within 5 s. A fetch poll would cost API calls.
- The plan_value row was refused with a real run three times. Recommendation: the replan rule, not the id rule, owns it.
