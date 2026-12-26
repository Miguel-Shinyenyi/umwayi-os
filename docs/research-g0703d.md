# Research g0703d: limits lifted in shadow mode

## Purpose
Owner order 2026-12-26: umwayi-os must not be limited to do its work. Shadow mode: the panel stands in for the owner. This round lifts six more limits from `docs/limits-audit.md`: the ask timer (Q-1437), the gate wait (Q-1439), the stale wait with a failed merge (Q-1440), the idle file line (Q-1445), the allowance line (Q-1446) and the panel phases (Q-1441). Flow place: the panel step and the loop, between goals and tasks.

## Current state
- Ask timer: `goalstate._expire_task` renews an unanswered ask once in shadow mode (`Approval renewed` logbook entry, `goalstate.approval_renewed_entry`, event kind `approval_renewed`). `parse_entries` allows one renewal per ask (`TaskView.renewed`). A second expiry is the old terminal stop, with the named line `Ask ended: ... still has no answer`. `repair` restores a renewal whose task file write was lost.
- Gate wait: `agent_cannot_be_gated` joins `needsyou.SHADOW_ROUTED` and `gapfeed.SHADOW_CAUSES`. The row names the helper (newest `failurectx` gate row of the goal, else the builder) and the one step: `umwayi agent check NAME`. The table text of the cause was a label ("a set up of the owner's"), not a quoted owner decision. The gate stays closed; the row sets no flag and edits no owner file.
- Stale wait: `goalloop._requeue_stale` skips a task while `goalrun.merge_failed_cause` is set (the merge tool failed for this branch tip) and nobody changes the branch in shadow mode (e2e36 line 1385, G-M0126). `gapfeed.stale_stuck` makes that case a gap row (`gapfeed.shadow_cause`, `feed`). A stale wait without the memo stays the loop's retry. G-M0087 is the same shape; its log lines show only the aggregate line, so this is inferred.
- File line: `goalfiles.lets_go` also releases a `running` task whose helper is gone (last `started` pid not alive) and whose newest event is 10 minutes old (`IDLE_RELEASE_S`).
- Allowance: `goal._grant_allowance` marks a `not added yet` line in `T-NN.allowance-pending.json` and the later grant says once `is added now`.
- Panel phases: `deploy/driver.py` times `seats`, `review wait`, `clip` and `amendments`, which sat inside the panel window but in no phase. The session store save and the image log run in `deploy/container.py` between slices, outside the panel window, so they are not panel phases.
- Fix try at the worktree cap (coordinator row): `goal.fix_run` parks it in shadow mode, no AskFirst.

## Decisions log
- Renew once, then stop: a Kubernetes Job retries "until a specified number of them successfully terminate" and then ends (https://kubernetes.io/docs/concepts/workloads/controllers/job/, fetched). Emulated: one retry, then a terminal state. Not emulated: exponential delay.
- Idle release: a lock holder that stops renewing loses it. Kubernetes Lease (https://kubernetes.io/docs/concepts/architecture/leases/, fetched) says "If another instance takes over the Lease, the `kube-controller-manager` exits." Emulated: the line of a task with no helper and no event is taken over after 10 minutes. Not emulated: a renew heartbeat from the helper.
- The gate wait is a gap row, not a flag: the gate is a security control, so the row only plans the missing set up step.
- The `Approval renewed` entry is a new logbook shape (not an edit of `Approval requested`) so one renewal per ask is counted from the log.

## Open questions
- `goalloop._note_released` prints `(N failed tries in a row)` from `failed_streak`. For an idle release N is 0. BC owns goalloop. Queue row text: "goalloop._note_released: for a task released by goalfiles.idle_s (>= IDLE_RELEASE_S) say `no helper and no event for N minutes` instead of the failed count."
- G-M0087 stale: confirm on the next Modal run that its memo was set (`T-01.merge-failed.json`).
- Conflict resolution itself (a conflict builder) is E36-04 in goalrun, not here.
