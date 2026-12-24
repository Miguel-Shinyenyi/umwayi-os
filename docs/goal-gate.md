# The gate of a combined goal

## Purpose

Owner order 2026-12-24. Tasks of one goal build side by side, but they must land in order and each landing must keep the checks green. This page says how `umwayi/goalgate.py` does it. Model: Zuul dependent pipeline, GitHub merge queue, Uber SubmitQueue.

## Current state

A goal with `pr: goal` is combined when every task is in review. Owner order 2026-12-24: the combine is a serialized gate (Zuul dependent pipeline, GitHub merge queue, Uber SubmitQueue), `umwayi/goalgate.py`.

- **Each merge is checked.** The task branches merge onto `umwayi/g-NNNN` in plan order. After each merge the declared checks run in a worktree of the goal branch, through the tester the combined-tip recheck uses. By default the checks of the merged task run. A goal whose text holds the line `gate: full` runs the checks of every task merged so far. A tree that already passed the same checks is not checked again (`.umwayi/gate-cache.json`, a private list of hashes).
- **A stop keeps what is before it.** A merge conflict or a failed check at task N leaves the tasks before N merged. N, and every later task that shares a plan file with N or with a task already restarted, go back to `queued` with the reason `gate_conflict` or `gate_failed`. A later task that shares no file keeps its branch and its result. One fixed line: `Gate: goal G stopped at task T (cause): tasks before it are kept`. The next combine goes on from the goal branch and skips the tasks it already holds.
- **Disjoint files do not skip the gate.** Disjointness only chooses who restarts. A silent break between files that do not overlap shows in the check after each merge.
- **Restack.** A task whose tip moved names its dependants in `restack_wanted`. Each dependant in review gets the new tip merged into its branch in plan order, through the git names of `goalgit.py`. The first conflict sends that task back to `queued` with `restack_conflict`.
- **Not run** for a goal that is not combined.

### Lock order (G-0571, guide review G-0382 point 2)

Every flock is taken with `LOCK_NB`: a held lock raises `GoalLockBusy` at once and the step tries again at its next pass. The one wait is the shared take of the publish lock, and `waited_goal_lock` (100 tries of 0.1 s). So no cycle of waiting exists. A step can only lose, never deadlock. Order, outer to inner:

