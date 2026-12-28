section: Goal loop
title: What the amendment step does not cover
number: 447

- The loop never applies a due amendment by itself. `amend.maybe_apply_due` lists what the switch would apply, but only the owner's `umwayi amend apply` runs it; with the switch off an accepted amendment stays recorded in shadow.
- No real judge voted. The vote path runs through `deploy.amendvote.start_vote` (drawing judges with `shadow.judges_for`, parsing with `panel.parse_verdict`), but every test uses made-up verdict texts; no helper was asked. The vote is started with `python3 -m deploy.amendvote`, not from the `umwayi` command: the core does not import the deploy layer.
- The owner notice is best effort. `amend.record_vote` tells the owner through the sender that `deploy.amendvote` passes in (one ntfy message with the veto line), but with no topic configured it only counts the message; the veto line is also in the logbook entry.
- Evidence reads only what the records hold. A harm counts only with a well formed date inside 14 days; a task file that cannot be read gives no task and no failed-or-capped count; free text anywhere never counts.
- The floor revert fires only in `umwayi check`. Other paths that lower a call through the always owner stop record nothing on the amendment; the answer they give is unchanged either way.
- A guard change is only filed, never shaped. Apply writes one queue task that names the amendment, but nothing checks that the later pull request carries the `Amendment: A-NNNN` line; that check belongs to a later step.

What a green pull request of a lapsed task does not cover

Step 4 (Q-0582, 2026-12-15): the merge step looks at every open pull request of a task of the root whose head is green, whatever the state of the task.

- A failed task whose pull request the panel merges is not recorded as merged. The state table has no move from `failed` to `merged`, and this step adds none, so `record_merged` reports the merged pull request through the same refused-record path as before ("could not be recorded as merged ... It waits for the owner"). A task that needs the owner is recorded as before (`merged_while_waiting` drops the ask and closes its queue row as "Merged").
- A reject on the head of a lapsed task still blocks, and no fix try starts for it. `fix_after_reject` only runs for a task still in review, so the refusal is remembered at its head like any other, and the task stays as it was.
- Only pull requests of the root's own tasks are covered. A pull request from outside (`fix/...`, `muse/try-NN`) is untouched by this step; step 5 decides that lane.

What voting on outside pull requests does not cover

Step 5 (Q-0463, 2026-12-15): the panel votes on every open pull request of the project's repository that is not a draft, in shadow form first.

- The vote needs the author's helper to have a seat, as for the loop's own. A pull request whose author sits on no panel helper gets two judges of two platforms drawn by seed; a panel that spans one helper, or names that are no panel, judges nothing and the pull request waits.
- A kept vote is read only at the very same head and only when the kept seed still draws the same judges for the same author. A panel that changed since, or an author login that changed, gets a new vote with a fresh seed, so its judges may differ from the shadow vote's.
- An outside wait holds no slice. The veto window of an accepted outside pull request is finished by a later pass of `merge_judged`; `panel_work` does not keep a slice alive for it, so with no other panel work the window ends on the next slice, not the current one.
- Drafts are never voted on, and a pull request the loop already counts as its own is never handled as outside, even when its branch is named `fix/...` or `muse/try-NN`: outside means not any task's own number.
- No real helper ran and no real pull request was merged. Every new check uses a fake pull request list, fake facts, made up verdicts and a fake merge step; the switch-on merge path was shown with the same gate call the loop's own uses, not with a real merge.
- The vote still needs the diff and both judges. A head the panel has not judged gets its vote first through the same `vote_at` path, so an unreadable or too large diff, a silent judge, or a missing seat sends the pull request back or to the owner exactly as today.
- No real helper ran. Every new check uses a fake merge step, a fake vote, and a fake GitHub head.

What a merge step that waits for the checks does not cover

Step 6 (Q-0478, 2026-12-15): while a check of the head still runs and none has failed, the merge step asks nothing and records no refusal; it says once per head that it waits for the checks. Only a failed check or a finished red result is `ci_not_green`.

