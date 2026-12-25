# Research for G-0678 (wire the row batch, absorb with no README)

## Purpose

G-0677s built `umwayi/rowpass.py` (a batch of waiting queue rows) and `absorb.absorb_if_due`, but nothing called them. This wires both. Automation first: the batch needs no person, and says one fixed line per pass. The search used the free `deploy.websearch` tool; one item was stored with `umwayi/research.py` append (topic `kubernetes workqueue serialize planning per subsystem`, R-0001) in a temporary store.

## Current state

| Question | Choice | Sources (https) | Verdict |
| --- | --- | --- | --- |
| Plan the rows of a batch at the same time? | No. The rows of a batch are planned one after the other in the same pass | https://www.golinuxcloud.com/controller-runtime-performance-tuning/ and https://viveksb.dev/notes/2026/03/kubernetes-workqueue-concurrent-reconciling/ | Confirms. Workers may take different keys at once, but work that must never touch one external resource together is served by one worker for that subsystem. Here the subsystem is the root and its helper |
| Which rows go together? | Rows that share no counted file (`goalfiles.counted`) with a row taken before, nor with a running or in review task of another goal (`goalfiles.busy_files`) | https://viveksb.dev/notes/2026/03/kubernetes-workqueue-concurrent-reconciling/ | Confirms. A key is held by one worker, other keys go on |

## Decisions log

- 2026-12-25 (G-0678): the plan lock is not made one lock per goal id. What the code says: `goalrun.plan_lock` is one flock per root, taken by `goal start` for the whole planning run (G-0120), and `goalsync` takes it so no planning helper reads the root while main moves under it. The helper itself holds `.umwayi/run.lock`, so two helpers of one root never run at once (docs/goals.md, three locks). Disjoint files do not remove either reason, so parallel planning is not shown safe. The batch plans its rows sequentially in one pass: `goalloop._fill_ready` calls `_row_batch`, which takes the rows in `goal._next_row` order, applies `rowpass.batch` with the cap `_max_ready_plans`, says `rowpass.pass_line`, and leaves the waiting rows out of `goal._next_row` for that fill (`goal._BATCH_SKIP`). This removes the one row per pass pace; it does not add a second planning run.
- 2026-12-25 (G-0678): rows of the batch are counted with the files of a gap row (the packet of its task). A row with no known files shares nothing and is taken. The file notion is the one of `goalfiles` that the plan lane (`goalloop._file_stuck`, G-0677t) also reads: `_file_stuck` looks at approved goals with a queued task, the batch looks at queue rows with no goal in work, so a row is in one set or the other and is not counted twice. The busy files are the same call, `goalfiles.busy_files(root, None)`.
- 2026-12-25 (G-0678): `deploy/driver.py` `shadow_flow` calls `absorb.absorb_if_due` in place of the README test. `absorb.due` never overwrites a `main-goal.md` or a draft, and the old branch ran only when no draft existed, so the never overwrite rule holds. One line says why it started.

## Open questions

- Would planning of rows that share no file and no helper turn be safe in parallel once each goal has its own helper lock? Only a run of the whole system can show it.

Links: [panel.md](panel.md), [goals.md](goals.md).
