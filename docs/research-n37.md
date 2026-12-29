# Research n37: a standby judge seat held back from the builder draw (Q-1933, E56)

## Purpose

Builders and judges draw from the same helper accounts. In e2e56 the builders spent the codex and copilot usage windows, so one agent in one helper was free for the judge seats. The panel could not seat two judges for pull request 608. Its checks were green and it never merged. The two judge quorum stays. The builder draw must leave enough judge capacity.

## Current state

`roleseats.eligible(root, "builder")` and `roleseats.pool(root, "builder", ...)` drop the agents of a held helper (`standby_keep`). The tester, guide, check and judge draws are unchanged, so a held helper still sits there.

`standby_need` reads the goal records. A judge is needed when a plan of a goal waits for its vote (its guide is the author) or a task is in review (its builder is the author). Without a need nothing is held. A record that cannot be read means no hold.

`standby_helpers` counts the judge-capable free helpers (an agent in `eligible(root, "judge")`), without the helper of an author. From 3 such helpers downwards (`STANDBY_AT`) it holds the helper with the most judge agents (a tie: the fewest runs in its window, then its name). It holds a second helper while the held judge agents are fewer than 2 (`STANDBY_AGENTS`).

A drain (SIGUSR1 in `goalloop`) calls `roleseats.release_standby()`: nothing is held after it. `UMWAYI_STANDBY_JUDGE=0` switches the hold off.

One log line per task and helper: `Draw: HELPER is held back from the builder draw for task G/T: it keeps a judge seat free (N judge-capable helpers free, a plan or pull request needs 2 judges).` It is said at the task start (`goalrun.prepare_role`) and at the plan approval draw (`deploy/panelstep.py`, task label `GOAL plan`).

Flow: plan approval draw and task start draw (both read the builder pool), and shadow mode, where the panel votes on the plan and the pull request. Nothing starts a helper or changes a vote.

## Decisions log

- The hold is in the pool functions, not at each caller. Every builder draw (panel draw, task start redraw, swap at a limit, fix try) then agrees.
- The hold is strict. When the only builders left are of the held helper, the task waits, as it does when every helper is at its limit. A fallback to the held helper would spend the judge capacity in exactly the case it is meant for. The hold ends when the need ends.
- One helper is the rule. A held helper with only one judge agent cannot give two judges, so a second helper is held then. The quorum counts agents, not helpers.
- The author's helper is not counted and never held: it cannot judge its own work.
- Not changed: the quorum of two judges, `judge_roster`, `no_seat_text`, the guard files and the owner files.

## Research

Slurm advanced reservations, fetched 2026-12-29, https://slurm.schedmd.com/reservations.html : "Creating a reservation prevents any jobs from using the reserved resources unless they run within the reservation." Emulated: resources are kept back from one class of work (builders) for another class (judges) while the other class needs them. Not emulated: a time window or a named user list. The hold follows the need (a plan or pull request waiting), and a drain ends it.

Kubernetes leases (https://kubernetes.io/docs/concepts/architecture/leases/) were not fetched, so they are unfetched here. The standby comparison rests on the Slurm page only.

## Open questions

1. A stuck pull request (judges that never answer) would hold the helper and starve builders. Recommendation: keep the strict hold for this run and read the next e2e log for the line `is held back from the builder draw`. If a hold lasts past one slice with no vote, add a release after one slice. The owner decides whether a time limit is wanted.
