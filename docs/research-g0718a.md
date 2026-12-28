# Research G-0718a: the review of pull request 585 (guide G-0412)

## Purpose

Answer the six notes of the guide's review of pull request 585: the accept binds to the head that merges, one set of gates for every merge path, the `Owner stop: yes` line, the protected path refusal, the 200 path bound of the supervisor commit, the session repair and the status log archive.

## Current state

Real sources, fetched 2026-12-27:

- GitHub merge queue docs, https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue : "A merge queue will wait for required checks to be reported before it can proceed with merging." Emulated: the merge step names the judged head (`gh pr merge --match-head-commit`), and a head that moved is not merged.
- Zuul gating, https://zuul-ci.org/docs/zuul/latest/gating.html : "However, if one fails, then changes that were expecting it to succeed are re-tested without the failed change." Emulated: a changed head is judged again; the old accept is not carried to it. Not emulated: speculative merging of several pull requests (umwayi-os has one open pull request at a time).

What was found: the accept was already bound to the head in `panelstep.finish` (head_moved) and by `--match-head-commit`. One gap: in `panelstep.merge` the facts and the head were read in two calls. A push between them gave a head that the judged diff did not belong to, and the veto window then kept the new head. It now ends as `head_moved`.

## Decisions log

- 2026-12-27, owner order: there are no owner stop pull requests in shadow mode. A decision is an open question; once the owner approves it, the panel's verdicts decide. So the watcher no longer reads the body line `Owner stop: yes`. The merge step and `merge_green_first` never read it. The line is a convention for pull requests an outside builder hands to the guide, not a gate for umwayi-os in shadow mode.
- Nothing reads the line any more (owner order, second part): `shadow.own_pr_word` no longer returns `stay`, so `own_pr_pass` asks a pull request with the line like any other; `Driver.judge_outside` no longer sends an outside pull request to the owner for it and judges it (the notice, its state file and `_outside_asked` are removed; no other reason was in that block); `goalpr.stop_first`, `guard_paths` and `changed_paths` are removed, so umwayi's own pull request for a guard file carries no such first line. No open question row can be pointed at from the pull request text (the row of an owner file write is made at plan time with the goal and task, not at the pull request), so no line is written. The three doc lines (`docs/panel.md` 55 and 190, `docs/goals.md` 45) now say it is a convention for outside builders. The fixed template line three of umwayi's pull request body (`Owner stop: yes. umwayi-os opened this pull request itself`) and the CI scan `tools/pr_story` (every code pull request of this repository needs that line) are unchanged: they are text for the human reader and for the repository's own CI, not read by the panel.
- `commit_in_scope` ends the try as `tree_not_clean` with a line naming the count above 200 paths; it never adds the whole tree.
- `repair_corrupt` renames only one plain named folder in the platform's session directory: no link on the way, no separator, no dot name.

## Open questions

- Should the fixed template line three and the `tools/pr_story` scan change too? Recommendation: leave them; they do not gate a merge.
