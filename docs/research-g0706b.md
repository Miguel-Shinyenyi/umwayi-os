# Research g0706b: panel fallbacks, kept votes, chain end, timer

## Purpose

Six panel faults of e2e37 (E37-12, Q-1488, E37-23, NEW-A-06, NEW-A-08, E37-22). Flow position: panel chat -> main goal -> goals -> tasks. These fixes sit in the panel steps after the loop. In shadow mode the panel stands in for the owner, so no step may end in "no verdict", a person or a timer denial.

## Current state

- E37-12: `judgelog.JudgeLog` says one line per silent ask (judge, cause word, seconds). `JudgeLog.next_vote` starts each queue row as a new vote. The queue vote replaces a silent seat again and again from the same roster in shadow mode (`needsyou.MAX_RESEATS`).
- Q-1488: `shadow.deferred_first` puts kept plan and answer votes at the head of the next slice. Used in `driver.py` (`waiting_plans`, answers sort). Queue rows already did it.
- E37-23: `panelstep.chain_end_due` lets a chain end answer run before the gap slot, kept vote and turn cap checks of the driver.
- NEW-A-06: `amendvote.start_vote` uses the roster fallback, replaces silent seats, keeps the vote when no seat is free. `amendlane` prints the full cause.
- NEW-A-08: `goalstate._panel_holds` keeps a renewed ask alive in shadow mode unless the cause is the owner's alone.
- E37-22: `driver.cap_applies` lifts the plan count cap in shadow mode. The vote time of the slice stays the limit.

## Decisions log

- Seats: emulate quorum degradation of a scheduler (fewer seats, same rule, then wait). Not emulated: lowering the two platform floor of `amend.check_judges`.
  Source (fetched): https://kubernetes.io/docs/concepts/workloads/controllers/job/ : "A Job creates one or more Pods and will continue to retry execution of the Pods until a specified number of them successfully terminate." (the retry-until-bound idea; the page text on backoffLimit was past the fetched part, so that sentence is unfetched).
- Timer: a lease is renewed by its holder, not denied while the holder lives.
  Source (fetched): https://kubernetes.io/docs/concepts/architecture/leases/ : "Under the hood, every kubelet heartbeat is an update request to this Lease object, updating the spec.renewTime field for the Lease."
  Emulated: renewal of the ask instead of denial. Not emulated: the lease timeout still ends a wait that is the owner's alone (money, key, guard file).
- Head of queue for kept votes: requeue at the head (unfetched, from memory of work queues).
- Per vote state reset: a retry is not counted against a judge that was not asked (our own finding in `_streak`).
- No new caps (owner order, open budget mode). The plan count cap is lifted in shadow mode only.

## Open questions

- A kept vote goes first in every slice with no retry cap. A row that never gets seats is asked once per slice, which costs little. Add a cap only if the owner wants one.
- `docs/panel.md` line 528 still says "then it is denied as before". The main session must change it (this lane may not edit that file).
- A chain end whose day gate or yes rule says no falls into `_rechecks_used`, which prints the "goes to the owner" line. Queue a task to make that line shadow-clean.
