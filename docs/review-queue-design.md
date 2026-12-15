# The review queue: two tasks in review, in a fixed order (design note)

## Purpose

Today one task of a root is in review at a time. The loop starts a task only when no task in review is waiting unpublished (`_ready_count` in `umwayi/goal.py`), and it publishes a task only when no pull request is open (`_publish` in `umwayi/goalloop.py`). The owner reads one pull request, merges it, and only then does the next task start building. The builder sits idle while the owner reviews.

The owner asked (2026-12-11) to let up to two tasks of one root sit in review at once, in a fixed order. The task in position 2 may not become ready, and may not be handed to the owner, until the task in position 1 is merged. When position 1 merges, main is merged into position 2, conflicts are resolved, its tests run, it is pushed, and only then marked ready.

This note designs that. It builds nothing. Every rule has an exact spec line and a planted fault, so the later build can prove each rule with a test that fails when the fault is put back. The build waits until the owner merges this note.

## Current state

What exists and is reused. A second ordered merge path is not written.

- **One pull request at a time.** `_publish` asks GitHub for the open list first. While one is open, it prints `Publish waits: pull request #N is open` and pushes nothing.
- **The start gate.** The loop does not start a task while `_ready_count(ctx) >= 1`: a task in review with no draft pull request in the logbook. A logbook that cannot be read counts as one.
- **The catch-up merge.** `goalpush.merge_open` (G-0081, PRs 335, 337, 340, 341) merges main into the branch of a published pull request, runs the task's own unittest checks, and pushes with no force. It refuses unless the branch is exactly the pull request head. It returns one fixed word, and it asks the kill switch, the `goal_publish` rule and the budget first.
- **The root keeps main.** `goalsync.take_main` fast-forwards the root's clean main before a task starts (G-0084), and never while a run is going.
- **Number and docs.** `tools.pr_number` writes the status part, and `goal docs build` rebuilds the generated files. Both run in the task worktree.
- **Locks.** `.umwayi/goal.lock` and `.umwayi/goal.run.lock` serialise goal commands of one root. A guard file changed during a run stops that run.
- **State.** A task has a state file `T-NN.json` and an event log `T-NN.events.jsonl` under `.umwayi/goals/G-NNNN/`.

## The design

Terms: **position 1** is the task whose draft pull request is open or whose review is first in the order; **position 2** is the task that entered review after it; **the window** is how many may sit in review at once (1 or 2).

### Rule 1. The position is set once, stored, and shown

Spec: when a task enters `in review`, the supervisor writes `review_position` (1 or 2) and `review_after` (the goal and task of position 1, or null) into its state file in the same write that sets the state. Neither field is ever changed afterwards, except that a merge of position 1 clears nothing: position 2 keeps `review_position: 2` and gains `predecessor_merged: true`. `goal status` prints `Position 2 of 2, waits for PR N` for it. The pull request body carries the same line, written by `goalpr` from the state file.

Planted fault: the position is computed again at each `goal status`, so a task that was 2 becomes 1 when position 1 is closed, and a status shows two position 1 tasks. The test sets two tasks in review, closes the first pull request, and asserts the second still reads position 2 and gains no new position.

### Rule 2. The window is an owner setting, default 1

Spec: `umwayi.json` has `review_window`, an integer. A missing value is 1, 1 is today's behaviour byte for byte, 2 turns the feature on, and anything else (0, 3, a string, a negative) is refused with the key name and no other text, and counts as 1. Only the owner edits the file. `umwayi.json` stays a guard file, so a run that sees it change stops as `guard_file_changed`.

Planted fault: the default is 2, or a bad value counts as 2. The test builds a root with no key and asserts the loop behaves as before: no second task starts while one waits in review.

### Rule 3. Task 2 builds from main, not on task 1's branch

Spec: the worktree of position 2 is made from the freshly fetched `origin/main`, never from the branch of position 1.

Why not stack: a stacked branch shows the diff of both tasks, so the owner cannot review task 2 alone and a rework of task 1 changes the base under task 2. When task 1 merges with squash or a merge commit, the stacked branch still holds the old commits, and git sees conflicts in files the owner already approved. A stack is also one unit for CI, so a red check on task 1 turns task 2 red too. What building from main costs: task 2 may conflict with task 1 and must take main once task 1 merges (rule 5). That cost is bounded and uses a path that exists. A stack's cost is unbounded and has no path.

