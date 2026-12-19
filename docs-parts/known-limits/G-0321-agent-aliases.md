section: Agent aliases (G-0321), found while building it
title: an alias finds an agent by an old name, and only the readers listed here resolve it
number: 553

These are facts of the code of this change. No real goal run used an alias.

- `agents.find`, `agents.canonical`, the goal run and plan run (`agent_of`), the fix builder rotation, the guide rotation of `goalloop` and `enforce set --agent` resolve an alias. Other readers of a name from an old file (for example a script, `UMWAYI_GUIDES`, `UMWAYI_PANEL_AGENT` or a `projects.json` list) are read through `find` only where the code already calls it. A name read as plain text is not resolved.
- A rule list is matched on the exact name of the run. A run started under an old name is recorded and ruled on under the new name, so a rules file must list the new name. While the old name is also listed, either works.
- Logbook rows, queue rows and goal files are never rewritten. They keep the old name for good.
- The old budget and mode records kept under an old name are not moved. A new record starts under the new name.
- An agents file that holds `aliases` is refused by code from before this change (the key is unknown), so the live file is edited only after this code is deployed.
