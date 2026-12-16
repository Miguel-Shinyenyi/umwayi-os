section: Goal loop
title: What the failure evidence for the flawless ask does not cover
number: 467

Step 8 (2026-12-15): goalevidence gathers, per area of the code map, what went wrong since the last ask: refused records by refusal word, stopped or failed tasks, tasks that need the owner, and fix tries from the fix try events, plus conflicts and scan findings the caller passes in. The counts order most events first, then area name; the prompt lines hold fixed words and counts only, never a title or a task text path. One ask is keyed on the sha256 of the main goal text, the tree and the gathered counts, with a bound on asks per day.

- The record reader only turns records into events. It never reads a file: the caller reads the goal and task files and passes them in. A stale or partial record set gives a short list with no warning from this step.
- An event path maps to the longest map area that holds it, and an event with no area counts as outside. An event that touches several areas counts once in each, so shared trouble is louder than solitary trouble by design.
- The module knows no clock. Days arrive as strings on the events, and an event with a bad day is left out rather than guessed at.
- No helper runs and nothing is asked here. The key only says whether the state was seen before; it cannot say whether the panel answered well.
