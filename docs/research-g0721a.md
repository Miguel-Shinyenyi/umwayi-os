# Research G-0721a: the next branch after a merge

## Purpose

Run the merge when the veto window of an accepted green pull request ends, and publish the oldest waiting ready task right after a merge. Linked from [panel.md](panel.md). Evidence: Modal run e2e48, pull request 590.

## Current state

Fetched 2026-12-28.

1. Zuul gating, https://zuul-ci.org/docs/zuul/latest/gating.html (fetched). Quote: Zuul "starts immediately testing all of the changes in parallel", and once the changes ahead merge the next follows, as when Zuul "will merge change A followed by change B." Emulated: the next queued change moves the moment the one ahead lands, with no wait for a later full pass. Not emulated: speculative testing of the queue in parallel (the loop opens one pull request at a time).
2. GitHub merge queue, https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue (fetched). Quote: "A merge queue will wait for required checks to be reported before it can proceed with merging." The page does not say what starts the next entry, so only the checks first rule is cited. Emulated: the merge runs as soon as its wait is over.

Findings in the code (e2e48): the watcher said a head once, so a pull request whose veto window ended at the same head was never written to `.umwayi/merge-now.json` again; no pass came between the end of the window (04:28:47) and the merge (04:34:34). The publish step lives in the loop, which was over, so task T-01 of G-M0170 stayed in review.

## Decisions log

- `mergewatch.LINE_WINDOW` and a key with the window flag: an ended window is a new finding at the same head.
- `Driver.merge_due`: the review lane ends its queue step once for each ended window, so `merge_green_first` runs next.
- `panelstep` says `Panel: pull request #N is already merged. Nothing to do.` and returns the same word.
- `goalloop.publish_next` runs the existing `_publish` (fresh open list, one pull request, oldest first) and `Driver.publish_after_merge` calls it right after a merge, even when the slice end was asked. The kill switch holds it.

## Open questions

None.
