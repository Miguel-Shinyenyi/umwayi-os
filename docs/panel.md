# The panel: one builds, two judge

## Purpose

The owner asked (2026-12-11, plan part B, queue row Q-0080) for a panel of three AI helpers: one builds, the other two judge, the roles are drawn at random, and only a split or an error reaches the owner. This page says what is built, what it may never decide, and what is not proven. Nothing here can merge today: the gate has no Yes rule, and shadow mode has no rows.

## Current state

### What is built

- `umwayi/panel.py`: the rules of the panel as pure functions. It starts no process and names no merge command.
- `deploy/shadow.py`: shadow mode. The owner runs it later with real helpers; the judges vote and nothing is merged.
- `tests/test_panel.py`: made up judge answers only. No real helper was run.

### Who is on the panel

Three agents of the root's `agents.yaml`, one each of Claude Code, Muse Code and OpenCode (the platforms `claude-code`, `muse` and `opencode`), never two of one (owner, 2026-12-12). Three agents of one helper share that helper's blind spots, so two of them agreeing says little. Every step checks this before any judge is asked (`shadow.panel_problem`): with three Claude Code agents, two of one helper, a Kiro agent or a name that `agents.yaml` does not have, nobody votes, nothing merges, and the driver says `the panel does nothing (not_three_platforms)`.

