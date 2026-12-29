# Research n39: the judge hold counts only open pull requests and expires (third audit of the e56 branch)

## Purpose

The third read only audit of `hub/integ-e56` said not ready with one blocker. `roleseats.standby_need` (N37) counted every task whose state is `in review`. N38 had fixed the same case in `goal._in_review`: a task from an earlier run with no open pull request is not a wait. With the stale task counted, the judge hold stayed on for the whole run and starved the builders of the held helper. Small items came with it: the drain flag was never cleared by a restarted loop, the `_drain_short` docstring was untrue, a builder dropped by the hold showed `cause: not_free`, and ten files had a first docstring line that the code map cannot use.

## Current state

- B1. The pure part of the N38 filter is now `goalpr.split_by_open_pr(root, found, heads)`. It returns (kept, dropped). `goal._in_review` and `roleseats.standby_need` both call it; the logic is not copied. N38's tests pass unchanged. A read error (heads None, a busy logbook, any fault) keeps the pair, so the hold is kept on a doubt, as the count is.
- B1 time release. `STANDBY_MAX_S = 2600`, one slice (`gapfeed.DEFAULT_SLICE_S`; a test pins the two together). The hold keeps a clock for what it waits for (the waiting plans and the live tasks in review). When the same votes are waited for one slice, `standby_need` answers (False, empty) and `standby_lines` says once: `Draw: the judge hold ends: no vote came in 2600 s, so the held helper is free for builders again.` A different set of votes starts the clock again. No vote wanted removes the clock.
- R2. `roleseats.reset_standby()` clears the drain flag, the clocks and the memo. `goalloop.run_loop` calls it where it clears `_DRAIN` and `END_ASK`.
- R5. The `_drain_short` docstring now says what the code does: at most `DRAIN_SHORT_PASSES` passes of one loop run go on, each pass that answers True counts. The second pick (the normal pass picks the task again) is not removed. The pick under the file lock is not handed to the normal pass, because a stale handed pick could start a task that was taken in between. The cost is one more read of the plan files, once per pass, at most three passes.
- N1. `goalrun.start_cause` answers `standby` when the builder's helper is in `roleseats.standby_helpers`. `START_CAUSES` has the word.
- Docstrings. Line 1 of ten module docstrings is one plain sentence under 160 characters, with the old text kept as the next paragraph.

## Decisions log

- One filter, one home. It sits in `goalpr` because both callers already import it (lazily in roleseats), so there is no import cycle.
- The time release is keyed by what is waited for, not by a plain timer from the first hold. A plan that is answered and a new one that waits are different votes, so a busy run does not release a hold that is still useful.
- The limit is one slice and not a new env name, so `docs/environment.md` needs no row.
- `standby` is checked last in `start_cause`, after every cause that makes the agent not eligible, because a held agent is otherwise free.

## Open questions

- Should the release be one slice or half a slice? Recommendation: one slice. A judge vote of a real pull request takes minutes; a hold that lasts a whole slice with no change is a fault, and half a slice would release holds of slow but real votes.
- Should the second pick in `_drain_short` be shared? Recommendation: no, see R5.

## Research

Kubernetes docs, Leases, fetched 2026-12-29, https://kubernetes.io/docs/concepts/architecture/leases/ : "every kubelet heartbeat is an update request to this Lease object, updating the spec.renewTime field for the Lease. The Kubernetes control plane uses the time stamp of this field to determine the availability of this Node." And for stand-by instances: "Kubernetes also uses Leases to ensure only one instance of a component is running at any given time ... where only one instance of the component should be actively running while the other instances are on stand-by." The page lists `leaseDurationSeconds` and `renewTime` in its example; the expiry rule itself is on the Nodes page (unfetched). Emulated: a hold that expires when its renewal stops. The renewal here is a change in what is waited for, and the duration is `STANDBY_MAX_S`. Not emulated: a holder identity, a renewal write, or a takeover by another instance.

## Flow

Task start draw: the builder draw skips the held helper (`roleseats.standby_keep`); the cause word `standby` shows in the start redraw line. Shadow mode panel: the held helper keeps a judge seat for a plan or pull request that waits for its two judges. The fix makes two things automatic: a stale in-review task no longer needs the owner to clear it, and a stuck hold lets go after one slice.

Live lines for the next Modal run: `Draw: the judge hold ends: no vote came in 2600 s, ...`; `cause: standby` in `Draw at start`; no `Draw: ... is held back` line for a task in review with no open pull request.
