section: Helpers
title: A guarded file goes to the panel first, tested against fakes only, with no real judges wired (G-0339)
number: 544

The gate in `umwayi/guardask.py` asks the panel before the owner when a plan lists a protected file, and tells the owner once when the panel says no. It is tested against fakes. No real judge is supplied yet: `_PlanRun.guard_judge` is `None`, because the panel's judges run in `deploy/panelstep.py`, which only the owner edits. Until a caller supplies them, every ask is undecided and the owner is told. The panel's never list stays as it was, so owner files, workflows, budgets and the panel's own files always go to the owner. A file that a guard test pins but no list names is stopped by CI, not by this gate.
