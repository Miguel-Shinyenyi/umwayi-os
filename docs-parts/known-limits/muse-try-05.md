section: Goal loop
title: What the own cause of a failed fix try does not cover
number: 446

- The next try is not told why the last one failed. The cause is only recorded and printed. The prompt of the next fix try is unchanged (steps 2 and 3 of this try are not built; step 4 is below).
- Only the first out-of-scope path is recorded. A diff that breaks the fix scope in several places names one path.
- The own cause of a try that never started is not recorded. A refusal before the start writes no `fix_try` event, as before.
- Old event logs have `fix_try` events with no cause. For those the cap message prints `fix_cap`, as before.
- The record still names `fix_cap` at the cap. The status line, the counts and the outcome word are unchanged.
- None of this ran with a real helper.

Step 8 (2026-12-14): what the longer repair limit for a builder does not cover

- A repair that starts no builder still gets only 120 seconds. The longer 900 seconds apply from the moment the builder starts, counted from when the repair limit began.
- The longer limit does not raise the builder's spend cap. A builder that runs out of budget still ends the try as before.
- Only one old cut try is forgiven. A head cut off twice while its builder ran counts, and a cut that happened before the builder started counts too.
- The forgiven try is only the merge fix try counted in `_merge_open`. The CI fix try of the same head is not forgiven by this step.
- No real helper ran to prove the 900 seconds. A fake clock stood in for the wait.

Step 2 (2026-12-14): what the next fix try is told about the earlier tries

- Only failed tries with a try number below the current one are told. A passed try leaves no line, and a try that never started still records nothing, as before.
- A `check_failed` try is told the failing check commands of the fix packet, not the checks that failed in its own run. All tries of one task usually fail the same checks, so the current failing checks stand in for each of them.
- An old `fix_try` event with no cause is told as `unknown`. The cap word `fix_cap` is never told as a cause.
- A log that cannot be read tells the try nothing. The builder prompt is then the same as before this step.
- No real helper ran to prove the block. Fake agents stood in for the builder, the tester and the check.

Step 5 (2026-12-14): what a plan that names a file that is not there does not cover

- The planner is told the files the tree defines for the names in the goal text, before it plans. The list is built from `planfiles.index`, so it names defining files only, at most six names of two files each, and nothing when the tree cannot be read.
- A missing listed Python file is never a fault. The facts mark every such file as made, so a typo in a `.py` path still sails through to the judges, as before.
- A task that adds a new test or doc file pays one replan. A missing file the facts stay silent about sends the plan back even when the file is genuinely new; the second plan goes on to the judges.
- The replan runs the guide a second time in the same planning run, with its own budget step. A plan that is refused by a check is not replanned, and over budget the second run can itself be refused as budget.
- The elsewhere fault reuses the judges' line. A task whose words match a short or common name is left out, as for the judges, and a second plan with the same fault goes on with the facts, as today.
- No real helper ran to prove the replan. Fake guides stood in for both runs.

Follow-up (2026-12-14): the older slow helper repair test runs past the new limit

- `CiRepairTests.test_a_slow_helper_is_cut_off_counts_no_try_and_leaves_no_process` moves its fake clock past `REPAIR_BUILDER_S` through the constant and still proves the same three things: the try is cut off, it counts no try, and no process is left.
- A repair with no builder is still cut off at `REPAIR_S`. The slow check merge repair test in `tests/goal/test_goal_loop_repair.py` proves it, so no new test was added for that case.

Step 6 (2026-12-15): what the open plan listed test file does not cover

- The fix builder prompt said a fix try may not edit a test file. The follow-up of step 7 below changed that sentence, so the prompt now names the test file the list above allows.
- A plan listed test file is open to the whole edit, not only to added lines. After a `tests_missing` reject the add only rule still holds for every other test file, but a file the plan lists is allowed before that check is reached.
- A plan that lists a folder opens the tests under it, not only named files. A bare `tests/` entry opens every test file under it, as the scope gate already does.
- No real helper ran to prove the opening. Fake builders stood in for the builder in every new test.

Step 7 (2026-12-15): what the chained command line does not cover

- The line only warns. A builder that chains still stops for the owner under `builder-no-chain`, as the two builders of Q-0315 did. The line tells it before it runs into the rule. It changes no gate.
- The merge fix prompt holds no such line. A merge builder that chains is still refused with no new warning. Only the builder prompt and the fix builder prompt hold the line, once each.
- The line names the search tool, not a command. A builder with no search tool still must run one command at a time, and a piped `rg` or `grep` is still refused.
- No real helper ran to prove a builder obeys the line. The new tests read the rendered prompts only.

