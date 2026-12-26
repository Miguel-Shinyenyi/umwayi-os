# Research G-0690i: a tester answer with no checks is a named fault, and the rule check is tested against the real rules engine

## Purpose

The guide's row G-0396 on PR 569 (ask 2 and ask 3). Ask 2: a tester script with no `checks` key passed the scenario check. Ask 3: the scenario rule check reads rules text by pattern, not through `umwayi.rules`. Shadow mode has no person, so a tester answer that checks nothing must end as a counted failed try, never wait for a person and never pass.

## Current state

- `goalpacket.parse_verdict` (`umwayi/goalpacket.py`) needs `{"checks": [...]}` with one entry per check. Any other object gave `shape`.
- `tester_run` (`umwayi/goalrun.py`) turned every parse failure into `result_unparsed`, which is `needs owner (unclear)`. A tester with no checks key therefore waited for a person.
- `person_needed` (`tests/goal/wholesupport.py`) used `body.get("checks", [])`, so a missing key meant no verdict other than pass, so a pass.
- The same helper reads `rules.yaml` by regex. With the planted `RULES` text the engine answers Ask me first for `goal_publish` (no rule matches) while the helper says nobody is needed.

## Decisions log

- New cause `tester_no_checks` in `CAUSES`: `("failed", "tester")`. A failed try is counted and the fix cap bounds it (`goalfix.FIX_STATES` holds `failed`). One fixed line is said and kept for the panel (`TESTER_NO_CHECKS_LINE`). Source for an empty test run being a failure: pytest exits with code 5 when no tests were collected, a distinct failing code, not a pass: https://docs.pytest.org/en/stable/reference/exit-codes.html
- `goalpacket.tester_no_checks(text, nonce, count)` is the one test of the fault: a parsed object with no `checks` key, or an empty or null list, while the task has 1 or more checks. Other shape faults stay `result_unparsed`.
- A task whose check list is empty by plan (count 0) is a different case and is never named by this fault. A real plan cannot reach it: `goalpacket` demands 1 to `MAX_CHECKS` checks per task. The function returns False for count 0 so a later plan with no checks does not fail its tester for having nothing to answer. A test pins it.
- The scenario helper names the `tester` step for a script with no `checks` key or an empty list. Scenario test and run tests are in `tests/test_g0690i_tester_rules_engine.py`.
- Ask 3: one test loads `umwayi.rules.load_rules` and `decide` on the same planted text and agrees with the helper on every case that has a matching rule. Four layouts the pattern misses are pinned in the test and listed in `docs-parts/known-limits/rule-check-by-pattern.md` (built into `docs/KNOWN-LIMITS.md`). One of them is a real finding: the list form of matchers that `tests/test_shadow_person_scenario.py` plants is refused by the real engine. Source for testing a copy against a reference implementation: https://en.wikipedia.org/wiki/Differential_testing

## Open questions

- Should the helper call `rules.decide` itself? It would name publish on every plain planted world today (no Yes rule for `goal_publish`), so the clean day test would change. Left as a known limit.
- The list-form layout test in `tests/test_shadow_person_scenario.py` plants a rules file the engine refuses. It passes only because the helper reads text. Say if it should change to the mapping form.
