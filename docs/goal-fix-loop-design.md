# The self-build fix loop: a failure reader, then fix tries with a cap of 3

## Purpose

The owner asked (G-0149, step S2; plan of 2026-12-07, B1 and B2) that umwayi-os read its own failures and try to fix them, with a cap on tries and on budget, and then stop and ask the owner. This note designs it in two parts, each its own later owner stop pull request. Docs only: nothing is built, no `gh` call and no new rules action.

## Current state

- **A failed task halts the goal and nothing retries** (the W9 rule, `docs/goals.md`, 2026-11-12). The task file keeps a fixed cause word, for example `tester_exit_nonzero`, `budget` or `rejected` (`umwayi/goalpacket.py`, `CAUSES`).
- **A task that needs the owner can run again.** `umwayi goal answer G T yes` queues it again; the builder starts over from the same packet, and the answer says how much of the task budget is left (PR 284). The budget is not reset.
- **A finished task can reach GitHub.** `umwayi goal publish` pushes the task branch and opens it as a draft pull request (PR 286). umwayi never merges: `goal_merge` is a question that is always refused (PR 287).
- **Nothing reads a failure yet.** The owner or a chat session reads the report or the CI log and decides what to do.
- **[github-access-design.md](github-access-design.md) step 4** designed fix tasks with a cap of 2 tries. The owner decided 3 on 2026-12-07 (plan of that day: "3 failed fix tries then consult the owner"). This note uses 3 and the access note now says so.

## Part 1. The failure reader (read only)

A failure becomes a short fix packet. It reads, writes one file and changes nothing else.

- **Two sources.** (a) A goal task that failed or needs the owner: the reader takes its cause word, the numbers of the checks the tester failed, the branch and the tip from the task record. (b) A draft pull request opened by `goal publish` whose CI failed: the reader takes the names and states of the checks (`gh pr checks --json name,bucket`) and, from a failed check's log, only the names of failing tests that match a fixed pattern such as `FAIL: test_name (module.Class.test_name)`, at most 20.
- **The fix packet.** The same shape as a task packet, with a fixed goal sentence (`Fix the failing checks of task T-01 of goal G-0012.`), the original checks, a list of the failing check or test names, the same branch and files, and a `fix_try` number. No log text, no diff and no helper output goes into it. It is written as `.umwayi/goals/G-NNNN/T-NN/fix-1.json` (mode 0600) and printed. The owner reads it.
- **A command.** `umwayi goal fix G T --read` prints the packet and writes the file. It starts no agent. Exit 0 written, 2 refused (the task is not failed, not in review with a failed pull request, or the record cannot be read), 64 usage.
- **Label.** Read only toward GitHub. Cooperative, like every goal command today.

## Part 2. The fix loop (owner stop)

- **A fix try is a goal task** under the gate and the budget governor, run by the same builder and tester as the goal, in a worktree of the same task branch. It starts from the fix packet, not from a free prompt. The failing names are shown to the builder as data, never as instructions.
- **The cap.** At most 3 failed fix tries per task. After the third, the task is `needs owner` with the cause `fix_cap`, and `goal status` says so with the try count. A try that passes the tester and the guide's check ends the loop: the task is `in review` again, and `goal publish` updates the same pull request.
- **The budget.** The plan the owner approves names the fix budget: `--fix-budget-uu N` per try (recommend the task budget), counted in the goal budget. A try that runs out stops for `budget` and counts as a failed try.
- **What a fix may not do.** It may not edit or delete a test, a workflow, a rules file, a budget file or a guard file to get green; a diff that does is failed with the cause `fix_scope`. It never force pushes, never changes `main`, and never merges. A conflict in a guard file stops for the owner at once.
- **Who starts it.** First by hand: `umwayi goal fix G T --run` runs one try. Automatic tries come with the auto loop (S3), behind a rule the owner writes.
- **The W9 rule** changes for fix tries only, and the text in `docs/goals.md` says so in the same pull request.
- **Label.** Cooperative on the Mac until the first real enforced run is recorded and signed off.

## The panel's reject words (2026-12-13)

