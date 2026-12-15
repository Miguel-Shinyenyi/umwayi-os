section: Goal loop
title: What the proven system register does not check
number: 462

Step 7 (2026-12-15): goalproven keeps one row per area of the code map with the problem, the proven system, its mechanism, what the project does today, and the gap as a goal. The panel is asked only for areas whose area hash changed since the kept rows. Each gap becomes a goal dict with title, aim, area and checks for the step 6 path.

- The panel answers from its own knowledge and nothing checks the answer. A named system may not use the named mechanism, and a free word mechanism is unchecked text of at most 80 chars.
- The area hash sees only file paths, sizes and line counts. A change that keeps every size and line count is not asked again.
- A kept row is reused verbatim. A better panel answer does not replace it until the area code changes.
- An area with no files gets the reason no code, and a reply that names no usable mechanism gets refused:nomech. Both add no goals, so silence from the panel means silence in the plan.
- Gap goals carry the panel check command when one was stated, else an empty checks list. The step 6 path still needs to shape them into real checks.