- A waiting head is looked at again every pass. Nothing is recorded for it, so a head whose checks read as ended still counts as panel work and the lane re-reads it each pass; the cost is read-only GitHub reads and no helper runs, and the line is not said again at the same head. A head whose checks still read as running is passed over by the existing `checks_still_run` path instead.
- Facts without a check list refuse as before. A fake or older reader that gives no `checks` list still gets `ci_not_green` for a red head; only the real `shadow._gh` list, which now carries the raw `statusCheckRollup`, tells pending from failed.
- An empty check list is not a wait. With no checks at all nothing is pending, so the head is refused for `ci_not_green` as today instead of waiting forever.
- A draft waits. A draft's skipped jobs read as still to come (`checks_not_started`), so a draft with no failure waits instead of refusing; the merge still needs green checks at the same head, which a draft never has.
- `merge-asked.json` keeps no `checks_running` word. The wait is kept in `merge-checks-said.json` instead; a `not_green_now` refusal of `finish` still records and still tells the owner.
- No real helper ran. Every new check uses made-up check lists, a fake merge step, and a fake GitHub head.

What asking a silent judge again does not cover

Step 7 (Q-0479, 2026-12-15): a missing answer is not a vote; with day budget left the same judges vote again on the next pass, a second silence reseats each silent judge to the next panel member of another platform, at most two more asks per head and day.

- The budget check reads the day's spend at the moment of the ask. A pass that starts under the cap can still run out mid-pass; the asks already kept stand, and the next pass asks no more.
- The reseat only looks at the panel list as named in the projects file. A list with no member of another platform than the silent judge and the answering judge leaves the seat as it was, and the same judges are asked again within the two-ask bound.
- A hand-edited votes row never seats anyone. Rows that fail the shape check are passed over for the retry and for the standing silence; at most one fresh vote goes out over such rows, and once a sound row is kept the bound holds again.
- The owner still hears once when the silence stands. While an ask is left the merge step stays silent; only the standing silence goes to the owner, with the word `unclear`.
- No real helper ran. Every new check uses made-up verdict texts, a fake judge run, and a fake merge step; the two-ask bound was shown by counting rows and runs.

What merging only at the tip of main does not cover

Step 9 (Q-0469, 2026-12-15): before the panel's merge the head must hold the tip of `origin/main`; a head behind it is refused with `behind_main` and no judge runs, and a kept vote carries to the new head only when the change against main reads the same apart from the merge.

- Nothing here merges main into the branch. Step 8 builds that lane in another worktree; a `behind_main` refusal waits for it, and the head it makes is judged (or carried) then. Until it runs, a behind head stays refused.
- The tip is read from the local `origin/main`, never fetched. A root that has not fetched since main moved refuses a head that GitHub would call current, and the refusal stands until the next fetch moves the local ref.
- The change comparison is byte exact. A merge that shifts hunk line numbers the judges never saw still counts as changed, so the panel votes again; that is the safe side.
- A silence never carries. Only a kept vote in which both judges gave a verdict is copied to the new head; a silent head is asked again by its own rule.
- No real helper ran and no real pull request merged. Every new check uses temp git repos, made-up verdict texts, a fake merge step and fake GitHub heads.

What a stopped task that frees its goal does not cover

Step 2 (Q-0553, 2026-12-15): a task the system stopped or gave up on (stopped signal or supervisor, failed for budget or with no fix try left) no longer holds a later queued task of the same goal when their plan files do not overlap. A task the owner stopped, or in needs owner for any reason, still holds the whole goal.

- A shared listed file holds, even a shared notes file. The check compares the packet `files` lists only, never context: two tasks that list the same file free nothing, even when that file is a notes file every plan lists. The fake guide used in the loop tests lists `umwayi/notes.md` in every task, so those fixtures free nothing without an edit.
- Failed means for good. A failed task with a fix try left still holds its goal: the loop's own retry runs first. Only a failed budget, or MAX_TRIES failed fix tries, counts as given up. An unreadable task file or event log holds too; the loop says the plan cannot be read instead of ending on the record.
- A task in needs owner holds everywhere. Nothing starts past an ask, in `goal run` or the loop; a goal that waits for the owner waits at the gate as before. The freed line is said by the loop only.
- No leapfrogging. A queued task that cannot start past the blockers stops the search: a later queued task behind it does not jump the queue, even when its own files are disjoint.
- No real helper ran. Every new check moves task records by hand and uses a fake supervisor.

