# Research behind G-0682d (goals form pull requests, a red main becomes a gap row)

## Purpose

Show which proven systems the two changes copy. Rule: a slipped error is found and queued by the system, not by a person who notices it.

## Current state

| Change | Proven idea copied | Source |
| --- | --- | --- |
| One pull request per goal is the default for a project that holds a `main-goal.md` (`goalcombine.pr_per_goal`); an explicit `pr_per_goal: false` stays false | A merge queue groups changes and lands each group in order, tested against the base plus the groups ahead. | https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/merging-a-pull-request-with-a-merge-queue |
| Tasks of one goal merge in plan order on the goal branch, each checked as if the ones before had landed (`umwayi/goalgate.py`, already built in G-0569) | Zuul's dependent pipeline tests each change on top of the changes ahead of it and merges as if tested one at a time. | https://zuul-ci.org/docs/zuul/latest/gating.html |
| `umwayi/mainwatch.py` reads the CI of the newest commits of `main` once per slice, walks the red commits back to the last green one, and queues one gap row for the oldest red commit | The Chromium sheriff keeps main green, finds the culprit change, reverts it first and relands with the fix. SafeRevert and culprit finding research: find the culprit after a change landed, then revert. | https://chromium.googlesource.com/chromium/src/+/0a98c2e84fd83c050532f12f105b57bf06f09dda/docs/sheriff.md, https://hackthology.com/saferevert-when-can-breaking-changes-be-automatically-reverted.html, https://hackthology.com/pdfs/icst-2024.pdf |
| The walk follows the first parent list of main (the merge list), not every commit | IREE's bisect tool uses `--first-parent` so merge commits do not blame an innocent commit. | https://opensecura.googlesource.com/3p/openxla/iree/+show/415a0f6a15052dbfa1c29ec4e36876770c9b9240/build_tools/pkgci/bisect/README.md |
| A red head must be seen at two reads before a row is queued | A flake or a late run is not a break; the Zuul gate and sheriff rotations both re-check before a revert. | https://zuul-ci.org/docs/zuul/latest/gating.html |

## Decisions log

- 2026-12-25: the default is read from the root: no setting in `autonomy.yaml` plus a `main-goal.md` means one pull request per goal. A root without a main goal stays per task, so older tests and plain roots keep their shape. The owner file `autonomy.yaml` is not changed.
- 2026-12-25 (first pass, replaced by the next entry): unrelated goals do not publish in parallel. The gate proves ordered merging of the tasks of ONE goal on one goal branch (`tests/test_g0569_gate.py`) and parallel builds (`tests/test_g0577_parallel_proof.py`). Nothing proves several goal pull requests safe against each other (no gate tests goal branch B on top of goal branch A). The rule one open pull request at a time (`docs/goals.md`) stays.
- 2026-12-25: unrelated goals now DO publish in parallel when their file sets are disjoint (`goalfiles.parallel_blocker`, called from `goalloop._parallel_ok` in the combine step): same file overlap test as tasks (a folder entry covers what is under it), shared-by-right files do not count, an unknown plan, an order_map pair (one goal reads what the other changes) or any pull request that is not a goal branch holds the goal back, at most 4 open. This supersedes the earlier no-parallel decision above, as the owner flow asks. Merge order stays with the existing merge steps and the gate; the line is `Combine parallel: goal G is published beside pull request #N of goal H: the two goals share no file and neither waits for the other`. Only the combine step lifts the hold; the per task publish and the goal root mode keep one at a time.
- 2026-12-25: flake guard: the culprit's own runs must have failed a workflow that failed on the head. The CI read gives workflow names (`goalci.read_runs`), not test names, so the guard is per workflow; a finer guard would need the job log read. The two reads rule stays.
- 2026-12-25: mainwatch writes a gap row and one fixed line only. A revert is a git command; the revert pull request is a goal the loop builds from the row.
- 2026-12-25: the row title carries the pull request number, the goal id when the merge message has one, and the failed workflow name. No new cause word was added to `gapfeed`: the row is its own kind of title, as `feed_cost` is.

## Open questions

- Merge order of parallel goal pull requests by goal number is not enforced by new code; the existing merge step and behind-main gate apply. Stacked pull requests across goals (goal B built on the tip of goal A, merged in order) would need a cross goal gate. Not built: no test proves it safe.
- The culprit is the oldest red commit of the red run. A flake that failed one older commit is named wrongly. A job level read (which test failed) would sharpen it.