Follow-up (2026-12-15): what the true test file sentence does not cover

- The sentence names the list of files above, which is the task's own packet files. A test file the plan lists but the packet does not name is still refused, as before.
- The open case after `tests_missing` is unchanged. It still allows only added test lines and still closes workflows, rules, budget and guard files.
- The merge fix prompt still says nothing about test files. A conflicted test file stays refused there, since it has no plan scope.
- No real helper ran to prove a builder follows the new sentence. The new tests read the rendered prompt and the scope gate only.

Step 11 (2026-12-15): what the one clock for logbook dates does not cover

- The clock is the latest of the date given and the newest logbook date, without the system date that `election_clock` adds. A stale date given on a root whose logbook is older stays stale, so older fixed-date tests keep passing; every caller in production passes a live date, where the two agree.
- A UTC date ahead of the local date still dates the entry ahead. A later writer that dates by the local day then fails, as before; only goal commands write that way, and they are outside this step.
- The vote file day, the day budgets, the state reads, the credit notes, the proof rows and the trouble log keep their own UTC dates. Only logbook entries and gate asks go through the one clock.
- The plain message on an unwritten gate entry carries the reason the rules gave, not the lock or disk error itself. A No whose entry cannot be written is still no merge, and it is looked at again like a Yes.
- No real helper ran. A planted logbook entry stood in for the local date, and a locked logbook stood in for the failed write.

Step 12 (2026-12-15): a helper umwayi would refuse for its cap is not started

- A builder (task build, fix try, merge fix try, CI fix try) or planning guide whose cap is below what umwayi counts for one run of its platform starts no helper, except on claude-code, which umwayi reads while it runs. The step ends the way a spent budget ends it: a task build asks the owner (`budget_said_ask`), a fix try is refused with the budget word and no state change, a spent goal budget stops the goal, and one plain line names the cap, the counted cost and the short budget (task, goal or day). The recorded cause is the budget word, never `agent_exit_3`.
- A cap refusal is not a budget race: `run_child` tries it no further. A real budget race is still tried again, and the run lock race is unchanged.
- The reader keeps the last 8 printable stdout lines, each cut to 200 characters. `after_exit` adds them to the why log when a helper ends with a non zero exit code, labelled as helper output read as data. An exit 0 leaves none. The why log redacts every line as before (`goalwhy.write` through `feedback.redact`), so no new redaction was added.
- The tester and the check beside a builder keep the old path: their small caps are their share of the task, and `agent run` judges them when they start. A planning guide that dies leaves nothing new in the why log: the plan run refuses the plan with its own word and never calls `after_exit`.
- No real helper ran to prove any of this. Fake agents stood in for the builder, the tester, the check and the guide.

Step 10 (2026-12-15): what the answered-after-cap resume does not cover

- The resume is only for tasks answered after their fix tries ran out. An answered task with tries left still goes to a fix try first, and its plain start still stops as leftover.
- The resume needs the task's own worktree on its branch, at the branch tip and clean. A task whose worktree is gone but whose branch is there still stops as leftover, and the owner removes the branch by hand.
- The resume runs the tester and the guide's check on the kept work with no builder. Work that failed its checks three times fails again unless the branch changed since.
- The no-start naming cannot read what cannot be read. A pass whose records cannot be read still says only that the view cannot be read.
- The release of the holder only covers branch holders at the cap. A task with an open pull request still holds its goal for its fix try.

Step 10, the repair (2026-12-15): what the single line repair for two waiting tasks does not cover

- The repair only trims the pass that waits on two finished tasks. That pass keeps its single line and names no queued wait there.
- The merge wait pass still names each queued task. It names the holder fix try, the owner, a busy lock, or the publish backlog once per task and state.
- A pass that cannot read its records still says only that the view cannot be read. The naming adds nothing there.
- No real helper ran for this repair. The fakes stood in for the wait.

Step 4 (2026-12-15): what the other helper for a repeat does not cover

