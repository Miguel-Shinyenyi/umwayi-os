date: 2026-12-15
pr: none
what: Try 6 fix 3: a refused plan passes the guide turn, a failing guide stops the plan lane, a builder refusal records the run
tests: python3 -m unittest tests.test_muse_try_06.Q0654GuideTurnTests tests.test_muse_try_06.Q0654LoopTurnTests tests.test_muse_try_06.Q0656PlanGiveUpTests tests.test_muse_try_06.Q0655RefusedRunTests

A real run on 2026-12-15 showed three faults. The guide `u-guide2` had its plan runs refused as `builder` 14 times in three hours (goals G-0263 to G-0280) while the other guide `u-muse` was never asked.

Now a refused plan passes the guide turn: the next goal gets the guide after the guide of the newest goal that started a planning run, so the other guide is asked next. After the same guide fails the same way 3 times in a row, with every guide of the list failed since the last plan that was made, the plan lane plans nothing more in this run and says one line naming the guides, their counts, the last refused goal and the logbook; the count survives a restart through the goal records and a made plan clears it. And a plan refused as `builder` records the exit code of the guide's run and its requests from the settled report in the logbook, with the fixed word `max_turns` when the requests equal the agent's `max_turns`; the loop's refusal line gains the same words.
