# A stopped builder keeps its work: a local wip branch on a budget stop

## Purpose

On 2026-11-26 two self-build tasks wrote real files and were then stopped before a commit: G-0006 T-01 ran out of its 150 UU cap after about 560 lines, and G-0007 T-01 was stopped as stalled. The supervisor fails a task with no commit, so the files stayed loose in a worktree that nobody may touch. This note says what happens today, gives options and recommends one. Docs only: nothing is built.

## Current state

- **A task needs a commit.** The scope check of a goal task reads a commit, a clean tree and the packet's files (`docs/goals.md`). A builder stopped for budget, a stall or a timeout has no commit, so the task is `failed` and the goal halts.
- **The files are kept, uncommitted.** The worktree of a failed task stays until the owner removes it (`git worktree remove`). Nothing names the files, and no branch holds them. In G-0006 and G-0007 the builder had written `umwayi/goalpush.py` and `tests/test_goalpush.py`; the work survived only because nobody cleaned the worktree.
- **A builder can commit early.** G-0008 shows it: the builder ran only the two named test modules and committed in 3 minutes. That depends on the plan's checks and on the builder, so it is not a guarantee.
- **The supervisor never pushes** (`umwayi/goalrun.py`), and any new git step must go through the fixed list of `umwayi/goalgit.py`.

### Options

1. **Commit on stop, to a local wip branch.** When a builder is stopped (budget, stall, timeout, a refused call that ends the run), the supervisor makes one commit of the files the packet lists (and the two task notes) on a branch `umwayi/g-NNNN-t-NN-wip`, with a fixed message, and writes one logbook entry with counts only. The task is still `failed`. The branch is never pushed and never accepted.
   For: no work is lost, and the owner can read it. Against: the supervisor writes a commit the builder did not choose; a half written file is committed; it is a change in `goalgit.py` and the supervisor, so an owner stop.
2. **Ask the builder to commit early.** The task card tells the builder to commit as soon as the named tests pass. For: nothing to build in the supervisor. Against: it does not help when the stop comes before the tests pass.
3. **Status quo.** The worktree stays, uncommitted.

### Recommendation

Option 1, with option 2 in the task card. The wip commit holds only the files the packet lists, never a guard file, never a path outside the worktree, and the fixed message says wip, not accepted. A wip branch is not a result: the task stays failed, the report names the branch, and nothing about it is pushed or merged by umwayi.

## Decisions log

- 2026-11-26 (the guide, G-0123 and B-0104 rows): a short design note on commit on stop; recommendation a local wip branch, never pushed.
- 2026-11-26 (this note): options and a recommendation; nothing built.

## Open questions

- **Q-w1.** Is a half written file worth a commit? Recommendation: yes, labelled wip; it costs nothing and shows what the builder did.
- **Q-w2.** Does the wip branch count against any budget or cap? Recommendation: no; it is a git write by the supervisor, with no helper run.
- **Q-w3.** Should the report print the wip branch name? Recommendation: yes, one line, so the owner finds the work.
