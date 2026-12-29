# Research n08: parked rows come back, a free refusal keeps the task, real exit causes, one reason per verdict

## Purpose

Four rows from the logs of e2e51: Q-1877 (a gap row parked `gap_goal_halted` stays parked after its goal is no longer failed), Q-1876 (a refusal
logged `not counted` still failed the task and halted the goal), Q-1879 (exit 2 printed three guessed causes and umwayi's own `Session:` line as the
helper's last line) and Q-1881 (a judge reply that carried a reason word was asked for a reason again). The e2e51 log itself was not readable in this
lane. The causes below come from the code and from the row texts; each was reproduced with a fixture that fails on the code of 32f911ce.

## Current state

**Flow placement.** Q-1877 sits in goal creation (`goal.free_held_rows`, run by the plan lane and the panel): a row that goal creation parked is fed
again when its cause is gone. Q-1876 sits in the goals step, in the task builds and fix tries (`goalrun`): a refusal of the route is the route's limit,
so the task keeps its state and no goal halts. Q-1879 sits in the fix loop (`goalfix.exit_cause_lines`): the line a person reads names the cause.
Q-1881 sits in the panel vote (`deploy/judgelog`): one ask for a reason, never two for what the judge already said. What is automatic now: the release
of a parked row, the return of a refused first build to `queued`, and the exit cause words.

**Emulated.** A dead letter queue redrive. Amazon SQS: https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-configure-dead-letter-queue-redrive.html
(fetched). Findings: "By default, dead-letter queue redrive moves messages from a dead-letter queue to a source queue", and "The redrive task resets the
retention period. All redriven messages are considered new messages". The guide on the same topic says to fix the consumer first, or the message fails
again. Copied: a parked row goes back to the queue once its cause is gone (the goal has a task that can start, the failed task still waits), and its age and
rounds start again (a reopened row has no stale record). Not copied: a velocity setting and a task object for the move; the sweep is one pass of the slice.
Added on purpose: each row is released once, so a row cannot flap between parked and open.

**Changes.**
1. `taskqueue.reopen` (closed task row with no answer, back to open, one logbook entry). `gapfeed.parked_note`, `parked_releasable`, `parked_released`
   keep the park word in `.umwayi/gap-parked.json` (queue.md keeps no reason). `goal.release_parked_rows` reopens a row parked with `gap_goal_halted` when
   the goal it names is approved, not stopped and not halted, and its task is still `failed` or `needs owner`, and fewer than `MAX_OPEN` rows are open.
   `free_held_rows` runs it before the park sweeps. Rows parked before this change have no record and stay parked.
2. `_Run.proxy_free_mode` says where a refused request body keeps the state: `build` (a running first build), `failed` (fix try of a failed task),
   `review` (fix try of a task in review). Before, the line said `this try is NOT counted` for every start, but only a fix try of a failed task kept its
   state; a first build and a fix try of a task in review were failed and counted. Now a first build goes back to `queued (resumed)` with the cause
   `proxy_body` (`park_for_proxy_body`, at most `PROXY_BUILD_FREE` = 3 per task, then it ends as before). A task in review stays in review at its reviewed
   tip, with no `fix_try` event. Any other start says `this try is counted`.
3. `refusalnote.WHY_WORDS`, `why_words`, `own_line`. `describe` with an exit cause word names that cause for exit code 2; `unknown_exit_2` says that no line
   names the cause. A call with no cause word (plan refusals) keeps `EXIT_WORDS`. `exit_cause_lines` and `_helper_last_words` leave out umwayi's own
   `Budget:` and `Session:` lines.
4. `judgelog.carried_reason`: the reason of a verdict is its `reason` text, else its short `line` when that names a fixed reason word
   (`verdictwhy.REASON_WORDS`, not `other`). `_no_reason` and the log line use it, so the first reason is kept and no second ask follows.

**Live lines for the next Modal run.** `Gap row Q-... released: its goal G-... is no longer failed`; `no failed task is recorded` or `this try is NOT counted and
the task keeps its state` with the task state unchanged; `exit code 2 (a usage limit of the helper), exit cause: usage_limit` or `no line of umwayi or of the
helper names the cause`, and no `Session:` after `last line:`; no `without a reason, asking once more` for a verdict whose line names a reason word.

## Decisions log

- 2026-12-29: release a parked row only for the word `gap_goal_halted`. The other words (`gap_goal_missing`, `gap_no_progress`, `gap_wait_cycle`) name a cause that does not go away with the goal's state.
- 2026-12-29: a row is released once. A second park of the same row stays parked, as the owner order of the dead letter row (G-0666d) wants.
- 2026-12-29: a first build is given back to `queued` three times at most. Past that the build fails as before, so a route that always refuses cannot loop for ever.
- 2026-12-29: Q-1879 prints a fixed word for the cause, never helper text. Q-1881 reads only the verdict line's own sentence, no free text.

## Open questions

- The e2e51 log was not available here, so the exact end of the vibe-build run (695 s, exit 2) is not known. If the next run still prints `no line of umwayi or of the helper names the cause`, the helper's error lines need a new pick in `refusalnote._EXIT_PICKS`. Recommendation: read that run's why file and add the one pattern it shows.
- Rows parked before this change have no park record and are not released. Recommendation: leave them; the loop feeds a new row for a task that still waits once the old one is closed and the cap has room.
