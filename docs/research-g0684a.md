# G-0684a: test quality asks of the guide row G-0395 (asks 1 to 3)

## Purpose

The guide reviewed the merged PR 568 and asked for three test fixes. (1) A test file that calls `unittest.main` before later test classes means those classes do not run when the file is run as a script. (2) Several tests check source text, not behavior. (3) Four tests were flipped to follow a purposeful change, and a flipped pin can pass without proving the new behavior. This file records what changed and why.

## Current state

### Ask 1: the main call goes last

Seventeen modules had `if __name__ == "__main__": unittest.main()` in the middle of the file with test classes after it: `test_ci_map`, `test_ci_shards`, `test_deploy_notify_delivery`, `test_g0453_judge_breaker`, `test_g0681d_judges`, `test_goal_rules`, `test_goalpush`, `test_merge_main_c`, `test_muse_try_07_agentopts2`, `test_seatbelt_git`, `test_whole_system`, and in subfolders and later files `adapters/test_stdio`, `agents/test_muse_platform`, `budget/test_change_values`, `goal/test_supervisor_commit`, `test_g0527_handled_gaps`, `test_panel_approves`. `tests/test_g0684a_quality.py` now fails if a class is defined after the main block in any test module. The block now sits at the end of each. `python3 tests/test_g0681d_judges.py` with `PYTHONPATH=.` reports `Ran 32 tests` (all classes). Under `python -m unittest` the position never mattered, so CI was unaffected.

### Ask 2: source text tests

Replaced with a behavior assertion (14 tests):

| File | Test | What it checked before | Now |
| --- | --- | --- | --- |
| test_g0681a_jam.py | FixLineTests.test_the_cap_line_makes_no_promise_of_a_cleanup | `inspect.getsource(gl.fix_run)` held a phrase | runs `fix_run` with a fake context and a `worktree_cap` outcome, asserts the raised line |
| test_g0681b_owner.py | PlanStartTests (one test, now two) | `inspect.getsource(goal)` held a phrase | runs `goal start` with `run_plan` returning an ask outcome, in and out of shadow mode, asserts the line said |
| test_g0681b_owner.py | StaleTextTests.test_no_stale_words | read `needsyou.py`, `docs/research-g0679c.md`, `docs/panel.md` and grepped | reads `needsyou.TABLE` rows and the `HARD_FAULT_S` figure; the two doc wording checks are dropped, wording of a doc is not behavior |
| test_g0681c_gaps.py | RefillBudgetHold | `getsource(budget_block)` and `getsource(task_budget_spent)` | calls both with open mode on and off and with spent equal to and one under the total |
| test_g0681c_gaps.py | test_rc15_the_driver_checks_before_the_vote | `src.index(...)` of two calls in `driver.py` | class DriverBeforeVote drives the real answers loop (`vote_waiting`) with a fake: a full wait is skipped with `Vote skipped: ...` said once and the vote never asked; a free wait is voted |
| test_g0681e_image.py | CopilotOneResult.test_the_slice_runs_the_check_once_and_both_read_it | counted a call string in `container.py` | runs the real `run_slice` with fakes: one check run, the line reads the same result, the child env carries the verdict |
| test_g0681e_image.py | StartOrder (early pass) | `assertIn("early=True, told=early_told", src)` | the same `run_slice`: the child env word is 0 when the early pass said nothing and 1 when it spoke |
| test_g0682c_chat.py | Source.test_the_new_code_has_no_em_dash... | read two source files | scans every fixed word constant of `chatwire` that the chat can say |
| test_g0683_guide_asks.py | recheck test | `getsource(recheck_left)` had no "budget" | calls it with three different budget figures: the count and the answer do not move |
| test_g0683_guide_asks.py | Bedrock stop test | `getsource(_reserve)` held a call | runs the real `_reserve` of a Bedrock agent in a root with no goal: refused at 5 percent |
| test_g0683_guide_asks.py | work reader test | `getsource(spawn_child)` and a count | runs `spawn_child` with a fake env and `_side_by_side` on and off |
| test_g0683_guide_asks.py | protected path test | `getsource(reuse_outside_patch)` held `gp.is_protected(rel)` | captures the check the fix run hands to `goalpatch.reuse` and calls it on in scope, out of scope and protected paths |
| test_g0683_guide_asks.py | stale goals test | `getsource(close_stale_goals)` held the four states | a goal whose task waits in review is not closed (the other three states were already run) |
| test_g0683_guide_asks.py | Hermes order | `chain.index("sha256sum -c -") < chain.index("bash ...")` | dropped: the neighbour test already runs the check segment and proves a bad hash never reaches the installer |

