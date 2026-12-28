# Research G-0721c: plan lane count, back-off, queue skip words

## Purpose
Lane C of the 2026-12-28 owner order: ready work is picked up once its blocker ends. Issue 4: the plan lane held while slots were free (e2e48 `3 of at most 3 ready ... held by queued tasks`). Issue 5: queue rows skipped as `vote_time` when a pull request interrupted.

## Current state
- `_queued_count` now skips goals in `_file_stuck`, the predicate `_runnable_goal_count` already used. The two counts agree.
- `_keep_ready` remembers `_ready_total` at each attempt (`st.ready_at_plan`). A lower count later ends the wait at once (`_backoff_over`). The cap of 3 stays.
- The queue step skip word is `pull_first` when `pull_waits_in_lane` stopped it, `vote_time` for the time share (`Driver.queue_time_gate`). In shadow mode a row skipped for `pull_first` is written to the deferred file and asked first in the next round (cause `pull_first`). Outside shadow mode rows keep queue order. There is no age field on queue rows, so no aging was added.
- `_fill_hold` holds extra plans while a pull request is open. Not changed: owner-rule question, see Open questions.

## Decisions log
- Emulated: Kubernetes PreEnqueue keeps gated pods out of the active queue, and queueing hints requeue on events (fetched, kubernetes.io scheduling framework: "When the QueueingHint finds that the event might make the Pod schedulable, the Pod is put into the active queue or the backoff queue"). Here a drop of the ready count is the event that ends the back-off.
- Emulated: Buildkite concurrency counts only active jobs (fetched, buildkite.com controlling concurrency: jobs in active states count against the limit). A file-stuck goal is not active, so it counts no queued task.
- Not emulated: Kueue BestEffortFIFO (fetched, kueue.sigs.k8s.io: "older Workloads that can't be admitted will not block newer Workloads that fit"). Already the rule for file-stuck goals; no new code.
- Kept: Temporal caps the backoff with a maximum interval (fetched, docs.temporal.io retry policies: "Use the Maximum Interval attribute to prevent the coefficient from increasing the retry interval too much"). `PLAN_AGAIN_MAX` stays.

## Open questions
- `_fill_hold` holds extra plans while any pull request is open (rule of step 3, Q-0554: keep one plan while a pull request is open, so no plan is made against a main that is about to move). The owner order of 2026-12-14 (one open pull request) governs publishing, not planning. Whether creation may go on while a pull request is open is the owner's call.
