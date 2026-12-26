# research-g0702f: slice end accounting, the drain hold and the owner list

## Purpose

Fix the driver and budget faults of run e36 that code can fix: E36-51 (panel phases add up), E36-52 (end of slice spend line), E36-07 (role on each settle note), E36-53 (driver part of the drain), E36-19 (print part of the owner list). Flow position: the driver step after the loops (panel steps) and the budget notes of the goal loop. Each fix makes one thing print itself; none asks the owner.

## Current state

- `deploy/driver.py` `phases_line(wall)`: the named phases plus `other N s (of W s)`. Called in `_panel_steps` with the panel's own seconds.
- `deploy/driver.py` `spent_line` and `ledger_ids`: `Slice spent: N runs, measured, declared, unknown, reserved (released ...); merged, in review, minutes`. Printed at the end of `run()`.
- `umwayi/budget.py` `new_settle_notes`: each note ends with `Role R, agent A.` and, when the reserve is above the figure, `The reserve is the per run cap; the unused part is released.` The role is read from `loopspend` (`note_run`), so no goalloop edit was needed.
- `deploy/driver.py` `hold_drain` and `fix_ready_count`: the SIGUSR1 at the drain time is held while a fix try is ready and more than `BUILD_MIN_S` (420 s) remain before the loop deadline. One line `Loop: slice end held: ...` per slice.
- `deploy/driver.py` `owner_causes_line` and `OWNER_WHO`: after the Owner flow steps line, one line names each `needs owner` cause, its count and who answers. A test pins that every reason word of `goalpacket.REASONS["needs owner"]` has a reader.

## Decisions log

1. Remainder bucket, not new timers. The unnamed 263 s is shown as `other`. Source: systemd-analyze (fetched, https://www.freedesktop.org/software/systemd/man/latest/systemd-analyze.html): "This command prints a list of all running units, ordered by the time they took to initialize." Emulated: every unit's time listed. Not emulated: naming the parts of `other` (session store save, image log, vote wait) needs timers inside `panelstep.py`; queued as a task below.
2. Drain hold. Source: Kubernetes Job (fetched, https://kubernetes.io/docs/concepts/workloads/controllers/job/): "a Job that is retrying one or more failed Pods will not deploy additional Pods once it reaches the time limit specified by activeDeadlineSeconds". Emulated: the deadline stops new starts. Not emulated: Kubernetes also terminates running Pods at the deadline ("all of its running Pods are terminated"); the loop keeps its own cut at the loop deadline, as before. The spec text that the deadline does not stop running work was wrong on that point.
3. Open mode reserve of 600 UU for a declared 100 UU. The ledger already gives back the difference at settle (`released`). The reserve is `limits.per_run` in `units.yaml`, an owner file, so only the print was changed.
4. Role on settle notes read from `loopspend` instead of a goalloop change, because goalloop is lane c's.

## Open questions

- Owner: lower `limits.per_run` in `units.yaml`, or accept 600 UU reserved per run in open mode (the ledger releases the unused part).
- Lane c (goalloop): pick a ready fix try when the drain is held; the driver now keeps the lane up, but `umwayi/goalloop.py` NO_NEW_LINE and DRAIN_LINE still decide whether a fix try starts.
- E36-19 routing of the nine causes (fix_cap, config, stale) to the panel is not done here, only the print. Queue row text: "E36-19 route: in shadow mode the panel takes needs-owner causes fix_cap, config and stale through a gap row, so Owner flow steps shows 0 waiting on them (umwayi/goalpacket.py, umwayi/gapfeed.py, umwayi/needsyou.py)".
- E36-51 queue row text: "Time the parts of the panel that no phase names (session store save, image log, vote wait) in deploy/panelstep.py and print them in Panel phases".
