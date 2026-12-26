# Research g0705f: loop picks and loop lines

## Purpose
Four faults of the goal loop (umwayi/goalloop.py) seen in runs e2e36 and e2e37: a line said twice (E37-01), two lanes starting one fix try (E37-03), a release line with a false cause (Q-1447), and no fix try after the slice end signal (Q-1442 loop part, with the lane busy line).
Flow place: goals build in parallel by lanes; fix try handles what slips; the loop picks the work. Each fix makes a pick or a log line true.

## Current state
- E37-01: `_tree_sync` lists each leaf once per word and says `leaf N is back` through `note_once`. The text no longer promises a split into tasks (no pass makes one).
- E37-03: `_fix_claim` is a non-blocking flock on `.umwayi/fixclaim-GOAL-TASK.lock`, taken before the start line and held until the try ends. The losing lane says nothing. The count of failed tries is read again after the claim.
- Q-1447: `_note_released` says `no helper and no event for N minutes` for an idle release, once; the failed streak line is unchanged.
- Q-1442: `build_may_start` lets a fix try start after SIGUSR1 while time left is at least the fix floor; a build never does. `_drain_hold` starts ready fix tries in the pass the signal ends, and says `Loop: slice end held: N fix try(s) ready, S s left; ...`. Each build lane says `Lane build-N busy S s of T s` once at its end.
- Root cause of E37-01 outside my files: `treesync.run` lists one leaf for each event (a stopped goal and its stopped task), so `applied` holds the leaf twice and the count says 2. Lane DG owns treesync; the loop now ignores the repeat.
- Not mine, builder DE: the driver part of Q-1442 (panel runs beside the loops).

## Decisions log
- Emulated: Kubernetes Lease. Source (fetched): https://kubernetes.io/docs/concepts/architecture/leases/ . Quote: "Kubernetes also uses Leases to ensure only one instance of a component is running at any given time." Emulated: one holder per item, claimed before work. Not emulated: renewal and expiry; the kernel frees a flock when its holder dies.
- Emulated: event reason names the true trigger. Source (fetched): https://kubernetes.io/docs/reference/kubernetes-api/cluster-resources/event-v1/ . Quote: "reason is a short, machine understandable string that gives the reason for the transition into the object's current status." Applied to Q-1447.
- Emulated: graceful termination. Source (fetched): https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/ . Quote: "Typically, with this graceful termination of the pod, kubelet makes requests to the container runtime to attempt to stop the containers in the pod by first sending a TERM (aka. SIGTERM) signal, with a grace period timeout, to the main process in each container." Work in hand finishes inside a grace period. Applied to Q-1442: a ready fix try starts while time is left; no new build starts.
- Not fetched (unfetched): Kubernetes event aggregation into a count (E37-01 spec); the repeat is dropped by `note_once` instead.
- Test, old code fails: tests/test_g0705f_loop.py (6 failures and 6 errors on old goalloop.py, none on new). Edited pin: tests/test_g0702c_tree_halted.py (wording and real loop state).

## Open questions
- Answered by the owner: a leaf sent back again after a vetting says its line again. The key holds the vet count (.umwayi/back-revets.json).
- Live lines for the next Modal run: `Loop: leaf N is back` once per leaf; one `Fix try K of 3 starts by itself` per try with no `another lane of this loop works on it`; `no longer holds the file line (no helper and no event for N minutes)`; `Loop: slice end held: N fix try(s) ready` followed by a fix try start; `Lane build-N busy S s of T s`.
