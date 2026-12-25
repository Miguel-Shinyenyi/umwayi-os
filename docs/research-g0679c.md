# Research behind G-0679c (close of the worktree cap and denied builder rows)

## Purpose

Show which proven systems three fixes copy. Rule: a failure recovers by itself. The owner decides only what no automatic path can settle.

## Current state

| Fix | Proven idea copied | Source |
| --- | --- | --- |
| A `worktree_cap` hit of a fix try says one line: the try was NOT counted and starts again after the cleanup (`goal.fix_run`). The cap check runs before the try is marked started, so no try is used (`_FixRun.finish` refuses with no count). | A scheduler does not charge a retry budget for a placement that never ran: Kubernetes Jobs count backoff only for pods that failed, not for pods that could not be scheduled. | https://kubernetes.io/docs/concepts/workloads/controllers/job/ |
| The cap gives back up to `RECLAIM_ROUNDS` (3) rounds, a test pins it | Collect under pressure, then look again. | https://plugins.jenkins.io/ws-cleanup/ |
| A builder that ends `helper_denied` is out for HARD_FAULT_S (4 hours, the same bench as a builder that changed nothing, G-0517) through `roleseats.mark_out`, so the next fix try draws another builder (`_Run.bench_denied_builder`) | Nomad reschedules a failed allocation onto another node. A Kubernetes taint repels pods from a node, so the scheduler avoids it until it is fixed. | https://developer.hashicorp.com/nomad/docs/job-specification/reschedule, https://kubernetes.io/docs/concepts/scheduling-eviction/taint-and-toleration/ |

## Decisions log

- 2026-12-25: no guard changed. The allow flag of a CLI stays the owner's decision (`needsyou.TABLE` keeps `helper_denied` as OWNER). The system does not wait on it: the bench is automatic.
- 2026-12-25: the bench uses the existing out mark with HARD_FAULT_S (4 hours), not a new file.
- 2026-12-25: one fixed line per automatic action, in the log of the run.

## Open questions

- Should a denied builder come back at the next probe instead of at midnight UTC? Not done: a new rule.
