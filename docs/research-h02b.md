# Research h02b: panel queue answers, Sources rule, ask clock

## Purpose
Close four e2e49 items in the panel: Q-1820 (queue decisions with accepts went to the owner), Q-1821 (accepts with no Sources line re-asked), Q-1825 (asks that wait on a clock), Q-1809 and Q-1812 (unclear seats of a queue vote).

## Current state
- `queuedecide.settle`: a failed write now names its cause. A row that is no longer open ends with no owner step. In shadow mode a failed write is a counted try; only the last try goes to the owner.
- The first judge prompt (`panelstep._sources_rule`) states the Sources rule with a real stored id.
- `panelstep._queue_unclear` asks a queue seat with no verdict line once more; a seat that stays unclear is no verdict, never a reject.
- Q-1825: the answer loop (`deploy/driver.py`, loop over `needs owner` tasks) takes every ask in the same pass; the 2 h and 6 h clock only decides when a task is stopped. The held asks in e2e49 were held by `gap_slots_full` (live line `Panel answers not taken: ... gap_slots_full`). No code change; a test pins that a fresh ask stays in the loop.
- Cause of the e2e49 write failure is not in the log: the rows were answered at 07:50, the container restored a snapshot at 08:11 (`snapshot restored 202`), and the same rows were open and failed at 08:18 with no message kept. The new line prints the message.

## Decisions log
- 2026-12-28: no weakening of `research.check_reply`; only the first prompt changed.
- 2026-12-28: a merge queue removes a failed entry and tells why on the entry itself. Emulated: the cause is on the log line. Not emulated: automatic requeue without a count (a count of 5 stays).
- Source (fetched) https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue : "the merge queue automatically removes pull request #1 from the merge queue."

## Open questions
- Why did the answer fail at 08:18? Recommendation: read the new `answer could not be written (...)` line in the next run; if it names the snapshot restore, make the restore also restore the logbook.
- Should the gap slot cap rise in shadow mode? Recommendation: no change until a run shows slots held by finished rows.
