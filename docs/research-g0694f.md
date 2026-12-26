# Research G-0694f: the owner flow end to end on a planted project

## Purpose

The Modal run e2e35 never ran the owner's flow. Log line 994 says `Main goal: the goal tree still has open leaves. Nothing was started.` and every goal had one task, so `want_combined` (`umwayi/goalcombine.py:123`, `kept_count >= 2 and pr_per_goal`) never combined anything. Reader A named these S1-01 and S1-03 (`e2e35_readA.md`).

The owner flow, as a test: a user and the panel agree a main goal from research; the panel breaks it into modules, core first; modules become goals; each goal becomes one pull request whose tasks build in parallel and merge in order; goals that share no file build side by side; a fix try deals with a slipped error; a new project is absorbed with a bigger context and a code map.

`tests/test_g0694f_owner_flow.py` runs that flow on a planted project that is not umwayi: a package `pkg/` with three modules (`b.py` imports `a.py`). Real git, real goal state, real supervisor and loop pick, real `treedraw`, `goal next`, `goal approve`, `goalgate.combine` and `goalcombine.publish`. The helpers are made up (the fake agent of `tests/goal/fake_agent.py`, `FakePanel` of `tests/test_muse_try_07_grow.py`). No network, no real helper. Run it as one module: `python3 -m unittest tests.test_g0694f_owner_flow` (16 tests, about 50 s).

## Current state

What each step does today, with the test that asserts it (all pass):

| Step | Real function | Test |
|---|---|---|
| a new project is absorbed: real code map, bigger context, draft with a `Refactor` module first, then the stand-in talk agrees it | `absorb.absorb`, `maingoal.standin_talk` | `test_0_...` |
| the stand-in flow agrees the main goal; modules are core first | `maingoal.standin_talk`, `maingoal.module_order` | `test_1_...` |
| the module list is written core first whatever the order it was agreed in | `modulechat.assemble` | `test_2_...` |
| the e2e35 wait is `grow_due` (see below); it clears when the leaves are done | `maingoal.grow_due` | `test_3_...` |
| leaves are drawn into rows, research is stored, each row becomes a goal with a plan of three tasks (two on different files, one on a shared file) | `treedraw.run`, `research.append`, `goal.next_goal` | `test_4_...` |
| the approval of three tasks makes a combined goal (`pr_mode goal`); one task stays per task | `goal.approve`, `goalcombine.want_combined` (`umwayi/goal.py:1359`) | `test_5_...` |
| T-01 and T-02 build at the same time (two loops overlap at a rendezvous); T-03 waits, then builds on the tip of T-01 | `goalloop._guarded_pick`, `gr.supervise`, `gr.stack_base_task` | `test_6_...` |
| the three tasks merge in plan order into one goal branch with a check after each merge | `goalgate.combine` | `test_7_...` |
| the goal is published as ONE pull request (one push, one `gh pr create`) | `goalcombine.publish` | `test_7b_...` |
| a second goal on other files is picked beside the first | `goalloop._guarded_pick` | `test_8_...` |
| a failed check after the combine requeues that task (`gate_failed`) and nothing else | `goalgate.combine` | `test_9_...` |
| a fix try of a task in review moves its tip and marks the stacked task for restack | `gr.run_fix_try` | `test_9b_...` |
| the next module waits while a leaf is open; when the goals merge, `treesync` marks the leaves done, goal creation closes the rows, `advance_module` moves to Beta | `treesync.run`, `maingoal.advance_module` | `test_10_...` |

### The e2e35 line: which function, what it waits for

`Main goal: the goal tree still has open leaves. Nothing was started.` is printed by `deploy/maingoal.py:1095` (`grow_due`, the shadow driver path through `Driver.shadow_flow`, `deploy/driver.py:1686`) and `deploy/maingoal.py:809` (`_grow_due_recorded`, the owner `--auto` path). Both compute `open_leaves = [leaf for leaf in goaltree.leaves(tree) if state != "done"]` for a tree of more than one node and stop before any grow pass. So it waits for every leaf of the current module's tree to reach `done`. A leaf reaches `done` only through `goalback.apply_event` with a `merged` event (`treesync.run`), so it waits for the merge of the goal of each leaf. In e2e35 the old module "Shadow mode" had 35 open leaves, so the stand-in flow never began a new main goal or module. `test_3_...` prints the exact line and shows it clear when the leaves are done.

### Can a live run start a NEW project's main goal while the old module still has open leaves?

Yes, for a second project; no, for a second main goal in the same project. The gate is per root: `grow_due` reads the tree of its own root (`goaltree.read(root)`). Each enabled project of `deploy/projects.json` has its own Modal function, volume and root (`deploy/modal_projects.py:117-124`), and `Driver.shadow_flow` (`deploy/driver.py:1648`) runs per project. A new project has no `main-goal.md`, so the driver absorbs it (README or code, `absorb.absorb_if_due`), runs the stand-in talk (two talks a day), and the next slice starts its grow thread. The old project's open leaves do not matter to it.

