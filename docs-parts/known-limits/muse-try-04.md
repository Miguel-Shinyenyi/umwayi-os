section: Shadow mode, try 4
title: Three faults that kept a task from the queue to a merged pull request with no person stepping in
number: 442

This try fixed three faults seen live on 2026-12-14, and `tests/test_muse_try_04.py` proves each. No older test was changed.

- G-0187 T-02: the merge fix try started no builder, because every conflicted path had a `fix_scope_word`. The supervisor now resolves those paths by code first, as `tools/merge_main.py` does: a listed generated file takes main's version and is regenerated after the builder, a number-only known-limits part takes main's number, and clashing numbers are freed for the regenerate. Only the paths that are left go to the builder and into its scope. With nothing left no builder starts. A left path a builder may not touch still refuses as before.
- The same task: a head that was asked about once was never tried again. A `try` after which the task went to `running` and came back to `in review` with no builder `started` in between no longer counts, so the loop may try that head once more. A try in which a builder did run still counts, and so does a second try however it ended. A `try` with no run back to `in review` after it still counts.
- Q-0544, G-0194 T-02: a failed task whose clean worktree was still there got no fix try (`worktree_leftover`). When the leftover is the registered worktree of the same task on its branch with no uncommitted change, the try removes it and makes it again, as for a missing worktree. Anything else is refused as before.

Not covered: a merge fix try whose code resolution leaves a generated file the regenerate commands cannot rebuild still ends as a check failure, and the branch stays at its head. The loop retries a builder-less head only once.
