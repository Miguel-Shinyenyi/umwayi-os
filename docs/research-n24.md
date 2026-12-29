# Research n24: roles drawn again when the task starts (Q-1912)

## Purpose

The e2e55 log (line 102) said "approved with the roles drawn for it". The builder, tester and guide were drawn when the plan was approved. The task started later. The drawn helper can be out by then (usage limit, bench mark, switched off CLI, failed probe, timeout too short). The task then failed or waited on a seat that was valid hours ago.

## Current state

- Approval draw: `deploy/panelstep` records builder and tester in the goal (and in the task `roles`). `_Run.redraw_benched` (G-0694d) already replaced a builder or tester that has a bench mark (`draw_gone`). It did not read the other reasons `roleseats.eligible` reads (CLI switched off, probe not working, timeout fit), and it never covered the guide.
- New: `_Run.redraw_at_start` in `umwayi/goalrun.py`, called first in `prepare_role`. At the first start of a task it checks the drawn agent against the current free list of its role (`eligible`, not held by another role, data rule, timeout fit for a builder). Still free: it keeps the seat and says nothing (no rotation churn: a full LRU draw would drop the agent just marked at approval every time). Not free: the next agent in the panel draw order takes the seat (`lru`, `builder_helper_last` for a tester, proven guide first), the rotation is marked, and one line says so. Nobody else free: the drawn agent stays as the fallback. Fix, merge and plan runs do not redraw (`START_REDRAW = False`); `rotated_builder` still moves a fix try.
- Line: `Draw at start: the builder of goal G task T is u-new; the one drawn at the plan's approval (u-old) is not free now.` Once per task, role and process.
- Reproduced with a fixture: a builder whose CLI is switched off (`UMWAYI_CLI_CODEX=0`) passed `redraw_benched` unchanged (old start). New start gives the next free builder. Guard files untouched.

## Decisions log

- Validate-then-redraw, not always redraw: the approval draw already marked the agent as most recently used, so a fresh LRU draw would pick another agent at every start. This differs from "draw again" read literally. The draw is run again; the drawn agent wins only while it is still a valid candidate.
- The one-open-PR rule and the cap of 3 are untouched.

Where it sits in the flow: goals are built from the core up and tasks build in parallel. Between approval and start a lane can wait for hours. This fix makes the seat check at the start automatic, so no fix try or owner step is needed to move a task off a seat that went out.

Research. Source (fetched): Kubernetes storage classes, https://kubernetes.io/docs/concepts/storage/storage-classes/. Quote: "specifying the `WaitForFirstConsumer` mode which will delay the binding and provisioning of a PersistentVolume until a Pod using the PersistentVolumeClaim is created". Same file: Immediate binding "may result in unschedulable Pods". Second fetched: https://kubernetes.io/docs/concepts/scheduling-eviction/kube-scheduler/ , "finds feasible Nodes for a Pod ... and picks a Node with the highest score". Emulated: bind late, when the consumer starts, with current facts. Not emulated: the scheduler's filter-and-score pass for every start (we keep a valid recorded seat, to protect the rotation). The scheduler page does not say that node state is rechecked at bind; that is our reading.

## Open questions

- Should a task that waited more than a set time redraw even a free seat (to even out the rotation)? Recommendation: no. The rotation already marks use at approval.
- Next Modal run: look for "Draw at start: the builder of goal" after a limit or a switched off CLI.
