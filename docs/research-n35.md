# Research n35: snapshot time and pre-loop time (Q-1937, Q-1940)

## Purpose
From a read only scan of e2e56 (7020 s of container time): 10 snapshots of about 140 s each (8 beside the run, 2 in series at the end), and a pre-loop of 226 s. This lane cuts the two serial snapshots at the end to one, takes the checksum while the tar is written, names what is big in each save, and runs the 13 helper version calls side by side.

Place in the flow: under every goal. The container wraps the driver. Slice start (pre-loop): the version calls (`helper_versions`) run before the driver starts. Slice end: after the driver, the old order was snapshot, session store save, sign in refresh, snapshot. Shadow mode and the goal flow need no owner step for either; the fix only removes waiting.

## Current state
- Before: `run_slice` called `live.before_end()` after the driver, then the end steps, then a second full save. Each save was about 141 s. `before_end` skipped only when a save was under 60 s old. The reason it was added (G-0724e, `docs/research-g0724e.md`): a preemption inside the end steps lost the whole slice.
- After: the reason is now covered by the SIGTERM delta (H04, `_save_on_term`, `snapshot.save_delta`; a restore unpacks it on top of the snapshot). When the driver ended with exit 0 and no `why`, the save before the end steps is left out and one line says so (`LINE_BEFORE_END_SKIPPED`). A restart or error exit keeps the save. The test `test_a_kill_in_the_end_steps_of_a_clean_slice_is_covered_by_the_delta` pins the reason. Cost of the choice: a kill in the end steps of a clean slice restores the last interval snapshot (up to 10 minutes old) plus the delta, which is bounded to 30 s of walking.
- `snapshot.save` wrote the tar, then read it all back to hash it (`_sha256(tmp)`). A `_HashingWriter` now hashes each block as the tar writer appends it (a tar writer only appends, so the running hash equals the file hash). `save_delta` does the same. `valid()` at restore still reads the file: that check stays.
- One line per save: `Snapshot N saved: M MB, F files, tar T s, hash H s; biggest folders: NAME MB, ...` (ten folders). Counted as the tar is written, no second walk. Not measured here: no Volume was read.
- `helper_versions` ran 13 `--version` calls in series (12 s in e2e56). Now a pool of at most `VERSION_WORKERS` = 8 threads; each call keeps its own 30 s timeout; the answer keeps the order and the single log line.

## Decisions log
- Emulated: incremental checkpoints. CRIU (fetched, https://criu.org/Incremental_dumps): "The `--track-mem` option makes criu ask kernel to monitor memory changes to optimize the subsequent dump." Here the delta is the incremental piece and the full save is the base; the full save before the end steps added no base the interval save had not. Not emulated: dirty tracking by the kernel (the delta walks mtimes) and a chain of incremental tars (restore applies one delta only).
- Hash while writing instead of a second read: the bytes are already in memory.
- Q-1938 (leave session paths out of the tar) is queued, not done: it needs the restore order proof first.

## Open questions
- Warm up skip (Q-1940 second half) is NOT done. The 5 serial warm turns that end `needs_rule` come from `umwayi/pool.py` (prime) through `umwayi/orient.py` `_one`, not from `deploy/container.py`. The lane brief limits edits to container.py and snapshot.py, and other builders hold pool.py. Recommendation: in `orient._one`, before the warm turn, read the last warm class of the agent from its warm record, and skip with one line (`Orientation: NAME skipped, its last warm up was needs_rule and the rules file has not changed`) while the stored rules sha equals the current one. Store the sha when a warm up fails with `needs_rule`. One task for the lane that owns orient.py.
- Should the interval save run less often now that the end has one save? Recommendation: wait for the next run's `Snapshot N saved` lines to show the biggest folders first.
