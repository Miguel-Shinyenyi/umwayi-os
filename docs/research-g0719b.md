# Research G-0719b: the ask clock cap and the seed proof (guide G-0413 notes 2 and 3)

## Purpose

The ask clock (`umwayi/askclock.py`, G-0718c) holds an ask while no slice runs. Without a limit, a dead run holds an ask open for days and says nothing. Where in the flow: the panel's gate for a task that needs an answer. The fix makes two things automatic: one pause is counted for at most 24 h, and the slice end line says the paused time. Note 3 asks for proof that the seed rewrite of `input_filePath__prefix` touches only that key, in the Modal copy only.

## Current state

- Before: `paused_s` summed every stop in full. The start line named a stop. The end lines said nothing of the clock.
- Now: `askclock.MAX_PAUSE_S` is 24 h. `paused_s` counts the first 24 h of each stop (and of the open stop). `Driver.ask_clock_mark(start=True)` keeps the stop it found and prints `Ask clock: the stop of N h is counted for 24 h only (cap of one pause), so the asks wait no longer for it.` when the cap bites. `say_end_lines` prints `Ask clock: paused 8 h at the start of this slice, held for the asks.` (minutes under one hour; capped at 24 h). `umwayi/logbook.py` is not changed.
- Seed: `deploy/seed.py _rewrite_prefixes` reads and writes only the placed copy (`root/rules.yaml` or its `.seed-new` temp). The owner copy on the Mac is read by `seed.plan` only. `PREFIX_LINE` matches four keys and only a value that ends a path in `-worktrees`.

## Decisions log

Options for the cap: 1 hour (the stop threshold, no gain), 6 h (the panel window, too short for a night), 24 h, 7 days (the plan ask, too long). Chosen: 24 h. A stop longer than a day is a dead run, not a pause, and the ask then ages by the wall clock again for the rest.

Research (fetched 2026-12-28):
- Temporal, https://docs.temporal.io/encyclopedia/detecting-activity-failures : "A Heartbeat Timeout is the maximum time between Activity Heartbeats." and "If this timeout is reached, the Activity Task fails and a retry occurs if a Retry Policy dictates it." Emulated: a missing heartbeat is capped by a fixed limit, then the work is treated as failed. Same page: "A Schedule-To-Close Timeout is the maximum amount of time allowed for the overall Activity Execution." Emulated: an overall bound that no pause can stretch.
- Kubernetes Leases, https://kubernetes.io/docs/concepts/architecture/leases/ : "Expired leases from kube-apiservers that no longer exist are garbage collected by new kube-apiservers after 1 hour." The example lease shows `leaseDurationSeconds: 3600`. Emulated: a holder that stops renewing loses the hold after a fixed duration. Not emulated: garbage collection (the ask is not deleted, it ages again). The page did not give the node lease duration in the text read; I did not use it.
- Not fetched, not used: Airflow sensor timeouts, Nomad heartbeat grace.
- Recommendation: 24 h. No research found a better value; the cap is a constant, `MAX_PAUSE_S`, easy to change.

Seed proof: `tests/test_g0350a_personal_files.py::test_the_owner_copy_is_never_written_and_only_the_prefix_keys_of_a_worktree_root_change`. It checks the source bytes and mtime, no temp file beside it, the store copy bytes, and that only lines of the four keys with a Mac worktree root changed (a prefix key with a plain path and another key with a worktree path stay). It passes on old code too: the rewrite was already safe, this is the pin.

Proof of the cap: `PauseCapTests` in `tests/test_g0718c_ask_clock.py`. Fail first: on a `git archive HEAD` copy, 5 of the 6 new tests fail or error (no cap, no `cap_line`, no `end_line`).

Live lines for the next Modal run: `Ask clock: paused N h at the start of this slice, held for the asks.` in the end lines after a stop; `Ask clock: the stop of N h is counted for 24 h only` after a stop over a day.

## Open questions

- The end line says the stop found at this slice's start, not the sum over all asks. Is the sum wanted? Recommendation: no, one stop per line is enough to read.
