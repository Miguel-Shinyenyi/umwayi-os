# Research G-0702a: free restarts, conflicts in a fix try, outside patches (E36-09, E36-04, E36-10)

## Purpose

Three faults of the Modal run e2e36 in `umwayi/goalrun.py`. E36-09: a fix try that ends for an uncounted cause starts again by itself without end. E36-04: `tools.merge_main` exit 3 `merge_conflict` inside a fix try goes to nobody. E36-10: a dirty tree at each restart saves outside patches, and a refused saved patch names no file.

Flow position: fix try handles what slips (after tasks build and merge in order). Shadow mode has no person, so each fix ends in a counted try, a builder, or a terminal cap.

## Current state

- Before: only `no_commit` (`NO_CHANGE_FREE`) and `worktree_not_clean` (`NOT_CLEAN_FREE`) were bounded. Other uncounted ends (already_done, tool_blocked_by_rule, check_unclear, main_behind_origin) had no bound.
- Before: `conflict_case` accepted only `type(self) is _Run`, so a fix try (`_FixRun`) never routed a conflict to `resolve_conflict_here`.
- Before: `goalpatch` returned the bare word `path_refused`; `goalworktree.set_aside` made a new patch for the same dirty state each time (cap `OUTSIDE_TRIES = 5`).

## Decisions log

1. E36-09: one ledger. `run_fix_try` wraps the try. An end with no `fix_try` event and a cause not in `FREE_NOT_RESTARTS` writes one `free_restart` event (`umwayi/goallog.py`) and says `free restarts N of 3 (CAUSE), this try is not counted.` The caller waits 10, 20, 40 s (`FREE_WAIT_S`, doubling). The next end is a failed try with that cause (`end_as_failed_try`, shared with `bound_not_clean`), so `MAX_TRIES` ends the loop; line `free restarts 3 of 3 (CAUSE), this try is counted.` Emulated: Kubernetes Job back-off limit and doubling delay. Source https://kubernetes.io/docs/concepts/workloads/controllers/job/ (fetched): "The `.spec.backoffLimit` is set by default to 6" and "exponential back-off delay (10s, 20s, 40s ...) capped at ten minutes". Not emulated: the ten minute cap (our wait never passes 40 s). Task not in `failed` state: the failed `fix_try` event is written without a state move.
2. E36-04: `conflict_case` now accepts `_FixRun` too (`_MergeRun` is the resolution itself and stays out). The clause that keeps a shadow conflict from a builder (root behind origin, tree not clean) is said once per run. Source https://zuul-ci.org/docs/zuul/latest/gating.html (fetched): "changes that were expecting it to succeed are re-tested without the failed change." Emulated in part: the conflict goes to a fresh builder on the task branch, not to a person. The live clause could not be reproduced here (no e2e36 root); the new line names it on the next run.
3. E36-10: `goalpatch.Reason` (a `str` equal to the old word) carries the file and cause; the line reads `(path_refused: FILE, CAUSE)`. `set_aside` names an earlier saved set that holds the same diff and the same untracked bytes instead of writing outside-N again; five distinct sets are still the cap. A dirty file outside the task gets one line `scope: file X is outside the task. Kept only as evidence in PATCH; not put back into the tree.` Source https://git-scm.com/docs/git-worktree (fetched): "Only clean worktrees (no untracked files and no modification in tracked files) can be removed." Emulated: every try starts from a clean checkout; the diff is evidence. The whole-reuse refusal stays (pinned by tests, a guard).

## Open questions

- Who writes the dirty files between tries is still not named: the log holds no writer. The scope line and the builder named in each `fix_try` event are the trail for the next run.
- A fix try of a task in review (CI fix) that ends uncounted gets the ledger event and a failed `fix_try` at the fourth end, but no move to `needs owner` (the pinned table allows it only from `failed`).
- `units.yaml` (owner file): a restart reserves the declared UU. No change made; ask the owner if a lower reservation per free restart is wanted.
