section: Goals
title: What the quick tests before a publish do not cover
number: 422

- The list is the `quick` job of CI, at most 180 counted seconds of test files. A failure that only a full shard finds still reaches the pull request, and the CI step of the loop handles it there.
- The list comes from `tools/ci_plan.py` of the task's own branch, as the merge tool and the tests do. A builder that changed that tool changes the list; the pull request's CI on GitHub is still the record.
- The tool compares the branch with the `origin/main` the root last fetched. A list made on an old `origin/main` can name more files than CI will.
- A worktree that is not clean, is not at the branch tip or cannot be made again runs nothing, and the push goes on. So does a tool that fails or runs too long.
- A publish now takes up to a few minutes longer. A quick test file that does not end in the tool time limit counts as failed, as a listed one does.
- `tools.ci_shards check` compares bytes. It does not say which entries are out of order.
- None of this ran with a real helper.
