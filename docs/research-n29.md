# Research n29: a draft opened in the last pass of a slice is marked ready at the slice end (Q-1926, E56-12)

## Purpose

In e2e56 the run opened its own pull request #608 at 09:03:30. The goal loops had been asked to end at 09:03:22 and 09:03:41 to 09:03:54. The only caller of `goalpr.mark_ready` is `goalloop._mark_ready`, which runs in a loop pass. No pass ran again, so #608 stayed a draft, every CI job was skipped, and the panel said `the checks of pull request #608 still run`. The draft held the one pull request slot for the next run.

## Current state

`goalloop.ready_at_end(ctx, ...)` is the end step. It reads the pull requests the logbook says umwayi opened for a task in review (`goalci._published`), keeps the open ones not yet tried, and for each one that GitHub says is an open draft (`goalpr.is_draft`) asks `goalpr.mark_ready` (`goalcombine.mark_goal_ready` for the pull request of a combined goal). `mark_ready` itself returns `waits` until the draft's runs have all ended (`idle_draft`), so the step polls every 10 s, at most 240 s (`READY_END_WAIT_S`), and the slice deadline less `CI_WAIT_MARGIN_S` cuts it shorter. It asks the `goal_publish` rule as a loop pass does, and the logbook entry `pull request ready attempt starts` makes it once for each pull request. One line: `Ready at slice end: pull request #N was marked ready after S s ...`. A refusal, a failed try, or a draft whose runs did not end in time says one line and the pull request is looked at again at the next slice end.

`Driver.ready_at_slice_end` (deploy/driver.py) calls it after each loop result (and after each loop restart), before the review wait and the panel steps, so the panel waits on a real CI run. It never raises. No subprocess was added in umwayi/: the function calls the goal module's own `mark_ready`.

The panel line is honest now: `Driver.checks_still_run` and the wait line say `pull request #N is a draft, its checks are skipped until it is marked ready` when `PrBatch.is_draft` says so. With a replaced reader (a test) the old words stay.

## Decisions log

- The end step sits before the panel steps, not in the slice end hold: the panel's own pass already polls a pull request that waits for CI, so a draft marked ready at once gets its CI run inside the same slice.
- One function in the goal module, called by the driver, so the rule check, the once mark and the lines are the loop pass's own.
- 240 s wait: the skipped draft runs end in seconds to a minute; a longer wait costs slice time. A draft left over is tried again at the next end step.
- A pull request that is not a draft, is closed, or whose head is not the task branch is never touched (`is_draft` is not True).

## Research

GitHub Docs, events that trigger workflows, fetched 2026-12-29, https://docs.github.com/en/actions/using-workflows/events-that-trigger-workflows : "By default, a workflow only runs when a `pull_request` event's activity type is `opened`, `synchronize`, or `reopened`." The page lists `ready_for_review` as an activity type to ask for with `types`, and this repo's ci.yml does ask for it. So a draft opened and not marked ready never sees the real run; marking it ready fires `ready_for_review`. A merge queue acts the same way: it enters a request only when its required checks can run. Emulated: the order of GitHub's own flow (open as draft, let the draft runs end, mark ready) with a bounded wait. Not emulated: a webhook that reacts to the end of the draft runs; the driver polls, as it does for CI elsewhere.

## Flow

Goals form pull requests; tasks are built in parallel and merged in sequence; the end of the slice is where this sits. The fix makes automatic the step that a loop pass did and a last pass could not: the pull request opened late in the slice is made ready by the end step, so the panel can vote and merge on a real CI run and the one slot is freed.

## Open questions

Should the end step also run when the slice ends by a kill switch? Recommendation: no. The kill switch stops all writes, and `mark_ready` already returns `kill`.
