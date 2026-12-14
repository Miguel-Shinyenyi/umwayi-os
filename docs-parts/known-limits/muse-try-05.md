section: Goal loop
title: What the own cause of a failed fix try does not cover
number: 444

- The next try is not told why the last one failed. The cause is only recorded and printed. The prompt of the next fix try is unchanged (steps 2 to 4 of this try are not built).
- Only the first out-of-scope path is recorded. A diff that breaks the fix scope in several places names one path.
- The own cause of a try that never started is not recorded. A refusal before the start writes no `fix_try` event, as before.
- Old event logs have `fix_try` events with no cause. For those the cap message prints `fix_cap`, as before.
- The record still names `fix_cap` at the cap. The status line, the counts and the outcome word are unchanged.
- None of this ran with a real helper.

Step 8 (2026-12-14): what the longer repair limit for a builder does not cover

- A repair that starts no builder still gets only 120 seconds. The longer 900 seconds apply from the moment the builder starts, counted from when the repair limit began.
- The longer limit does not raise the builder's spend cap. A builder that runs out of budget still ends the try as before.
- Only one old cut try is forgiven. A head cut off twice while its builder ran counts, and a cut that happened before the builder started counts too.
- The forgiven try is only the merge fix try counted in `_merge_open`. The CI fix try of the same head is not forgiven by this step.
- No real helper ran to prove the 900 seconds. A fake clock stood in for the wait.

Follow-up (2026-12-14): the older slow helper repair test runs past the new limit

- `CiRepairTests.test_a_slow_helper_is_cut_off_counts_no_try_and_leaves_no_process` moves its fake clock past `REPAIR_BUILDER_S` through the constant and still proves the same three things: the try is cut off, it counts no try, and no process is left.
- A repair with no builder is still cut off at `REPAIR_S`. The slow check merge repair test in `tests/goal/test_goal_loop_repair.py` proves it, so no new test was added for that case.

Step 6 (2026-12-15): what the open plan listed test file does not cover

- The fix builder prompt still says a fix try may not edit a test file. The prompt text is unchanged by this step, so a helper told only by the prompt may still avoid a plan listed test file it is allowed to edit.
- A plan listed test file is open to the whole edit, not only to added lines. After a `tests_missing` reject the add only rule still holds for every other test file, but a file the plan lists is allowed before that check is reached.
- A plan that lists a folder opens the tests under it, not only named files. A bare `tests/` entry opens every test file under it, as the scope gate already does.
- No real helper ran to prove the opening. Fake builders stood in for the builder in every new test.