What a new merge of main when main has moved does not cover

Step 8 (Q-0477, 2026-12-15): the one try is per pair of head and tip of `origin/main`, not per head. When main has moved since the newest record, a new merge may run through the same merge tool and fix try, at most `MAIN_MERGE_MAX` (3) times per pull request and day.

- An old record stops every pair. A `main_merge` record without a tip names no pair, so the loop refuses as before and runs no extra fetch; only records written with a tip allow a retry at a new tip.
- A refusal after the owner was asked stays refused. When the records hold `asked` for the head, the loop keeps pointing at the queue row even after main moves; the retry needs a head with no ask on it.
- A loop that ended during its try asks first when main stands still. When the tip is unchanged or unreadable, or the day cap is reached, the unfinished-try path asks the owner as before instead of retrying.
- The extra fetch reads only. It fetches `origin/main` and reads its tip, the same fetch the merge itself runs; a failed fetch refuses as before and starts no retry.
- The in-memory held set still stops repeats in one run. A pass that already tried the pair says the old line again; only a fetch that shows a new tip drops the held key for a retry.
- No real helper ran for the pair rules. Every new record-level check uses made-up tips and hand-written records; the loop-level checks run the real merge tool and fix try with fake helpers against a local bare origin.
- The CI fix-try gate is unchanged. `goalci` still blocks a fix try after any main merge of the head; the merge queue behavior belongs to step 9.

Step 10 (Q-0511, 2026-12-15): both judge prompts list the root's open goals with the files of their tasks, capped; a reject with the code `scope` counts only when its line names a file of the diff that the task's plan does not list, else it is recorded as `unclear` and the judge is asked once more.

- The block reads live goal state at vote time. A file renamed or removed after planning still lists, and a file the builder already made but the plan never listed still does not; the judges see the plan's words, not the tree.
- A last part shared by two paths counts for either. When an out-of-plan file and an in-plan file share a name, a line naming that name alone counts as scope; that errs toward hearing the scope claim.
- Kept votes keep their codes. A vote kept before this step with a nameless scope reject is not reprocessed; the rule bites only on fresh votes.
- An unreadable plan skips the check. When the task's files cannot be read the verdicts stand as before, so a broken record never costs a judge run.
- One re-ask per judge, then `unclear` stands. A second nameless scope reject is not asked a third time; the fix try gets `unclear` instead of `scope`.
- No real helper ran. Every new check uses made-up verdict texts, a fake judge run, and a patched goal state.

What the panel's logging follow ups do not cover

Step 11 (Q-0506, 2026-12-15): the head of a pull request is read once per pull request and pass; a failed merge-ask write is said with its reason; an exception in the panel's work names its type and the pull request; a moving head is judged at most three times per pull request and day.

- The head memo lives for one panel pass only. A new pass reads the head again, so a push between two passes is still seen; a slice still reads GitHub once per pass, not once per slice.
- The day cap counts judging asks only. A veto finish and a waiting head cost nothing against it, and the shadow vote of `judge_new` is untouched by it.
- The exception line names only the exception type, never its message and never a traceback. Two different failures of one pull request read the same.
- A failed write is said on the slice output only. When the home directory itself is gone, the line still prints but nothing is kept, and the next pass tries again.
- No real helper ran. Every new check uses a fake merge step, a fake GitHub head, and made-up home files; the three asks a day were shown with moving fake heads.


Step 12 (Q-0590, 2026-12-15): every path in `deploy/panelstep.py` that sends a plan to the owner names one fixed reason word and one plain sentence, in the driver's log, the logbook entry and the message the owner sees.

