# Research G-0692a: a dirty task tree must not loop for ever

## Purpose

The Modal run e2e35 (log lines 1062-1125) showed G-M0126 and G-M0128 restarting a fix try every 20 s, at least three times each. A builder was refused a tool (`tool_blocked_by_rule`) or ended nonzero and left an edit in the task tree. Each next try found the tree dirty, said `NOT counted (worktree_not_clean)` and started again. No try was counted, so no cap ended it. The same log printed the Audit line twice at the same second. Check: `tests/test_g0692a_dirty_restart.py`.

## Current state

- `_FixRun.step_worktree_preconditions` (`umwayi/goalrun.py`) sends a dirty tree to `set_aside_dirty`. That saved the edits only when the failed try had the reason `scope` or `outcome` (`SET_ASIDE_REASONS`). A task failed for `builder` (a refused tool, a nonzero exit) fell through to `finish("worktree_not_clean")`, which is a refusal before the start: no state change, no `fix_try` event.
- `goal.py` prints `Fix try ... was NOT counted (worktree_not_clean). It starts again by itself.` for such a refusal in shadow mode. The loop then asks again. Nothing bounded this path (`NO_CHANGE_FREE` bounds only the no change path).
- The Audit line: `goalloop._audit` kept its once-per-run flag in the lane's own `st.said`, which two lanes (two processes of one slice) do not share. The log shows one `NOT counted (tool_blocked_by_rule)` line only (line 1066), so that part of the report is the Audit line alone.

## Decisions log

- The task's own leftover edits are saved first: `SET_ASIDE_REASONS` now also holds `builder`, `timeout`, `budget`, `stalled`, `looping`, `readonly` (reasons where a builder ran). In shadow mode every failed reason counts (`set_aside_wanted`, `gapfeed.shadow_on_root`). The save is the existing `goalworktree.set_aside` (patch plus a folder of untracked files beside the task file, `T-01.outside*.patch`). It refuses a tree on another branch, so a stranger's folder or another goal's tree still stops. The tree is then made again from the task tip and the try runs and counts.
- Remaining refusals are bounded: `NOT_CLEAN_FREE = 3` restarts in a row at `worktree_not_clean` are free, each writes one `not_clean_free` event (`umwayi/goallog.py`) and one fixed line. The next one is written as a failed try (cause `tree_not_clean`), so the cap of three fix tries ends the loop. The count is read from the task's own log since its last `fix_try` event (`not_clean_streak`). Nothing in the tree is deleted. At the cap the task goes `failed` to `running` to `needs owner (fix_cap)` with the same two entries a started try writes (the table `FIX_TRANSITIONS` is pinned and stays as it is). Source: a bounded retry, then the job fails: https://kubernetes.io/docs/concepts/workloads/controllers/job/#pod-backoff-failure-policy
- Save before clearing: https://git-scm.com/docs/git-stash (the work goes aside first, then the tree is clean).
- The Audit line goes through `saidmemo.once` (key `audit`), the file the loops of one slice share, as the other fixed lines do. A plain run keeps its bytes. Source for one shared claim file across workers: https://kubernetes.io/docs/concepts/architecture/leases/
- The sources were not fetched by this builder (no web tool in the run); the URLs are the pages named in earlier research files.

## Open questions

- After the cap the owner (or the panel) sees `fix_cap` with the cause `tree_not_clean` in the last try. Should the gap row say that the tree held unsaved edits that could not be saved (size limits of `goalworktree.set_aside`)? Wording only; not changed.
