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

Test: `tests/test_g0569_gate.py`.

## Decisions log

- 2026-12-24: the gate stops at the first conflict or failed check and keeps what is before it. Only tasks that share plan files with the stopped task restart. The check after each merge stays even for disjoint files, since a silent break between files shows only there.
- 2026-12-24: the state table gains `in review` to `queued` with the reasons `gate_conflict`, `gate_failed` and `restack_conflict`.
- 2026-12-24: the check cost is bounded: the merged task's checks only (`gate: full` for all), and a tree that already passed is not checked again.

## Open questions

- The field `restack_wanted` is written by G-0568 (a fix try that moves a task tip). Until it lands no task carries it and `restack` does nothing.
- A requeued task restarts on its old branch. Whether it should restart from a fresh base is for the start rule of G-0563.
- Not run on Modal.
