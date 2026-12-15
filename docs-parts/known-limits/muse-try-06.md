section: Goal loop
title: What the amendment step does not cover
number: 447

- The loop never applies a due amendment by itself. `amend.maybe_apply_due` lists what the switch would apply, but only the owner's `umwayi amend apply` runs it; with the switch off an accepted amendment stays recorded in shadow.
- No real judge voted. The vote path runs through `shadow.judges_for` and `panel.parse_verdict`, but every test uses made-up verdict texts; no helper was asked.
- The owner notice is best effort. `tell_owner` sends one ntfy message with the veto line, but with no topic configured it only counts the message; the veto line is also in the logbook entry.
- Evidence reads only what the records hold. A harm counts only with a well formed date inside 14 days; a task file that cannot be read gives no task and no failed-or-capped count; free text anywhere never counts.
- The floor revert fires only in `umwayi check`. Other paths that lower a call through the always owner stop record nothing on the amendment; the answer they give is unchanged either way.
- A guard change is only filed, never shaped. Apply writes one queue task that names the amendment, but nothing checks that the later pull request carries the `Amendment: A-NNNN` line; that check belongs to a later step.
