# Research n48: generated files in the scope check, the net under the regenerate line, an already_done claim with no proof (Q-1962, Q-1917, Q-1904)

## Purpose

e2e58 G-M0211 T-01 (log 19:48:52Z to 19:49:08Z): the kept commit cb2ec7847195 held `docs/status-log.md`. The scope check named it, no builder ran, the run failed (scope) after 26 s, the three fix tries were used and the goal halted. `docs/status-log.md` is in `goalpacket.PROTECTED`, so `drop_scope_files` never takes it out (a guarded path). The same fault repeats at every start because nothing changes the kept branch. e2e55 G-M0211 T-01 ran 27 minutes and failed `tests.test_docs` because the generated docs were not rebuilt.

## Current state

1. Q-1962. `_Run.scope_check` now removes the generated files (`generated_paths`: the list of the worktree `tools/generated_files.json`, else the fixed `SERIAL_SHARED` names) from the violations and says one line. This is the rule of `goalfiles` and the merge step: a generated file is never merged by hand, main's copy is taken and the regenerate command runs (`goalcommit.generated_regen`). A stray non generated file beside it still fails, and the line names only the stray. A protected hand edit, for example `rules.yaml`, still halts. The kept commit path (`take_kept_work`) uses the same check, so the e2e58 shape passes at the next start with no repair of the branch.
2. Q-1917. The brief line `BUILDER_REGEN` exists (n32). New: `_Run.regenerate_built` runs the regenerate commands of the generated list (docs build, ci_map update and table, ci_shards; not the npm and node UI build) when the builder's diff holds a file under `tests/`, `docs/` or `docs-parts/`, commits what they wrote, and runs before `nearby_tests` and the tester. A failing command is said once and the checks judge the tree.
3. Q-1914. Already built in n31 (`_Run.kept_no`, line `the kept branch is not published as already satisfied (cause: ...; value: ...)`). Nothing changed.
4. Q-1904, Q-1909. Q-1909 is built in n26 (`goalloop`: no builder run while only the own PR holds the one slot). Q-1904: N-21 let the first claim go free and counted the second. `already_done_again_unproven` now reads main first (`satisfied_on_main`) and counts the first claim at once when the files are off main and the branch holds no commit past the base. A claim with files on main stays free and unbounded (the loop closes it), a branch with work goes to review.

Not built: a protected stray file in a kept commit still stays as evidence (taking an owner file out by the run is a guard change). Not used: the blob proof helpers (`goalgit.blob_on_branch`, `same_on_branch_and_main`); the existing `file_in_commit` read of main answers the question.

Where it sits: tasks built in parallel and merged in order (scope check and checks of one task), the fix try (the claim). It makes automatic: the passing of a generated file through the scope check, the rebuild of generated files, and the count of an unproven claim.

## Decisions log

- Exact path match only: `docs/status-log.md.bak` is not a generated file.
- The commit of the generated files is a second commit after the builder's; `own_diff` (what the tester judges) stays the builder's own.
- Emulated: Bazel and Make treat generated outputs as outputs, never as declared inputs of an action; the merge step already did this. Not emulated: restoring a protected file by the run.

## Open questions

- Should the run take a protected stray file out of a kept commit once the fix tries are used (revert to base, one commit)? Recommendation: yes, as a later guard change with its own owner step; the restore moves the file toward the guard, not away.
- Live check on the next Modal run: the line `scope: N generated file(s) are not counted as outside the task`, the line `umwayi built the generated docs and lists again and committed what changed`, and for an unproven claim `this fix try is counted` with no `NOT counted (already_done)`.

## Research

- Source: https://bazel.build/concepts/build-files (unfetched): an action declares its inputs and outputs; an output is not an input of another change.
- Repo: umwayi/goalfiles.py (generated files are regenerated, not merged), umwayi/goalcommit.py `generated_regen`, tools/generated_files.json.
