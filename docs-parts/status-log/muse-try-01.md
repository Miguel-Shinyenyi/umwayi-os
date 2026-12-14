date: 2026-12-14
pr: 425
what: only the newest run of each required check counts for the panel, the merge tool solves a conflict on the number line of a known limits part, and the loop takes a push from outside to a task's pull request
tests: `tests/test_muse_try_01.py` (14).

On 2026-12-14 the loop built three small tasks, two judges accepted each, every test passed, and nothing merged: a person pressed the button on pull requests 422, 423 and 424. umwayi opens a pull request as a draft, GitHub runs the tests once for the draft and skips every job, and that skipped run stayed in the list beside the real one. The panel read the skipped job as a test that had not passed.

It is like a referee with two score sheets for one match, an empty one from the warm up and a full one from the game, who refuses to name a winner because one sheet is empty. Now the referee reads the newest sheet.

Muse Code built this as its first of ten tries. A check outside the required ones is still read entry by entry, and a branch that diverged from its remote is never taken.
