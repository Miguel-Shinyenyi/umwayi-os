# Research g0705g: exits for stopped and failed leaves, and the flow from chat to pull requests

## Purpose

Close E37-04 (four owner list items "stopped unanswered" in shadow mode), E36-14 (a failed leaf had no exit, no split) and FLOW-1 (flow tests from the chat agree to a pull request per goal). Flow place: modules to goals (the grow pass). Shadow mode makes each step automatic.

## Current state

Cause found by running the pieces on a planted tree (tests/test_g0705g_stopped_exit.py):

- `deploy/maingoal.py` `grow_due` ran the grow pass, the only place a back leaf is refined (G-0703c), only when every open leaf was `back`. One queued or building leaf kept it at "the goal tree still has open leaves". e2e37 had 35 goals, so the four stopped goals were never refined. That is why they were not picked up although the refine code existed.
- `umwayi/goal.py` `shadow_failed` knew only `failed`. A stopped task stayed on the owner list.
- A stopped goal with no tree leaf (a gap row goal) had no exit at all.
- A back leaf that the refine could not change was voted on again as it was. No split.

Built:

- `goalgrow.grow(back_only=True)`: refine or split each back leaf, vet, two judges. No there, gaps or proven stage, no day bound, no checkpoint, no ask key. Runs beside queued and building leaves.
- `maingoal._back_gate` handles the back leaves of a mixed tree; `grow_due` passes `back_only` and prints `BACK_PASS_LINE`. The re-vet count and the stuck row after BACK_REVETS are unchanged.
- `goalgrow._split_back`: when the refine gives nothing usable, the guide splits the leaf into 2 or more children (the existing split prompt and parser), each a goal of its own. Fewer than two children is no split.
- `treesync.file_replan_rows`: a stopped task whose goal has no leaf gets one queue row, filed once, never again after it is closed. `kill` stays the owner's.
- `goal.shadow_failed` answers for `stopped` in shadow mode: the owner list shows none, the handled block names the leaf or the replan row.
- `treesync.run` lists one leaf once per word (DF report: `2 sent back` for one leaf).
- Files touched outside the named list: `umwayi/goal.py` (shadow_failed, a few lines), `umwayi/treegrow.py` (pass `back_only` through). Pins changed on purpose: tests/test_g0695a_back_leaf.py (queued leaf), tests/test_g0677r_shadow.py (stopped).

## Decisions log

1. A back pass beside running goals, not a whole pass. A whole pass adds gap and proven goals and would run on a tree in flight. Emulated: a Kubernetes Job controller treats a failed Job as terminal and acts on it while other Jobs run. Source (fetched): https://kubernetes.io/docs/concepts/workloads/controllers/job/ : "A Job creates one or more Pods and will continue to retry execution of the Pods until a specified number of them successfully terminate." Not emulated: backoff delays (BACK_REVETS counts passes).
2. Dependents are re-planned without the failed leaf: the refined or split leaf is a new goal and the stopped goal stays stopped. Source (fetched): https://zuul-ci.org/docs/zuul/latest/gating.html : "if one fails, then changes that were expecting it to succeed are re-tested without the failed change." Not emulated: speculative merging.
3. Independent goals run in parallel; generated files never count as shared (`goalfiles.counted`). Source (fetched, same Zuul page): "independent pipelines always have unlimited windows".
4. Split uses the existing `goalsplit` prompt and parser, forced for a leaf that fits by size. At the depth cap there is no split; the leaf goes to the stuck row after BACK_REVETS.
5. Research is mandatory in the back pass: `_panel` wraps the refine, split and judge roles (tests/test_g0705g_flow_chat_to_pr.py). The vote, split and gap modules themselves have no research text, the guard is in `goalgrow._panel`.
6. A stopped task with no leaf becomes a queue row (a gap row of the plan lane), not a new mechanism.

## Open questions

- Live proof needed in the next Modal run (FLOW-1 items 1 and 4): `Main goal: N back leaf(s) go through goal creation now`, `Main goal: leaf N vetted again`, `Replan row Q-... filed`, `Owner list` with none of the four, a goal pull request of 2 or more tasks, `Parallel:` with 2 goals.
- Goal pull request conflict between two goals (FLOW-1 item 4, E36-04): covered by conflict tests; no new live proof built here.
- goalloop (DF): none required. `treesync.run` now returns `replanned`; the loop may print it, but `gapfeed.say` already prints the fixed line.
