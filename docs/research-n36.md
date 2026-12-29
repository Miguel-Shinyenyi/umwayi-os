# Research n36: a usage pause tries the swap again and holds no file line; the nearby base run runs only the failing modules (Q-1934, Q-1935, E56)

## Purpose

Q-1934. In e2e56 (08:20:01 to 08:50:43) task G-M0207 stopped at a usage limit when no other helper could take over. `usage_pause` slept 30 min in 1 s steps and never tried `limit_swap` again. Lane build-3 lost 1937 s. On wake the swap worked at once (qwen-next took over at 08:50:43). The paused task also held its plan files for the overlap rule, so goals that share those files could not start.

Q-1935. In e2e56, G-M0211 had 2 failing nearby tests. The branch run took 644 s. The base run took 666 s, because `nearby_base` ran every module that ran on the branch (40 modules in 4 batches), not the two that failed.

## Current state

`usage_pause(role, n, reset, retry=None)` in `umwayi/goalrun.py` calls `retry` every `RETRY_SWAP_S` (60) seconds of the wait. The caller passes `limit_swap`. A swap that works ends the wait, leaves its hand over in `_pause_took`, and the caller continues with the same hand over as a swap at the moment of the limit. No try is counted. The `Pause n of 8` line and the logbook entry are unchanged.

While it waits, a task writes a marker `T-NN.paused` (the wake epoch) in the goal folder (`goalstate.pause_path`). `goalfiles.paused_at_limit` reads it, and `lets_go` says True for a running task with a live marker, so `busy_files` leaves it out. A marker left by a crash stops counting a minute after its wake time. Before this, only the 10 minute idle rule released the files, and only when no event was written.

`nearby_tests` now passes `failing_modules(names, modules[:ran])` to `nearby_base`: the modules of the failing test ids, in run order, or all of them when no id names one. The cache key already holds the module tuple, so a later try with the same failures reuses the answer.

## Decisions log

- Retry every 60 s, no growth: the swap is a local read of the seat files, not a call to a loaded service, so a short fixed step costs nothing. A growing delay would only lengthen the wait.
- A marker file, not a new event kind: an event would reset the idle clock of `idle_s` and add a kind to the log table.
- The base run is cut to failing modules only. A failure that needs another module's state in the same process may not repeat on the base. Then the test counts as a branch failure, as before when the base was unavailable.

## Research

Kubernetes docs, Pod lifecycle, fetched 2026-12-29, https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/ : "After containers in a Pod exit, the kubelet restarts them with an exponential backoff delay (10s, 20s, 40s, ...), that is capped at 300 seconds (5 minutes)." The kubelet tries again on a timer and does not wait out one long fixed pause. Emulated: trying again on a timer, bounded by the pause. Not emulated: growth of the delay (see Decisions). The AWS Architecture Blog page on exponential backoff and jitter was fetched but its body text did not come through, so it is unfetched here.

pytest docs, cache plugin, fetched 2026-12-29, https://docs.pytest.org/en/stable/how-to/cache.html : "--lf, --last-failed - to only re-run the failures." Its example: "You have run only the two failing tests from the last run, while the 48 passing tests have not been run". Emulated: re-run only the failing units, here at module level. Not emulated: test level selection, because `unittest` batches run by module. Bazel test targets (unfetched) work the same way: a target is the unit that is re-run.

## Flow

Tasks of a goal are built in parallel in lanes and merged in order. Q-1934 sits in the lane that holds a task at a usage limit. The fix makes the swap automatic during the pause and frees the files for unrelated-by-time goals. Q-1935 sits at the end of a task's build, before the task goes to review, and makes the base comparison cost the failing modules only.

## Open questions

- A growing retry delay (as Kubernetes) if the swap check ever costs a call: not needed now.
