# Research behind G-0687h (Q-1378: a standing auditor of the open work)

## Purpose

The supervisor catches a single failure. Nothing checked that a whole list of open work is finished, finished in line with the rules, and that a free lane has work. `umwayi/auditor.py` reads the board once per loop run, grades each open item, and queues one gap row per partial or idle item so that goal creation plans it. Rule: a gap goes through the flow from goal creation, never around it.

## Current state

| Part | Proven idea copied | Source |
| --- | --- | --- |
| One read of the whole board per run, by a standing role, not by the job that failed | The Chromium sheriff has one overall role: make sure the build infrastructure helps developers deliver, in a fixed priority order. | https://chromium.googlesource.com/chromium/src/+/refs/tags/112.0.5598.1/docs/sheriff.md |
| The auditor files a gap and never fixes it itself; the fix is a goal | The sheriff files and reverts through the normal tracker. Zuul files a red main as a gate fault and lets the pipeline handle the fix (see `docs/research-g0682d.md`). | https://zuul-ci.org/docs/zuul/latest/gating.html |
| IDLE: a runnable goal waits while a build lane is free, seen at 3 reads in a row | A queue monitor pairs queue latency (age of the oldest job) with worker utilisation; the Sidekiq tooling reports a stuck job only after a delay, not at the first sight. | https://runbooks.gitlab.com/sidekiq/sidekiq-queue-not-being-processed/ and https://github.com/ydah/sidekiq-vigil/wiki |
| PARTIAL needs 2 reads; a finding is queued once and never twice | `umwayi/mainwatch.py` queues a red head only at the second read, and one row per culprit. | `umwayi/mainwatch.py:6-20` |
| The cap of gap rows holds | The existing gap feed bounds open rows (`gapfeed.MAX_OPEN`, `gapfeed.is_full`). | `umwayi/gapfeed.py:434` |

## Decisions log

- 2026-12-26: the module reads only. It starts no helper, no process, no network call, and imports no `deploy`. It never merges, pushes, edits an owner file or answers an ask (`umwayi/auditor.py` module docstring).
- 2026-12-26: grades. DONE: every task of an approved goal is merged. PARTIAL: a task in review whose state reason is not `checked` (no check recorded), a merged task whose reason is not `observed` or `declared`, or a goal whose tasks are all settled (merged, failed, stopped) and not all merged. IDLE: `goalloop._runnable_goal_count` above zero while running tasks are below the sum of the goal windows (`goalwindow.limit`, one build lane each), or an open queue row that no goal was planned from while the plan lane has room. BLOCKED: a task in `needs owner` or `failed` with a recorded cause; the gap feed already carries it, so the auditor counts it and queues nothing.
- 2026-12-26: the sheriff question "what is the threshold" is answered with reads, not time: PARTIAL needs 2 reads, IDLE needs 3 (`PARTIAL_READS`, `IDLE_READS`). A read is one loop run, so a record about to change, or a lane about to fill, is not a gap. The count lives in `.umwayi/auditor.json`.
- 2026-12-26: one gap row per finding key, remembered in the same file (20 keys of 200) and checked against closed rows (`gapfeed.closed_gap`), so a closed row is not queued again. Titles start `Shadow: audit:` (the form of `scan_dead.PREFIX`), have no `MARK`, and name no person. At most 3 new rows per read; at most `gapfeed.MAX_OPEN` open audit rows; none when `gapfeed.is_full` is true. The held count is in the line.
- 2026-12-26: one fixed line per run, with counts and names, never more than 8 names (`auditor.LINE`, `MAX_NAMES`).
- 2026-12-26: wiring is `goalloop._audit`, called once per loop run after `_slice_summary` in `_pass_steps`. `mainwatch` is wired in the driver (`deploy/driver.py` `watch_main`) because it needs the gh path. The auditor needs the loop's lane count, so it sits in the loop; `umwayi/` may not import `deploy`.
- 2026-12-26: `docs/panel.md` gets one dated line in its research list. `docs/goals.md` is untouched. No new `UMWAYI_*` name.

## Open questions

- The "feed path" for queue rows: `gapfeed.feed` is keyed to a task that parks (goal, task, reason word), and `feed_blocked` to a goal and a task. An audit finding has neither, so the auditor uses `taskqueue.add_row` with the same recommendation text and the same cap checks, as `scan_dead` does. Should a later change give `gapfeed` a generic `feed_text` so all three share one function? Recommendation: yes, when a fourth caller appears.
- IDLE for a queue row uses the plan lane count (`runnable < _max_ready_plans`). Goal creation also stops on other holds (module order, the 12 automatic starts a day). A row that waits for such a hold is reported after 3 reads and may be a false alarm. The row is then planned as a normal gap and closed.
- The auditor does not read the checks of a task in the event log, only the reason of its last state move (`checked_all` gives `checked`). A deeper check of each test name is not built.