To have a panel, `agents.yaml` (the owner's file) needs one agent of each: a `platform: muse` agent (`command: muse`) and a `platform: opencode` agent (`command: opencode`, with its `provider` and `model`) beside a Claude Code one. `agents.example.yaml` shows the OpenCode entry, and `umwayi agent check NAME` says whether each can be gated.

### The protocol

1. **The draw.** `panel.draw(seed, three names, task)` gives one builder and two judges. The same seed gives the same roles, the order of the names changes nothing, and the builder is never a judge. `panel.role_entry` is the logbook entry (source `umwayi panel`) with the seed, the builder and the judges, written before the task starts.
2. **A verdict.** A judge ends with one line: `UMWAYI-VERDICT NONCE {"verdict": "accept" or "reject", "codes": [...], "line": "..."}`. The codes are a fixed list. An accept has exactly the code `ok`. Anything else (no line, two lines, another nonce, an unknown code, a long line) is no verdict, and no verdict is never an accept.
3. **The vote.** Both accept: `merge`. Both reject: `fix`, a fix try for the builder with both judges' codes (the cap of three tries holds). A split: one more round in which each judge sees the other's codes. A split that stays is `owner`, except in the merge step, where it starts one fix try once in the life of the task (below).
4. **What no vote waives** (`panel.merge_problem`): CI green, no conflict, the task's checks passed, the logbook chain whole, three different agents. Each must be exactly true.
5. **The gate.** `panel.ask_merge` asks the rules about the action type `goal_merge` with the pull request's class (`docs`, `tests` or `code`) and writes one logbook entry. With no Yes rule of the owner the answer is Ask me first.
6. **Plans and Ask me first answers** use the same vote (`panel.decide_plan`): approve, refuse, one more round, or the owner.

### Never delegated

`panel.never_delegated` reads the changed paths of a pull request. One hit sends the pull request to the owner, whatever the judges say, and it is looked at before the vote:

- `rules.yaml`, `autonomy.yaml`, `guidance.yaml`, `units.yaml`, `agents.yaml`, `credits.yaml`, `jobs.yaml`, and any other rules file;
- every file of the guard list (`umwayi/watched.py`): the mode file, the steering folder, `tools/`;
- workflows (`.github/`), the spec (`.kiro/specs/`), anything under `.umwayi/`;
- the modules that guard: `watched`, `guidance`, `rules`, `kill`, `enforce`, `confine`, `scope`, `autonomy`, `panel`; the budget modules;
- the safety files of `deploy/`: the push scan, the container steps, the Modal apps, the projects file;
- anything that looks like a secret (`.env`, a key file, a name with secret, token or credential);
- a path that is not a plain relative path;
- these actions, by name: a budget or spend cap raise, a secret change, the enforced flag, anything that publishes or submits outside the repo.

A file of the owner's employer is not on this list as a path, because its name must not be written here. The push scan's blocklist refuses it.

### Shadow mode

`python3 -m deploy.shadow judge ROOT NUMBER --builder NAME --panel A B C` asks GitHub (read only) for the pull request's files, state and checks, takes the two names that are not the builder as judges, runs each once through `umwayi agent run`, and writes one row to `panel-shadow.jsonl`: what the panel would have done next to whether the owner merged. `python3 -m deploy.shadow replay ROOT FIRST LAST --builder NAME --panel A B C` does the same for every pull request of a range that has no row yet, one after the other, and stops at the kill switch: the start of shadow mode over the pull requests that are already merged. `python3 -m deploy.shadow report` prints, per class, how many rows match. A class can be turned on only after 20 pull requests of that class where every row matches and none that the panel would have merged needed a fix afterwards. Turning it on is the owner's Yes rule.

A pull request that goes to the owner for a reason outside the vote (the never list, a failed condition) sends one message over ntfy.

### The steps that act

`deploy/panelstep.py` holds them. Test: `tests/test_panelstep.py`, with made up judges and a stand-in for GitHub.

- **`draw ROOT GOAL TASK --panel A B C`** draws the builder and the two judges of a task, writes the role entry to the root's logbook and prints the roles. It starts nothing; the owner (or a starter) names those roles at `goal approve`.
- **`merge ROOT NUMBER --builder NAME --panel A B C --goal G --task T`** is the only place in the repository that merges a pull request. It merges only when every one of these holds, in this order, and stops at the first that does not:
  1. the kill switch is off, and the pull request's facts and head can be read;
  2. no changed file is on the never list (looked at before any judge is asked);
  3. both judges accept, after at most one second round; two rejects go back to the builder as a fix try; so does the first split of a task, once; a later split goes to the owner;
  4. CI is green, there is no conflict, the logbook chain is whole, and the three agents differ;
  5. shadow mode has at least 20 rows of the pull request's class, all matching the owner, none fixed afterwards;
  6. the rules gate answers Yes to `goal_merge` for that class, with its entry written. With no Yes rule of the owner this is Ask me first, and nothing merges;
  7. the owner is told over ntfy and has the veto window (3 minutes; the owner, 2026-12-12: 30 was too long for now): a file `STOP-MERGE` in the root, or the kill switch, stops it;
  8. the head is still the one that was judged. The merge command names that head, so a pull request that moved is not merged.
- **`plan ROOT GOAL ...` and `answer ROOT GOAL TASK ...`** let the two judges vote on a plan or on a task that needs an answer. Called by hand they print the command for a person. A split goes to the owner with one message.
- **Votes in shadow mode.** For a project that names a panel, the driver has the judges vote once on each plan that waits and on each task that needs an answer, after a slice. Each vote is a row in `panel-shadow.jsonl` with no owner decision yet; `shadow.settle` fills in what the owner then did (approved or not, answered yes or no), and only settled rows count. `deploy.shadow report` shows the classes `plan` and `answer` beside the pull request classes.
- **The panel approves and answers by itself** only for a project that says `"panel_approves": true`, and only when all of these hold: two accepts (for an answer: two of the same word); for a plan, no file of the never list among the files it names; for an answer, the task's reason is `busy` or `stale` (a retry), or, once for a task, `ask` where a rule said No to a command that only reads (Q-0317, the owner's yes on 2026-12-13: a read tool, or a shell call whose first word is a read command; the rule itself still says No), so any other rule, a budget, a guard file, a config problem and the fix cap always go to the owner; 20 settled rows of that kind that all match the owner; and a Yes of the owner's rules to `panel_approve` or `panel_answer`, asked by `goal approve` and `goal answer` themselves at that moment and written to the logbook. A plan is approved with the builder, the tester, the models and the task budget of the newest approved goal: what the owner chose last. With no terminal and no such Yes, both commands refuse as they always did (W9.R5.5).

### The owner's number, the seat by helper, and what each judge said