- The word rides in the logbook result as `owner (why)` on a decided plan and `approve (why)` on an accepted plan that waits; the shadow row keeps the plain vote word, so `settle` and the matching counts read exactly what they read before.
- A retried approval writes a note, not a vote. `approve_voted` takes no new vote, so its waiting paths log one `Panel plan wait` note entry instead of a vote entry; the gates and the return values are unchanged.
- The never word is the reason. A plan that names a never file keeps that file's never word (for example `budget`) rather than one of the fixed seven; the tuple test pins the seven only.
- `answer` is untouched. A task that waits for an answer still goes to the owner with its old lines; this step covers plans only.
- No real helper ran. Every new check uses made-up verdict texts, a fake judge run, and a patched `judges_for`; the owner's message is captured by a fake post, never sent.

What a plan lane that keeps three plans ready does not cover

Step 3 (Q-0554, 2026-12-15): when a pass ends with no task started and no pull request open, the plan lane starts goals from the next open queue task rows until three plans or goals with a runnable task exist. Only rows of the module the root's `main-goal.md` names when it names one; every plan spends the recorded plan budget through the same `goal next`, so no budget number changes.

- The fill tops up only right after the single keep made a fresh plan. While a plan waits for the panel, or anything else stops the keep, the keep's own gates stay authoritative and nothing more is planned that pass. Repair (2026-12-15): a plan the panel sent to the owner no longer stops the fill; the lane reaches three from empty and refills while the owner is asked, and it refills while owner-waiting plans exist. This keeps the panel-waits gate pinned by `tests/goal/test_loop_lanes.py` (its fixture plans wait for the panel); refilling while a panel-waiting plan waits would need that test changed.
- The module is the first line that is not empty under the heading `## Current module` in `main-goal.md` (matched without regard to case, up to the next heading), the owner's own shape: "Shadow mode" in the real root. A row is of the module when its title starts with the first word of the name and a colon without regard to case ("Shadow: ..."), or its title or recommendation holds the whole name without regard to case; nothing else matches, so a row that only mentions the word in passing is passed over. A missing file, heading or part means no module, and the old `Module:` line reading is gone: one place holds this fact.
- A pull request list that cannot be read stops the fill silently for that pass. The publish lane already says the list could not be read, so the owner still hears it.
- The peek that avoids a `goal next` call when no row is plannable runs the row choice on muted lines. A row it closes as already done or merged still closes, with its record and logbook entry, but its `Queue row ... is closed` line is said nowhere; the loop's companion line is still said when the guide itself reports covered.
- Runnable means approved and not stopped, with a queued task, no task in needs owner, and the next queued task free and within budget. A failed or stopped sibling does not disqualify the goal: step 2 lets a later task start past it. Repair (2026-12-15): the next queued task must also start past the earlier tasks (`gr.start_past`), so a task behind an owner stop counts nothing. The count is recomputed every pass from the records, never asserted by a helper.
- Every plan still waits for the owner's approval. The loop never approves; the panel approves a plan only with `panel_approves` in the projects file, `panel_after` (default 20) matching shadow rows of the plan class, no never-listed file, and the owner's Yes to the `panel_approve` rule. So this step only helps when the owner approves; what would let the panel approve a plan is that switch, those rows, and that Yes. The rules file is the owner's and differs per project: the self root's `rules.yaml` has `owner-lets-panel-approve` and `owner-lets-panel-answer`, a project without such a Yes rule only votes.
- No real helper ran. Every new check uses a fake guide (`plan_line`), a fake pull request list, and made task records; the budget refusals use the real budget readers with spent ledgers.

What sending an oversize plan back once does not cover

Step 13 (Q-0591, 2026-12-15): a plan refused because one task's context passes the 200 KB limit goes back to the planner once with the refused task's number, each context file with its size in KB, the total and the limit, and the instruction to split the task or name fewer files.

