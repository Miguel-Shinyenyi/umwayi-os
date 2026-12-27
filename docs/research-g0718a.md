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
- Still reading the line (not in this lane's three paths, pinned by older tests, owner to decide): `shadow.own_pr_word` for `own_pr_pass`, and the outside pull request notice in `Driver.merge_outside`/`outside_pass`. The text of `docs/panel.md` line 55 and 190 and `docs/goals.md` line 45 describes them.
- `commit_in_scope` ends the try as `tree_not_clean` with a line naming the count above 200 paths; it never adds the whole tree.
- `repair_corrupt` renames only one plain named folder in the platform's session directory: no link on the way, no separator, no dot name.

## Open questions

- Should `own_pr_word` and the outside pull request notice stop reading `Owner stop: yes` too? Recommendation: yes, in the same way, because the order says shadow mode has no owner stop pull requests; it needs a test update in the older modules.