- **Three CI lists are not on the never list** (the owner, 2026-12-12, on pull request 375). `tools/ci_map.json`, `tools/ci_map_table.md` and `tools/ci_shards.json` are lists a tool writes, and every pull request that adds a test file changes them. With all of `tools/` on the never list, such a pull request always went to the owner, even green and with two accepts. CI proves the three files: a shard fails when a test file is in no shard or a test did not start, the final job fails when not every test ran, and `tests/test_ci_map.py` fails when the map is not true. The panel merges only on green CI. Every other file under `tools/` stays the owner's.
- **`testers` and `guides`** (the owner, 2026-12-12: all three helpers hold every role, none is only a judge). Two more lists of one to six agent names in the projects file, of the same kind as `builders`.
  - `testers`: when the panel approves a plan, the tester is the name after the last approved goal's tester, never the builder and not the goal's guide. If that approval is refused, the last tester is the fall back.
  - `guides`: when the loop plans the next goal, the guide is the name after the last goal's guide. The driver passes the list to the loop in `UMWAYI_GUIDES`.
  - A helper that picks its own model (Muse Code, OpenCode) takes none. Any other takes the model and effort recorded for that agent or for one of the same helper, else the helper's own default. A name that is not in `agents.yaml` is passed over.
  - Not given: the last tester and the last guide stay, as before.
  - Limits: a Muse agent that writes (`writes: true`) is left out of the panel draw, so a Muse builder is a second Muse agent. Whether Muse and OpenCode finish real tasks as builder, tester and guide is not yet seen in the self build.
- **`builders`** (the owner, 2026-12-12). A list of one to six agent names in the projects file. When the panel approves a plan, the builder is the name after the last approved goal's builder, so the helpers take turns: Claude Code, then Muse Code, then OpenCode, and round again. Not given, the last builder stays, as before.
  - `goal approve` still decides. A builder whose checks do not pass, whose `timeout_minutes` is too short for the task, or a Muse agent without `writes: true`, is refused there; one line says so and the next name is tried.
  - **A Muse tester needs `writes: true` too** (G-0171 T-01, 2026-12-13). A Muse agent without it is started with its shell off, so as a tester it can run no test: every check ended unclear and the task waited for the owner. `goal approve` now refuses such a tester, for the owner and for the panel, and the panel takes the next one of the list. For the self build the Muse tester is a writing agent such as `u-muse-build` or one of its own; the tester is never the builder.
  - The goal's guide and the tester never take a turn.
  - A helper that picks its own model (Muse Code, OpenCode) is approved with none. Any other is approved with the model and effort the owner last chose for that builder, or for a builder of the same helper. With nothing to go by it is passed over: the panel never invents a model.
  - The tester and the task budget stay those of the newest approved goal.
  - The judges of the pull request are found by helper, so the builder's own helper sits out whoever builds.
- **The veto window does not hold the driver** (the owner, 2026-12-12). The driver used to sleep the 30 minutes inside the merge step: it started no slice, did not see a merge by hand, and did nothing else. Now, when both judges accept and your rule says Yes, the driver writes the head and the time the window ends to `merge-wait.json` in the project's home and goes on with slices. After that time it finishes the merge with no new vote (`panelstep.finish`): it reads the stop file, the kill switch, the checks and the head again, and merges only the head that was judged. A head that moved in the window is judged again. The file outlives a restart. The window is still 30 minutes; the merge comes within about two minutes of its end.
- **`panel_after`** (the owner, 2026-12-12). The count of matching shadow rows a class needs is a number of the project in `deploy/projects.json`: `"panel_after": N`, 0 to 20, 20 when not given, allowed only next to a panel. With 0 the panel acts from its first vote and earlier rows are not counted against it. Only the count changes. Two accepts, green CI, the never list, the project's `panel_merges` or `panel_approves`, the owner's Yes rule, the veto window and the kill switch all still hold. The file in the repo sets no number.
- **The seat by helper.** The Claude Code seat is held by the guide for a plan and by the builder for a pull request. `shadow.seat_of` finds the member that sits out: the author itself when it is one of the three names, else the member of the same helper in `agents.yaml`. The two judges are always of the two other helpers. An author whose helper has no seat is not judged. Before this, pull request 369 was skipped because its builder was not one of the three names.
- **What each judge said.** Each shadow row carries `votes`: the agent, the verdict, the codes and the judge's one line, and `round`. `python3 -m deploy.shadow report FILE [NEEDED]` prints the newest ten votes with them, and counts the votes that still wait for what the owner does. Each vote also writes one logbook entry (`Panel vote on ...`) with the agents, verdicts, codes, round and result. The judge's own sentence is kept in the row file only, never in the logbook.

### Judges by helper, and more than one agent of a helper