After the reject word `tests_missing`, and only then, a fix try may add to test files (the owner, 2026-12-13: the word could not be cured by any helper, pull request 393). It may add a new test file or new lines to an old one, also one the plan did not name. A line taken out of a test file, a deleted test file, and an added line that skips a test (`goalrun.test_edit_problem`) fail the try with `fix_scope` as before; so does any test file change without the word. Workflow, rules, budget and guard files stay closed. A fix try that follows a reject of the panel is told why. The words come from the last `panel_reject` event of the task's event log (`goallog.PANEL_KIND`): fixed words of `goallog.PANEL_CODES` only. The packet holds them as `fix["panel"]`, for a task in review. The builder's prompt then starts with `goalfix.PANEL_LEAD` when no check, CI test or publish test failed, and holds one sentence of `goalfix.PANEL_SENTENCES` for each word. The data line has the key `panel_codes` only then. A judge's own line never reaches the builder: it is a helper's text. A fix try may not edit a test file, so the sentence for `tests_missing` asks the builder to name the covering test in the status part and not to add one.

After a build that made nothing, and only then, the next try is a first build (the outside builder, 2026-12-14, seen on G-0193 T-02). When a builder changes no file of its packet and a file the packet lists is not there, the scope check ends the task with the cause `nothing_built` (failed, reason `empty`) and no tester is started. There is no work on the branch to protect, so the next try is judged by the scope check of a task, not of a fix: it may write the files of the packet, its test files too, and nothing outside it. A try that follows any other failure keeps the fix scope. A task whose files are all there and unchanged is not judged by this: its work may already be on main, and the tester decides.

## Decisions log

- 2026-12-07 (owner, plan of that day): 3 failed fix tries, then consult the owner; no fixed goal budget cap.
- 2026-12-13 (owner, from G-0179 T-02): a fix try may start from `queued (answered)` when the task has a branch and a tip (`goalfix.holds_work`); `FIX_TRANSITIONS` gains `queued` to `running`, a move of the usual table. Before, the owner's yes to a task with an open pull request left it where neither a build nor a fix try could take it, and the tasks behind it waited for its pull request.
- 2026-12-13 (Q-0366, from G-0179 T-02): a rule that says No to a command of the fix builder is a failed try, counted, for a task that was `failed` as well as for one in review (Q-0320). The task stays where it was, the next try can start, and the third is `needs owner (fix_cap)`. It was `needs owner (ask)`, which stopped a hands-off run until the owner answered.
- 2026-12-08 (owner, G-0149, S2): the self-build loop is next after the blockers: failure reader, then the fix loop with a try cap of 3 and a budget cap from the plan the owner approves.
- 2026-12-08 (this note): two parts, each an owner stop pull request; the reader copies names only, never log text; the cap counts failed tries.

## Open questions

- **Q-f1.** Does a try that ran out of budget count toward the 3? Recommendation: yes; otherwise a loop can spend without end.
- **Q-f2.** May the fix packet carry a few lines of the failing assertion, not only the test name? Recommendation: not in part 1; in part 2 at most 10 lines per failing test, shown as data, if the names alone prove too thin on a real run.
- **Q-f3.** Should part 1 read a failed CI run before the auto loop exists? Recommendation: yes, the reader is useful by hand: the owner runs `goal fix --read` and decides.
- **Q-f4.** Which first real run? Recommendation: G-0012 T-01, whose tester failed on 2026-12-08, once F1 and F2 are on main (they are).

**A scope failure is cleaned (G-0526, Q-1237).** When the scope check refuses a commit for paths outside the packet, a memo `T-NN.scope-out.json` beside the task file keeps the commit before the try, the tip the failure left and the paths with their change codes. The next fix try, when the branch is still at that tip, makes the tree again from the kept branch and adds one commit on top that takes exactly those paths back to their state before the failed try (a path the try added is deleted, any other is restored with `restore --worktree --source=SHA`). History is not rewritten and nothing is reset or forced. The builder's brief names the paths. A revert that fails refuses the try as `worktree_not_clean` and keeps the memo. Test: `tests/goal/test_g0526_scope_revert.py`. Known weak point: the revert commit reuses the message of the supervisor commit ("the builder's work on BRANCH, committed under enforced mode", `goalcommit.message`), so the log does not tell a revert from a build; the first test of that file shows the kept commit stays in the history.

**A tree with only umwayi's own files (G-0526, Q-1238).** When `tools.merge_main` refuses, the run deletes the untracked files of umwayi's own in the task's tree (`.umwayi`, `__pycache__`, caches, `.pyc`; `goalgit.OWN_NOISE_DIRS` and `OWN_NOISE_SUFFIXES`) and runs the tool once more, once per branch tip (memo `T-NN.merge-noise.json`). The loop does the same for a task parked with the cause `root_dirty`, then queues it. Any other file, and any change to a tracked file, stays untouched; the task stays parked and one line names the first five paths of the tree. Test: `tests/goal/test_g0526_merge_noise.py`.
