section: Goals
title: What the check of a task's files against the rules does not see
number: 419

- It asks the rules about a write of each listed file by its path and action type only. A rule that refuses by a command word, a count or a time is not seen, and the builder meets it as before.
- A plan is refused (`ruled`) only when every platform in `goalrefuse.WRITES` is refused the file. A file that one platform may write passes the plan; the check before the builder starts then uses the goal's real builder.
- A platform whose write action is not in `goalrefuse.WRITES` is not checked.
- The check after a builder looks for a listed file that does not exist. A refused edit of a file that already exists is not seen there; the check before the builder covers it when the rules refuse by path.
- A task that waits for the owner for this reason cannot be finished by a helper. The owner makes the change, or answers no and plans the work without that file.
- `tools/fixed_date_tests.py` is not run in CI. Its 18 findings of 2026-12-13 are places to look, not proven faults.
- A panel vote with no answer from a judge is tried once a day for a head. On a day with no budget left, the pull request waits for the next day or for the owner's merge.