Also fixed: `assertLess(text.index(...) if ... else 0, 10 ** 6)` is in `tests/test_g0682b_growresearch.py` (not in `test_g0682c_chat.py`, which the row named). It could never fail. It now asserts the module's research item is listed after the goal head item (best fit last).

Left on purpose (3):

- test_g0682c_chat.py `Page`: reads `accounts-ui/project.html` and `app.js` to check the agree button and that the page mark equals the chat's verdict line. There is no browser here, so the page contract cannot run. Real behavior of the page needs a browser test.
- test_g0683_guide_asks.py `test_the_read_run_word_is_set_by_the_judge_path_only...`: scans `umwayi/` and `deploy/` for who sets `UMWAYI_READ_RUN`. A security guard on purpose, like the host word guards.
- test_g0683_guide_asks.py Hermes command text: no pipe into a shell, a pinned commit, a URL without the commit. A supply chain guard on the command string, on purpose.

Modules with no source text test: test_g0681d_judges, test_g0681f_budget, test_g0682a_module, test_g0682d_goalpr.

### Ask 3: flipped pins

- test_g0644_unanswered_ask, `test_after_48_h_it_is_denied_as_before`. New behavior: a wait whose gap row is open is not denied by the timer (`gapfeed.panel_holds`). The test closed the rows first, so the hold was never exercised. Now it asserts at 48 h with the row open that `deny_expired` returns nothing and the task stays `needs owner`, then closes the rows and asserts the denial.
- test_g0653_shadow_no_wait, `test_a_rule_that_said_no_stays_with_the_user_and_says_why`. New behavior: in shadow mode a rule that said No is one queue task row and the wait waits. Added: a `rule_blocks_tool` row is open and the task is still `needs owner`.
- goal/test_answered_kept_branch, the `without the rule` test. New behavior: the start clears its own tree and builds again. The `assertNotEqual` is now `assertEqual(("in review", "checked"))` plus no `stops as leftover` text; the test is renamed.
- test_g0671l_boot / test_g0681e_image, Bedrock line. The `assertNotIn("aws configure")` passes on an empty line. test_g0671l already asserts the new words; test_g0681e now does too.
- test_muse_try_05, Step10ResumeTests. New behavior: a leftover is saved and cleared, no stop. Both tests now assert the warned lines do not say `stops as leftover`; the saved patch (first) and the kept branch (second) were already asserted.

## Decisions log

- Move the main block, do not delete it: running a file as a script stays supported. Source: the Python docs end the basic example with the main block, [unittest](https://docs.python.org/3/library/unittest.html).
- Replace source text with behavior: [Testing on the Toilet: Test Behavior, Not Implementation](https://testing.googleblog.com/2013/08/testing-on-toilet-test-behavior-not.html), and [Change-Detector Tests Considered Harmful](https://testing.googleblog.com/2015/01/testing-on-toilet-change-detector-tests.html) for tests that fail on any edit of the text.
- A flipped pin needs one assertion that fails when the old behavior returns: the test must kill the mutant of the old code, as in [Practical Mutation Testing at Scale](https://arxiv.org/pdf/2102.11378). Each pin above was checked by what the old code would have done (a stop, a denial, a `user` result).
- Keep security scans of source: a guard for a property that code cannot show at run time (who sets a word) is the one place a source scan is the right test. The same Google post allows a test that checks a specified rule.
- Reuse the existing fake patterns (`tests/test_g0679c_close.py` fix harness, `tests/test_g0551_bedrock_stop.py` reserve harness, `tests/test_g0676w_asks.py` spawn harness) so the new tests are the same shape as proven ones.

## Open questions

- The row says the `else 0, 10**6` check is in `test_g0682c_chat`. It is in `test_g0682b_growresearch`. Fixed there.
- The `Page` test may move to a real browser check if the UI gets one.
