section: Goal loop
title: A main goal module is a second level or deeper heading, not a bullet under Context
number: 483

A main goal whose modules are listed as bullets under Context names no module that the tooling accepts. `current_module` in `deploy/maingoal.py` and `_module_of` in `umwayi/goalgrow.py` read the one name under `## Current module` and match it against the second level or deeper headings of the file, skipping the fixed parts (`Where this ends`, `Context`, `What the panel said`, `Current module`). A name that matches no heading is refused with the word `unknown`, before any helper runs, and the refusal line names the heading to add (`## NAME` with its text under it). The dry run of `tree grow` says the same. A bullet list of modules under Context keeps being refused until one of its names becomes a heading.

- What happens today: on a root that lists its modules as bullets under Context, `ask`, the talk and `grow` all refuse with `unknown`, and `tree grow --dry-run` prints the one line with the heading to add. Nothing is asked and nothing is written.
- Why it matters: the real root hit exactly this on the dry run. Bullets read as intent to a person but are not modules to the code, and the old line did not say what to do, so the refusal looked like a dead end.
- A later fix: accept a bullet list of modules under Context as modules, or read the module from the tree record when the file has none. Until then the heading rule stands and the refusal line carries the repair.
