# Research g0706e: WIP commit, scope files, split trigger, lane lines, execute card, chain word

## Purpose

Close E36-10b (Q-1494), NEW-A-09, the E36-14 residual, E36-17 (Q-1480), E37-09b (Q-1477) and the CHAIN_RULE_WORD tie. Flow place: tasks built in parallel and merged in order (the WIP commit, the scope files), modules to goals (the split trigger), lanes (the lane lines), the builder card (execute).

## Current state

- E36-10b: a failed builder step left its files in the task tree, so the next try saw `not clean` and made `outside-2`, `outside-3` patches. Reproduced: tests/test_g0705j_dirty_stage.py showed `?? umwayi/piece1.py` after the failed step. Built: `goalrun._Run.wip_commit_failed_step` (called in `finish` for a failed end, before the tip is read) and `goalworktree.wip_commit` commit the files of the task scope as ONE WIP commit of the supervisor identity (`goalcommit.commit_paths`, `wip_argvs`: only the named paths, `commit -- PATHS`). Files outside the scope, protected files and owner files are never named, so they stay and the old set-aside still saves them as evidence. Pins changed on purpose: tests/test_g0705j_dirty_stage.py and tests/goal/test_g0523_dirty_scope.py now use a file outside the scope for the dirty cases.
- NEW-A-09: the scope line named no file. Built: `_Run.drop_scope_files` prints `scope: N file(s) outside the task: a, b.` (five names, cut, a count). With the fix tries used (3 failed `fix_try` events) and no protected path, the run takes exactly those paths out in one supervisor commit (`goalcommit.revert_paths`) and goes on to the checks, so the goal is not halted. With a try left the line says a fix try takes them out (the G-0526 path). Pin changed: tests/goal/test_why_scope_exit.py (the printed line names the file; logbook and queue still do not).
- E36-14 residual: `goalrefine.size_stop` (reason scope, budget, timeout, stalled, looping) and `goalsplit.too_large` now send a back leaf to the guide split BEFORE the refine ask (`goalgrow._refine_back`). A split of fewer than two children falls through to the refine. The g0705g split code is kept. Files outside my list: umwayi/goalgrow.py, umwayi/goalrefine.py (the trigger lives there).
- E36-17: `goalloop._lane_text` prints `Lane build-N: goal G task T started` and `ended (S s)` for builds and fix tries. Fixture of 3 loops, 3 disjoint goals and 3 failed goals: 3 pieces of work start already on the old code (the lane takes a ready fix try first, `_pass_steps` calls `_retry_failed` before the pick). No fault was reproduced there, so no change was made to the count. Decision: a ready fix try is NOT added to `_runnable_goal_count` because a try that cannot start (rule refusal, held) would then stop planning for good.
- E37-09b: `goalrun.EXECUTE_CARD_LINE` is a new card line for the opencode platform; the owner's rules line is untouched. `after_block` no longer prints `was refused the call` when the move to failed of a fix try prints the full line (`bench_unmatched_builder`), so one block is one line. The `swap_on_rule_block` line is a different action and stays.
- CHAIN_RULE_WORD: tests/test_g0706e_chain_word.py asserts the two copies are equal. The modules are not merged (the gate runs in a helper hook without the umwayi package).

## Decisions log

1. A supervisor commit of leftovers, not a stash or a reset. Source (fetched): https://zuul-ci.org/docs/zuul/latest/gating.html : "However, if one fails, then changes that were expecting it to succeed are re-tested without the failed change." Emulated: the next try starts from a defined state. Not emulated: speculative merging.
2. Independent goals fill every lane. Source (fetched, same page): "independent pipelines always have unlimited windows, and serial pipelines have a fixed window size of 1."
3. A failed unit is retried and then handled by its controller (split instead of retry). Source (fetched, partial page): https://kubernetes.io/docs/concepts/workloads/controllers/job/ : "A Job creates one or more Pods and will continue to retry execution of the Pods until a specified number of them successfully terminate." The backoffLimit sentence was in the unread part of the page (unfetched).
4. An unmapped OpenCode tool falls to the default ask, so the card tells the builder to avoid it. Source (fetched): https://opencode.ai/docs/permissions : "If no rule matches, OpenCode uses `ask`."
5. The drop of out of scope files at the used cap is the same revert that a fix try does (G-0526), done by the run itself because no try is left.

## Open questions

- Live lines for the next Modal run: `the builder step failed, so N file(s) of the task's scope were kept in one WIP commit`, `scope: N file(s) outside the task: ...`, `The fix tries are used, so umwayi took them out of the branch with one commit`, `Lane build-N: goal G task T started` and `ended (S s)`, one `was refused the call tool_other (tool execute)` line per block, no `outside-2` patch.
- The third lane fill (E36-17) could not be reproduced as a fault. If e2e38 still shows two goals at once, the cause is file overlap holds, not the lane pick; queue row text: "E36-17: with 3 build loops and 3 ready disjoint goals only 2 start: read the goalfiles hold lines of that pass".
