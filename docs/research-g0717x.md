# Research G-0717x: green, accepted pull requests merge first (e2e44)

## Purpose

Close E44-30 and E44-31 and the owner order of 2026-12-27: remove the 20 matching rows rule when the panel agrees, merge green pull requests first, and have a watcher tell the merge step at once. In e2e44 the pull request 584 was green and both judges accepted its head, and nothing merged it. Where in the flow: panel chat -> main goal -> modules -> goals -> tasks merged in order -> goals form pull requests. The fault sits at the last step, the merge by the panel. The fix makes the merge, and the call to it, automatic.

## Current state

Real sources, fetched 2026-12-27:

- GitHub merge queue docs, https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue : "GitHub will merge all these changes into the `base_branch`" once the required checks of the group succeed. Emulated: a change merges when its checks pass and it has its approval, with no one looking again. Not emulated: grouping and speculative merge branches.
- Zuul gating, https://zuul-ci.org/docs/zuul/latest/gating.html : "If they do succeed, they can all be merged." Emulated: the gate is the checks plus the approval, not a count of earlier runs.
- Mergify merge queue (https://mergify.com/docs/merge-queue): unfetched, the page answered 404. Bors: unfetched. Both are named only as the same "merge when green" pattern; nothing was taken from them.

What was built: `panelstep.rows_waived` (the count is waived on two accepts, green, clean), `Driver.merge_watch` and `merge_green_first` with `umwayi/mergewatch.py`, `Driver.off_vote_clock` (CI wait and merge step are not vote time), the line for a project with `panel_merges` off.

## Decisions log

- 2026-12-27: the count of rows is waived for a merge only. Plans and answers keep `panel_after`, as the owner order names the merge.
- The never list, the checks, the owner's Yes rule `goal_merge`, the veto window, the backup and the kill switch are unchanged. `umwayi/panel.py` needed no change.
- `deploy/projects.json` is an owner file. The owner ordered `"panel_merges": true` for `self` on 2026-12-27, so this pull request sets it. For a project without the key the watcher prints a line instead.
- The watcher reads GitHub only through the driver's helpers; `umwayi/mergewatch.py` has no network and no process.

## Open questions

- Decided by the owner on 2026-12-27: `"panel_merges": true` is set for `self`. The owner's `goal_merge` Yes rule (`owner-lets-panel-merge`, docs, tests and code) is in the owner copy of `rules.yaml`; the Modal copy needs a new seed.
- Should the owner's Yes rule for `goal_merge` stay a per class rule? Recommendation: keep it. It is the one human gate left, and it costs one entry in `rules.yaml`.
