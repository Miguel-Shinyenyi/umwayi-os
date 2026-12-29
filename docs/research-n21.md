# Research n21: a repeated already_done counts, and an outside pull request is said once

## Purpose

Q-1904 (e2e54 G-M0206 T-02): the builder answered `already_done` three times with the task's files not on main. All three were free restarts, then three counted tries followed: six builder runs. Q-1902 (e2e54 G-M0203 T-01): `Ask me first: ... waits: pull request #605 from outside is open` was printed at every pass, five times in one slice.

Flow placement: Q-1904 sits in the fix try (after tasks built in parallel and merged in order). It makes the stop of a task that claims "done" with no proof automatic after one free try. Q-1902 sits in the publish of a goal's pull request (goals form PRs). It makes the wait silent after the first line, and the publish still goes ahead on the first pass with a free slot.

## Current state

- Before a builder run, the loop already calls `goal.close_satisfied` for a `failed (already_done)` task. With every file on main it closes the task as merged (observed) and no builder runs. Unchanged.
- New `_FixRun.already_done_again_unproven`: True when one free restart of the cause already_done is logged, `satisfied_on_main()` is False and the branch holds no commit past the task base. `_FixRun.move` then counts the try at once. A fact that cannot be read keeps the N-12 and G-0710a bound (`SATISFIED_FREE`, `ALREADY_DONE_FREE`, then counted). A branch with work still goes to review through `publish_kept_satisfied` (N-12).
- Effect on the e2e54 shape: one free try, then counted (was three free, then counted).
- Q-1902: `goal._publish_checked` keeps a memo `_OUTSIDE_SAID` keyed by root, goal, task. The line is said when the holder or the list of outside open numbers differs from the last one said, and the memo is cleared when the slot is free. The list is still read at every pass, so the publish goes ahead as soon as the slot is free. A new process (a new slice) says it again once.

## Decisions log

- The check uses the branch's commits past the base and main's files, both read with git alone, as `publish_kept_satisfied` does. No new state, no new event.
- Memo in the process, not on the Volume: a slice boundary is a process boundary, so no extra file. The cost is one repeated line per slice, which the brief allows.
- Source (fetched): Kubernetes Jobs, https://kubernetes.io/docs/concepts/workloads/controllers/job/ : "By default, each pod failure is counted towards the `.spec.backoffLimit` limit". Emulated: a claim with no proof is a failure that counts. Also fetched there: the `Ignore` action "excludes Pod disruptions from being counted towards the `.spec.backoffLimit`", the model of the free try for a cause that is not the builder's fault, which stays for the first answer. Not emulated: per index limits.

## Open questions

- Should the first free try also go once the task's base differs from main's tip with no file overlap? Recommendation: no, keep one free try; the facts are the same.
- Should the outside wait line be said again after a long wait (an hour)? Recommendation: no, the run's five minute update already lists waiting tasks.
