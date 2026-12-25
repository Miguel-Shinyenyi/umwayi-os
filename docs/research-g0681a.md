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

## Open questions

- Jenkins Workspace Cleanup and Bazel reuse a workspace between runs instead of removing it; reusing an idle tree for the next task of the same goal is accepted and not built now: the sweep must free slots at once, and a reused tree would need its own state check and lock rules.
- Gap row rounds counted for a planning run that never started (B8) belong to `gapfeed.py`, owned by another builder.
