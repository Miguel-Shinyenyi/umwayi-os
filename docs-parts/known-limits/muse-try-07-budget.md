section: Goals
title: A spent task budget gets one allowance on yes
number: 498

When the owner answers yes to a task whose spent UU is at or over its task budget (2026-12-17), the answer grants one allowance: the task budget becomes spent plus the original budget, so the rerun has the full original budget again. The grant is recorded in the task file as `allowance_uu` (the UU added) and `allowance_at` (the day), and the rerun lines name it before anything runs. A task with budget left gets no allowance, and answering no changes nothing.

- One per task only. A second yes after the allowance was granted adds nothing and says `The task already got its one allowance on <day>. Raise its budget in the goal instead.`
- Capped by the goal budget left. When the goal has less left than the original task budget, the answer grants what is left and says so; when nothing is left it grants nothing and says `The goal budget is spent too.`
- The grant lives only in the task file and the printed lines. The goal record and the logbook carry no allowance entry, because the logbook words are a closed list: adding a new entry shape would change the strict entry tables. The file repair keeps the grant, since it only syncs state, reason, sequence and branch fields from the logbook.
- The packet sha is renewed with the new budget, so the next start does not stop for a changed packet. The raised budget may pass the per-day limit; each run is still capped by the per-run and day limits.
- The allowance line also shows on the resume paths (a yes that goes on from a kept commit), since those print the same budget lines. Only the answer yes path grants; every other command is unchanged.
