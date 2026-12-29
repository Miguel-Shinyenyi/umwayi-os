# Research n23: a stale entry in the merge wait (Q-1906)

## Purpose

The e2e55 log (line 837) said "Slice end hold: the veto window of pull request #601 ended, the merge step runs now". PR 601 was merged the day before. Its entry was still in `.umwayi/merge-wait.json`. `slicehold.due_windows` returns every entry whose window ended. The `gone` check (`gone_windows`) looked only at windows still open. So the hold asked the merge step about a finished pull request.

## Current state

- `deploy/slicehold.py` `hold_for_veto`: before a due window is acted on, `gone_windows` reads the state of its pull request (the shared batch read, one cached list read). If it is merged or closed: one line (`LINE_STALE`: "Slice end hold: pull request #N is already merged, its entry leaves the merge wait"), the entry leaves the file, `merge_judged` is not asked for it. An unreadable state keeps the old behaviour (fail open).
- `deploy/driver.py` `merge_judged`: at the start of the pass the same read drops entries of merged or closed pull requests and rewrites the file. The old code kept them: `loop_pulls` leaves a closed pull request out, so no code path popped its entry, and the file carried it across slices. This is a small change in the same function path, so it is done here.
- Reproduced with a fixture (ended window, PR state MERGED): old code printed the "merge step runs now" line, asked the merge step once and kept the entry. New code prints one "already merged" line, asks nothing, and the file is empty.
- Guard files are untouched.

## Decisions log

- The check reuses `gone_windows`, so one reader decides "gone" for open and ended windows. No second GitHub reader.
- The read is made once for each due entry (an entry is tried once per hold), so it is bounded and needs no extra `CLOSED_LOOK_S` timer.
- The drop in `merge_judged` costs one cached batch read per pass for each entry, and writes the file only when something was dropped.

Research. Source (fetched): Zuul gating, https://zuul-ci.org/docs/zuul/latest/gating.html. Quote: "Since C failed, Zuul will report its failure and drop C from the queue, keeping D and E". Emulated: a queue removes entries that are finished, instead of acting on them again. Not emulated: Zuul's dependent re-queue of later items (not needed, entries here are independent). The page says nothing about abandoned or closed changes; that part is our own reading of the GitHub state. A second source, the GitHub merge queue docs, was not fetched (unfetched).

## Open questions

- None open. Next Modal run: look for "is already merged, its entry leaves the merge wait" and no "merge step runs now" for a pull request that is merged.
