# Research G-0715l: the elastic agent pool

## Purpose
Owner order 2026-12-27: each role keeps a floor of 6 drawable agents per project. The supervisor spins up agents from usable helpers when the drawable holders fall below the floor and the role has demand, primes them, and discards them when the load falls or a limited helper's usage is restored.

## Current state
- A role is a seat kind (`roleseats.KINDS`), derived from the agent's platform and `writes`. One agent holds every role it fits. `agents.yaml` is the owner's file (cap 50) and is never edited by the pool.
- Drawable is far lower than fit: Modal e2e41 showed 24 of 49 guide agents drawable (limits, cooling, off, unproven).
- The one seam is `agents.load` (79 callers). It now appends `pool.agents(...)` built from `.umwayi/pool.json`. No pool file or `UMWAYI_POOL=0`: the list of the file, unchanged.
- The judge roster fix (`roleseats.eligible(root, "judge")` returned []) is built by G-0715j. The pool takes the eligible list through the argument `eligible`; its default falls back to the guide and tester lists for a judge.

## Decisions log
- Floor of drawable, not a fixed count: 6 per role (`UMWAYI_POOL_SIZE`, per role `UMWAYI_POOL_SIZE_<ROLE>`), ceiling 12 pool agents (`UMWAYI_POOL_MAX`). A judge counts by voice (helper, provider, model); a copy of a held voice adds no vote, so a judge spin up uses another model the template lists.
- Target is floor plus demand (no demand, no growth). At most 2 spin ups and 1 discard a slice. A pool agent goes after 3 idle slices (`UMWAYI_POOL_IDLE`) or when the base alone meets the floor again.
- Discard is a drain: not while the session lock is held or a task names the agent. Only umwayi's own records go (`.umwayi/sessions/NAME.*`).
- Helper diversity first: the helper with fewest holders of the role gets the next agent. Swaps stay a usage limit matter: the pool reads limit records only and decides no swap.
- Priming reuses `orient.on_main_goal`; a new name has no session record, so its first run takes the full orientation path. Two failed tries drop the agent.
- Where in the flow: panel chat, main goal, modules, goals, tasks. The step made automatic is the sizing of the roster that the owner edited by hand.

## Sources (fetched 2026-12-27)
- https://kubernetes.io/docs/concepts/workloads/autoscaling/horizontal-pod-autoscale/ : "For scaling down the stabilization window is 300 seconds". Copied: scale down by the recent maximum over a window. Not copied: CPU metrics.
- https://docs.celeryq.dev/en/stable/userguide/workers.html : "Before removing processes, it waits for the keepalive period (30 seconds by default)". Copied: idle keepalive, min and max.
- https://developer.hashicorp.com/nomad/docs/commands/node/drain : drain "prevents any new tasks from being allocated to the node". Copied: remove only when work has ended. Not copied: the node deadline (a draining pool agent keeps its seats, see open questions).
- https://slurm.schedmd.com/power_save.html : "Nodes becomes eligible for power saving mode after being idle or down for this number of seconds"; "Maximum number of nodes to be removed from power saving mode per minute." Copied: idle time before suspend, a rate limit each way.
- https://docs.oracle.com/en/java/javase/21/docs/api/java.base/java/util/concurrent/ThreadPoolExecutor.html : excess threads "will be terminated if they have been idle for more than the keepAliveTime". Copied: core plus extra up to a maximum.
- https://docs.github.com/en/actions/tutorials/use-actions-runner-controller/deploy-runner-scale-sets : "The target number of runners created will be calculated as a sum of minRunners and the number of jobs assigned to the scale set". Copied: floor plus demand, clone from a template. Not copied: runner registration tokens (no credential is made; a pool agent reuses the helper's sign in).

## Open questions
- A draining agent is not kept from new seats (the draw reads usage limit records only). It is removed at the next pass that finds its lock free. Recommend a drain mark in `draw_gone` if the live run shows a seat drawn for a draining agent.
- A clone shares its helper's usage limit and account: it adds seats, not quota.
- Live lines the next Modal run must show: `Pool: judge 6 drawable (4 base, 2 spun up: ...)`, `Pool: spun up NAME (helper H, primed, role R)`, `Pool: discarded NAME (helper H limit restored)` or `(helper H idle 3 slices)`, `Pool: floor met for all roles` or `Pool: floor not met for ROLE: ...`.