Planted fault: the worktree is made from the branch of position 1. The test asserts the base commit of position 2 is an ancestor of `origin/main` and not a commit of the other task.

### Rule 4. If task 1 is closed unmerged or needs rework, task 2 goes to needs owner

Spec: when the pull request of position 1 is closed without a merge, or position 1 leaves `in review` for any other state (failed, stopped, needs owner), position 2 goes to `needs owner` with the reason `predecessor_not_merged` and the name of position 1. Nothing rebuilds on its own, nothing is closed, and no new task starts into the free position until the owner answers. One queue row asks.

Planted fault: position 2 is promoted to position 1 by itself, or is rebuilt. The test closes the first pull request and asserts the second is `needs owner`, its branch tip is unchanged and no helper started.

### Rule 5. A new fix try on task 1 leaves task 2 as it is

Spec: a fix try of position 1 changes only position 1's branch. Position 2 stays in review, unready, with its tip unchanged. When position 1 finally merges, position 2 gets main merged in (rule 7) exactly once for that main tip.

Planted fault: the fix try of task 1 re-runs the catch-up merge on task 2, or marks task 2 failed because main moved. The test runs a fix try on task 1 and asserts task 2's tip and state are unchanged.

### Rule 6. Enforcement: umwayi never merges, and task 2 stays a draft

Spec: umwayi merges nothing, as today. The draft pull request of position 2 is opened only after position 1 is merged, or is opened early as a draft and never marked ready until then (recommendation: open it after the merge, so no draft sits unreviewed). A check named `predecessor merged` is added to the pull request: it fails while the pull request named in `review_after` is open, and passes once it is merged. Branch protection that requires it is the owner's setting.

What this cannot stop: an admin merging position 2 first, or merging with the check off. Then umwayi writes one logbook entry `merged out of order`, names both pull requests, and takes no action: it does not revert, close or push. The owner decides.

Planted fault: the check passes while the predecessor is open (for example it reads a stale cache), or umwayi marks task 2 ready on its own. The tests feed an open and a merged predecessor and assert fail and pass, and assert no `gh pr ready` call is made by umwayi.

### Rule 7. The catch-up merge reuses the existing path

Spec: when position 1 merges, the loop calls `goalpush.merge_open` for position 2: main is merged in, conflicts of the add-only and generated files are resolved by the existing tools, the task's own unittest checks run, and the push is a fast-forward with no force. Only then the pull request is marked ready, by the owner command or the existing publish path. A failing check counts as a failed fix try of task 2. The kill switch, the budget and the `goal_publish` rule gate the merge and the push, in that order. A conflict outside the add-only and generated files is not resolved: it is one queue row, `conflict_no_check` or the existing conflict word.

Planted fault: a second merge routine is written, or the push skips the rule gate. The test asserts the review queue calls `merge_open` and that a denying rule and a stopped kill switch each push nothing.

### Rule 8. The cost is shown: waiting is inherited

Spec: while position 1 waits for the owner, position 2 waits too, and gets no earlier review. `goal status` shows the age of position 1 (`waiting for the owner 3 h`). The window helps only when the owner reviews slower than a task builds, and it costs one more conflict check at the merge.

Planted fault: the age is missing or is counted from the task start, not from the time it entered review. The test sets a known time and asserts the printed age.

### Rule 9. The order field is reserved: `strict` only

Spec: a task state has `review_order`, and the only value written or accepted is `strict`. A free order for tasks with disjoint file scopes would let both be reviewed in any order; it is refused for now with the word `order_not_supported`, and is a later design that needs the file scope of each packet to be proven disjoint.

Planted fault: any other value is accepted and silently treated as strict. The test writes `free` and asserts the refusal.

### Rule 10. One design with the per-goal lock

The G-0233 note asks whether the goal lock should be per goal and per project. The review order and the lock scope are one question: the order is meaningful inside one root and across its goals, because two goals in one root touch the same files and docs. Recommendation: the review queue is per root and covers every goal of that root; the lock stays per root for now, and moves to a per-project lock only with the multi-project step, with one queue per project. A queue never spans two projects, since each has its own main. The two notes must be built in this order: the lock scope first, then the window above it.

Planted fault: the queue orders tasks across two roots, so a merge in one project unblocks a task in another. The test builds two roots and asserts they keep separate positions.

