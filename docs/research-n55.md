# Research n55: guide notes on PR 610 (LogTail bound, merge commit proof, hold cost, code line)

## Purpose
The guide reviewed PR 610 (row G-0424) and asked for four things. N1: state what forces the full logbook read and bound the tamper gap of `LogTail` (see `research-n50.md`). N2: prove a PR that closed with a merge commit. N3: show what the standby judge hold costs the builders. N4: say which commit a run holds.

Place in the flow: N1 under every builder run (the watch). N2 in shadow mode, where a task parked as `pr_closed` is closed as merged or handed to goal creation (`panelstep._closed_pr`). N3 at each panel step's judge draw. N4 at the start of every slice. N2 makes the merged proof automatic for the merge method the umwayi merge step uses.

## Current state
- N1: `LogTail` reads in full on a bound (every 20 reads, 300 s), at each watch start and at the end of each task run. Details: `research-n50.md`.
- N2: the umwayi merge step runs `gh pr merge N --merge --match-head-commit HEAD` (`deploy/panelstep.py` `_gh_merge`), a MERGE COMMIT. `umwayi/goalmerge.py` merges locally with git and has no `gh` call. After a merge commit the branch tip is an ancestor of main, so `merge-base main branch` is the tip and the old `branch_changed_file` compared the tip with itself: False, so a really merged task went to a gap row. New: when the merge base is the tip, `goalgit._merged_into` lists `rev-list --parents --merges --ancestry-path tip..main`, takes the merge commit that has the tip as a non-first parent, and compares the tip with the merge base of that commit's first parent (main as it was) and the tip. No such commit (a fast forward) gives False, so a gap row, never merged on a guess. A squash or a rebase leaves the tip off main and uses the old path. Tests (real git, `tests/test_n55_merge_methods.py`): squash, rebase, merge commit, merge commit after main was merged into the branch, merge commit of a branch that never touched the files, fast forward, never merged.
- N3: `deploy/judgesupply.py` `say_cost` prints `Judge supply: builder seats: 7 free, 4 after the standby hold of open-b, open-j1, open-j2` when `roleseats.standby_helpers` holds a helper, once for each change, nothing when no hold is active.
- N4: `deploy/modal_projects.py` reads `git rev-parse` and `git status` on the Mac when `modal run` or `modal deploy` loads the file, keeps `SHA yes|no` as `RUN_COMMIT`, and gives it to each project function as the default of `run_commit` (a deployed schedule carries the commit of its deploy; `once` passes it too). The function passes it to `container.run_slice(run_commit=)` (no environment name, so no new `UMWAYI_` word); `container.code_line` prints `Code: commit SHA of the uploaded tree (local checkout, dirty: no)` after the switch line, or `Code: commit unknown`. `umwayi/` runs no git for this.

## Decisions log
- Emulated: GitHub merge methods (fetched, https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/about-merge-methods-on-github: a merge commit means "all commits from the feature branch are added to the base branch in a merge commit", while squash and rebase "create new commits"). So only a merge commit keeps the branch tip on main.
- Emulated: `git merge-base --is-ancestor` (fetched, https://git-scm.com/docs/git-merge-base: "Check if the first <commit> is an ancestor of the second <commit>, and exit with status 0 if true"). Not emulated: reading the PR from GitHub; the proof is git alone.
- A fast forward has no merge commit and so no base: left as a gap row. `gh pr merge --merge` never fast forwards.
- N4: the commit is baked as a function default, not an image env layer, because `tests/test_g0319_pythonpath.py` pins one `env` layer with only PYTHONPATH.

## Open questions
- N4 for a deploy made from a CI checkout: the default is the commit of the checkout that ran `modal deploy`. Recommendation: keep it; if the deploy runs in CI, the same code reads that checkout.
- N3 names agents, not the helper. Recommendation: keep agents, the owner sees which seats went.
