# Research n30: gaps of the ready step at the end of a slice (Q-1927, Q-1928, Q-1929)

## Purpose

N29 added `goalloop.ready_at_end` (Driver.ready_at_slice_end): a draft pull request that no loop pass was left to mark ready is marked ready at the slice end, after its skipped draft runs end. Three gaps remained. Q-1927: a draft opened in a panel step (`publish_after_merge`, G-0721a) waited for the next slice end. Q-1928: the wait was cut by the slice deadline only, and the still-a-draft warning and the 240 s wait came back at every slice end. Q-1929: each 10 s poll made two gh reads of the same pull request.

Flow: goals form pull requests; a pull request opens as a draft and CI runs only after it is ready. The end of a slice and the panel steps sit after the goal loops. The fix makes automatic the step from an open draft to a real CI run, with no loop pass needed.

## Current state

- Q-1927: `Driver.publish_after_merge` calls `ready_at_slice_end` when `publish_next` published a task. Same function, same once-per-pull-request record (`goalpr.ready_tried`), same line `Ready at slice end: ...`, same cap.
- Q-1928: `ready_at_slice_end` caps the wait at `READY_RESERVE_SHARE` (0.25) of the reserve (`_reserve_s`: the review wait and panel steps), then by the deadline less `CI_WAIT_MARGIN_S`. When a wait ends with the draft runs still going, `goalpr.note_wait_gave_up` writes the logbook entry `pull request ready wait gave up`; the warning says `This is said once`. A later slice end (`goalpr.ready_waited` true) tries once with no wait and says nothing if the runs still go.
- Q-1929: `goalpr.draft_view` reads the pull request once; `is_draft`, `idle_draft`, `mark_ready` and `goalcombine.mark_goal_ready` take it (`view`, `pr_view`). The origin check is a local git call, not a gh read, and stays.
- Checks: `tests/test_n30_ready_at_end_gaps.py` (10 tests). It fails on a git archive copy of HEAD (5 failures, 3 errors) and passes now.

## Decisions log

- The cap is a share of the reserve, not the reserve start: the loops end at the reserve start, so a cap by it would be 0 at the slice end. A quarter leaves three quarters for the review wait and panel steps.
- The panel step runs the same function, not a copy, so one rule decides once per pull request.
- The give-up record is in the logbook, as `ready_tried` is, so a restart of the loop and a new slice read the same answer.
- Source (fetched): Kubernetes pod lifecycle, https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/ : "Once the grace period has expired, the KILL signal is sent to any remaining processes, and the Pod is then deleted from the API Server." A shutdown step has a bounded time budget, and the work after it still runs when the budget ends. Emulated: a bounded wait with a fixed budget, then move on. Not emulated: the page did not say that a hook shares the grace period countdown (the page links the Termination of Pods page, not read here), so the share of a reserve is our own choice. gRPC deadline propagation (a call passes down the time left) is unfetched; the cap by deadline less margin is the same idea.

## Open questions

- Should the share (0.25) change with the number of panel steps still to run? Recommendation: no, until a Modal run shows the review wait or a panel step starved. Look for `Ready at slice end` lines with a wait over a quarter of the reserve.
- Live lines for the next Modal run: `Ready at slice end: pull request #N was marked ready` right after a `Loop: pull request #M merged` publish line; at most one `is still a draft ... This is said once` line for a pull request.
