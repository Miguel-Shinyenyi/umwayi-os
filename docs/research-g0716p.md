# Research G-0716p: loop, goal and builder gaps of e2e42

## Purpose

Where in the flow: modules to goals to tasks built in parallel. These gaps sit at the task start (a build needs a time), the file line between goals (a task at its fix cap), the task end (a builder that exits 0 with changes) and the counters and lines that describe them. What becomes automatic: a queued task at its fix cap frees the goals behind it, a dead run's open reservations leave the day at boot, a build starts only with the time a long run of this slice took, an exit 0 with changes is committed and then checked.

## Current state

### Sources (fetched)

- Slurm backfill, https://slurm.schedmd.com/sched_config.html. Quote: "Backfill scheduling will start lower priority jobs if doing so does not delay the expected start time of" higher priority jobs. And: "reasonably accurate time limits are important for backfill scheduling to work well." Emulated: a build starts in the gap before the slice end only when the gap fits the time a build takes (`goalloop.build_start_floor`, the upper quartile of the runs of this slice, not the median). Not emulated: declared per job time limits (a task has only a size in minutes, which the panel draw already uses).
- Kubernetes Job, https://kubernetes.io/docs/concepts/workloads/controllers/job/. Quote: "Failed Pods associated with the Job are recreated by the Job controller with an exponential back-off delay (10s, 20s, 40s ...) capped at ten minutes." And for `Ignore`: "use to indicate that the counter towards the `.spec.backoffLimit` should not be incremented and a replacement Pod should be created." Emulated: an uncounted end (a record fault) is its own label and counter beside the free restarts (`goalloop._free_note`), as Ignore keeps a failure out of the back-off counter. The wait before a free restart already doubles (G-0702a). Not emulated: the ten minute cap.

### Built

| Item | Change |
| --- | --- |
| E42-17 | `goalfiles.lets_go`: a `queued` task whose fix tries are used holds no file line (`tries_used`). The skip line says it goes on from its kept work. Cause by reading: the halt reads only state `failed`, the task stays `queued`, `earlier_files` kept its line. |
| E42-18 | `goalfiles.failed_counts`; the release line says `N failed runs in a row, M of them counted fix tries`. The streak counts runs, the fix cap counts tries. |
| E42-19 | `budget.release_dead_reserves`, called at slice boot in `deploy/driver.py`: proof is the free exclusive run lock (`settle_lost`); each open reservation settles as unknown at the worst case. One line. |
| E42-20 | `judgelog.JudgeLog._not_started`: no `Session:` line for a refused run. |
| E42-33 | `bench_unmatched_builder`: the not votable counted line names who starts the task again. |
| E42-36 | the empty branch remake line is said once per task and says why. |
| E42-37 | `goalloop._free_note`: a restart with no new `free_restart` event is labelled apart with its own counter. |
| E42-38 | the loop line names a declared or unknown figure. `Spent 0` beside `declared 100` was the E42-05 window fault (fixed in G-0716o). |
| E42-14 | one `skip_lines` call for builder and tester names; the timeout line names the largest task behind the minutes (they differ by task size). |
| E42-15 | the redraw line is said once per pair in a process. |
| E42-16 | the re-draw line names the cause line of the refused run. |
| E42-35 | a `Session:` line is not a last line of the helper; the bench line names its cause. |
| E42-55 | `commit_exit0_work`: exit 0, changes, no commit: umwayi commits, then scope and checks judge it. |
| E42-58 | `_other_lane_running`: no `Slice end: no PR` while a lane builds. |
| E42-10 | `build_start_floor` with `upper_run_s`. |

## Decisions log

### Not done

- E42-15: writing the replacement builder into the task record needs a new record entry (logbook is a guard file). Only the line repeat is removed.
- E42-16: the report header still names the drawn builder, not the one that ran.
- E42-33: a counted plain run still ends as an ask; a free restart there is a flow change for a later task.
- E42-35: the 4 hour bench of an exit 0 run with no change stays (owner design R1-06).
- Not edited: `umwayi/logbook.py`, `umwayi/panel.py`, `umwayi/amend.py`.

## Open questions

- Should a plain run that meets a block no vote can resolve take a free restart at once (E42-33)? Recommendation: yes, in a later task, because the Kubernetes Ignore action keeps such a failure out of the retry counter.
- Should the 4 hour bench of an exit 0 run with no change be shorter for a run under 10 s (E42-35)? Recommendation: wait for one more live run to show the cause line first.
