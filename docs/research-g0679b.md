# Research for G-0679b (close RB5 and RB12 of goal creation)

## Purpose

G-0677s built `rowpass.run_batch`, a bounded parallel planner, and G-0678 wired only `rowpass.batch` (the file overlap filter). Nothing called `run_batch`. This closes the loop: no dead code stays, a folder entry covers the files under it, and the two counts that were not pinned are pinned. The search used the free `deploy.websearch` tool. One item was stored with `umwayi/research.py` append (R-0001, temporary store).

## Current state

| Question | Choice | Sources (https) | Verdict |
| --- | --- | --- | --- |
| Keep a parallel planner? | No. `run_batch` and its test are removed. Planning stays one run per root | https://github.com/kubernetes-primitives/k8s-watch-mechanics/blob/main/docs/workqueue-mechanics.md and https://viveksb.dev/notes/2026/03/kubernetes-workqueue-concurrent-reconciling/ | Workers may take different keys at once, but one key is never held by two workers. Here the key that serializes is the root: `goalrun.plan_lock` (G-0120) and `.umwayi/run.lock` allow one planning run per root. A parallel planner would need a lock per goal and per helper, which is not shown safe |
| What of the batch is used? | `rowpass.batch` (which rows go in one pass) and `rowpass.pass_line`, called by `goalloop._row_batch` | same | The rows of a pass are planned one after the other by `_fill_ready` |
| Folder entries | A folder entry (trailing slash) in a busy plan covers the files under it, and the other way round | same rule as `goalrun._covers` | `rowpass.batch` had compared exact paths only, so a row on `umwayi/goal.py` was taken beside a busy `umwayi/` |

## Decisions log

- 2026-12-25 (G-0679b): `run_batch` is dropped, not wired. It can only be used where planning needs no plan lock and no helper lock, and no such part exists: the plan step is the one part that holds both. The planning calls stay sequential. Check: `tests/test_g0679b_close.py` `test_there_is_no_parallel_planner`.
- 2026-12-25 (G-0679b): `rowpass._covers` copies the rule of `goalrun._covers` (rowpass stays pure and imports nothing). Check: `test_a_folder_entry_covers_the_files_under_it`.
- 2026-12-25 (G-0679b): the old test `test_next_row_leaves_out_the_skipped_rows` only asserted an empty dict. The real check now runs `goal._next_row` with `_BATCH_SKIP` set and asserts that skipped rows are not returned and the others are. Check: `NextRowSkip`.
- 2026-12-25 (G-0679b, RB12): `ReadyCountLeavesOutFileStuck` asserts that a goal whose files wait on a busy goal is left out of `_runnable_goal_count` and `_ready_total`, and is counted again when the holder has merged (no busy task).

## Open questions

- Would planning of rows that share no file be safe in parallel once each goal has its own helper lock? Only a run of the whole system can show it.

Links: [panel.md](panel.md), [goals.md](goals.md), [research-g0678.md](research-g0678.md).
