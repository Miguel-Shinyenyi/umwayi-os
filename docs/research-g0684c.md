# Research for G-0684c (guide row G-0395, asks 6 and 7)

## Purpose

Ask 6: `advance_module` rewrites `main-goal.md` and prunes backups. Prove the backup is written and checked before the rewrite, that unsaved work is never cleared, and that the prune touches only old main goal backups. Ask 7: show the code that checks a worktree is clean or saved before `remove_idle`, `sweep_idle` and `free_worktrees` remove it, and prove it with real git. Line numbers are those of this branch, read on 2026-12-26. Tests: `tests/test_g0684c_saved_before_removed.py`.

## Current state

### Ask 6: advance_module

- Before this change the backup was written with `write_bytes` and never read back, the prune ran before the tree reset (so a refusal after it had already deleted old backups), and the prune globbed `*-main-goal.md`, which also matched a stranger such as `notes-main-goal.md`. A stranger sorting last also pushed real backups out of the keep count. No check looked at task trees for unsaved changes.
- Now (`deploy/maingoal.py:452`): `_unsaved_trees` (`deploy/maingoal.py:434`) refuses first when any worktree under the fixed worktree root fails `goalgit.clean_status` (`umwayi/goalgit.py:1143`). Then the file is copied and read back (`deploy/maingoal.py:486`), and a failed write or a different copy refuses with one fixed line (`deploy/maingoal.py:490`). Then `growtools.fresh_backup_and_reset` backs up the tree and grow state, now also read back (`umwayi/growtools.py:321`), and only then clears. Then `atomic_write` rewrites the file, and last `_prune_module_backups` (`deploy/maingoal.py:443`) runs.
- The fixed lines are `ADVANCE_LINES["refused"]` with the reason `a task tree holds unsaved changes`, `the backup could not be written`, `the backup does not match` or `the tree is busy or could not be saved`. A refusal leaves `main-goal.md` and the tree as they were.
- Open task rows of the module and an open leaf already stop the move in `_module_done` (`deploy/maingoal.py:411`). A busy tree node stops the reset in `fresh_backup_and_reset` (`umwayi/growtools.py:306`).
- The prune counts and deletes only names that fully match `\d{8}T\d{6}Z-main-goal.md`, never a link, never a folder, never `newest`. If the new stamp sorts below ten others (a clock that went back), it is kept and the folder holds ten plus it.

### Ask 7: removal of worktrees

- The check that a tree is clean before git removes it: `_remove_clean` calls `clean_status(root, path, clear=True)` and returns `not clean` otherwise (`umwayi/goalgit.py:1377`), then `worktree remove` without force (`umwayi/goalgit.py:1383`). Only the loop's own noise files (`.umwayi`, caches) may be deleted by `clean_status`.
- `remove_idle` (`umwayi/goalgit.py:1458`) never saves. It refuses a dirty tree (`not clean`). It first calls the new `own_head` (`umwayi/goalgit.py:1443`): a tree on another branch, or a head the task branch does not hold, is not the task's own and stays. A detached head counts only when `branch_has_tip` says the task branch holds it.
- The save path is `goalworktree.set_aside` (`umwayi/goalworktree.py:181`): patch and untracked files are written, now read back byte for byte (`umwayi/goalworktree.py:224`, `:227`), and only then `shutil.rmtree`. Any failure returns `''` and nothing is removed.
- Gaps found and fixed. (1) `set_aside` had no branch check, so `sweep_idle` removed a dirty tree that had another goal's branch checked out (the patch is not that branch's commits) and a dirty detached tree with a commit the branch lacks, losing the commit. It now starts with `own_head` (`umwayi/goalworktree.py:190`). (2) The read back compared sizes only. (3) `sweep_idle` probed the task lock and then released it before removal; it now holds `gs.task_lock` for the whole removal and re-reads the state under it (`umwayi/goalrun.py:7655`). `free_worktrees` calls `reclaim_worktrees` (clean tree at the branch tip, state failed, stopped or needs owner, task free) and then `sweep_idle`, so it inherits both.

## Decisions log

- D1: copy, read back, compare, and refuse on a difference before the rewrite. Source: write to a temporary file, re-read it and compare its SHA-256 before the rename [arXiv 2604.10842](https://arxiv.org/pdf/2604.10842).
- D2: refuse to remove a tree git calls unclean, and never force. Source: `git worktree remove` removes only clean worktrees, unclean ones need `--force` [git-worktree](https://git-scm.com/docs/git-worktree/2.48.0).
- D3: prune by sorted stamped names with a fixed keep count, only for names of our own pattern, and keep the newest. Source: logrotate sorts rotated file names to decide which are older and removes by count [logrotate.conf(5)](https://www.man7.org/linux/man-pages/man5/logrotate.conf.5.html). The search did not show a "never the newest" rule, so that part is our own guard.
- D4: hold the task lock while a tree goes. Source: the same flock rule as `task_lock` (one holder, kernel frees it) [flock(2)](https://man7.org/linux/man-pages/man2/flock.2.html), not searched separately.
- D5: backup order is check, copy, verify, clear, rewrite, prune. Source: D1.

## Open questions

- Should `fresh_backup_and_reset` (used by `--fresh`) also refuse on unsaved task trees? Only `advance_module` does now.
- Should an unsaved tree be saved by `advance_module` itself (through `set_aside`) instead of refusing? It refuses, and the sweep saves it later.
- A backup kept beyond ten when the clock goes back is rare. Say if ten exactly is wanted.
