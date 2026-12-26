section: Goal loop
title: the scenario helper reads rules text by pattern, so four layouts differ from the rules engine
number: 573

Found while answering the guide's row G-0396 (ask 3). `person_needed` in `tests/goal/wholesupport.py` finds a publish or merge step that asks first by reading `rules.yaml` as text. It does not call `umwayi.rules`. `tests/test_g0690i_tester_rules_engine.py` loads the real engine on the same planted text. The two agree on every planted case that has a matching Ask rule. They differ on these layouts.

- No rule at all for `goal_publish` or `goal_merge`: the engine answers Ask me first (no rule matches), the helper sees no ask rule and says nobody is needed.
- A No rule for `goal_publish`: the engine refuses, the helper reads only `verdict: ask`.
- An ask rule with a second matcher the action lacks (for example `repo: other/name`): the engine does not match it, the helper names publish.
- The list form `matchers:` then `- type: goal_publish`: the helper reads it, the engine refuses the whole file ("matchers must be a mapping"), so a world planted that way is not a valid `rules.yaml`.

Why it matters: a scenario day can read as "needs nobody" while the real engine would ask. A later fix: make the helper call `rules.decide` for the actions `goal_publish` and `goal_merge`, once the planted world carries a Yes rule for each.