- Only a size refusal sends the plan back this way. A context refusal for a missing, private or bad path still ends at once with no second run, as today.
- The second run costs plan budget like any replan. Its cap is counted from the budget left after the first run; when the rest covers nothing, no second run starts and the refusal stands with one plain line.
- A second plan that is still too large is refused with its own fresh counts; any other unusable second answer (unclear, no answer, another refusal, a helper error, a cut off, over budget) leaves the first refusal, task number and counts, as they were.
- A valid second plan still passes the missing-file check. When it names a file that is not in the tree, the fault replan may run after it, each run budget checked, so one planning can spend at most two extra guide runs.
- The owner never sees a path from this. The status, logbook and ask lines keep only the task number, the total and the limit, as today; only the guide's prompt names the files.
- No real helper ran. Every new check uses a fake guide with made-up plan bodies and a fake plan worktree; the 251 KB file is made bytes committed to a temp root.

What running Muse on its stored sign-in does not cover

Step 16 (Q-0595, 2026-12-15): `MUSE_API_KEY` leaves the container and the doc, and the slice start checks each installed helper's own sign-in: a variable for Claude and OpenCode, `muse usage` as the project's user for Muse. One line per helper, names only, and the slice starts with one sign-in; fewer than three panel platforms prints the panel line.

- A fresh project with only Muse signed in cannot start its first slice alone. The usage check runs before the user and the home exist, so `runuser` has nobody to run as; the owner's shell session (docs/modal-deploy.md step 7) or a helper variable carries the first slice, and later slices sign in from the snapshot.
- `muse usage` exiting 0 is the whole proof. A sign-in that exists but whose allowance is used up still starts the slice; the credit gate refuses the run later, as today.
- kiro-cli has no sign-in check. It prints an installed line and never counts toward the three platforms.
- OpenCode still signs in by variable only. A stored `opencode auth login` sign-in is not detected, so the same gap stays open for it; that is a later task.
- The snapshot keeps the sign-in place because it holds the whole home, modes included. Nothing filters dotfiles; a test pins the round trip of `.config/muse/auth.json` at mode 0600.
- No real `muse` ran. Every new check uses a fake `muse` script with a made exit code, a made environment, and a planted credential name; the real launcher was read only for the path name, and no credential was opened, read or run for real.


Step 14 (Q-0593, 2026-12-15): on the start of a task queued by an answer, when its own branch exists with no worktree of it registered and nothing else holding the branch, the worktree is made again from the branch with work on it and the task goes on with no builder, and the worktree is made again from an empty branch too and the task builds from the start in it.

- An answered task with fix tries left still stops as leftover. The orphan point needs the cap used up, like step 10; a yes with tries left and no worktree asks the owner exactly as today.
- The empty call needs the record base on main. A branch at a base that main does not hold (for example reset to a fix-try base that holds refused commits) is not an orphan at all: a doubtful branch still asks as leftover, and the ancestor check is the backstop.
- Extra commits on top of the recorded tip are let through. Only the recorded tip must still be held; the scope check judges the tree only up to the recorded tip, so refused content between the tip and the head is not re-judged for scope, though the tester still sees the whole tree.
- A remake that fails does not retry. Kill, cap, an unreadable branch, or a branch that moved under the remake falls back to a plain build, which stops as leftover; the next start tries the remake again from the unchanged state. No branch is ever deleted; the empty branch stays and the task builds on it.
- The answer lines are decided at answer time. A branch that is removed or a worktree that is made between the answer and the start changes what the start does, not what the answer said.
- No real helper ran. Every new check uses temp git repos with fake builder, tester and check scripts; no real task ran and no real branch was merged.

What a skip check on code, a told refusal, a rotated third try and a named builder does not cover

Step 17 (Q-0601, Q-0600, 2026-12-15): a fix try passes a test file only when the added lines hold a real skip construct in code (decorator, call, raise, `__test__ = False`, a renamed test), judged on the parsed file; the next prompt holds the earlier refusal lines from the events with the plain word that the refused commit is still on the branch; a `no_commit` after a refusal rotates the third try to the other builder; the pull request names the task's own builder and tester and counts its diff against main.