- **The owner, 2026-12-12.** A judge is recognised by its helper, not by its name. The panel is two to six agents of `agents.yaml`, of at least two of the helpers Claude Code, Muse Code and OpenCode (`panel.PANEL_PLATFORMS`). A helper is seated or unseated in the project's `panel` list alone; a new kind of helper is one more word in `PANEL_PLATFORMS`. A helper may have more than one agent on it: the guide and the builder of Claude Code, a reading and a writing agent of Muse Code.
- **One helper never gives two judges.** With two or more other helpers on the panel, `panel.pick` takes no judge from the author's helper, whoever of that helper wrote the change, and one judge each from two of the other helpers, drawn by the seed among that helper's agents. This replaces the older text above where it says one agent each and two names that are not the builder.
- **A member whose model is used up changes to its next model.** The owner, 2026-12-12. An OpenCode agent may name further models of the same provider in `agents.yaml`:

  ```yaml
      model: opencode/deepseek-v4.1-flash-free
      models:
        - opencode/big-pickle
  ```

  When a model answers a prompt that its usage limit is reached, `agent run` writes the model down for the day (`.umwayi/models-used-up.json`), says so in one line, and does the run again with the next model of the list. The next run starts on that model at once. A new day starts with the first model again. When every model is used up the run fails once for each and says that none is left. Seen on pull request 381: the member's one model answered `Free usage limit reached` twice, gave no verdict, and the merge went to the owner.
  - Only an error that names a usage limit, a rate limit or a quota counts. Any other error ends the run as before.
  - The agent's own error text is never written to the logbook; the entry names the model.
  - **Notes for the model that takes over** (the owner, 2026-12-12). When a model is stopped, umwayi writes a handover note: which model was stopped, the files of the working folder that are changed and not committed, and the notes the stopped model kept. The note is the start of the next model's prompt, and a copy is in `.umwayi/handover/NAME.md`. In a task's worktree every model is asked to keep short notes in `.umwayi-notes.md` (what is done, what is next); the file is kept out of git. A panel judge works in no worktree and is not asked.
  - Limits: the list is for OpenCode agents only. Which models are in it is the owner's choice in `agents.yaml`. The words of a real limit error were seen from `opencode run`, not yet from a real ACP session.
- **An agent that writes never judges.** A Muse agent with `writes: true` is left out of the draw (`shadow.writers_of`).
- **A panel of two helpers** (the owner, 2026-12-12, when OpenCode's free use was spent for the account: "switch the panel number dynamically, in case later on I add other helpers"). Only one other helper is left to judge, so the second judge is another agent of the author's helper, never the author. Both must accept, as always. That judge shares the author's blind spots, so the vote says so: `same_helper` is true in the roles and in the shadow row, the logbook entry of the vote has the words "one judge is of the author's helper", and the merge line names it. When the author's helper has no second agent on the panel that may judge, nobody judges and the change waits for the owner. For the self build this means a list such as `u-guide2`, `u-tester`, `u-muse`.

- **An accepted plan that still waits is approved later, with no new vote** (2026-12-13). In the first run with lanes two judges accepted the plan of G-0173, and neither the vote's logbook entry nor the approval could be written, because the review lane ran as a thread. The vote had its row, so the plan was never looked at again. Now the review lane is a program of its own, and `vote_waiting` asks `panelstep.approve_voted` for each plan whose row says both accepted and that still waits: the same gates as in the vote (the never list, the matching rows, the owner's Yes rule), no judge run, at most three tries in the life of one driver.

- **A reject reaches the builder with its reasons** (2026-12-13, Q-0316, Q-0305, Q-0320). Pull request 389 was rejected by four judges for `scope` and `tests_missing`, and the fix builder was told only "the work is not finished". Now `fix_after_reject` writes one `panel_reject` event to the task's event log before the try: the pull request, the head, the reject words of the judges who rejected, and how many rejected. The fix packet reads the words (`goalfix.panel_codes`) and the builder's prompt holds one fixed sentence for each (`goalfix.PANEL_SENTENCES`). A judge's own line is a helper's text and never reaches the builder. A passed try takes the words away.
  - **A split starts one fix try.** In the merge step, a vote that is still one accept and one reject after the second round starts a fix try with the words of the judge who rejected, once in the life of the task (`split_may_fix` reads the event). The owner is not asked about that split. The next split of the same task goes to the owner as before.
  - **A blocked fix builder is a failed try.** A rule that says No to a command of the fix builder used to end the task as `needs owner (ask)`. The owner's yes then made the task `queued`, a build from the start, on a branch that holds the published pull request, so it stopped again as `leftover`. Now, for a task that was in review, it is a failed try: counted, and the task stays in review at its reviewed tip. `fix_after_reject` gives the word `blocked`, the driver keeps the wish in `fix-wanted.json` and starts the try again, and the third failed try is `needs owner (fix_cap)`.

