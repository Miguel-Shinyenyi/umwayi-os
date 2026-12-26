# Research G-0686c: start, publish, merge and CI steps in shadow mode

## Purpose

The Modal run e2e34 showed that in shadow mode (no person) the start, publish, merge and CI steps still spoke to a person or lost time. This builder fixes the ids R1-13, R1-19, R1-20, R1-21, R2-07, R2-09, R2-21, R2-23, R2-25, R2-26, R2-28, R3-01, R3-02, R3-05, R3-06, R3-07. Every fix recovers by itself and prints one fixed line. Check: `tests/test_g0686c_start_publish.py`.

## Current state

- Pull request words said "Only you merge it" in shadow mode (`umwayi/goal.py` publish and fix try texts, `umwayi/goalloop.py` `_mark_ready`), though `goal._claim_ok` has `--by panel` and `goalpr.py` says the panel merges under the owner's rule.
- `goal.auto_publish` checked `_published` before the shared lock `goalsync.publishing`, which is a shared flock, so two loops both published (e2e34 lines 642-648).
- The slice end line said "no PR because" when the loop had opened a pull request (`goalloop.slice_end_text`).
- The panel passed a pull request with running checks over until the next slice (`deploy/driver.py` `checks_still_run`), with 589 s left.
- `goalrun._Run.check_start` cleared its own leftover only when the found list held one kind; a list mixing the own folder or branch with `cap` or `unlisted` ended with the person text of `goalgit.py` SENTENCES["leftover"].
- The panel's yes (`goal._answer`) was written for a task whose start meets the worktree cap, so it restarted nothing.
- `goalstate.task_lock` refused a lock whose holder pid was gone or a day old.
- The halt line said "Nothing more of goal starts" while the loop started a fix try of the same task.
- `goalloop._guarded_pick` printed the Parallel line before the start; the start then ended as leftover.
- `goalfiles.earlier_files` and `order_map` kept a goal as blocker when its next task had no budget left.
- `goalloop._runnable_goal_count` counted goals of every module against the cap of the current module.

## Decisions log

- R3-01: `goal._who_merges(ctx, owner_text)` gives "The panel merges it after CI and the checks pass." in shadow mode and the old text otherwise. Used in publish, fix try passed, status line and `_mark_ready`. Source: GitHub merge queue merges a pull request after the required checks pass, with no person: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue
- R3-02: `slice_end_text(opened=...)` names the pull request of goal and task opened in the slice (`_State.opened`, filled in `_publish_task`). Source: same merge queue page (a queue entry is reported by its result, not by the absence of one).
- R3-06: `goalsync.publish_claim` is an exclusive non-blocking flock per goal and task. The second caller finds it held and stays quiet; `auto_publish` also reads `_published` again inside the claim. Source: flock(2) as the single-instance lock of daemons: https://man7.org/linux/man-pages/man2/flock.2.html
- R3-07: `Driver.wait_for_checks` polls the checks every 30 s while the slice deadline is more than 60 s away (at most 600 s per look), then lets the merge step go on; `goalci` names the pending runs and the time since the first look, once per 300 s. Source: the merge queue waits for required checks and polls them: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue
- R2-07: `check_start` splits the found list into the task's own kinds (folder, registration, task-branch) and the rest. A mix with `cap` or `unlisted` first gives back idle worktrees (`free_worktrees`), then `clear_own_leftover` and `park_leftover_branch` work on the own part. `clear_own_leftover` also runs the one prune for a registration whose folder is gone. In shadow mode what stays left says that the sweep and the panel clear it. Source: kubelet garbage collection frees unused images under disk pressure before it fails a pod: https://kubernetes.io/docs/concepts/architecture/garbage-collection/
- R3-05: `goal._free_for_yes` runs before the panel's yes in shadow mode: it frees a worktree when the cap is met, and refuses the yes with one line when none can be freed. Source: same garbage collection page.
- R1-21: `goalstate.task_lock` releases a lock whose pid is gone or whose file is older than 6 h (`STALE_TASK_LOCK_S`) by unlinking it, and queues one line (`take_stale_releases`) that the loop says. Source: a Kubernetes Lease is taken over once its renew time is old: https://kubernetes.io/docs/concepts/architecture/leases/
- R2-09: one rule. A halted goal whose failed task has fix tries left says "Its fix try N of 3 starts by itself; no later task of goal G starts before it ends"; "Nothing more starts" stays for the rest. The pin `tests/test_g0658_halt_words.py` was updated for it. Source: systemd `Restart=` keeps the unit failed until the restart limit is hit: https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html
- R2-25: `_note_parallel` keeps the line in `_State.parallel`; `_pass_steps` says it after the start began (not for leftover, stale, config, dirty, worktree_cap). The pin in `tests/test_g0656_small_fixes.py` reads it from the state.
- R2-26: the busy case says the task builds on main as it is. See Open questions.
- R1-19: `goalfiles.goal_stuck` adds "no task running or in review and the next queued task has no budget left" to the halted rule, in `earlier_files` and `order_map`. Source: a Lease holder that does not renew loses the lease (see R1-21).
- R2-21, R1-20: `goalloop._other_module_goals` leaves goals planned from a row of another module out of `_runnable_goal_count`, so one module's goals do not fill the lane of the current module. Goals blocked by file overlap were already left out (`_file_stuck`). Source: Bazel builds a target set from its dependencies up, one set at a time: https://bazel.build/concepts/build-ref
- R1-13: the contradictions of that group (the loop starts it by itself, the start stops at once, the cap) are removed by R2-07 and R3-05. No separate code.

## Open questions

- R2-28 (merge conflict of `tools.merge_main` handed to a builder): not built. The merge by hand (`goalrun._MergeRun`, `goalcommit.start_merge`) needs a published task in review; the in-run conflict happens before the tester, when the task is not in review. Routing it needs an owner decision: run the merge try before the tester on the task's own branch, or let the task go to review untested.
- R2-23 (one change split into four goals that share `umwayi/gapfeed.py`): the plan step should merge goals that share files. Too large for this change; it needs a plan-time overlap check in `goal next`.
- R2-26: the line tells which base the task has; a real fetch while a goal run holds the lock needs a read-only fetch function in `goalsync`, which does not exist.
- R2-07 residue: other callers that print `str(Refused)` for leftover (fix path) still show the person text; `goalgit.py` SENTENCES is the text for a person and was left alone.
- R1-21: the cause of "process 1333" is not proved from the log; the fix releases only a holder that is gone or older than 6 h.