- The 442 fixture is rebuilt from the step's description, not the lost file. That pull request's exact added file is not in this tree, so the test fixture holds its described shape: tests asserting on strings with "skipped", a docstring with "skipped", a method named `test_a_skipped_result_is_2`; a word in any other place would behave the same.
- The refusal lines are rebuilt from the events, never read from the why file. The owner's why file can hold helper text, which never goes into a prompt, so the prompt holds the fixed refusal shape with the recorded path only; the exact kept line is not reproduced word for word.
- The refused commit is never reset by umwayi. The next try is told the commit is still on the branch and must be corrected by a new commit; nothing checks whether the commit was pushed, and nothing force pushes or rewrites history.
- The fork point needs the local main. When git cannot name a merge base (no local main, no branch), the file count falls back to the task's start base, which counts main's newer files too.
- No real helper ran. The rotation is shown with made-up agents, the prompt with made-up packets, the body with made-up roles and events, and the file count on a small made git tree; no refused branch was rebuilt for real.

What a periodic scan for deprecated and harmful code does not cover

Step 15 (Q-0594, 2026-12-15): `umwayi scan run` reads the tree with fixed rules, counts harm from the typed records, writes one report `.umwayi/scans/S-NNNN.json` plus a logbook entry, and by default only reports: it says which rows it would queue and which proposals it would file, and queues and files nothing. Only with `scan_fixes: true` in the owner's `autonomy.yaml` does it queue at most five `Scan:` rows and file amendment proposals for rule and guard harm candidates instead of rows. The driver runs it at most once a day in an idle pass. G-0722a adds the kind `inefficient`: five fixed code rules (I1 poll, I2 serial slow calls, I3 repeated read, I4 flat floor, I5 pass count wait) whose findings are candidates, not verdicts; a line with the comment `scan: ok` is never reported, and I3 is proven by planted tests. A poll with a lower-case variable delay, a sleep hidden in a helper and a slow call reached through a name the rule cannot see are not found.

- The scan cannot write replacement rule or guard text. A rule or guard harm proposal carries the current text plus one fixed template sentence naming the scan and the counted harm; the panel judges it and the owner can veto or repeal. A scan key that outlives its wording gets no new proposal by itself: one open or accepted proposal per target.
- Harm counts read the typed event logs and the structured logbook entries the goal loop itself wrote for a block, by their kind: a queue title that says "Blocked: rule X" and a helper's words never count. Guard harm reuses the typed event counters of step 1. A blocked call that named a never file or followed an owner no is a real catch. Check and cause harms need at least two runs or tries in the window; a check that ran once, or a cause tried once, is never a candidate.
- Attribution is by packet file or by the evidence tasks. A key fixed by a task whose packet never named its file, or by a change outside any goal, closes its row without a pull request number; "fix did not remove it" is said once per key, and twice-failed means two failed attributed tasks. The close loop works on rows that exist: with the switch off there are no rows, so nothing closes and no third goal is refused.
- Each file is read once per scan; later phases share the cached text. Deprecated (rule c) is a MARKER, not a mention: one comment or docstring line of the named thing itself holding `deprecated:`, `DEPRECATED`, `legacy:`, `temporary:`, `remove after <date>`, `until <date>` or `no longer used`. A string constant, a word list, a regex, a test fixture, a variable name, or prose that merely uses the word is never a finding, and the scan never reports a line of itself or of its tests. A future date stays silent.
- Unused is a guess, and the scan only reports it until the owner turns scan_fixes on. Rules (a) and (b) survive every way a name is reached: any other file in the tree holding the name as a whole word (code, a string, a doc, a workflow, a yaml or json file, a test), getattr and dict dispatch, `__all__`, cli wiring, dunder and protocol methods, test names, dataclass fields, in-module use, and registering decorators. Only a name NOWHERE else as a whole word, and nowhere else in its own file besides its definition, is a finding, and every finding says it is a guess.
- No real helper ran and no real scan row was planned. Every new check runs on made trees and made records; the real-tree counts come from one read of this worktree (see MUSE-REPORT.md), then the artifacts were removed.

