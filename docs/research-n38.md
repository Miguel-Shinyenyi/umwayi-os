# Research n38: a task in review waits for gap rows only while its pull request is open (e2e57)

## Purpose

In e2e57 (14:45:26, 14:49:00, 14:53:44) the log said `Gap rows wait with no count: G-M0206 T-01 of 1 is in review, so the loop waits for its checks or for the one pull request slot`. No pull request was open (`gh pr list` was empty). G-M0206 T-01 was in review from an earlier run, a kept branch that was never published (Q-1914, Q-1918). `goal._in_review` (N25) counted every task whose logbook state is `in review`, so no pass counted against the gap rows until the cap of `gapfeed.WAIT_CAP_S` (3600 s, N27).

## Current state

`goal._in_review(ctx)` still lists the tasks in review of goals that are not stopped. It then reads the open pull request heads once (`goalpr.open_heads`, the list the loop already reads) and keeps a task when one of these is true:

- the number the logbook records for it (`goalpr.own_number_read`) is open;
- an open head names its goal and is the goal branch or its own task branch;
- the logbook could not be read.

If the list cannot be read, the repo is not on GitHub, or anything raises, every task in review is kept: the old behaviour, so a network error never loses the wait. A task left out says once per task: `In review with no open pull request: goal G task T is not waited for.` (`gapfeed.LINE_NO_PR`). No existing test changed: the tests of N25 and N27 patch `_in_review` or read a root with no GitHub origin.

## Decisions log

- The check lives in `_in_review`, so `park_stale_rows` and the wait cap need no change.
- One `open_heads` read per call, no `gh` call per task. The number comes from the local logbook.
- Doubt counts the task. A wrongly dropped wait parks rows early; a wrongly kept one costs at most the cap.
- The line is said once per task for the life of the process.

## Open questions

- A task in review with no open pull request and an unpublished branch stays in review. Should the loop publish it or reset it? Recommendation: leave it to the ready-at-end step (N30); a reset needs the logbook, a guard file.

## Research

Kubernetes docs, Leases, fetched 2026-12-29, https://kubernetes.io/docs/concepts/architecture/leases/ : "every kubelet heartbeat is an update request to this Lease object, updating the spec.renewTime field for the Lease. The Kubernetes control plane uses the time stamp of this field to determine the availability of this Node." A holder counts only while it renews. Emulated: a task in review is a holder that counts only while the live source (the open pull request list) still shows it. Not emulated: a lease duration and a renewal clock; the open list read each pass is the renewal, and the existing cap stays as the outer bound. etcd lease TTL: unfetched.

## Flow

Gap rows go back to goal creation (a gap row is a task that failed and waits for a plan). One pull request at a time: a task in review is a real wait only while its pull request holds the slot. The fix makes the count automatic: with no open pull request the passes count at once, so stale rows park or replan without the one hour wait.

Live line for the next Modal run: `In review with no open pull request: goal G-M0206 task T-01 is not waited for.` and no `Gap rows wait with no count` while `gh pr list` is empty.
