# Research G-0706c: gap wait lines, goal creation duplicates, replan prompt

## Purpose

Close the e2e37 findings of lane L3: E37-02 (residual), E37-21, NEW-A-02, NEW-A-03, NEW-C-06, E37-14, NEW-A-12, E37-19, Q-1489, and the kill word of `shadow_failed`. Flow place: fix try and goal creation (gap rows become goals), then the plan step of a goal.

## Current state

- E37-02: `gapfeed.wait_clause` is the one sentence for every wait line. It names the older wait (`waits behind older G T (word)`), the full table with its holders, or the next pass. Used by `goal._full_text`, `panelstep` (LINE_FULL, new LINE_BLOCKED_BEHIND), `gapfeed.cannot_move_line` (replaces LINE_CANNOT_MOVE, used by the driver and `say_cannot_move_once`) and `_say_full_once`. The e2e37 lines 589 to 622 ran on code before G-0705h for `goal._full_text`; the vote skip, `Handled` and `Blocked` lines were still unfixed. A table is never counted full when no row is held (`is_full` is False with no held row); the count `0 of 5` with a refusal always came from `older_waiter`.
- E37-21: three `gap_rows_blocked` rows (one jam, one act: free a held gap row) each made a goal. `_twin_in_work` keyed only rows with `parked as`. Rows of the word `gap_rows_blocked` are now one key, so the second row waits while a goal of the first is in work.
- NEW-A-02: `goal._gap_task_done` closes a gap row whose task is already merged or dropped, before any plan or guide run.
- NEW-A-03: the module line now counts the rows that are not of the module and says to retitle them. umwayi does not edit queue.md.
- NEW-C-06: `goal.close_satisfied` closes a `failed (empty)` task whose cause is `already_done` as `merged (observed)` when every plain file it lists is in the tip of `main` (git only). The loop calls it before a fix try starts. No builder runs.
- E37-14, NEW-A-12: a plan that waits says `chosen at approval (the builder's draw)` and `set at approval (the task budget)`. The guide does not choose model, effort or budget; the approval does.
- E37-19, Q-1489: cause found in code. The first plan prompt carries the stored research block and the line that asks for the key `sources`. The four replan prompts (size, field, faults, overlap) left both out. A good second plan had no `sources` line and `plan_word` refused it as `no_research`. `replan_extras` now gives the replan the same two parts. The line also names the refusal word, and for a helper that exited, its exit code and last line.
- Cross lane: `shadow_failed` tested the word `kill`. The task reason is `kill`; the cause word of the same stop is `kill_switch`. Both are now the owner's.

## Decisions log

1. A wait line never prints `0 of N open, held by none` beside a refusal. Fixed words, ids and numbers only.
2. Duplicate rows of one jam are merged by waiting (one goal in work), not by deleting rows. Nothing is closed that was not done.
3. A satisfied task is closed from git facts alone (`git cat-file -e main:FILE`), so no model call decides it. A folder entry or a missing file leaves the old path (the fix try runs).
4. The second guide answer fix is the prompt, not the parser. The parser is right to demand `sources` (research is mandatory).
5. No cap is added. Open budget mode and the 600 UU per run ceiling are untouched.

Sources:
- https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html (fetched). Quote: "The `maxReceiveCount` is the number of times a consumer can receive a message from a source queue before it is moved to a dead-letter queue." Also: "if a message is received 3 or more times without being deleted, SQS moves it to the back of the queue." Emulated: a head that is not taken again loses its place (G-0705h); the refusal names the cause. Not emulated: moving a wait to a dead-letter store (the wait stays recorded).
- https://kubernetes.io/docs/concepts/workloads/controllers/job/ (fetched, first 100000 characters). Quote: "As pods successfully complete, the Job tracks the successful completions." Emulated: a task that is complete is recorded complete and not started again (NEW-C-06). The page text on deduplication was beyond the part read: unfetched.

## Open questions

- Live proof of E37-19 needs a Modal run with a model guide: the next run must show no `second answer was not usable (no_research` line.
- A satisfied task closed as `merged (observed)` has no pull request of its own. Does goal publish (pr_per_goal) handle a goal whose only task merged this way? Not run live.
- The 412 untitled rows (NEW-A-03) still need titles from the owner or the panel; this lane only says so.