What an open budget mode does not cover

Step 19 (Q-0616, 2026-12-15): `limits.mode: open` in the owner's `units.yaml` lifts umwayi's own counted limits, so a spent task, goal, plan, fix, replan or day budget starts the next run with the per-run cap; every gate reads the one switch `budget.limited(units)`. Each pass writes one `umwayi budget open` logbook line plus one log line; `budget status`, the slice review and the goal report show the over-spend and the mode.

- A direct `agent run` over a spent day budget starts with no pass line. The `agents.py` gate is byte for byte unchanged, so the open fit it sees leaves no would-have-stopped record; only goal-supervised starts (task, fix, plan, replan, slice) write one.
- A stopped goal is not reopened by the step. The wait text names `goal answer` (needs owner), `goal fix --run` (failed) and a new `goal start`; `goal approve` still refuses a stopped goal, and no state or move was added.
- Approval-time budget numbers are still validated. `approval_problem` and `plan_budget_problem` stand: inconsistent budgets are refused at approval in both modes; open mode only stops spends from refusing runs.
- The pass line for a day bind names no single limit. The day figure is the smallest of the three day limits, so the line says the day budget with the left figure and no `of X` total.
- The per-task spend lines of the goal report are unchanged. Only the goal and planning lines carry the open note; a task over its own budget shows as today under the goal-level open line.
- No real helper ran. Every new check runs on made roots, ledgers and records; the day-spent ledger is two hand-written reserve entries, the fix path a failed task with a recorded check verdict, the slice a driver shell with a mocked pass.

What one goal pull request for a combined goal does not cover

Step 18 (Q-0604, 2026-12-15): off by default. With `pr_per_goal: true` in `autonomy.yaml`, a goal approved with two or more tasks is a combined goal (`pr: goal` in the goal record): its tasks in review wait for the goal and are not published alone, and when every kept task is in review, dropped, or given up by the system with no file in common with the rest, the goal branch `umwayi/g-NNNN` is cut from the tip of main, each task branch is merged into it in task order through the fixed git runner, and the goal goes out as ONE pull request `G-NNNN: <title>` with one story per task. Absent or false, every goal is published one pull request per task, exactly as before, and its record holds no `pr_mode` key. The goal pull request is built and published and then waits for the owner, because the recheck on the combined tip (point 4) and the panel single vote and merge (point 6) are not built.

- No new state and no new lane. A waiting task stays `in review`; the loop still counts it as waiting, and disjoint tasks run in the lanes the loop already has while tasks that share a file stay stacked. A goal with one task, and every goal approved before, behaves exactly as today.
- The merge needs repo-local git identity. `commit-tree` writes the merge commits without checking anything out, so it reads the identity the existing merge tool reads; without it the combine stops as `commit`.
- The shared number lives in the publish record, not in the status-part files. Like goal mode, every task's logbook record carries the one number; writing the `pr:` line of each status part would need a commit on the task branches, which stay unpushed, or a new commit on the goal branch, which would move the judged head.
- The panel's single vote and merge are not built. The panel still judges task pull requests as today; a combined pull request waits for the owner until the vote and merge path lands. The combined-tip recheck with its fix try is not built either.
- A conflict sorts by hand. A real conflict stops with one line naming the two tasks and the file; the goal branch keeps the earlier tasks, nothing is force pushed, and no task branch is pushed or rewritten.
- `pr_per_goal` is ignored by graded-autonomy scoring. Settings validation accepts the boolean switch next to a valid file, but the score never reads it; an unknown key of any other name is still refused as before.
- No real helper ran and no real pull request was opened. Every new check uses temp git repos, fake builders and testers, a fake push and a fake GitHub answer; the older loop, publish and merge suites were re-run unchanged.
- The guide's combined read is booked to the last task. The guide reads the combined result once for the goal and its spend is booked to the last combined task, not split across the tasks; each tester's spend stays with the task that owns each check. Pinned by `tests/test_muse_try_06.py` (`Q0604RecheckTests`).
