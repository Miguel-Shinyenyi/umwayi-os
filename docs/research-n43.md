# Research n43: audit 5 fixes (closed pull request proof, rules fail open, helpers in the judge draw)

## Purpose

Audit 5 of batch e56 found one blocker and three smaller faults. B1: `panelstep._closed_pr` (n40) closed a `pr_closed` task as merged when every file it lists EXISTS on main. A name is no proof for a task that edits existing files. R1: `roleseats.rule_state` failed closed for every agent when rules.yaml was unreadable, empty or covered no `agent_run` rule. R2: `shadow.rank_judges` counted agents, not helpers. N1: the rules were parsed once for each name.

## Current state

B1. `goal._task_work_on_main` returns main's tip only when every listed file has the same git blob on main's tip as on the tip of the closed task branch (`goalgit.same_on_branch_and_main`, two `rev-parse` reads: `blob_in_commit`, `blob_on_branch`). A missing branch, blob or any git error is None. `_closed_pr` also closes by name when the task record says `already_done`, as `goal.close_satisfied` does. Else the task goes to goal creation as before.
R1. `roleseats._rules_of` loads with `rules.load_rules` (the loader of `rules.check`) and returns None for a missing, unreadable or empty file and for a rule set with no rule on type `agent_run`. `rule_state` is then None and `rule_open` is True. A parsed set that covers `agent_run` and has no Yes for a name stays closed.
R2. A slow or refused agent is dropped only when agents of two or more other helpers (not the author's) remain. Else it stays, last in its helper.
N1. `_rules_of` is memoised on inode, size and mtime; `roleseats.rules_closed` reads the agents file once; `shadow.rule_closed` uses it.

## Decisions log

- Blob equality, not a patch-id walk: the closed branch may be rebased or squashed, so the commits differ but the files do not. Equal blobs are exact and cost two reads for each file.
- A missing local branch is not satisfied, even if main looks right: the proof needs both sides.
- tests.test_n41_judge_supply and tests.test_n33_judge_reseat_learners now write a real rules.yaml, not a faked `rules.check`, because the decider reads the parsed rules once. The e2e57 test now says vibe stays when opencode is the only other helper (R2).
- The closed line says `the work it lists is on main`, not `every file it lists is on main`.

## Open questions

- A branch that exists only on origin (deleted locally) reads as not satisfied. Recommendation: keep; goal creation then plans a replacement, which is safe.
- Live check on e2e57 root needs the Modal volume, which this lane may not touch.

## Research

git-cherry, fetched 2026-12-29, https://git-scm.com/docs/git-cherry : "The equivalence test is based on the diff, after removing whitespace and line numbers. git-cherry therefore detects when commits have been "copied" by means of git-cherry-pick, git-am or git-rebase." Emulated: the idea that a change is merged when its content is upstream, not its name. Not emulated: the diff equivalence walk; we compare the final blobs of the listed files, which also holds after a squash.

## Flow

Shadow mode panel; a task whose pull request closed (goals form pull requests, tasks merge in order). The fix makes the step "was this work merged by another path" exact and automatic. Live lines for the next Modal run: `Closed PR #N: goal G task T is closed as merged, the work it lists is on main (commit ...)` only when the content matches, otherwise `is handed to goal creation`; `Judge supply:` shows a vibe or other helper kept when it is the only second helper.