## Clearing a stale repair lock

This section describes the code as it is today. It is not part of the window design. `RepairLockGuideTests` in `tests/test_docs.py` runs the `lsof` and `kill` steps below against a process that holds the lock and only sleeps. It has not been tried on a real hung repair, and it does not try Ctrl-C.

**Lock timeout: none.** The repair lock is an operating system file lock (`flock`) on `.umwayi/goal.repair.lock`. It does not expire. The system releases it when the umwayi process that holds it ends, also after a crash or a kill. The file stays on disk and that is normal: a file with no holder locks nothing.

The nearest time limit is the repair try of the loop: 120 seconds (`REPAIR_S` in `umwayi/goalloop.py`). It cuts off the work of a try. It is not a timeout of the lock, and not every holder runs under it (`goal sync` also takes this lock).

So a lock is "stale" only when a process that still runs holds it and makes no progress. The signs are a line that does not go away: `another umwayi goal repair holds the repair lock`, or `Main merge waits` or `Publish merge waits` with `a goal run or another goal command holds a goal lock`. The last two lines also appear for other goal locks, so check who holds this one.

**Operator action: stop the process that holds the lock.**

1. In the root, run `lsof .umwayi/goal.repair.lock`. It lists the processes that have the file open. No output means that no process holds the lock, so there is nothing to clear.
2. Check that the listed process is an umwayi command that makes no progress. A repair that still works is not stale.
3. Stop it: press Ctrl-C in its terminal, or run `kill <pid>`. Use `kill -9 <pid>` only if it does not end.
4. Check that nothing it started is still running, such as the merge tool, a test or a helper. These run in their own process groups, do not hold the lock, and can outlive a killed parent.
5. Run step 1 again. Then start the loop again if you stopped it.

**Never delete the lock file.** The old process would keep its lock on the deleted file, the next repair would lock a new file, and two repairs could run at once.

After the clear, read `queue.md`. If the loop ended during a fix try of a conflict, it does not start a second try. It adds a row and asks you.

## What this note does not prove

- That a window of 2 raises throughput. It shows the owner's idle time shrinks only if builds are slower than reviews. A measured run with `review_window: 2` is needed first.
- That the catch-up merge is safe for a task that conflicts in code, not only in generated files. Rule 7 stops and asks in that case, and no test here proves it picks the right resolution.
- That an out of order merge is rare. Rule 6 logs it and does nothing else.
- That two tasks can share one CI run. They cannot, and each pull request runs its own.
- That the guide's plan order is the right review order. Position is the order of entering review, not of value.

## Build order

1. Rule 2 (the setting), rule 1 (the field and the status line), rule 9 (the reserved value). Read and write state only. Tests with a planted fault each.
2. Rules 3 and 8 (the start gate reads the window, the worktree base, the age line).
3. Rules 4 and 5 (the failure paths).
4. Rule 7 (the catch-up merge call) and rule 6 (the check and the logbook entry). The code that calls `gh` stops for the owner.
5. Rule 10 follows the lock scope of the G-0233 note.

## Decisions log

- 2026-12-11 (owner, relayed by the guide as G-0241): design note first, docs only, one pull request, no build.
- 2026-12-11 (this note): task 2 builds from main, not on a stack; the window is an owner setting that defaults to 1; the order is strict only.
- 2026-12-12 (G-0149 T-02): the repair lock is per root and follows rule 10. One repair lane per root covers every goal of that root. Test: `tests/test_repair_lock_scope.py`.

## Open questions

- **Q-r1.** Open the draft of position 2 at once or only after position 1 merges? Recommendation: after it merges. An early draft is a pull request the owner may review by mistake, and the loop already refuses to publish while one is open.
- **Q-r2.** Should the window count tasks of different goals? Recommendation: yes, per root, so the review order is one list and the owner reads one queue.
- **Q-r3.** Is a window of 3 ever wanted? Recommendation: no. Each added position adds a catch-up merge and a longer wait, and the setting refuses 3 until a measured run shows two is too few.
- **Q-r4.** Who resolves a conflict that is not add-only? Recommendation: the owner, through one queue row, as now. The loop never guesses code.
- **Q-r5.** Should `merged out of order` stop the loop? Recommendation: no. It writes the entry and one queue row, and keeps going, since the owner did it on purpose.
