section: Shadow mode, try 7
title: What the judge slice of the code map does not cover
number: 458

The plan context limit is the cap the repository already puts on what a guide may ask a builder to read first: the context of one task holds at most 12 files and 200 KB in all, and a plan over it is refused with the word context. On 2026-12-15 a plan was refused because its context held 417 KB, so it went back to the planner once with the refused task number, each context file with its size in KB, the total and the limit. A judge slice keeps at most one fourth of that cap, so the map view never crowds out the plan it helps judge.

Step 2 (2026-12-15): slice_text keeps only the areas at or under the asked folders, one line per file with its language, line count, tests and rules mark, and for_goal adds the sibling areas in one line each. When the slice would pass its share of the cap, the test lists shrink to counts first, then deeper areas fold to one line each, then whole areas drop, deepest and largest first, and the left out lines say what was cut.

- The map itself is step 1, built in another worktree. This step reads only its record shape and never the tree, so a wrong or stale map gives a wrong slice with no warning from this step.
- A slice is data for a judge, never an instruction. Paths with a line break or another control character are shown escaped and every line is cut at a fixed width, so a crafted file name cannot smuggle a new line past the reader.
- The slice never passes its share, not even through the left out lines. When the cuts cannot all be named in the room left, the printed list ends with a count of the trims not shown; the full list still comes back to the caller.
- No real judge ran. Every new check uses a planted non Python record and a made up record of 400 areas and 20000 files; the live check builds the map of this repository only when step 1 is present, and it is skipped otherwise.
