# Research G-0714e: cost lines, the logbook hop, the roster and amendment lines, the boot lines and the automatic prune

## Purpose

Owner order, 2026-12-27: umwayi-os shows the UU of each run, never hangs on the main thread, proves who sat in a vote, says why no amendment was applied, prints one honest boot state, and avoids unnecessary memory growth itself, on this device and in the Modal volume. Sources in the issue list: Q-1611 to Q-1617, E39-16, E39-20, E39-35, guide G-0405 and G-0406.

Flow: this sits at the end of the owner's flow (goals, tasks, PRs, slice). It makes the slice end lines carry the proof the guide asks for, and it makes housekeeping automatic so the owner does not clean the volume.

## Current state

- `Slice spent` gave sums and a top 3. No line named each run. `budget.run_table` now prints one line per run (task, role, agent, seconds, declared UU, measured UU or `unknown`), from the loop end lines (`budget.run_rows`) and the ledger. No Modal volume is read.
- An Aider run that the proxy refused (413) settled `unknown 100 UU`: the proxy wrote a token row only for answers below 400. A refused call now writes a row of 0, so the run is measured at 0. The proxy count is exact, so for the Aider route it is read before the rounded `Tokens:` display of Aider.
- `votepool._hop` waited with no limit for the main thread. It now waits `UMWAYI_HOP_TIMEOUT_S` (default 60), cancels the call and raises `HopTimeout` (`log_fault`). The driver says the vote is not counted and starts again in the next pass.
- The judge draw marked the seats judge1, judge2, reserve, so the reserve had the newest tick and with three helpers the order never turned (copilot sat only as reserve). The reserve is marked first now.
- Slice end lines: `Judge roster: N agents of M helpers, K outside the projects.json panel.`, `Judge seats: V votes seated, no vote seated one agent twice.`, `Amendments applied: none (voted N: refused R, no seat S; nothing filed).`, `Pruned: M MB.`
- Boot: a program with no login line (gemini) is named and not counted. One `Sign-in result after the probes` line gives the final state of each helper. A halt line no longer says `after the running fix try` when no lane holds the fix claim (`goalloop._fix_running_now`).

## Decisions log

- Prune is a fixed allow list in `deploy/prune.py`: session files older than 30 days (`UMWAYI_PRUNE_SESSION_DAYS`), snapshots beyond the newest 3 and `.tmp` leftovers older than a day, outside patches older than 14 days (`UMWAYI_PRUNE_PATCH_DAYS`), and `docker image prune -f` plus `docker builder prune -f --filter until=168h` only on a host with docker and never in the Modal container. Never a login, a volume, the logbook or a worktree. `UMWAYI_PRUNE=0` turns it off. At most 5000 files a kind in one pass.
- The Volume side runs in the container before the restore (it knows the store). The driver side runs at the slice start. Bytes are noted in `.prune-slice.json` of the home and printed once as `Pruned: M MB`.
- Emulated: Docker prune with an age filter, logrotate (age based removal, a fixed keep count), and the kubelet image collector (a bounded, automatic pass, never a manual step). Not emulated: kubelet's disk percentage trigger, because the Volume has no free space reading here; the age rule is the bound.
- Not built: a prune of finished task worktrees. A worktree given back is already gone and one in use must stay, so nothing is in the list.
- Boot: the start line stays (it is labelled as counted from login files). The truth comes in one line after the probes, so a reader has one place that does not contradict itself.

## Open questions

- Is 30 days right for sessions of a helper that is used rarely? A session older than that is lost and the helper starts a fresh one. Recommendation: keep 30; the word `UMWAYI_PRUNE_SESSION_DAYS` moves it.
- Should the hop timeout count against the vote after a number of repeats? Recommendation: no, a stalled main thread is not the judge's fault; the free restart is bounded by the slice.

Sources:
- Docker, Prune unused Docker objects, fetched 2026-12-27, https://docs.docker.com/engine/manage-resources/pruning/: "By default, `docker image prune` only cleans up _dangling_ images." and a filter example "to only consider images created more than 24 hours ago".
- logrotate(8), fetched 2026-12-27, https://man7.org/linux/man-pages/man8/logrotate.8.html: "It allows automatic rotation, compression, removal, and mailing of log files." and the option "Do not rotate logs which are less than <count> days old."
- Kubernetes, Garbage collection, https://kubernetes.io/docs/concepts/architecture/garbage-collection/: fetched, but the page text for the image thresholds did not load; the kubelet flags `--image-gc-high-threshold` (85) and `--image-gc-low-threshold` (80) are named from memory and are unfetched.