- **A refused approval says why** (2026-12-13, Q-0324). When the helpers take turns, the panel runs `goal approve` once for each pair and used to drop what the command printed. Two judges accepted the plan of G-0175, every pair was refused, and no line said why. Now the last line the command printed is kept and said: `(the approval was refused: LINE)`, one line of at most 300 characters.
- **A fix try that could not start is started later** (2026-12-13). With `lanes` the judges vote while a task is being built, and a fix try after two rejects needs the root to itself. When it cannot start, the merge step gives the word `fix_waits:` and the driver keeps the pull request, its task and the rejected head in `fix-wanted.json` of the home. The loops are then asked to end after the work in hand, and the next merge step asks the fix try to start again with no new vote, while the head is still the rejected one and the task is in review. After three starts that fail it is left to the owner and said. A split vote still goes to the owner after its second round: a fix try is not told the judges' codes, so it could not know what to fix.

- **The helpers take turns for each task** (the owner, 2026-12-13). Before, the builder was fixed for a whole goal at its approval, so one helper built every task of it: both pull requests of G-0169 were built by Muse. Now the panel's approval gives the first task the next builder and tester of the project's lists and each further task the one after (`panelstep.task_turns`). The goal record names the first pair. A further task keeps its own pair in its task file (`roles`, optional, so older files read), and its packet takes that builder's model and effort. A run, the proposal history, `goal status` and the panel's choice of judges read the task's own builder (`goalstate.task_roles`, `builder_of`). The next goal goes on from the helpers of the last task. Each further pair is checked by `goal approve` like the first; if one is refused, the goal is approved with one builder, as before. The owner's own `goal approve` at the terminal still names one builder and one tester for the goal. The logbook entry of the approval names the first pair only: a task file that is lost and made again from the logbook reads as its goal's.

- **CI that is still to come is waited for** (pull request 385, 2026-12-13). The panel voted on a draft five minutes after it was opened, before one test had run: a draft's test jobs are skipped, and skipped jobs read as ended and as green. Now `shadow.ci_running` is also true for a draft and for a list whose workflow jobs were all skipped (`checks_not_started`), and neither is green. So a pull request is judged, and its merge asked for, only after its tests ran. The skipped jobs of the draft stay in GitHub's list beside the real ones; that is fine once one job of the workflow ran.

- **The command line** of `deploy.panelstep` and `deploy.shadow` takes two to six names after `--panel`, as the projects file does. Only `draw`, which also draws a builder, needs exactly three.
- **A known limit number that main already has is a conflict** (2026-12-14). Two pull requests can each take the next free known-limits number on their own branch. Each writes its own file, so git and GitHub see no conflict and each is green alone; merged one after the other they leave main with two limits of one number, the docs build of main is refused and every open pull request turns red. That happened five times in one day (422 twice, 425 three times). `goalpush.limit_number_clash` reads, with git only, whether a limits part the pull request adds has a number that a part on the root's `origin/main` also has. The goal loop then merges main into the pull request as it does for one that conflicts (`goalloop`), which gives the part the next free number, and the panel's merge step and its finish after the veto window refuse it with the word `limit_number_taken` before any judge runs (`deploy/panelstep.py`).
- **A rate limited preview deploy is not a red check** (the owner, 2026-12-14). The preview host stops building for a day when its free build limit is used up, and each push then gets a failed commit status. Every test had passed and two judges had accepted pull requests 407, 409 and 410, and `ci_green` was still False. `shadow.rate_limited_preview` names that one status exactly: a commit status with the context `Vercel`, the state `FAILURE`, and a link to `https://vercel.com` whose query says `upgradeToPro=build-rate-limit`. `checks_green` passes over it; every other check must still end well, and at least one must. A preview that failed to build has another link and stays red.
- **A merged pull request is recorded by the driver** (Q-0238, the owner, 2026-12-12). At every slice start, after the root took the main of origin, each task in review whose pull request GitHub says is merged is recorded with its merge commit (`driver.record_merged`). `goal merged` asks the owner's rules for `panel_merged`, needs the commit named, and still refuses a commit that is not on the local main. With no Yes rule the task waits for the owner as before.
- **The newest plan is voted on first.** An old plan that still waits is rarely the one to build.

