section: Goal loop
title: what the guide-turn pass, the failing-guide stop and the builder-refusal record do not cover
number: 450

A real run on 2026-12-15 showed three faults. The guide `u-guide2` (Claude Code) had its plan runs refused as `builder` 14 times in three hours (goals G-0263 to G-0280), each costing 15 to 100 UU, while the other guide `u-muse` was never asked. The owner changed the Claude default model and the guide ran out of its `max_turns: 12`; the cause of the failures is not fixed here, only what the loop did about it.

Repair of step 9 (Q-0654, 2026-12-15): a refused plan is never approved, so the turn never moved and the same guide planned again. The turn now passes from the guide of the newest goal that started a planning run (any goal that has a guide and was made by `goal next`, planned or refused, newest by creation time), not only from the approved template. Model and effort still come from the rule that is there today. With one guide in the list nothing changes.

Repair of step 9 (Q-0656, 2026-12-15): the plan lane made a goal every pass for a guide that always fails. The back-off (`PLAN_AGAIN_PASSES`, `plan_misses`) never engaged there, because the plan lane resets `planned` every pass, and a loop restart makes a new state. After the same guide fails the same way (a plan refused as `builder`, or the planning run failed) 3 times in a row, and every guide of the list has failed at least once since the last plan that was made, the plan lane plans nothing more in this loop run and says one line: which guides failed, how many times, and that the owner should look (`umwayi goal show GOAL` of the last refused goal and the logbook). The count is kept in the loop's state and also read from the goal records on a restart (the newest goals in a row that were refused as `builder`), so a restart does not forget it. A plan that is made clears it. Nothing is written to a file of the owner.

Repair of the refusal (Q-0655, 2026-12-15): a plan refused as `builder` recorded the last Ask me first only when one was seen. It now also records the exit code of the guide's run and the number of requests it made, read from the settled report of the run in the logbook (never the helper's output), and the fixed word `max_turns` when the requests equal the guide agent's `max_turns`. The one refusal line the loop says for it gains the same words, for example "the guide used all 12 of its turns". The record keys are optional, so older goal records stay valid.

What the repair does not cover

- The turn passes only over goals made by `goal next` (their text names the queue row they were planned from). A goal started by hand never moves it. An unreadable goal record is skipped, so a corrupt record keeps the older turn.
- The stop counts only plans refused as `builder` and failed planning runs. Any other refusal word breaks the row it belongs to. A failed run that leaves no goal record counts only in the loop's own state, so a restart forgets it.
- A guide of the list that was never asked holds the lane open: until every guide of the list has failed at least once, planning goes on, so one unknown name in the list keeps the lane planning.
- The requests count needs the settled entry of the guide's run in the logbook. A run that never settled records the exit code only, with no `max_turns` word.
- `tests/test_muse_try_06.py` proves each repair (`Q0654GuideTurnTests`, `Q0654LoopTurnTests`, `Q0656PlanGiveUpTests`, `Q0655RefusedRunTests`). One older test changed because it pinned the replaced refusal line (`tests/goal/test_plan_refused_ask.py` now expects the exit code and the requests).
