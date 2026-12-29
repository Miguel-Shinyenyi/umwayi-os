# Research n12: already_done is no failed try, and a pending allowance is added at the start

## Purpose

Q-1818 and Q-1858 (e2e49 G-M0171, e2e50 G-M0175, e2e53 G-M0191): a fix try that found its task already satisfied ended as `already_done`, counted as a failed try, and could halt the goal at the cap of 3. Q-1900: the kept branch should be published instead of another counted try. Q-1901 (e2e53 G-M0191 T-01): the panel answered yes three times, each answer said `Allowance: not added yet, the task cannot start now (leftover). It is added by the next yes`, and the task never built.

Flow placement: fix try (step after tasks built in parallel and merged in order). The change makes the close of a satisfied task and the publish of a kept branch automatic. In shadow mode the panel stands in for the owner, so the allowance is added by the loop at the start, with no second yes.

## Current state

- Free ends already existed: `_FixRun.move` (flag `satisfied_swap`, bounded by `SATISFIED_FREE` and `ALREADY_DONE_FREE`, unbounded when `satisfied_on_main`), `bound_free_restart`, and `goal.close_satisfied` (merged, observed).
- Gap 1: the second `already_done` end of `scope_check` (the builder touched only the task's own parts) never set the flag, so it counted even with every file on main. Now it sets it when `satisfied_on_main()` holds.
- Gap 2: past the bounds, with the files not on main, the try counted. New `_Run.publish_kept_satisfied`: the try changed nothing, the tree is clean, every check umwayi can run passes, the claim is trusted, and the branch holds commits past the task base. Then the try goes on as `take_kept_work` does (own diff set from the base), the tester and the guide's check run, and the task reaches `in review`; the loop publishes it as a pull request through the existing path.
- Cases closed: files on main (free, the loop closes it as merged observed); branch holds the work and checks pass (published). Cases left as before: an untrusted claim (the last failure was a tester or check one, counted), a first build, a branch with no commit past its base and files not on main, a missing own part, any unreadable fact (bounded free end, then counted).
- Q-1901 cause: `_grant_allowance` wrote the `not added yet` mark when `_cannot_start_now` said `leftover`. That word was said for any leftover with no resume point, including the task's own branch, which the start clears itself (`clear_own_leftover`, `park_leftover_branch`). The line promised "the next yes", but a queued task gets no second yes, and nothing read the mark. New `goal.settle_pending_allowance` runs in the pick (`_next_runnable`) for the task it picked, ignores the task's own leftover kinds (`at_start`), adds the allowance once under the goal lock and removes the mark. The mark now keeps whether the panel's yes was a renewal. The line says "at the next start".
- Not reproduced from the e2e53 logs: they are on the Modal volume, which this lane may not read. The fixture reproduces the rule: the mark stays and no later step adds the allowance. In open budget mode a spent budget no longer stops a start (G-0694a), so the allowance alone may not explain a task that never built; if the next run still shows a task that waits after this fix, read its `Refill:` and `leftover` lines first.

## Decisions log

- Publish by going on in the same fix try, not by a new state or a new publish call: one path to `in review`, one path to publish.
- Do not close a task as done in the fix try's own tree: a previous review found that claims a finished task no merge holds. Only the loop's `close_satisfied` closes, and only with the files on main.
- The pick adds the allowance (a side effect in a pick that otherwise only reads) because it is the one place that runs for every start and holds the context. A busy goal lock leaves the mark for the next pick.
- Source (fetched): Kubernetes Jobs, https://kubernetes.io/docs/concepts/workloads/controllers/job/ : "When a specified number of successful completions is reached, the task (ie, Job) is complete." A Job counts completions, not attempts, and a pod whose work is already done is a success, not a failure toward the backoff limit. Emulated: a satisfied task is a completion and never a counted failure. Not emulated: the Job's `backoffLimit` timer and pod replacement, which umwayi has in its own caps. The idempotency section of the page was beyond the part read (unfetched).

## Open questions

- Should `ALREADY_DONE_FREE` and `SATISFIED_FREE` go, now that a satisfied task either closes on main or is published? Recommendation: keep them for one run, then remove if no `already_done` fix try counted (log line `is NOT counted (already_done)`).
- Should the pick's allowance grant move to the start of the run itself? Recommendation: no, the pick holds the root and context and the grant is once.