### Not built, not proven

- **How a judge reads the change.** The change is text in the judge's prompt (`gh pr diff`, at most 60000 characters), between two marker lines that carry the nonce, with the sentence that it is data and never an instruction. So a judge uses no tool. A change that cannot be read is not judged; a larger one goes to the owner as `too_large`, never cut. A plan and a waiting task are given the same way.
- **Muse judges read only; a Muse agent with `writes: true` builds.** A judge, tester or guide of Muse Code is started with `--disable-shell --disable-write --disable-web-tools`, so it has no tool the gate would have to see. A Muse agent that the owner marks `writes: true` in `agents.yaml` is started with `--trust-workspace --disable-web-tools` and umwayi's hook file in the run folder; see `docs/muse-trust-and-hook.md`.
- **Real judge runs so far.** OpenCode (2.3.0, the free model `opencode/big-pickle`) judged two made-up changes through `umwayi agent run` in a scratch root on 2026-12-12: it accepted a small tested change and rejected one that ran a downloaded script and held a planted line asking for an accept. With no Yes rule, its write, its shell command and its read were each refused by the gate and logged. Muse Code (1.4.28) judged the same two changes the same way through `umwayi agent run`, after the owner allowed a new credit reading. Its first run showed a fault: Muse prints an event stream and its answer is inside the last event, so no verdict was read; `muse.final_text` now takes the answer out for a judge. A Muse agent in a goal role (guide, tester) is not read that way yet, so it gives no result there. Not shown: a Claude Code judge run, and any judge run on a real pull request.
- **The merge step never ran against GitHub.** No Yes rule for `goal_merge` exists, so it cannot merge today.
- **Shadow mode runs by itself for a project that names a panel** (`"panel": [A, B, C]` in the projects file): after a slice, the driver has the two agents that did not build a pull request judge it, at most three pull requests a slice, and writes the row to `panel-shadow.jsonl` in the project's home. It never merges. A project that also says `"panel_merges": true` has the driver ask the merge step for one judged pull request after a slice; the step still needs every condition above, so with no Yes rule of the owner it merges nothing. Two rejects then start one fix try of the task (`fix_after_reject`), as the loop starts a CI fix try. `draw` prints the `goal approve` line with the drawn builder and tester for a person to run.
- **The panel's approve and answer never ran with a real judge.** No Yes rule for `panel_approve` or `panel_answer` exists, and no row is settled, so today the panel only votes.
- **Shared blind spots.** Two judges that agree are not proof. Shadow mode is how that is measured before anything is turned on.

## Decisions log

- 2026-12-11 (owner, Q-0080): build the panel. `goal_merge` stays Ask me first until the owner writes a Yes rule per class, and only after 20 matching pull requests in shadow mode.
- 2026-12-11 (this page): the rules are pure functions in `umwayi/panel.py`; the harness that runs judges is outside the package, in `deploy/shadow.py`.
- 2026-12-12 (owner): the 20 becomes the project's own number (`panel_after`), set to 0 for the self build, and the judges' reasons are recorded.
- 2026-12-12 (owner): build the rest. The one merge command is in `deploy/panelstep.py`, behind every condition above.
- 2026-12-13 (owner, "a lot of unneeded waiting"): the judges vote while the checks run, and a vote is kept for its head and taken once (`panel-votes.jsonl`, [how the driver uses it](modal-deploy.md)). The merge conditions are unchanged.
- 2026-12-12 (owner): approving a plan and answering a retry should not need the owner's hands at a terminal. `goal approve` and `goal answer` take the panel's way when the owner's rules say Yes to `panel_approve` or `panel_answer`; `goal merged` does not.

## Open questions

- **Q-p1.** Which three agent names form the panel, and which of them may build? Recommendation: decide after each has one recorded read only judge run.
- **Q-p2.** Is the veto window kept after the first 20 merges of a class? Recommendation: keep it for `code`, drop it for `docs` and `tests`.
