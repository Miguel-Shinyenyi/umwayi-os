# Research n16: a granted retry never sits queued; the re-ask line in every path

## Purpose

Q-1901 (guide G-0420 note 5, e2e53 G-M0191 T-01): the panel answered yes as a retry three times, the task was queued again and never built, for over 10 hours. The guide now requires that after the third yes the task starts or goes to the owner with a cause line. Note 1: the e2e54 log must show the re-ask of a vote kept at pending checks (Q-1888).

Flow placement: tasks built in parallel and merged in order, the pick of the loop (step after the fix try). Shadow mode: the owner row is answered by the panel, so no person is needed. The fix makes the step "a granted task is drawn or named" automatic.

## Current state

Ways a granted task (queued by a yes, a free restart or a requeue, or holding an allowance or its mark) stayed queued with no lane drawing it, read in `goal._next_runnable`, `goalloop._guarded_pick` and `_start_block`:

- A: closed budget mode, task budget spent, mark of a `not added yet` allowance. `_next_runnable` read the budget first and skipped the task; `settle_pending_allowance` ran only for a picked task, so the allowance was never added. FIXED: the pick settles the mark before it reads the budget (test `test_a_pending_allowance_is_added_before_the_closed_budget_skips_the_task`, fails on the old code).
- B: closed budget, the one allowance already used (a person's yes keeps one allowance). Nothing adds more, so the task is skipped on `budget` on every pass. Now: owner row after 3 passes.
- C: the task lock held (a live or stale holder), the window, the file overlap, the order of goals. A live wait. Now: one cause line after 3 passes, no row, the task goes on when that work ends.
- D: the pick named the task and the supervisor began no run (`o.word == "waiting"`) with no filter in `blocked_by`. Now: owner row after 3 passes in a row.
- Not counted: pass-level holds before the pick (halt, merge gates, build start floor, main behind origin). They clear by themselves or have their own line and cap.
- Open budget mode (G-0694a): a spent budget no longer stops the pick (`task_budget_spent` is False), so open mode alone does not explain a task that never built. The e2e53 log lines for G-M0191 are on the Modal volume and were not read. If e2e54 still shows a waiting granted task, the cause line now names it.

The rule: `umwayi/goalnever.py`. `goalloop._guarded_pick` collects the reason word of each queued task it passed over (`why`), `goalnever.track` counts passes in a row for a granted task and the same word. At 3 (`goalfix.MAX_TRIES`, the number of yes answers a task gets) it says `Goal G task T is queued but not started: <cause>.` once. A cause another run holds ends there. Another cause calls `goalstate.change_state(... "needs owner")`, the path of `fix_cap` and `pr_closed`: one state entry, one queue row, one deadline; no rules.yaml, no new row path. A started run ends the count.

Note 1: `shadow.vote_at` already said a line, but only with `out` set, and `shadow.judge` and `judge_outside` did not pass `out`. Now both pass it, and the text is `Panel: the checks of pull request #N ended and the vote kept at pending checks is asked again (head SHORT)`. `reask_due` allows one re-ask per head, so the line is said once per head. The vote logic is not changed.

## Decisions log

- N = 3, `goalfix.MAX_TRIES`: three yes answers is the cap of a task's tries, so "after the third yes" and "three passes in a row" meet. Passes of the loop are seconds apart, so a live wait (window, files, lock) must not reach the owner: only causes no run will clear get a row.
- The row uses the existing reasons: `ask` for budget, `unclear` for an unexplained wait. No new reason word, so the state table and `goalpacket` are unchanged.
- A task not reached by the pick (a task before it started) is not counted: it was not skipped.
- Emulated (unfetched, named from memory, not read in this lane): Kubernetes scheduling, https://kubernetes.io/docs/concepts/scheduling-eviction/kube-scheduler/ . A pod with no feasible node stays unscheduled and the scheduler records a `FailedScheduling` event that names the filters. Emulated: the cause line names the filter. Not emulated: the scheduler retries forever; here a cause no run clears ends at the owner.

## Open questions

- Should a live wait (lock, window) also reach the owner after a much longer time? Recommendation: no for now; the lock of a stale holder is released by `gs.take_stale_releases` and the window follows running tasks. Read the e2e54 cause lines first.
- Should the shadow panel's yes on the new row grant a fresh allowance (`_panel_renews`)? Recommendation: yes, it already does in open budget mode; no change here.
