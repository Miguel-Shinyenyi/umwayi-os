# Research G-0711b (builder T2): gap rows fix the stuck task, and wait a bounded time

## Purpose

Run e2e38 showed that gap rows were fed too early (E38-19), planned as rewording of the row text instead of a fix for the stuck task (E38-30), named the wrong row (E38-31), planned in overlap with open goals (E38-32), held the cap of 5 for 30 minutes and more (E38-53), counted an own logbook fault as a failed try (E38-20) and hid free restarts (E38-40).

Place in the flow: goal creation (queue row to plan) and the fix try loop (tasks built and retried). The fix makes three steps automatic: a row appears only after the three fix tries, the row body tells the planner what to fix, and a stale row leaves the cap by itself.

## Current state

Research (fetched 2026-12-26): Kubernetes Jobs, https://kubernetes.io/docs/concepts/workloads/controllers/job/ says "The `activeDeadlineSeconds` applies to the duration of the job, no matter how many Pods are created." It also says the deadline takes precedence over `backoffLimit`. Emulated: a gap row has a deadline of its whole life (2 slices) and a retry bound (the three fix tries, `backoffLimit`), and the deadline wins. Not emulated: the Job controller's exponential back off between pods (umwayi already doubles the free restart wait, G-0702a).

## Decisions log

- E38-30: row body from `gapfeed.stuck_detail` (task, branch, last 3 causes, last report line, the ask). `already_done` is in `FIX`. The guide gets `goal.GAP_RULE`. A plan from a row with `Cause already_done.` that lists only gapfeed or goalloop files is sent back once, then refused as `unclear` (`goalrun.plan_only_gap_text`).
- E38-19: `goalloop._feed_stuck` returns for a task with a fix try left, unless a rule refuses the builder a file or the check names a missing module.
- E38-31: the "planned from queue row" line reads the row from the plan call's own `Planning from queue row` line.
- E38-32: the overlap line names the goal and files. After an unusable second answer the guide is asked a third time to plan the change as one more task of the open goal. Holding the row was not built: the third ask is the first remedy, and the first valid plan still stands when it fails.
- E38-53: `goal.park_aged_rows` closes a gap row after 2 slices (`UMWAYI_SLICE_SECONDS`, set by the driver) or at once when its task is merged. A row whose goal has a running or in review task is kept.
- E38-20: exit 2 with the exit word `log_fault` is the cause `log_fault`. It is not counted, and restarts free (FREE_RESTARTS).
- E38-40: the start line of a fix try adds `(free restart N of 3, not counted)`.

## Open questions

- The slice length defaults to 2600 s when the driver does not set it. Is a row that waits for an approval the owner gave late still to be kept? Proposed: yes when its goal runs.
- Row id of the stuck task is read from the title only. A row of another title shape is never merged-checked.
