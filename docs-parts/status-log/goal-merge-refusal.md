date: 2026-12-08
pr: none
what: The rules action `goal_merge` and its refusal (`umwayi/goalmerge.py`, blocker B5 of G-0149; step 3 of docs/github-access-design.md, the design and the refusal only). umwayi builds the action from ids, asks the rules once and logs the answer, then refuses whatever the answer was: the merge word stays with the owner. `goal_merge` is on the never list of graded autonomy. Nothing calls it yet; it has no gh, no git and no network. Code: owner stop.
tests: `tests/test_goalmerge.py` (the action, bad shapes, the never list, every answer refused and logged once, no merge code) and the rules tests.
