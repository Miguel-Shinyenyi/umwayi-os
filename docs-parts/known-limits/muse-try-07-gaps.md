section: Goal loop
title: What the gap goals for the lines not met do not cover
number: 467

Step 6 (2026-12-15): goalgaps asks the panel for goals of the current module that close each line not met of the step 5 record, with the unmet rows, the module name, the step 8 evidence lines and the whole map slice as nonce-tagged data. The answer is one line per goal: `goal|module|title|aim|area|checks|clear yes or clear no|open question`. parse_gaps returns goals, open question lines and a dropped count: a goal for another module is dropped and counted, a goal with clear no becomes one open question line and never a goal, the area must sit inside the map, at most 7 goals are kept, and checks must hold at least one line. add_goals adds each goal as a child through the tree module and returns the new tree, the ids added and a note word. No file is written; the caller files the open questions.

- An answer is read after its last nonce line. An echoed prompt never parses, lines that are not of the answer shape are skipped and not counted, and a row with no readable goal simply adds nothing.
- A clear no goal is filed, never queued. Its line holds only the module, the title and the question, cut to 200 characters, so no path from the answer lands in the open questions file; a clear no with no question is dropped instead.
- The map check is names only. An area counts when it is a mapped file, a map area, or a folder holding a mapped file; a new file that is not tracked yet counts as outside and is dropped. The check never reads a file and never runs a command, so a stale map proposes goals for the wrong files with no warning from this step.
- The tree rules still refuse. A parent at depth 4 or holding 7 children takes nothing, goals past the width cap are left out, and a goal outside the parent area is left out for the next goal; the input tree never changes.
- The module match ignores case and extra spaces. A goal naming another module is dropped even when its area and checks are usable, and the count says how many were dropped.
