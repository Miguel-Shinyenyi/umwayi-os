date: 2026-12-14
pr: 418
what: an answered task with work on its branch and no pull request gets a fix try on that branch by the loop, where it was built from the start and stopped as leftover on every yes
tests: `tests/goal/test_answered_kept_branch.py` (4).

On 2026-12-14 the owner said yes to the same task four times, and each yes was thrown away. The task, G-0191 T-02, had been built. Its tester could not tell whether the work was right, so umwayi kept the work on the task's branch and asked the owner. The owner said yes. The loop then started the task from the very beginning, the fresh start found the task's own branch already there, called it left over, and stopped to ask again. The loop knew to work on a task where its work is, but only for a task that had a pull request.

It is like a tailor who is told to carry on with a half made coat, and each time takes a new roll of cloth, finds the half made coat on the table, and asks what to do with it. Now the tailor picks up the coat on the table. The picture stops being true in one place: the tailor here may mend and finish, but may not cut new test cloth.

This change does not touch `goal run` typed by hand, and the text that `goal answer` prints still says the builder starts over.
