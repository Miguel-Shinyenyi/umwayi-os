# Research: the worktree jam (G-0681a)

## Purpose

e2e33 made no pull request. Eight task worktrees held the cap, so fix tries and planning runs ended as `worktree_cap`. The one cleanup gave back one tree. The line "It starts again after the cleanup" was printed 13 times and no cleanup ran. A panel yes on a leftover added 120 UU and the rerun died after 10 s. This note says which proven systems the fix copies.

## Current state

Causes found in the code, each reproduced in `tests/test_g0681a_jam.py`:

- `goalrun.reclaim_worktrees` frees only clean trees of failed, stopped and needs owner tasks whose head is the branch tip. A dirty tree, a tree behind its tip, an in review or queued tree, a plan tree of an approved goal and a folder git does not list were never freed, yet `goalgit.leftover` counts every folder toward the cap.
- The fix try path (`step_worktree_preconditions`) never swept. It ended as `worktree_cap` at once.
- `fix_run` printed a promise ("starts again after the cleanup") that nothing kept, and the loop announced the start again on each pass.
- A start that found its own leftover tree refused. A yes only queued the task again, so the rerun failed by design.
- A planning start took a goal id before the worktree check, so the ids G-M0130 to G-M0132 were burned.
- `Waiting for a merge` was said with no pull request open.
- "A goal blocked by its own lock": `task_try_locks` and the supervisor use `with`, so a refused start frees the lock (test `LockReleaseTests`). The kernel frees a flock when its holder dies. In e2e33 the lock was held by a sibling loop that was really running the task for its 10 s, so this is a sibling, not a stale lock. No code change; the line already says the lock is held by another run.

## Decisions log

- 2026-12-25 Sweep in stages, cheapest first (Kubernetes kubelet image garbage collection: unused items only, sorted, stop at the low mark; a second kind of garbage only when the first did not reach it). Source: https://www.redhat.com/en/blog/image-garbage-collection-in-openshift . Stage one is the old `reclaim_worktrees`, stage two is `sweep_idle`, run only while the cap still holds.
- 2026-12-25 Only items nobody uses: no running task, no held task lock (kubelet frees only images no container uses).
- 2026-12-25 Nothing is lost: a tree with changes is saved whole beside the task file (patch and untracked files) before it is removed, an unlisted folder is moved to `<root>-kept`, no branch is deleted. Git itself keeps a grace period before it prunes stale worktree records (`gc.worktreePruneExpire`, default 3 months), because a missing folder may come back. Source: https://sources.debian.org/src/git/1%3A2.51.0-1/Documentation/config/gc.adoc . We take the same care: move or save first, delete nothing.
- 2026-12-25 A refused fix try backs off 2, 4, 8 ... passes and says its reason once (Nomad reschedule with `delay_function = exponential` and a `max_delay`). Source: https://developer.hashicorp.com/nomad/docs/job-specification/reschedule . It reuses the loop's `busy` map with `RETRY_BUSY_MAX`.
- 2026-12-25 The try says "starts" only when a slot exists: the sweep runs before the announcement and again inside the try, so the promise is true or not made.
- 2026-12-25 A start clears its own leftover (clean tree removed, changes saved, branch parked as a kept name). A yes on a leftover means run again from the packet, so the branch that holds work is parked at once, not after 24 h. Pins changed on purpose: `tests/test_g0679c_close.py` (the promise line) and `tests/goal/test_worktree_cleanup.py` (a dirty idle tree is now saved, so the cap that holds is a held task lock). The registration prune of G-0520 is untouched and stays once per task.
- 2026-12-25 A planning start checks the cap before it takes a goal id, so a refused start burns no id.
- 2026-12-25 Owner decision (via the coordinator): a saved patch plus the untracked files is enough. No work is lost and no new git write command is whitelisted. A test applies the saved patch to a fresh tree with `git apply --check` to prove it restores.

- 2026-12-26 RB-02 decision: a goal is halted because it holds a failed task, and the fix try is the remedy (`_retry_failed` skips a task at `goalfix.MAX_TRIES` and a stopped goal, `_tasks_of_open_goal`). So a halted goal with tries left is tried and one at the cap is not; test `test_rb02_a_goal_at_the_fix_cap_gets_no_fix_try`. The repeat of the announcement is the backoff above.
- 2026-12-26 RB-03: the task lock is a flock, so the kernel frees it when its holder dies and a stale pid never blocks a start. The holder writes its pid into the lock file (`goalstate.task_holder`), and a refusal names it: "another umwayi goal run (process N) works on ...". Same idea as a systemd or Nomad job that names its owner.
- 2026-12-26 RC-01: the slice-end line counts from the task records (`goalloop.needs_causes`), each under its own cause (`7 task(s) wait on leftover`, `3 ... on worktree_cap`), and says nothing is asked of the owner in shadow mode. Old text stays for a call with no causes.
- 2026-12-26 RB-09: `no_start_line` says "Waiting for a merge" only when a finished task or a holder waits for one.
- 2026-12-26 RB-10 and RB-11: the pick already tries the next goal when the head is blocked (`_guarded_pick`). The serial run in e2e33 came from a parked goal that kept holding files in the order rule. `goalfiles.goal_halted` is now one rule for the order and the overlap rule, and `goalfiles.held_files` is the one list of files both read, so the Order line and the overlap line name the same files. Tests: `test_rb10_*`, `test_rb11_*`.
- 2026-12-26 RC-13: the floor was already in `build_may_start` ("no fix try starts, N s left, a build needs at least 900 s"); the test `test_rc13_*` pins it at 882 s.

- 2026-12-26 CI of the merged branch: the start clears a tree only when it is on the task's own branch or detached (`goalgit.on_other_branch`), so a tree of another branch still asks. Pins changed on purpose, each with a comment in the test: a yes on a leftover now clears the task's own tree and parks the branch (`test_stale_resume`, `test_muse_try_05`, `test_answered_kept_branch`), a shadow wait is no owner gate (`test_plan_lane_held`), and pins of other builders' purposeful changes (`test_goal_next` and `test_g0525_stuck_tasks` for worktree_cap as an automatic cause and ghost goals, `test_g0644` and `test_g0653` for the panel hold and the task row).

## Open questions

- Jenkins Workspace Cleanup and Bazel reuse a workspace between runs instead of removing it; reusing an idle tree for the next task of the same goal is accepted and not built now: the sweep must free slots at once, and a reused tree would need its own state check and lock rules.
- Gap row rounds counted for a planning run that never started (B8) belong to `gapfeed.py`, owned by another builder.
