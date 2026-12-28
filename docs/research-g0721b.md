# Research G-0721b: ready work is picked up once its blocker ends

## Purpose

Release the files of a merged pull request at once, count fix tries with the loop's own test, and let the end ask use the measured build time. Linked from [panel.md](panel.md). Evidence: Modal run e2e48 (G-M0166 T-01 waited on G-M0154 after pull request 590 merged; `slice end held: 10 fix try(s) ready` with none startable).

## Current state

Fetched 2026-12-28.

1. Slurm scheduling configuration, https://slurm.schedmd.com/sched_config.html (fetched). Quote: "Backfill scheduling is difficult without reasonable time limit estimates for jobs." The page also says a quick scheduling attempt runs when a job finishes. Emulated: a pass of the release when the blocker merges, and a floor taken from measured run times (upper quartile of this slice). Not emulated: reservations for the top priority job.
2. Kubernetes scheduling framework, https://kubernetes.io/docs/concepts/scheduling-eviction/scheduling-framework/ (fetched, first 100000 of 108060 characters read). Quote: "QueueingHint is a callback function for deciding whether a Pod can be requeued to the active queue or backoff queue." Emulated: the merge is the event that re-queues the tasks that waited on its files. Not emulated: per plugin hints.

Findings in the code: `goalfiles.busy_files` holds a task in review until its merge is recorded, and the record ran only at a slice start or in a loop pass. `fix_ready_count` counted stopped tasks and tasks the loop set aside. The end ask used the flat 420 s.

## Decisions log

- `Driver.release_after_merge` records the merged task right after a panel merge and says `Loop: pull request #N merged and recorded; files released from ...`.
- `goalfix.fix_try_ready` is the one test of the loop pick and the driver count.
- `goalfix.end_floor`, `.umwayi/loop-measure.json`: the loop writes its run seconds and the tasks it set aside; the driver reads them. The floor is capped at the slice length less 60 s. No new environment name.

## Open questions

A kept branch with no pull request is counted by the loop but not by the driver (the driver has no cheap read of branches).
