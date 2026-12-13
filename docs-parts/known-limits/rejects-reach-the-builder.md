section: The panel
title: What a fix try after a reject of the panel still cannot do
number: 414

- A fix try may not edit a test file. A reject for `tests_missing` can therefore not be cured by a fix try: the builder is told to name the covering test in the status part.
- The builder is told the judges' words, not their line. A reason that only the line holds does not reach it.
- A fix builder that was blocked after it changed files leaves a worktree that is not clean. The next try is refused for that and, after three starts, the pull request is left to the owner.
- A split vote on a plan or on an answer still goes to the owner. Only a split in the merge step starts a fix try.
- A task that was resumed after a signal starts its builder again in the kept worktree. Work the builder had not written to disk is lost.
- Ctrl-C on a `goal run` by hand also puts the task back to `queued`. To end a task for good use `goal stop`.
- None of this ran with real helpers.