- Only a repeat of the same cause and detail rotates, and only `fix_scope` on the same path or `tool_blocked_by_rule` with the same fixed words. Two `check_failed` tries keep the same builder for the third try, as before.
- The rotated builder is never the task's tester, guide or judge. When no other known builder may build, the goal's builder runs the third try, as before.
- What may build is read statically: a platform `agent run` starts, and for Muse Code one that writes. The normal start steps still gate the other builder; one that cannot be gated ends the try as before.
- The builder's name is recorded only on a try that ran with another helper. Tries with the goal's builder hold no such key, as before, and old logs without it still count.
- The rotated try gets the same prompt as the goal's builder would. Step 2, which tells the next try why the last one failed, is on another branch.
- Only a known builder runs a rotated try. Known means an approved goal of the root names it as a builder (its own or a task turn). An agent only agents.yaml lists, such as a judge of the panel or a tester of another goal, never builds a fix try; a judge that built one would later judge its own work. With an unreadable source nothing rotates. The judges come from the logbook role entries of the goal.
- No real helper ran. Fake child doubles stood in for the builders.
- Late in a task, with little budget left, a turn that goes to a Muse or Kiro builder is refused for its cap. The cap is below what umwayi counts for one run, so the try starts no helper and ends as a budget stop.

Repair (2026-12-15): what the kept first plan does not cover

- A false elsewhere fault still spends a second run. The clash tests failed on the name `one_line` (task words "one line" matched `umwayi/agents.py`), not on a missing file. The first plan now stands, but the second run still starts when the budget covers it.
- A missing file outside `docs-parts/` and outside the tests still faults. A new code file under another folder, or a typo in any other path, sends the plan back as before.
- A second run that ends valid still stands even with the same fault. Only an unusable second answer keeps the first plan.
- A stop of the second run still stops the run. A kill, a signal, a log failure or an owner stop raises through the replan as before; only a worded refusal keeps the first plan.
- The recorded plan spend now covers both runs. `plan_spent_uu` holds the first and the second run together, where step 5 held the second run alone.
- No real helper ran to prove the repair. Fake guides stood in for both runs, and the short budget test uses a plan budget of 5 UU.

Second repair (2026-12-15): what the hard fact rule does not cover

- An elsewhere line alone never starts a second run. A plan whose only fault is a name the words match in a file the task does not list stands with one guide run, and the facts still carry the line to the judges, as before step 5.
- Only a listed file that is not in the tree and that the task does not make sends the plan back. The `task_made` and `marked_new` rules still decide what the task makes, so a new docs part or test file is no fault and a missing doc outside `docs-parts/` still faults.
- A hard fault carries the elsewhere lines of the same plan as data. The replan block holds the missing file lines first, then the elsewhere lines, capped as before.
- No real helper ran to prove the second repair. Fake guides stood in for both runs, and the elsewhere-only plan is proved with one guide run against a holder file that defines the matched name.

Step 13 (2026-12-15): what the missing test repair does not cover

- The tester and guide block is fixed text built from the recorded panel codes only. It names no judge text and no plan check text, so a renamed plan check is still read by the same block.
- The open scope case after `tests_missing` is still add only for test files the plan does not list. A removed line, a deleted file and a skip line still fail the try, and only a new test file is covered, never an edit of an existing test file.
- The regenerate step runs only the CI shard and map commands from the generated list, and only after a recorded `tests_missing` reject. Any other generated file is left for the merge tool, and a failing command ends the try as a check failure.
- The number restore runs the repo number tool and commits the status part with the rebuilt status log, and it never pushes. The publish step pushes after it, as when the pull request was opened.
- No real helper ran to prove any of this. Fake builders, testers and checks stood in for the helpers, and a fake number tool stood in for the pull request number step.

Repair of step 12 (2026-12-15): the cap pre-check refuses only what `agent run` surely refuses

- The pre-check (`budget.cap_doomed_reading`, called from `goalrun._cap_reading` with the same `units.reading` arguments `agent run` uses) covers only `kiro` and `muse`. Claude Code is read while it runs, and opencode needs the agent provider, model, route and public mark, which a platform and cap alone cannot decide. `umwayi/agents.py` is unchanged: its W9.R15.5 refusal still holds for every platform other than claude-code.
- An opencode run with too small a cap is still started and refused by `agent run` with `agent_exit_3`, as before step 12, minus the race retry, which step 12 removed for every platform: the helper starts once and is not tried again. The kept last lines still reach the why log; both are checked for opencode.
- An opencode guide with a plan budget of 20 UU and no units.yaml (worst case 100 UU) starts its planning run again, as on main. A kiro or muse builder or planning guide below the worst case still starts no helper, and the tester and check beside a builder keep the old path.
- No real helper ran to prove this repair. Fake guides and builders stood in for the runs. One direction is proved below, at and above the counted reading for each platform: whenever the pre-check refuses, the `agent run` condition holds too. The pre-check never refuses claude-code or opencode.
