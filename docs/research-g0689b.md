# Research G-0689b: a builder with no research source fails the try, rule answers cite research, a yes with no room is refused, one first sign in report, a lane is not a foreign run

## Purpose

Owner order, 2026-12-26: finish the partial items of the e2e34 audit and build the ones not built. "May train on what is sent" is never a reason not to build (open source). Items: Q-1374 in full, R1-24, R2-10, R1-01, R1-21. Checks: `tests/test_g0689b_partials.py`. Owner stop: yes (code change to the build, answer and loop paths).

Risk first: Q-1374 makes a builder report fail a counted try. The bound is two refusals per task (`SOURCE_REFUSALS_MAX`), then the note of before, so a builder that never cites cannot stall a hands-off run.

## Current state

- Builder Q printed a flag only (`pinning.LINE_NO_SOURCE`, `goalrun._Run.check_builder_report`). The report check read `research.matching` with no date, so a 30 day old item counted as research of the prompt although `research.block` (the prompt) leaves it out.
- Rule answers print `Automatic answer counted: ... (a rule answer, not a panel vote)` (`deploy/autocount.py` `count_one`) and the `Answered by the panel` / `Panel answer: recheck` lines (`deploy/panelstep.py`). None cited research. `LINE_HANDED` said "it cites no research".
- `umwayi/goal.py` `_answer` calls `_free_for_yes` (R3-05) before any state change for a panel yes in shadow mode. R2-10 (builder S) only added `LINE_NO_ROOM` after the state was written.
- `deploy/container.py` `run_slice` prints the second sign in report minus the lines the first report said (builder P, by line identity). No `run_slice` test covered it.
- The task lock is an `flock` on `.umwayi/task-G-T.lock` that holds the holder's pid (`goalstate._task_lock_once`). With `lanes` the driver starts every build loop as its own process, so two lanes can pick the same failed task. `_retry_failed` (`goalloop.py`) announced "starts by itself" and then said "another umwayi goal run (process 1333)" for the loop's own other lane.

## Decisions log

- Q-1374 full. After the builder, `check_builder_report` reads stored research of the goal's topic with the date (items older than 30 days do not match, as in the prompt). With research stored and no `R-nnnn` in the report, it prints `LINE_SOURCE_TRY`, writes one `source_refused` event and ends the try with the new cause `no_research_source` (`failed`, `outcome`, counted, bounded by the fix cap; a fresh builder runs). After two refusals of a task it prints the old note line. With no stored research it prints the fixed line and fails nothing. Source: a Job with a backoff limit marks the pod failed and starts a new one, then stops at the limit: https://kubernetes.io/docs/concepts/workloads/controllers/job/#pod-backoff-failure-policy
- Tester check. `check_builder_report` keeps the ids the builder cited. In `tester_run`, `check_cited` fails the check (`check_failed`, fail note names the ids) when a cited id is not in the research store (`research.missing_ids`). Source: a commit hook that checks a reference exists before the commit counts: https://git-scm.com/docs/githooks
- R1-24. `autocount.cite` adds ` Research: R-0001, R-0002.` (best three matching items of the goal's topic, fresh only) or ` Rule: no research needed (rule panel_answer).` to the counted line, and `panelstep._cited` does the same on the answered, handed, retry, no and recheck lines. Rule ids are the action words of the kinds (`panel_answer`, `panel_recheck`, `panel_replan`, `panel_queue`). Source: an audit log entry names the policy that allowed the action (Kubernetes audit `annotations` with the authorization reason): https://kubernetes.io/docs/tasks/debug/debug-cluster/audit/
- R2-10. `goal._room_for_yes` runs first in `_free_for_yes`: in open mode, with the task budget spent and no allowance possible (the task waited as `pr_closed`, or the owner stopped the goal) and no start pending, the panel's yes is refused with `LINE_NO_ROOM_REFUSED` and nothing changes. `_grant_allowance` is read in the same order. The post-state `LINE_NO_ROOM` stays as a guard. Source: admission control rejects a request before it is persisted: https://kubernetes.io/docs/reference/access-authn-authz/admission-controllers/
- R1-01. The existing line identity filter stays. The test drives `container.run_slice` with fakes and fails with the filter removed (checked by hand).
- R1-21. Proven: a lane is its own process and `flock` is per open file, so a sibling lane meets the lock (https://man7.org/linux/man-pages/man2/flock.2.html). Not proven from the log: the pid 1333 belongs to a lane (the log names no lane). `goalstate.holder_is_own_lane` treats the holder as ours when its pid is this process or its parent pid (read from `/proc`) is our parent. The loop then says `LINE_OWN_LANE` once instead of "another umwayi goal run (process N)", and does not read it as a foreign run. A lease held by the same identity is the holder's own: https://kubernetes.io/docs/concepts/architecture/leases/
- The reader's "claim held since 2026-12-24" lead is a goal claim (`goalclaim`, side M), a different thing from the task lock; G-0686c already releases a stale task lock.

## Open questions

- A refused panel yes for a `pr_closed` task is asked again each pass, with one line each time. Say if it should go to a gap row after N passes.
- `/proc` exists on Linux and Modal only. On a Mac the holder is judged ours only by the same pid.
- The tester check is deterministic code, not a tester model question. Say if the tester prompt should also list the cited ids.
- `tests/goal/test_g0514_no_fix_start.py` `test_a_fix_try_does_not_start_with_500_s_left_and_the_line_is_said_once` fails on this base before my change (it expects no "starts by itself" in a halted goal line). Not touched.
