section: Helpers
title: The first goal starts by itself, and its approval path is unverified on Modal (G-0343)
number: 547

When a slice finds no approved goal, the driver now starts one planning goal itself (`deploy/boot.py`). It has run only against fakes. No real helper, no real `goal approve` and no Modal slice has run it.

- The driver asks `goal approve` for the plan of that one goal only when the plan lists no file for any task. The command still asks the owner's rules for `panel_approve`. If the rules answer No, or no agent pair of agents.yaml qualifies, the plan waits and the owner's line is printed.
- A claude-code agent needs both `model` and `effort` in agents.yaml to be a builder or tester here. The driver never invents them.
- A project whose panel approves leaves the plan to the panel. The panel's own limits apply to it.
- The driver starts the goal at most once a day, from a marker in the root's `.umwayi/`. A start that fails is not tried again the same day.
- The planning goal is bound to the cap of 300 UU in all. A day with 100 UU already spent starts nothing.
