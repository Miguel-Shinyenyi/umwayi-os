section: Shadow mode, try 1
title: Three faults that kept a task from the queue to a merged pull request with no person stepping in
number: 437

This try fixed three faults seen live on 2026-12-14, one test module proves each, and no older test was changed.

- Q-0534: `checks_green` in `deploy/shadow.py` now counts only the newest run of each required check, read from the entries' detailsUrl run numbers. Stale SKIPPED jobs of a draft run no longer hide a green real run. A skipped run alone stays not green.
- Q-0519: `tools/merge_main.py` now resolves a textual conflict on a `number:` line of a known-limits part by taking main's number, then lets the clash repair renumber this branch's own parts. A change past the number line still asks first.
- Q-0533: the goal loop now fast-forwards the local task branch when the remote branch is strictly ahead of it, in the worktree when one holds the branch and clean, else by moving the ref. A diverged branch is never taken.

Not covered: non-required checks still read each entry alone, so a stale FAILED non-required check of an older run still reads as not green. The fast-forward fetches the task branch on every loop pass while the tips differ.
