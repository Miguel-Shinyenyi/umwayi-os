section: Goal loop
title: What the fix try of an answered task with a kept branch does not cover
number: 433

- It needs the branch in the root. A task whose branch was deleted is built from the start, as before.
- The try counts toward the fix cap of three, and it runs on the budget the task has left. A task that spent most of its budget before it stopped can run out in the try.
- The fix try has the fix scope: it may not edit or make a test file. A task that stopped before its tests were written cannot be finished this way and ends at the fix cap.
- `goal answer` still prints that the builder starts the task over from its packet and that a kept branch stops the next start as leftover. For such a task that text is no longer what happens.
- Only the loop does this. `goal run` typed by hand still builds from the start and stops as leftover.
- None of this ran with a real helper.
