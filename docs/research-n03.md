# Research n03: a vote taken at pending is asked again, a closed line once, the code map

## Purpose

Guide G-0418 (review of run e2e51) found four things. Q-1888: both judges voted on pull request 599 at 15:48Z while its checks were pending, the vote was kept for the head ("the vote on pull request #599 was kept for this head. No judge was asked again."), and at 16:11Z the merge step read it as a refusal with CI green. Note 7: the closed line for pull request 595 printed six times in one run. Note 3: where the code map is written and whether it can reach a pull request. Note 4: the count of loosened assertions in PR 598. This page records what was found and decided.

Flow: Q-1888 sits at the panel step that stands in for the owner's merge gate (tasks built in parallel, merged in order; shadow mode). The fix makes the second look automatic, so no fix try starts on a vote the judges gave before CI had run. Note 7 sits in the loop's own log. Note 3 sits at the start of a task slice (modules, goals, tasks). Note 4 is docs only.

## Current state

- The vote store is `panel-votes.jsonl` in the project home, written by `shadow.keep_vote` (deploy/shadow.py), read by `shadow.vote_at`. Not a guard file. `shadow.judge_early` votes with `ci_pending=True` while checks run. `panelstep.merge` does not judge until the checks end (`checks_wait`), then calls `vote_at`, which used to return any kept vote of the same head.
- The row had no memory of the pending state. Now `keep_vote` stores `ci_pending: true` for a vote taken at pending and `reask: 1` on the row of the one vote taken again. `shadow.reask_due` is true when the newest row of the head is pending, the vote is a refusal or a split (not two accepts), and no row of the head has `reask`. `vote_at` then drops the kept vote once and both judges are asked; the line `Panel: the vote on pull request #N was taken while its checks ran and was not an accept. The checks have ended, so both judges are asked once more for this head, with the check results.` is said.
- The judge prompt already holds the CI result: `shadow.pr_info_text` adds `shadow.ci_state_text(facts["checks"])` (for example "Checks: all that ran passed or were skipped."), and `facts["checks"]` is the raw list from `shadow._gh`. The merge step passes it on the re-ask. The coordinator's audit said the text had no CI result; reading the code shows it has. The file list stays in the diff the judge reads and in `diff_paths`; adding a separate file list would change every prompt, so it was not added.
- Note 7: the closed line comes from `Driver.live_pulls(say=True)`. It already had a set cleared at each `merge_judged` pass, so it printed once per pass and the run had six passes. The set is the driver's own `self.out`, so `quietlog.Quiet` does not cover it: `Quiet` filters only the lines a child process prints (`_read`), its rules are halted, digest, budget and blame, and the `Log: N repeated line(s)` summary counts only those. Now the line also needs `_said_once(("closed", number))`, which is cleared at each slice start with the lines about main.
- Note 3: `orient.ensure_map` writes `<root>/.umwayi/code-map.json` (`codemap.record_path`), where root is the project root of the goal run, once per process (`_MAP_BUILT`). Before this change `git check-ignore .umwayi/code-map.json` exited 1: not ignored (`.gitignore` named only single files under `.umwayi/`). A line was added. It never reached a pull request even so: the supervisor stages with `git add --all -- .` in a task worktree (`goalcommit._STAGE`), after `tidy_noise` (goalcommit.py line 88), which deletes untracked files of `goalgit.OWN_NOISE_DIRS`, and `.umwayi` is one of them. The map is written in the root, not in a task worktree. tests/goal/test_g0535_tracked_noise.py pins this for `.umwayi/mark.json`; the new test pins it for `.umwayi/code-map.json` too.
- Open point from the audit: `_MAP_BUILT` is keyed by root only, so a long process builds the map once and does not rebuild when main moves. Not changed. Reading the head needs a git call, and `umwayi/` starts no subprocess; a key from `.git/HEAD` would need ref resolution. See Open questions.
- Note 4: the exact count is eight, see the table "Loosened assertions of PR 598" in docs/research-n01.md.

## Decisions log

- Emulated: GitHub protected branches dismiss an approval when the diff changes (https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches). Here the diff is the same but the evidence changed: a vote given before CI had run is stale for a refusal. Fetched by the coordinator this session; not fetched again by this builder.
- Emulated: Gerrit copies a vote to a new patch set only when a `copyCondition` matches, for example an unchanged code delta (https://gerrit-review.googlesource.com/Documentation/config-labels.html). Here the kept vote is copied for the same head only when it was not taken at pending, or was an accept. Fetched by the coordinator; not fetched again here.
- Emulated: Zuul gates on review and CI together (https://zuul-ci.org/docs/zuul/latest/gating.html). The merge step already reads both; the re-ask makes the review see the CI result. Fetched by the coordinator; not fetched again here.
- Not emulated: Gerrit's per-label copy rules or a dismissal of an accept. An accept taken at pending stays; the merge step still reads the checks, the head and the owner's rule every time.
- One re-ask for each head, kept as `reask` in the new row, so the loop cannot ask for ever. A changed head is a new vote with no flag: a vote carried to a head that only adds a merge of main (`panelstep.carry_vote`) does not carry the flag. Rows of the old shape have no flag and stand.
- The re-ask draws a fresh seed, so the judges may differ from the first pair. A second opinion with the CI result is the point.
- Closed line: once for each slice and pass, not once for each run, so a pull request that closes in a later slice is still said.
- `.gitignore` is not an owner file; one line was added for the code map.

Live lines for the next Modal run: `Panel: the vote on pull request #N was taken while its checks ran and was not an accept.` followed by one merge or one refusal with no further re-ask; at most one `is closed, so it is passed over` line per slice for a pull request.

## Open questions

- Should `_MAP_BUILT` be keyed by (root, HEAD sha)? Recommendation: yes, but in a later task that reads the sha without a subprocess (read `.git/HEAD` and the ref file), because the map is a derived file and a stale map costs a worse slice, not a wrong merge.
- Should the Q-1888 re-ask also cover a pending vote that was a split resolved in round 2? It does today (any non-accept). Recommendation: keep it; one extra ask is cheaper than a fix try on a stale vote.
- Should a file list be added to `pr_info_text`? Recommendation: no, the diff already names every file.