| Lock | Mode | Taken by | Longest hold |
|---|---|---|---|
| publish lock (`goal.publish.lock`) | shared by `publishing`; alone by `take_main_idle` | publish of each task; the idle update | one publish; one idle update (git's time limit) |
| repair lock (`goal.repair.lock`) | alone | repair of a branch, main merge, passed fix try publish; `take_main_idle` | one repair (builder 900 s, merge 3600 s) |
| run lock (`goal.run.lock`) | shared by task runs, fix tries and repairs; alone by `take_main` | `supervise`, `task_try_locks`, `take_main`, probes | one task run or one try (their time limits) |
| plan lock | alone | planning run; `take_main` inside the run lock | one planning run |
| task lock (`task-G-T.lock`) | alone | `supervise`, `task_try_locks` | as the run it covers |
| goal branch lock (`goal-G.branch.lock`) | alone | combine step of `publish` (restack and combine only); a fix try on the goal branch | one combine; one fix try |
| goal lock (`goal.lock`) | alone | one record write | a moment; waited 10 s at most |

Paths that take them: `supervise` is run shared, then task. `task_try_locks` is run shared, then task (`goalloop._repair_locks` adds the repair lock first; `goalci` adds the goal branch lock last). `take_main` is run alone, then plan. `publish` takes the goal branch lock only around restack and combine, and lets it go before `recheck_loop`, because a fix try of the recheck takes the same lock itself (a flock of the same process on a second descriptor would be refused).

Three ways to lose, and the longest wait:

1. **Writer preference starves readers.** A loop whose `take_main` is busy writes `goal.run.want`, and no new shared holder (task run, fix try) starts while it is fresh. The loop wrote it again at every pass, so a planning run or a helper run that no task run can end kept it fresh without end. Found and fixed in G-0571: the wish counts for at most `RUN_WANT_MAX_S` (600 s) from its first write. Then the loop stops renewing it, it goes stale after `RUN_WANT_S` (90 s), readers start, and a later wish begins a new period. Longest block: 600 s, then a window of at least 90 s.
2. **Fix try against `take_main`.** A fix try holds the run lock shared for its whole try, so `take_main` (alone) says busy and main is not updated meanwhile. A fix try does not call `want_run`. The try ends at its time limit and the next pass updates main. Newer shared holders are held back only by the wish of case 1. The timeout outcome of the try is `repair_timeout`; the loop goes on.
3. **Goal branch lock against the publish recheck.** A fix try on the goal branch holds the lock for its try. Meanwhile `publish` returns `busy` before anything runs, the goal stays as it is, and the next pass asks again. A stream of such tries could delay a publish, each one bounded by its fix cap. `publish` holds the lock only for restack and combine, so the recheck's own fix try never meets its own lock.

At every timeout the step records nothing, writes nothing, and the next pass tries again.

Tests: `tests/test_g0569_gate.py`, `tests/test_g0571_locks.py`.

## Proof of parallel work

`tests/test_g0577_parallel_proof.py` (G-0577) runs the parallel work of PR 555 together once, with real git in a temp root. Each loop is a real process (a logbook write must run in the main thread). The fake builders meet at a rendezvous: each writes a start marker and waits for the marker of the builder it must overlap with. Builders that did not run side by side would time out and fail the task. No wall clock decides anything.

What it proves:

1. A goal of four tasks. T-01 and T-02 declare disjoint files and run at the same time. T-03 shares a file with T-01 and waits (`order`). Then T-03 and T-04 run side by side, each on the tip of the earlier task it overlaps.
2. A goal with files of its own starts beside a goal that has a finished task. A goal that shares a file with it waits and says the fixed line `waits: its files overlap goal`.
3. Two starts in the same instant against a goal budget for one task: exactly one starts (the G-0572 reservation).
4. A fix try of T-01 runs beside the builds of T-03 and T-04. After its tip moves, the task stacked on T-01 wants a restack, and the tasks with files of their own do not.
5. The combined goal passes the gate in plan order with the checks run after each merge, after the restack. A failed check of T-02 requeues T-02 and T-04 (its dependant) and keeps T-01 and T-03.

Bugs it found, both fixed in G-0577:

- `restack_wanted` was written only to tasks that already had a tip. A task that was still running when the fix try ended, built on the old tip of T-01, was never marked and the gate then met a conflict or a stale base. A running task is marked now.
- `restack_wanted` was written to every later built task, also those with files of their own. A restack then merged T-01 into a task that never stacked on it, and the gate stopped on `gate_conflict`. Only the tasks whose plan overlaps (`goalrun.stacked_on`, the rule of `stack_base_task`) are marked.

What it does not prove: no real helper ran (the helpers are fake processes), no Modal run, no real clock or network, no pull request. The check runner of the gate is a fake that answers pass or fail. The next Modal run is the first real look. A fake helper that does not take the `--run-id` of the supervisor is counted by agent, so two builders of one agent at once would over-count each other. `agent run` takes the id, and the proof's double does too.

## Decisions log

- 2026-12-24: the gate stops at the first conflict or failed check and keeps what is before it. Only tasks that share plan files with the stopped task restart. The check after each merge stays even for disjoint files, since a silent break between files shows only there.
- 2026-12-24: the state table gains `in review` to `queued` with the reasons `gate_conflict`, `gate_failed` and `restack_conflict`.
- 2026-12-24: the check cost is bounded: the merged task's checks only (`gate: full` for all), and a tree that already passed is not checked again.
- 2026-12-24 (G-0571): the wish for the root counts for at most 600 s from its first write, so a busy `take_main` that no run can clear does not block task runs and fix tries for ever.

## Open questions

- The field `restack_wanted` is written by G-0568 (a fix try that moves a task tip) and, since G-0577, only to the tasks stacked on it.
- A requeued task restarts on its old branch. Whether it should restart from a fresh base is for the start rule of G-0563.
- Not run on Modal.
