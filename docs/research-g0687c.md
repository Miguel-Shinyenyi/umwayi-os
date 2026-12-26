# Research G-0687c: close the partial items of the g0686 builders

## Purpose

The five g0686 builders each listed items they fixed in part or tested only as text. This file closes them with behaviour tests and fixes the real faults found on the way. The check is `tests/test_g0687c_partials.py`. Ids are those of the e2e34 reader reports (R1-nn, R2-nn, R3-nn).

## Current state

- R3-13 and the shadow fix cap were tested as set membership and as a constant (`deploy/notify.py:61`, `umwayi/goal.py` `LINE_CAP_SHADOW`). No test ran `notify.events` or the fix run path.
- R2-25 (the Parallel line after a start that began, `umwayi/goalloop.py` `_pass_steps`) and R3-07 (the unfinished CI line, `umwayi/goalci.py:724-730`) had no test.
- R2-31 (a swap draws a non Bedrock agent first, `umwayi/goalrun.py` `pick_after_limit`) was checked by source text. R3-17 (the reserve column, `deploy/shadow.py` `judges_for`) had no test.
- R1-18 (the plan lane line), R3-04 and R3-18 (shadow words of the fix try and the run end line) had no own test.
- `goalloop.settle_notes` marked every new run id as said and then cut the list to the first four. The four oldest were shown and the newer ones were lost for good (`umwayi/goalloop.py:3183`).
- R1-05: a task found satisfied ended `already_done` in a fix try, which recorded a counted failed `fix_try` (`umwayi/goalrun.py` `_FixRun.move`). Three such tries ended in `fix_cap`.
- R2-10: a panel yes on a task with nothing left of its task budget, after the one allowance was used, queued a rerun that the pick passes over (`goal._next_runnable`) without a word.
- R3-10: a builder that was refused again and again was drawn again (u-bedrock-opencode-gptoss120b, 498 s each time).
- R3-01: the owner list line `G-M0090 T-01 (is)` named the word `is` (`umwayi/goalloop.py` `_short_items`, `_ITEM_ID`).
- R3-19: `Owner flow steps: 6 done, 27 waiting, 2 failed` named no step or cause (`deploy/driver.py` `flow_counts`). The notice and the CI wait line named no checks and no merger in shadow mode.
- Merge of the five branches: the merges were textually clean. Functions changed by two or more branches are listed in the decisions.

## Decisions log

1. Behaviour tests with real functions and fakes: `notify.events` with a shadow `RootState`; `goal.fix_run` with stood in locks and `run_fix_try`; `_pass_steps` with each earlier step stood in by a quiet one; `goalci._step` with a fake clock and runs; `pick_after_limit` with fake agents; `judges_for` in a temp root. Tests that cover G-0686 code only pass on both trees, so each one was proved by taking the G-0686 code out (mutation) and by the stash of the source (the new fixes). The two source text checks in `tests/test_g0686d_judges_limits.py` are replaced.
2. `settle_notes` (`umwayi/goalloop.py:3183`): the cap of four is applied while the notes are marked as said, newest first, and the result is returned oldest first. A note that was cut is not marked, so the next call shows it. Source for change only output that keeps a count of what it left out: [journald rate limiting](https://www.freedesktop.org/software/systemd/man/latest/journald.conf.html).
3. R1-05 (`umwayi/goalrun.py:4930`, `:6206`, `:6039`): a fix try that ends `already_done` after `satisfied_without_change` is not counted. No `fix_try` event, the task keeps its state, one fixed line says so. Bounded by `SATISFIED_FREE` (2): the task log is read for `failed (empty)` moves, and from the second one on a try is counted as before, so a task that stays satisfied still ends at the cap. Source for a bounded retry: [SQS maxReceiveCount](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html).
4. R2-10 (`umwayi/goal.py:1771`, `:1832`): the fix try itself uses its own try budget, so a try never stops at once for the task budget; the rerun that does is the build a panel yes queues. The pick already passes a task with nothing left (`gr.task_budget_spent`). The shadow answer now says so in one line when no allowance was added, and says nothing when the allowance only waits for a start (the R3-05 rule of `_free_for_yes`). Source for not scheduling what cannot run: [Kubernetes scheduler filtering](https://kubernetes.io/docs/concepts/scheduling-eviction/kube-scheduler/).
5. R3-10 (`umwayi/goalrun.py:2802`, `:2805`): after the second `refused` result of one builder in a slice, `roleseats.mark_not_ready(..., "exit_2")` gives it the readiness mark that a sign in fault gets, with one fixed line. The count comes from `agentresults.read` of the slice. Source: [circuit breaker](https://martinfowler.com/bliki/CircuitBreaker.html).
6. R3-01 (`umwayi/goalloop.py:3899`): an owner list item that is in review, failed or stopped is named by that state and its reason word (`G-M0090 T-01 (in review)`), not by `is`. The `_who_merges` call sites (publish: draft opened, opened though gh did not say, unrecorded; fix try passed; task status block; ready line) each have a shadow and an owner test.
7. R3-19 (`deploy/driver.py:980`, `deploy/notify.py:189`, `deploy/driver.py:2842`): the flow line adds ` Waiting: ...` and ` Failed: ...` by step and reason word, after the pinned part. The `is open` notice and the `checks still run` line say the panel merges when the checks pass, in shadow mode only. The notice text keeps to the safe character set of `notify.safe` (no semicolon: a first draft was dropped by it).
8. R1-09: a test of the `signin_report` line replaces the source text check. R1-12: tests of the `_answer` shadow branch (two lines, no command for a person; the owner path keeps its lines).
9. Clash check of the five merges. Functions changed by two or more branches: `fix_run` (a, b, c, e), `_needs_you_lines` (b, c, e: only added constants and a helper), `_answer` (c, e: a call before the lock and a shadow branch after it, no overlap), `_pass_steps` (c, e: different lines), `slice_end_text` and `_slice_end` (c adds `opened`, e adds `holders`; the merged signature and the call hold both). One real clash: in `fix_run` the counted failed try in shadow mode returns early with `Read it with: umwayi goal fix G T --read` (builder a, R3-04), so the `nxt` text of builder e (R1-12: no command for a person) is never reached. Not changed here: the lines belong to builder R. The fix is to drop the early return and let `nxt` say the line.

## Open questions

- The clash of decision 9 needs one edit in `umwayi/goal.py` `fix_run` (builder R's lines): remove the shadow early return and keep the `nxt` text.
- R2-10: should the panel yes be refused (as `_free_for_yes` does for the worktree cap) when no allowance can be added, instead of queueing a task the pick passes over? Not done: the yes changes state before the allowance is read, and a refusal there would need the allowance check moved first.
- R3-10: the readiness mark lasts the cool time (`roleseats.COOL_S`, 600 s). A longer bench for a builder refused many times is an owner decision.
- The source pages above were not fetched in this run (the search tool was not used); they are the standard pages for each pattern.
