# Research G-0677t: ready goals that cannot build, and a judge that changes its verdict

## Purpose

The e2e32 run showed `4 of at most 3 ready`, `9 of at most 3 ready` and `no plan is made, 895 s left`, and a judge that rejected a plan and accepted it later. This note records the proven systems the fix copies and the decisions.

## Current state

- `umwayi/goalloop.py`: `_file_stuck` finds approved goals whose next queued task shares plan files with a busy task of another goal or an earlier goal. `_runnable_goal_count` leaves them out of the ready count. The plan lane line and the idle pass say once which goal waits on which goal. The count is read again each pass, so a goal returns by itself when the other goal merges.
- `deploy/judgecache.py` and `deploy/panelstep.py`: a judge that gives another verdict on the same plan after a recheck gets one line that names the verdict that counts.

## Decisions log

- 2026-12-25: a goal blocked on files is parked, not ready. Source: the Kubernetes scheduler keeps pods that no node fits in a separate unschedulable queue and moves them back on a cluster event. https://github.com/kubernetes/community/blob/main/contributors/devel/sig-scheduling/scheduler_queues.md
- 2026-12-25: no retry budget file is added. The park ends on the event (the other goal merges), as in the scheduler, so no state needs a flush. The backoff of the scheduler (1 s, doubling, to 10 s) is the pass wait the loop already has. https://github.com/kubernetes/kubernetes/issues/75419
- 2026-12-25: the block reason is said once per goal and holder, as Jenkins names why a queued item waits. https://www.jenkins.io/doc/book/using/executor-starvation/ and https://www.baeldung.com/ops/jenkins-fix-pending-waiting-for-next-executor-issue
- 2026-12-25: a recheck note stays part of the cache key (a split vote is rechecked on purpose, the judge sees the other codes). A reject is still reused for the same input and the same note. The changed verdict is said, not hidden.

## Open questions

- Plans that wait for the panel (not for files) still hold the plan lane; that is the panel and judge run lock matter of other rows.
- Goals blocked because every builder fails are not parked by this change.