The exact owner step (`deploy/projects.json` is an owner file; this builder did not edit it): add a project entry modelled on `deploy/projects.example.json`: a new `id`, `kind` (`hackathon` for an outside project), `repo`, `branch_prefix`, a new `volume` (`umwayi-project-<id>`), `queue_file`, `daily_cap_uu`, `schedule`, `enabled: true`, a `panel` of at least three names and at least one name in `guides` (shadow_flow returns False below that, `deploy/driver.py:1659`). Then `modal deploy deploy/modal_projects.py` (a project that is not enabled gets no schedule), or one slice by hand with the `once` entry (`deploy/modal_projects.py:255`). The project needs a README or code so `absorb.due` finds something, or a `.umwayi/main-goal-draft.md` left by its seed.

## Decisions log

Gaps found by the scenario. A gap is a step the existing code cannot do, or does wrongly. Fixed ones have a test that fails on the old code.

- **GAP 1, fixed (`umwayi/treesync.py`, `_all_merged`, `collect`).** `collect` made a `merged` event for each merged task, and the first one marked the leaf done. A goal of three tasks went done at the first merged task, and the module could move on while two tasks were open. e2e35 could not show it: one task a goal. Now a `merged` event is made only when every task of the goal that is not dropped is merged. Test: `BuildSteps.test_gap_a_leaf_is_not_done_while_a_task_of_its_goal_is_still_open` (fails when `_all_merged` always answers true). Source for the rule (a change lands as one unit when all its parts are in): https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue
- **GAP 3, fixed (`umwayi/goalrun.py`, `_planning_text`).** This is why e2e35 had no goal with two tasks. The planner was told "1 to 8 tasks, aim for 60 minutes" and never that parts on different files build side by side and that two tasks make one pull request. The leaves of the tree are already small (the grow pass splits what is too large for one pull request), so a plan came back with one task. One sentence was added: make one task for each part that touches other files; do not split work that cannot stand alone. Test: `GrowSteps.test_gap_the_planning_prompt_asks_for_a_task_for_each_part_that_touches_other_files`. Source for splitting by independent files and running disjoint changes in parallel: https://zuul-ci.org/docs/zuul/latest/gating.html
- **GAP 2, open (not fixed): a leaf sent back blocks the module for ever in shadow mode.** `goalback.apply_event` moves a leaf to `back` after two refusals or a conflict (`umwayi/goalback.py:134-142`). `back` is not `done`, so `grow_due` stops at `open_leaves` (`deploy/maingoal.py:1095`). The grow pass vets `draft` and `back` leaves again (`umwayi/goalgrow.py:1602`, `1661`, `1710`), but `grow_due` is the only caller in a driver run (`deploy/driver.py:1686`), and it never reaches the pass while any leaf is open. So a goal that fails twice stops its whole module and every later module. This is likely a large part of the 35 open leaves of e2e35. Pinned as an open gap: `GrowSteps.test_open_gap_a_leaf_sent_back_keeps_grow_due_at_open_leaves` (change it when fixed). Why it is not fixed here: letting the pass run with a back leaf changes how the row of the failed goal, the gap row and `treedraw.queued_nodes` meet, and the whole cycle (back leaf, re-vet, new row, new goal) has no test. Proposed fix: count `back` leaves apart from open ones in both gates, run the grow pass, and let `treedraw` draw the re-vetted leaf when its old row is closed. Source for retrying a failed change on its own while the queue goes on: https://zuul-ci.org/docs/zuul/latest/gating.html
- **Not a gap, checked:** parallel start of two tasks of one goal on different files (`test_6_`), goal A beside goal B with no shared file (`test_8_`), a combined PR from three tasks with one push and one create (`test_7b_`), `advance_module` after the merges (`test_10_`), the absorb path (`test_0_`). The combine, gate, restack and fix try paths already worked; they were never reached in e2e35 only because of GAP 3.
- **Other e2e35 causes of "no flow", from the reader report, not in this task:** S1-02 (goals share files: five goals touch `umwayi/gapfeed.py`) is the same shape as GAP 3 from the other side: goal creation draws one leaf per goal, so one file ends in many goals. S1-11 (gap rows park after 10 minutes) and S1-07 (dirty worktree) are in other builders' lists (G-0692a).

## Open questions

- GAP 2: may `grow_due` run the grow pass while leaves are `back`? The proposal above needs an owner or panel yes because it changes when the grow pass runs and how much the shadow run spends on helper calls.
- GAP 3: the added planning sentence may raise the number of tasks per goal and so the spend of each goal (each task has its own build, test and check). Should the task budget rule be checked after a real run with the new sentence? The sentence is guidance, not a rule in `rules.yaml`.
- A leaf is one goal and one pull request by design (`treedraw`). Should a module with several small leaves on one file be grouped into one goal, so the combine path is used more? That is the S1-02 shape and needs a decision in goal creation (`umwayi/goaldraw.py`), not here.
- The tests use fakes for `gh` and the push. A real run still has to show `goalcombine.publish` with a real `gh`.
- The URLs in the Decisions log were not fetched by this builder (no web tool in the run); they are the pages named in earlier research files.
