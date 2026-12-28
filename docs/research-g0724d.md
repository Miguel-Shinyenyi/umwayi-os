# Research G-0724d: task retries (e2e49 Q-1817 to Q-1819, Q-1828)

## Purpose
Lane D of the 2026-12-28 owner order. Four faults of the task run in the live Modal run e2e49: a saved patch put a stale file back (Q-1817), a satisfied task was restarted or failed (Q-1818), a tester answer that could not be read threw away a finished build (Q-1819), a task was started twice at once (Q-1828). Flow position: tasks built in parallel, step "start and retry of a task". The fix makes each of these automatic.

## Current state
- Q-1817: `goalpatch.reuse` already refuses a file outside the task or protected (`path_refused`, the file named). It did not check that the file in the new tree is the one the patch was made against. A file main changed since was written over. The log line said only how many files came back.
- Q-1818: `already_done` ends a try as a free restart (3 per run, `ALREADY_DONE_FREE` over the task's life). The close on main (`satisfied_on_main`) applied only after three free restarts, and `close_satisfied` ran only after the cap and repeat holds of the retry pass.
- Q-1819: the tester answer (`parse_verdict`) that cannot be read ended the try as `result_unparsed`, a free restart, though the builder's commit was in the tree.
- Q-1828: the pick checks `task_free`, then the run takes the task lock later. Two lanes that picked the same task in that gap gave one run and one `did not start: blocked by: lock` line.
- The halted line with a fix try in the same second (log lines 195 to 209) is by design: a failed task is halted, and its fix try is what ends the halt (G-0713d, "halted after the running fix try"). No change.

## Decisions log
- Q-1817: `goalpatch.plan` reads the `index OLD..NEW` line of each diff. A file whose blob in the tree is not OLD is left out, and `_FixRun.reuse_outside_patch` says one line: `not restored from NAME: FILE (CAUSE)`. Scope refusal stays all or nothing (pinned by tests). PR 595 (coordinator hypothesis, proven in code): the scope diff was `git diff BASE HEAD` (or `BASE..resume_tip` for kept work). After `tools.merge_main` put main into the branch, what main changed since BASE (the five files of PR 590) read as the builder's files outside the task, and the take-out (`take_scope_out`, `drop_scope_files`, both `goalcommit.revert_paths`) sent them back to their state at BASE, which reverts main. Fixed three ways: (a) `_FixRun.scope_diff` leaves out a path that main changed since BASE and that the branch holds exactly as main has it (`goalcommit.main_owned`); (b) `revert_paths` restores a path main changed from main's content, and deletes one main deleted, never from BASE; (c) `main_revert_gate` after `merge_main`: a branch that holds main and deletes or reverts a file main changed after BASE ends as `file_outside_packet` with one line naming the file and main's commit.
- Q-1818: `bound_free_restart` closes at once when `satisfied_on_main` holds (no wait for three restarts). The retry pass calls `close_satisfied` before the repeat hold and the cap.
- Q-1819: `_FixRun.reread_wanted`: when the tester answer cannot be read, and the worktree has a commit past the base, no change left over, every file in scope, the tester is asked once more in the same run, with one line. Not for the check (guide) answer.
- Q-1828: `goalloop._start_gate` takes the claim of `_fix_claim` (a flock never waited for) before the run and holds it to its end. The losing lane starts nothing and says the old line once.
- Emulated: Temporal (fetched, docs.temporal.io/workflow-execution/workflowid-runid): "Temporal guarantees that there can be at most one Workflow Execution with a given ID running at any point in time". One start gate for each task id, taken before the start.
- Emulated: Kubernetes Job (fetched, kubernetes.io/docs/concepts/workloads/controllers/job/): "A Job creates one or more Pods and will continue to retry execution of the Pods until a specified number of them successfully terminate". A finished task stops the retries. The `backoffLimit` sentence itself was not in the fetched part of the page: unfetched.
- Not emulated: Celery `acks_late` redelivery. Unfetched, and the loop has its own bound.

## Open questions
- Not proven live: which of the kept-work or the fix path read main's files at 06:46:15Z (the 14 s run). Both use the same scope diff, so both are covered. Recommendation: look for `reverts work that was merged into main` in the next run; it should not appear.
- Should the check answer (guide) also be read once more when it cannot be parsed? Recommendation: yes, after one live run shows how often the tester re-ask succeeds.
