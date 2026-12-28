# research-g0723a: finish mode (FINISH flag)

## Purpose

Owner order 2026-12-28: "update the stop the run code where, no new work is taken in but everything already in the pipeline is done to completion and merged." The flow place: the owner's run control sits under the whole flow (panel chat, main goal, modules, goals, tasks, goal PRs). STOP ends it at once after the task in hand. FINISH stops the intake at the top of the flow (plans, goal creation, queue rows, first tasks) and lets the rest run to the merge. The step made automatic: the owner no longer waits for a slice end and a next slice to see a PR merged and recorded.

## Current state

- STOP: a file `STOP` in the project home (`deploy/driver.py` `STOP_FLAG`; copied from the Volume by `deploy/container.py` `mirror_flag`, `deploy/snapshot.py` `STOP`). `Driver.once` reads it every second and sends SIGUSR1; the loop sets `goalloop._DRAIN` and `goalrun.END_ASK` (`_drain_signal`), the task in hand ends and nothing more starts (`NO_NEW_LINE`, `DRAIN_LINE`).
- Slice end: at `drain_at` (a quarter of the slice, at most 30 minutes before the loop deadline) `once` asks the same drain unless `hold_drain` (G-0702f) holds it for a ready fix try. At the deadline: SIGTERM, then SIGKILL (`cut`).
- Not carried to completion today: a PR waiting in CI at slice end, tasks in review not yet published, and a merge not yet recorded (e2e49: merged at 09:03, the task was not recorded) wait for the next slice.

## Decisions log

1. A separate file `FINISH`, same place and copy mechanics as STOP (`snapshot.FINISH`, `finish_asked`, `mirror_flag`; the copy keeps the Volume file time, so the cap counts from the time the owner set it in every container). STOP wins: `finish_mode()` is `FINISH exists and not stop_asked()`. Commands `deploy.driver finish|unfinish PROJECT`.
2. Pure core in `umwayi/finish.py`: `pipeline(tasks, fix_ready, open_prs, owner_waited)` returns active, left over and not taken ids. A task is in the pipeline when its goal has an approved plan (tasks exist only then) and a task of the goal started (any state but queued). running and in review: active. queued: active only for a started goal. failed or stopped: active only while a fix try is ready (`goalfix.fix_try_ready`, counted rules unchanged), else finished. merged, dropped: finished. needs owner: waiting for `OWNER_GRACE_S` (1800 s), then left over and named in the end. A closed PR is not an open goal PR, so it is finished.
3. Reuse, not a parallel mechanism. Extended: `Driver.hold_drain` (finish mode holds the drain while the pipeline is not empty; only the hard deadline `cut` ends the loop), `Driver.once` (one new end word, `finish_empty` or `finish_cap`, sent as the same SIGUSR1 with the same `Loop end asked` line), `Driver.stop_asked` (the cap becomes STOP for every gate that already reads it), `Driver.run` (start and end checks), `Driver.vote_waiting` (`do_rest` is off: no plan vote, no queue decision; answers of started tasks go on), `maybe_scan`, `maybe_scan_dead`. Loop side (`umwayi/goalloop.py`): `_keep_ready`, `_fill_ready`, `_plan_pass` (no planning from queue rows), `_guarded_pick` (a goal that started nothing is passed over, `_finish_unstarted`). The loop learns the flag from `UMWAYI_FINISH_FILE` (the path, set by the driver for every loop; the loop tests the file in each pass, so a flag set during a slice reaches a loop already running).
4. Cap. `UMWAYI_FINISH_MAX_HOURS` (default 6). At the cap with items left: the cap line, `_finish_capped` (kept in `finish-state.json` of the home, so later slices also see STOP), and every gate that reads `stop_asked()` stops. The state file is cleared when the flag is gone.
5. Empty pipeline: at slice start (after `record_merged`, so a merge made last slice is recorded first) and after the panel steps. `Result(0, "finish_empty")` is in `GIVES_UP`, so `keep` ends; later slices find the empty pipeline at once and print the same line (the flag persists, the project is treated as stopped until the flag is removed).
6. Visibility: `Finish: new work is not taken in; N item(s) in the pipeline: ids.` once per slice; `Finish: <id> is finished (<state>).` when an item leaves the pipeline (read at slice start, every 15 s in the loop, at slice end).
7. Nothing in finish mode loosens a rule: the panel judges and merges as before, with the veto window and never list.

### Sources

- Slurm `scontrol` (fetched, https://slurm.schedmd.com/scontrol.html): DRAIN "Indicates that no new jobs may be started on this node." and "Existing jobs are allowed to run to completion, leaving the node in a DRAINED state once all the jobs have completed." Copied: the pipeline stays; the end state is reached by itself when the last item ends. Not copied: a per node state; the flag is per project.
- Nomad `node drain` (cited in docs/research-g0715l.md, URL https://developer.hashicorp.com/nomad/docs/commands/node/drain, not fetched again): drain "prevents any new tasks from being allocated to the node". Copied: refuse placement, keep running. Not copied: the node deadline that force stops (here the cap, which falls back to STOP).
- Kubernetes (fetched, https://kubernetes.io/docs/tasks/administer-cluster/safely-drain-node/): "When `kubectl drain` returns successfully, that indicates that all of the pods (except the ones excluded) have been safely evicted (respecting the desired graceful termination period)". Copied: the drain ends when the node is empty. Not copied: eviction (FINISH evicts nothing).
- Zuul gate pipeline (fetched, https://zuul-ci.org/docs/zuul/latest/gating.html): "Zuul will merge change A followed by change B, leaving this queue:" Copied: changes already in the queue are merged in order; the merge happens after the tests. Not copied: speculative testing.
- GitHub merge queue: unfetched; not relied on.

## Open questions

1. The loop's own deadline floor. A build or fix try still needs `BUILD_MIN_S` of loop time (`build_may_start`); a task that cannot fit waits for the next slice (the flag persists, so it starts there). Recommendation: leave, because the hard deadline is the slice's real end (Slurm drain also lets jobs hit their own time limits).
2. Outside pull requests (`judge_outside`, `merge_outside`) are other people's PRs, not umwayi-os work. Recommendation: leave them running; they take in no work of the loop. Ask the owner if finish mode should pause them.
3. Task rows opened by failures (gap rows) are filed by the existing pipeline's fix path, but goal creation from them is off in finish mode, so they wait for `unfinish`. Recommendation: accept; they are new work by the owner's wording.
4. A goal PR with no task row (combined goal) counts as active through `loop_pulls` only. A PR of a failed task with no fix try left counts as finished even when open. Recommendation: accept; the cap bounds any other case.
5. The container does not run the driver per project forever: it runs one slice per call. The owner sets the flag with `deploy.driver finish` on a host, or by putting a file `FINISH` next to `STOP` on the Volume.

## Live lines for the next Modal run

- `Finish: new work is not taken in; N item(s) in the pipeline: ...`
- `Finish: goal G task T is finished (merged).`
- `Loop: slice end held: finish mode, the pipeline is not empty; ...`
- `Loop: finish mode: no new work is taken in (...)`
- `Loop end asked (SIGUSR1): reason finish_empty` or `finish_cap`
- `Finish: the pipeline is empty, nothing new was taken in. The run ends in order.`
- `Finish: the cap of N hours was reached with K item(s) left: ... The run stops as with STOP.`
