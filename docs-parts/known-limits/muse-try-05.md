section: Goal loop
title: What the own cause of a failed fix try does not cover
number: 444

- The next try is not told why the last one failed. The cause is only recorded and printed. The prompt of the next fix try is unchanged (steps 2 to 4 of this try are not built).
- Only the first out-of-scope path is recorded. A diff that breaks the fix scope in several places names one path.
- The own cause of a try that never started is not recorded. A refusal before the start writes no `fix_try` event, as before.
- Old event logs have `fix_try` events with no cause. For those the cap message prints `fix_cap`, as before.
- The record still names `fix_cap` at the cap. The status line, the counts and the outcome word are unchanged.
- None of this ran with a real helper.
