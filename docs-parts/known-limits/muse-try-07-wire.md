section: Goal loop
title: What the loop now runs by itself in the goal creation flow
number: 488

- The plan lane syncs the tree and draws rows on its own. After the merges are observed, `treesync.run` runs once per pass and `treedraw.run` queues the missing rows up to the ready count. Each prints one fixed loop line; a problem prints one fixed waits line and the pass goes on. With no tree file neither step runs and nothing is printed.
- A grow pass never starts by itself. `grow --auto` runs one only when a tree exists, no leaf is open, the grow day bound is not used, and the guide and two judges seat from the project's panel. Otherwise one line says which condition held and nothing runs. A refused current module never starts.
- `stale` is the reason of the cause `main_behind_origin`, not a decision of its own. When the root holds origin/main again, the loop requeues the task with the new reason `root_current` and says one line; no answer is recorded. While the root stays behind, the task waits for the owner as before.
- A panel-run answer or merge that is refused or fails leaves one logbook entry with the fixed word `refused`, the goal and the task, and no helper text. Person-run commands write no such entry. The merge step itself is unchanged: its refusal words stay in the driver's log for the owner to record.
