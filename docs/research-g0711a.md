# Research g0711a: the slice end, the review lane and the kill clock

## Purpose

Close e2e38 E38-42 (the end lines never printed: the container killed the driver 4200 s after the process start, the slice clock began about 6 min later), E38-43 (the review lane had no slice deadline and voted 1563 s), E38-47 (the phases line hid the lane), E38-46 and E38-33 (a new pull request or plan waited behind queue rows; stale plans held the plan cap), E38-38 (plan approval retries after the end ask), E38-41 (idle lanes after the end ask). Flow: slice end, panel steps, review lane. The fix makes the end orderly and automatic.

## Current state

- `deploy/driver.py` `effective_slice_s`: the slice is `slice_s` minus the boot seconds, so the slice deadline falls before the container's kill (`deploy/container.py` MARGIN_S 600 stays as the grace).
- `say_end_lines` says `Slice spent`, `Top 3 cost`, `Votes`, the lanes and the amendments once; before the late panel steps when the end is within 300 s; and on SIGTERM.
- `review_argv` passes `--slice-seconds` and `--deadline` (wall clock epoch). `review_wait` waits to the deadline plus 120 s.
- The lane writes its phase seconds to `review-phases.json` (keyed by the slice id); `phases_line` adds them after the main figures.
- The lane runs in rounds (at most 4): a pull request or plan with no vote row that appears after a round began ends the queue step, and the next round reads it first.
- `goalloop._ready_total` counts a waiting plan only for two slices of an hour.
- The retry of a plan approval needs `BUILD_MIN_S` left (as a new vote did). After the end ask, an idle lane starts a review pass when a plan or answer waits (`idle_vote_due`, at most 8 passes).
- Tests: `tests/test_g0711a_slice_end.py` (14 tests, all fail on the old code).
- Live lines for the next Modal run: `Slice spent:` and `Top 3 cost` before the container steps, with no `driver_timeout`; `Panel phases: ... ; review lane (inside review wait): plans N s, queue N s`; the review lane ends within 120 s of the slice end; `the end was asked and no build fits. The review lane votes ...`; a `Panel skipped plan ... no_build_time` instead of approval refusals near the end.

## Decisions log

- Fetched https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/ : "Once the grace period has expired, the KILL signal is sent to any remaining processes". The kill comes after a period that starts with the stop request. Emulated: the slice end (the stop request) is placed inside the kill window, with SIGTERM handled to say the end lines. Not emulated: the container still kills by subprocess timeout; no SIGTERM step was added there (the driver handler covers a TERM from any caller).
- The page does not say what the period counts from; that part is not a source.
- The order plans before queue rows already held inside one pass. The fault was that the lane never looked again. The rounds fix that.
- E38-38: the end ask itself does not stop approvals, the time left does (`build_time_ok`, and now the retry path).
- E38-41: only a plan or an answer that waits starts the idle pass. A queue row alone does not (no cheap read of queue rows was added).

## Open questions

- Whether the container should send SIGTERM before the kill. ANSWERED in G-0711d: yes. `container._run` now sends SIGTERM at the timeout and SIGKILL after `TERM_GRACE_S` (20 s), the pod rule quoted above (a stop request, a grace period, then KILL). The driver's SIGTERM handler now runs against the real kill. Not verified here: that `runuser` forwards the TERM to the driver; the next Modal run shows it as the `Slice spent` line before the container's end.
- The 7200 s stale age is a constant, not read from the slice length.
