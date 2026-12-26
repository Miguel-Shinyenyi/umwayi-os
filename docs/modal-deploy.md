# umwayi-os on Modal: tests on a Linux container first

## Purpose

The owner asked (G-0170) to run umwayi-os on Modal, test it and record it, as the first step toward long goals that run in the cloud while the owner is away (the auto mode design, S3 of G-0149). This page says what is built, how the owner runs it, and what is not proven. `deploy/modal_app.py` is outside the `umwayi` package: the core stays standard library only, and only this file imports `modal`.

## Current state

### What is built

- `deploy/modal_app.py`: one Modal function that runs a fixed test suite in one Linux container (Debian slim, Python 3.12, git), one CPU, 2 GiB, a 30 minute timeout, and no secret attached. It is started with `modal run`, never deployed, so nothing keeps running after a run ends.
- Three suites, a fixed list: `smoke` (a few fast modules), `goal` (the goal suite: the supervisor end to end with fake helpers, no model), `landlock` (the Landlock tests: does this kernel offer it).
- Each run writes one small result (suite, exit code, the unittest summary line, the kernel release, the time) to the Modal Volume `umwayi-os-root` under `results/`, and prints it. No test output beyond the summary is kept.
- `tests/test_modal_app.py` reads the file as source, because CI has no `modal` package: the suites are fixed and exist, the timeout is at most 30 minutes, no secret or key name appears, it is never deployed, and `.git`, `.umwayi` and `memory/private` are not shipped.

### How the owner runs it

1. Once, on the Mac: `python3 -m pip install modal`, then `python3 -m modal setup` (a browser sign-in). Claude Code never types or reads the token.
2. From the umwayi-os folder, in order, each recorded:
   - `modal run deploy/modal_app.py --suite smoke`
   - `modal run deploy/modal_app.py --suite goal`
   - `modal run deploy/modal_app.py --suite landlock`
3. Each prints one line: `suite NAME: exit N, Ran N tests in Ns OK, kernel RELEASE`.

### Projects that run by themselves (G-0256)

The aim: umwayi-os runs away from the laptop, several independent projects side by side, and reaches the owner only when a person is needed or work is done. Nothing below runs until the owner sets `enabled` for a project and deploys.

| File | What it does | Test |
| --- | --- | --- |
| `deploy/projects.json`, `deploy/projects.py` | The projects: id, kind (`self` or `hackathon`), public repo, branch prefix, Volume, queue file, daily cap in UU, schedule, enabled, and optionally `panel_after` (0 to 20: how many matching shadow rows the panel needs before it acts, 20 when not given), a deadline, `loops` (1 to 4 goal loops side by side, named build-1, build-2 and so on, each on another goal that shares no plan file with the running ones), `lanes` (true: one more loop only plans, the loops only build, and the panel acts during the slice; see [the lanes](goals.md)), `panel` (three agent names: each new pull request, waiting plan and waiting answer is then judged in shadow mode), `panel_merges` and `panel_approves` (the panel may act, behind its rows and the owner's Yes rules). A hackathon project needs an open source licence, and its repo is asked about once without a token (a 200 is the proof that it is public). | `tests/test_deploy_projects.py` |
| `deploy/driver.py` | The starter outside the goal system: one slice of `umwayi goal loop all` for one project. Starts the loop again after its restart exit, asks it to drain before the slice ends, stops at the daily cap and at the stop flag. At every slice start the driver fast forwards a clean root to the main of origin (a fetch and a fast-forward-only merge, never a reset or a force); a root with uncommitted changes (but see the owner's two files below) or a diverged history is left as it was, with one printed line that says why. A root left behind twice in a row adds two extra printed lines, one trouble log entry and one logbook entry, once for a streak: the third slice behind and each one after it only count. The logbook entry is written only where git ignores `LOGBOOK.md` in the root, so the entry never becomes the uncommitted change that holds the root back. The streak is kept in `root-behind.json` of the home until a fast forward clears it. The step makes no merge commit. It moves only what the root has checked out, so it brings main into no task branch: that is for the owner or the panel. Then, before the loop starts, the stale goal stop and the worktree removal (below). | `tests/test_deploy_driver.py` |
| `deploy/notify.py`, `deploy/rootstate.py` | Messages over ntfy: needs owner, budget, done, kill, each once, and one digest a day. Ids and counts only, and for a task or a plan that needs the owner the line to paste (`umwayi goal answer G T yes`, `umwayi goal show G`, `umwayi goal approve G --builder NAME --tester NAME`), as many as fit in 300 characters. No path: a notice holds no slash. | `tests/test_deploy_notify.py` |
| `umwayi/blocklist.py`, `deploy/safety.py` | The owner's blocklist. umwayi pushes with git's hooks off, so the check is inside the one function that pushes (`goalpush._push_logged`): a push that holds an entry is refused with a count, never the word, and a hackathon project with no blocklist pushes nothing. `deploy/safety.py` installs the same scan as a pre-push hook for a push made by hand in the clone, and refuses any address but the project's repo. | `tests/goal/test_goal_pr_mode.py`, `tests/test_deploy_safety.py` |
| `deploy/snapshot.py` | Numbered, checked snapshots of a project's home on its Volume, a lease and the owner's stop flag. | `tests/test_deploy_snapshot.py` |
| `deploy/container.py` | The steps of one container around the driver, as root. | `tests/test_deploy_container.py` |
| `deploy/modal_projects.py` | The Modal app: one function, one Volume and one schedule per project. Names four Secrets, reads none. Installs the AI helper CLIs at exact versions (Claude Code and Codex). No API key is used (G-0304 PR 4). | `tests/test_modal_projects.py` (as source) |
| `deploy/projects.example.json` | Examples only: a toy hackathon project and two hackathon entries with a deadline, each with a place holder repo and `enabled` false. | `tests/test_deploy_projects.py` |
| `deploy/boot.py` | The driver starts the first planning goal itself when none is approved (G-0343). | `tests/test_g0343_first_goal_bootstrap.py` |
| `deploy/first_goal.py` | The first small real goal, started by the owner: at most 300 UU in all. Without `--start` it only prints. | `tests/test_deploy_proof.py` |
| `deploy/proof.py` | The proof harness: each later run of the owner writes one result row. `probe`, `snapshot`, `conflict` record; `kill-resume FILE ROOT GOAL` kills a goal loop in the middle of a task, starts it again and sees the task go on; `conflict-watch FILE ROOT NUMBER` times how long a pull request conflicts with main. | `tests/test_deploy_proof.py` |
| `deploy/review.py` | The end review of a root, read only: the chain check, tasks by state and why, pull requests, spend against the cap, pauses seen, what waits for the owner. | `tests/test_deploy_review.py` |
| `deploy/shadow.py`, `umwayi/panel.py` | [The panel](panel.md) in shadow mode: two judges vote on a pull request and nothing is merged. The driver says each judge's outcome and each vote in its log (`deploy/judgelog.py`, G-0385): fixed words, never the reply. | `tests/test_panel.py` |

**The stale goal stop and the worktree removal (G-0140).** At every slice start, after the root care step and before the loop starts, the driver looks for stale goals. A goal is stale when it is not stopped, has a stopped or failed task, and has had no logbook event for 14 days (a goal id named in an entry's Added or Checked line is an event). A goal with no logbook event is aged from its creation time (`created` in its goal file, counted in UTC days): it is stale when that is 14 days old or more, and it is not stopped when the creation time cannot be read. Each stale goal is stopped with umwayi's own `umwayi goal stop`, run as a child process with the tool, at most 20 in one slice, in id order; the rest wait for the next slice. Each stop gets one logbook entry from the driver, on top of the record `goal stop` itself writes. The driver runs no other goal command: it never approves a plan, answers a task or merges. Then each task worktree of a goal that was just stopped is removed with `git worktree remove` and no force flag, only when `git status --porcelain` there shows nothing; a worktree with uncommitted changes is kept, and so is the task branch. The owner gets one message for the slice (`notify.stale`): goal ids, five at most, and two counts. An error in the stop, notify or worktree step never keeps the slice from starting. Each one is also one line in the root's `.umwayi/trouble.log`: the date, the time and a fixed word (`stale_stop_failed`, `stale_notify_failed` or `stale_worktree_failed`), never a path, a goal text or an error message, and no queue row. A goal that `goal stop` could not stop, a stop that could not be logged, a message the server did not take and a git call that failed count as errors; a worktree kept for its uncommitted changes and a topic that is not set do not. **A stopped goal cannot be started again:** no command clears the stop, and a stopped task has no next state. To undo a wrong stop, the owner starts a new goal with the same text (`text` in `.umwayi/goals/G-NNNN/goal.json` of the root): `umwayi goal start "TEXT" --guide NAME --plan-budget-uu N`, then approves its plan. That is a new planning run with a new goal id; it does not take over the old goal's task branches. A task of the stopped goal that was already in review stays in review. Tests: `tests/test_deploy_driver.py` (`StaleGoalTests`), `tests/test_deploy_notify.py` (`StaleMessageTests`).

**Going on without the owner (pull request 371, the owner 2026-12-12).** Six steps keep a hands-off run moving. None of them approves, answers or merges anything; where they change a goal they only stop it, with umwayi's own `goal stop`. The one exception is outside these six: Boot's first plan of a project with no approving panel (Q-m6, below), which the guide recommended and the owner has not yet decided.

- **Several slices in one call.** `python3 -m deploy.driver run PROJECT --slices N` (1 to 24, 1 when not given) starts up to N slices one after another. Each one is a whole `run` with every gate. The next slice starts only when the last one moved something (a goal, a task state, a waiting plan or an open task row changed), the stop flag is not set and the day's cap is not reached. A root where nothing can move ends after one slice.
- **A refused plan is stopped.** When the panel acts (`panel_approves`) and both judges refuse a plan, the driver stops that goal. A plan that waits keeps the loop from planning anything else, so a refused one would end all new work. The queue row stays open and is not planned again by itself: it waits for you. At the start of every slice, before Boot, each plan that still waits is voted again by the same panel step, once a goal and a day (G-0401); a plan both judges refuse, or one that waited more than 3 days, is stopped the same way.
- **A retried task starts clean.** When the acting panel answers a task with a retry, the driver clears what the last try left: the worktree when it is clean (`git worktree remove`, no force flag) and the task branch when it holds no commit of its own (`git branch -d`). Without this the next start stopped as leftover. What holds work is kept, one line says so, and the task waits for you.
- **An old plan is stopped.** At slice start a plan that still waits although a goal with a higher number was approved since is stopped (at most 40 in a slice), with one logbook entry each.
- **A new credit reading does not hold the root.** The root care step fast forwards the root when its only changes are to the owner's `credits.yaml` and `main-goal.md`. Git itself refuses when main changed such a file too, also when the `merge.autostash` setting of git is on, and the printed line says that the change is why. Any other change still leaves the root as it was.
- **No fast forward under a running helper (Q-0505).** The root care step and the goal loop's update before a task start leave the root as it was while a helper run is going in it, and one line says so; the next chance does the update. Every agent run holds the run lock of `umwayi/runlock.py` for its whole run, so a plain run outside the goal locks is seen with a shared take. Four guard findings of 2026-12-14 came from a fast forward to a merged pull request while such a helper ran.
- **Messages with no topic.** With no topic set, each message is printed as a line of the slice output and remembered as told, and one line says that no topic is set. Nothing is posted.
- **A conflicting publish gets one fix try (Q-0543, 2026-12-14).** A task in review whose publish said the merge of main conflicts went straight to the owner at every pass. Before the owner is asked, the loop now starts one fix try of the task on its own branch, whose prompt says that the merge of main conflicts and names the conflicted paths, as it already does for a conflicting open pull request (`main_merge` events with the result `try`). Once for a task and tip; after that the owner is asked as before, and the line is printed once for a tip.
- **A merge fix try resolves generated files and number lines by code (G-0187 T-02, 2026-12-14).** The fix try of a conflicting publish or pull request ended in two seconds with no builder, because every conflicted path had a `fix_scope_word`: three generated files and the task's own limits part with only the `number:` line changed. The supervisor now resolves those paths itself before any builder starts, as `tools/merge_main.py` does: a listed generated file takes main's version and is regenerated after the builder, a number-only limits part takes main's number, and clashing numbers are freed for the regenerate. Only the paths that are left go to the builder and into its scope, and the regenerate commands run before the merge is finished. A left path a builder may not touch still refuses as before, and with nothing left no builder starts.
- **A builder-less merge try does not count (G-0187 T-02, 2026-12-14).** The events held `main_merge` `asked` for the head, so the loop never tried it again after the fix above landed. A `try` after which the task went to `running` and came back to `in review` with no builder `started` in between no longer counts, so the loop may try that head once more. A try in which a builder did run still counts, and so does a second try however it ended. A `try` with no run back to `in review` after it still counts.
- **A new merge of main when main has moved (Q-0477, 2026-12-15).** A conflicting pull request that already had its one merge of main never got another after main moved again. The try is now per pair of head and tip of main: each `main_merge` record names the tip it ran against, and a moved tip allows one new try through the same merge tool and fix try, at most three per pull request and day (`MAIN_MERGE_MAX` in `umwayi/goalloop.py`). A record from before this change names no tip and still stops every pair. Tests: `tests/test_muse_try_06.py` (`MainMergePerPairLoopTests`, `MainMergePairRecordsTests`).
- **A clean leftover worktree is remade for the fix try (Q-0544, G-0194 T-02, 2026-12-14).** A failed task whose worktree was still registered, on its branch and with no uncommitted change got no fix try (`worktree_leftover`), and the goal halted. The try now removes that worktree and makes it again, as for a missing one. A dirty tree, a tree on another branch and a removal git refuses are still refused as before.
- **A pass that starts nothing names what each queued task waits for (2026-12-14, G-0210 T-02, G-0191 T-03, muse try 5 step 10).** The loop printed `Loop: no task can start now. Waiting for a merge.` for hours while two answered tasks with work on their branches could not start, and named neither. Such a pass now names each queued task and what it waits for (the holder's fix try, the owner, a busy task lock, the publish backlog), once per task and state. A branch-holding task whose fix tries ran out also holds its goal back no longer: no fix try can start for it, so the plain start goes on from its branch instead of never being picked. Tests: `tests/test_muse_try_05.py` (`Step10NamingTests`).

Repair (2026-12-15): the pass that waits on two finished tasks keeps its single line. It names no queued wait there because that line already names the tasks and the reason. The merge wait pass still names each queued task. Tests: `tests/test_muse_try_05.py` (`Step10RepairWaitTests`).
- **A system stop frees a disjoint later task (Q-0553, 2026-12-15).** A task the owner stopped, or in needs owner for any reason, still halts its whole goal, and the loop line names the holder. A task the system stopped or gave up on (a signal or supervisor stop, a budget failure, no fix try left) frees a later queued task whose packet files share none of the stopped task's files; the loop line says it starts past that task because their files do not overlap, and a shared file or an unreadable plan keeps it held with one line saying why. Tests: `tests/test_muse_try_06.py` (`Q0553Step2UnitTests`, `Q0553Step2LoopTests`).

**The Linux ideas this copies** (the owner's design reminder, 2026-12-11):

| Linux idea | The part here | What is copied | What is not |
| --- | --- | --- | --- |
| Users and homes | A project is the user `umwayi-ID` with its home at mode 0700 and its own clone and umwayi root inside it | No project reads another's files; the tool is installed once and read by all | Groups and quotas per user; the admin project has no special rights yet |
| A service supervisor (init) | `deploy/driver.py` starts the loop, starts it again when it asks, ends it in order | Restart on a known exit, a bounded number of times; a drain before the time is up | No restart on a crash inside a slice: the next slice is the restart |
| Process ids and reaping | Each helper run has a run id (PR 361); a run inside a run names its parent; a task whose supervisor died is found by its free lock and goes on from its kept work | Every run is accounted to one owner; nothing that died is forgotten | A lost fix try is stopped, not resumed |
| Signals | SIGUSR1 asks the loop to end after the work in hand; SIGTERM then SIGKILL only at the end of the slice | A polite signal before a hard one | |
| Resource limits (cgroups) | A daily cap in UU per project, read from the project's own budget ledger; spend is reserved before it happens | A cap per owner of the work | CPU and memory are Modal's limits, not counted in UU |
| Locks freed by the kernel | The working files are on the container's disk, so `flock` behaves as on any Linux and a dead holder holds nothing | Locks never outlive their holder | The Volume is not a lock: two containers are kept apart by a lease only |
| Readers and writers, one lock order | The run locks are shared by runs that keep to their own task and worktree and taken alone only by the update of main; fix tries and repairs share (2026-12-24) ([goals page](goals.md#two-task-runs-at-once-g-0256)) | Two builds and a planning run at once; no lock is waited for, so no deadlock | The update of main waits for readers; new ones are kept out by `want_run` |
| A lease with an end | `snapshot.take_lease`: a container's claim on a project runs out by itself | Dead is told from slow by a time limit | Two containers that look at the same moment can both get it |
| Write a new file, then rename | Snapshots, the lease, the notifier's state and the hook are all written this way | A kill in the middle leaves the old file whole | |
| A database checkpoint and its log | A snapshot is a checkpoint; the logbook inside it is the log the next loop recovers from | Restore takes the newest snapshot whose checksum matches, else the one before | No log shipping between snapshots: work since the last snapshot of a killed container is redone |
| Sequence numbers and duplicates (TCP) | Snapshots are numbered; a message has a key and is sent once | A repeat does no harm | |
| Least privilege | A project pushes to its own repo only; the driver's environment is built from nothing plus a short list of names; a judge only reads | Each part gets what it needs and no more | The helper's own tool calls are still governed by the root's `rules.yaml`, which is the owner's |
| A vote with a quorum | [The panel](panel.md): two judges that are not the builder must agree; a split goes up | No single agent decides its own work | The judges may share a blind spot; shadow mode measures that first |
| Flow control and retry (TCP) | A helper at its usage limit is paused and started again; a message that failed is tried at the next look | Wait, then send again, a bounded number of times | No backoff that grows |

**Nothing leaves the repo.** A project pushes to its own repo only: the pre-push hook refuses any other address with the fixed word `submit_refused`, before the blocklist scan. `safety.outside_action` gives the same word for a command that would send work elsewhere (a release, a package upload, a deploy, a named site), for a rules file or a wrapper to refuse. A project with a `deadline` starts nothing after that day. A slice in a container starts nothing, and says so in one line, when no AI helper is installed (`helper_missing`) or no sign-in variable is set (`no_sign_in_variable`); it looks at names only, never at a value.

**What Modal costs is not counted.** The budget governor counts UU of AI helpers: what a model run costs. It does not see what Modal charges for a container's CPU, memory and time, for a Volume's storage, or for a schedule that fires and finds nothing to do. The bound on that is the slice (5 hours), the schedule, and the limit the owner sets on the Modal account itself.

**The daily cap refusal.** The daily cap counts every run recorded in the ledger of the project root toward one spent figure for the day. When a slice refuses to start for the cap, one line says which cause stopped it. When the spent figure is at or over the cap, the line holds the spent UU figure and the cap UU figure, names the projects file and its daily_cap_uu key as the place where the cap is set, and says every run in the root counts toward the spent figure. When the ledger cannot be read, the line says the ledger cannot be read and names the cap and the projects file, and it does not say the cap is reached. Both cases end with exit 3 and reason daily_cap and start no loop.

**The steps to deploy, when the owner wants to.** Nothing here was run. Each step is the owner's; from the umwayi-os folder, after this pull request is merged.

1. **Modal sign-in, once.** `python3 -m pip install modal`, then `python3 -m modal setup` (a browser sign-in). Set a spending limit on the Modal account.
2. **Four Modal Secrets** (no API key in any of them), in the Modal dashboard or with `modal secret create NAME KEY=VALUE`. This repo holds only their names and the names of the variables they set:
   - `umwayi-github` sets `GH_TOKEN`: a fine grained token for the project's public repo (contents and pull requests).
   - `umwayi-ntfy` sets `NTFY_TOPIC`: a random topic name of at least 16 letters and digits. Subscribe to it in the ntfy app on the phone.
   - `umwayi-blocklist` sets `UMWAYI_BLOCKLIST`: names that must never be pushed, one per line.
   - `umwayi-cli-signin` sets `CLAUDE_CODE_OAUTH_TOKEN`: the subscription token that `claude setup-token` prints on a machine where you are signed in to Claude (not an API key). Modal has no optional Secret, so this one must exist before a deploy. If you want no token there, create it with `modal secret create umwayi-cli-signin UMWAYI_CLI_SIGNIN=unused`; nothing reads that name. The old `umwayi-helper` Secret is gone.
   - Every other helper keeps its sign-in in login files, so it takes no variable. Those files live on the private Volume `umwayi-cli-logins`, in a folder per user, never in a snapshot. See [Sign-in of each helper](#sign-in-of-each-helper-g-0304-pr-4).
3. **The probe.** `modal run deploy/modal_projects.py::probe`, then record it: `python3 -m deploy.proof probe proof-results.jsonl 'WHAT IT PRINTED'`. Go on only when `useradd`, `runuser` and `flock_disk` are true (Q-m3).
4. **The helper's version.** `HELPER_VERSION` in `deploy/modal_projects.py` is `2.1.346`: what `claude --version` said on the owner's Mac on 2026-12-12, where the adapter and the gate were tested. To change it, set three numbers through a pull request. Every slice start prints the installed version of each helper and the pin, names `helper_unpinned` (no pin) or `helper_version_changed` (another version, or one that cannot be read) and goes on, and the driver writes the versions into the project's logbook.
5. **Enable one project.** Set `"enabled": true` for it in `deploy/projects.json` through a pull request. For a hackathon project, copy its entry from `deploy/projects.example.json` and put the real repo in place of the place holder.
6. **One slice by hand first.** `modal run deploy/modal_projects.py::once --project ID --slice-seconds 1800`. It prints the exit code and the snapshot numbers. A first slice clones the repo. When no goal is approved and open task rows can be planned, the driver starts one planning goal itself (`deploy/boot.py`, G-0343): fixed text, plan 20 UU, goal 280 UU, once a slice and at most 6 goal starts a UTC day (`boot.BOOT_STARTS_PER_DAY`, a ceiling open mode cannot lift, owner 2026-12-21; `UMWAYI_BOOT_PER_DAY` may only lower it; the once a day limit is OFF by the owner's word of 2026-12-20, `boot.DAY_LIMIT`, set True to return it), off with `UMWAYI_BOOT=0`. It approves that one plan only when the project has no approving panel and the plan lists no file, and only through `goal approve` and the owner's rules. Otherwise the plan waits for the panel or for you, and the slice prints the approve line.
7. **The first goal, in a terminal session.** `modal shell deploy/modal_projects.py::shell_project` opens a terminal in a container. Inside it, `python3 -m deploy.container shell ID` restores the project's snapshot and opens a shell as the project's user in its root. There: `python3 -m deploy.first_goal ROOT --guide NAME --start` (at most 300 UU), then read the plan and approve it with the line it prints. To sign Muse in (Q-0595), still in that same shell as the project's user, run `muse login` and approve the code in a browser. Type `exit`: the next snapshot is written, and the next slice goes on from it. No slice of that project starts while the session holds its lease (at most 4 hours).
8. **The schedule.** `modal deploy deploy/modal_projects.py`. From then on each enabled project runs a slice of 5 hours on its schedule. `modal app stop umwayi-os-projects` ends that.
9. **Stop one project.** `modal run deploy/modal_projects.py::flag --project ID`: the loop ends after the work in hand, and no slice starts until `--no-stop`.
10. **Look.** `python3 -m deploy.review ROOT --cap UU` for the end review of a root; `python3 -m deploy.proof table` for the proof rows; `python3 -m deploy.shadow report` for the panel's shadow rows.

**Muse runs on the owner's stored sign-in (Q-0595, 2026-12-15).** `MUSE_API_KEY` is gone from the container and the doc: the name never worked (`muse login --help` says `META_API_KEY` takes priority, and umwayi strips every Muse and Meta key variable before a start), and no Muse or Meta key variable reaches a container. The slice start prints one line per installed helper with the word signed in or not signed in and how to repair it, and starts only with at least one sign-in; with fewer helpers signed in than the platforms of the project's `panel` names (read from agents.yaml, Q-1254; Claude, Muse and OpenCode when it is not readable yet) one more line names those platforms and says the panel will do nothing there. The sign-in is `~/.config/muse/auth.json` of the project's user (or `MUSE_AUTH_PATH`). Since G-0304 PR 4 the snapshot no longer keeps it: it lives on the private Volume `umwayi-cli-logins`, is copied into the home for the slice only, and is never in the repository, a log or a pull request. OpenCode is unchanged: it still signs in by variable here, although `opencode auth login` exists, so the same gap is open for it and waits for a later task.

### Merge to main deploys to Modal (G-0304 PR 4, the owner 2026-12-17)

The aim: a merge to `main` puts that commit on Modal without a person typing `modal deploy`. All model access is a signed-in CLI on a subscription (free tier included). No API key is passed as an environment variable anywhere in the pipeline, the image or the container; an AWS key for Bedrock lives in the login files like other sign ins.

**The pipeline.** `.github/workflows/deploy.yml` runs after the `tests` workflow finished with success on a push to `main`. It checks out that exact commit, checks that it is on `main`, installs the Modal client at one exact version (`modal==1.7.1`), and runs `python -m modal deploy deploy/modal_projects.py`. It also runs `deploy/modal_web.py` when the repository variable `DEPLOY_ACCOUNTS` is `true`. The last step prints the deployed commit. It never runs on a pull request, runs one deploy at a time and never cancels one that has started. A project runs only when the owner sets `enabled` in `deploy/projects.json`. The owner enabled the `self` project on 2026-12-18 and turned it off again on 2026-12-23 (see the next part), so a deploy now schedules nothing. **Turning it on again (G-0510).** Since PR 549 (owner order 2026-12-23) `deploy/projects.json` has `enabled: false` for `self`. A deploy schedules no slice of it until the owner turns it on. The owner does this in one setting: `enabled` true for `self` in `deploy/projects.json`, together with the three pinned tests that expect no enabled project (`tests/test_deploy_projects.py`, `tests/test_g0313_g0314.py`, `tests/test_modal_projects.py`). Then one deploy: a merge to `main` whose tests pass deploys, or `modal deploy deploy/modal_projects.py` by hand. A manual slice (`modal run deploy/modal_projects.py::once --project self`) refuses a project that is not enabled. It returns `not_enabled` with exit 3 (`slice` in `deploy/container.py`, and `run` in `deploy/driver.py`) and prints: `Ask me first: project self is not enabled in the projects file. Nothing was started. The owner enables the project in deploy/projects.json (one setting) before a slice runs.` The project shell (`open_shell`) checks nothing, so it still works on a disabled project. The rule is unchanged: a manual `once` run does not start a disabled project, even for the owner. Whether it should is the owner's decision. **Budget mode (G-0510).** The first lines of a slice now include one fixed line, `Budget mode: open (limits.mode in units.yaml); a task may end over its limit by up to one run, the per run ceiling is N UU` or `Budget mode: capped (limits.mode in units.yaml); every counted limit stops a run, the per run ceiling is N UU`. N is `limits.per_run` of `units.yaml`. What open allows, in numbers, is in [the budget governor](budget-governor.md#what-open-mode-allows-in-numbers). **Environment names added in PR 549 (G-0510).** `UMWAYI_LOOP_LEFT_S`: the seconds left before the loop's deadline when a goal loop starts. The driver (`deploy/driver.py`) sets it for the loop it starts; `umwayi/goalloop.py` reads it so that no build starts with fewer seconds left than its start floor (420 seconds, or the median of the slice's runs once three ended, never under 120; G-0694a). Nobody sets it by hand. `UMWAYI_ALL_HELPERS`: `1` lets a project that gave the panel no builder or tester list draw from every eligible helper (`umwayi/roleseats.py`). The container sets it to `1` for the driver unless the environment already says `0` (`deploy/container.py`). A test or a run by hand keeps the owner's list.

**Rollback.** In the GitHub Actions tab, run the workflow `deploy` by hand and give an earlier commit of `main` in `ref`. A commit that is not on `main` is refused.

**GitHub secrets (the owner creates them; Claude Code never sees them).**

| Name | Kind | What it is |
| --- | --- | --- |
| `MODAL_TOKEN_ID` | repository secret | The id of a Modal token made for deploys (`modal token new`, or a service token in the Modal dashboard). |
| `MODAL_TOKEN_SECRET` | repository secret | The secret of the same token. |
| `DEPLOY_ACCOUNTS` | repository variable | `true` once the accounts web app's Volume and Secret exist. Anything else skips that app. |

Until the two secrets exist the workflow deploys nothing and says so in its log. It does not fail.

**Modal Secrets (the owner creates them in Modal; the names are in the code, the values never are).**

| Secret | Variable | Who makes it |
| --- | --- | --- |
| `umwayi-github` | `GH_TOKEN` | The owner: a fine grained token for the project's public repo. |
| `umwayi-ntfy` | `NTFY_TOPIC` | The owner: a long random topic name. |
| `umwayi-blocklist` | `UMWAYI_BLOCKLIST` | The owner: names that must never be pushed. |
| `umwayi-cli-signin` | `CLAUDE_CODE_OAUTH_TOKEN`, `UMWAYI_ADMIN_OWNER` | The owner: the token `claude setup-token` prints, and the admin's own user id (16 hex characters). Required to exist. |
| `umwayi-accounts` | `UMWAYI_GOOGLE_CLIENT_ID`, `UMWAYI_SESSION_KEY` | The owner, for the accounts web app only (`DEPLOY_ACCOUNTS`). |

**The Modal client on the owner's Mac.** Modal needs Python 3.12 on the machine that deploys, because the project functions are serialized and must match the image's Python. Make a clean virtual environment outside the repo and install exactly one package, with nothing typed after it:

```
/opt/homebrew/bin/python3.12 -m venv ~/umwayi-modal-venv312
~/umwayi-modal-venv312/bin/pip install "modal==1.7.1"
chmod 600 ~/.modal.toml
```

Type nothing after the package name. Anything else on that line is installed too: on 2026-12-18 a stray `cd` pasted onto the line made pip fetch an unrelated package named `cd` from the public index and run its build code. The script `umwayi-modal-setup.sh` in `docs/` does these three steps and refuses extra words. If a stray package was installed, delete the venv (`rm -rf ~/umwayi-modal-venv312`), make it again and think about creating a new Modal token.

**The first deploy, by hand, watched.** From the umwayi-os folder, once the Secrets above exist: `~/umwayi-modal-venv312/bin/modal deploy deploy/modal_projects.py`, then `modal run deploy/modal_projects.py::probe`, then one slice (steps 3 to 6 above). Only then give the two GitHub secrets. The first run on a real Modal is the first proof that the options in `modal_projects.py` are right.

#### Every download in the image, and what each step assumes (G-0313)

Each line is in `deploy/imagecmds.py`. Each one downloads to a file, checks the checksum written in that file, and only then unpacks. A line that finds no program, or finds two, fails the build. Each ends with the program's own `--version`, so a program that cannot start fails the build and not a slice. Nothing was downloaded to read an archive: the layout assumptions below come from the Mac's own install and the pages named in `deploy/imagecmds.py`, and the only proof is a real Modal build.

| Step | File | Checksum | Layout assumption | Proof |
|---|---|---|---|---|
| Node.js | `node-v24.24.0-linux-x64.tar.xz` | sha256 from `SHASUMS256.txt` | The archive has one top folder with `bin/`, so `--strip-components=1` into `/usr/local` works. | The line ends with `test "$(node --version)" = "v24.24.0"`. |
| OpenCode | `opencode-linux-x64.tar.gz` | sha256 shown by GitHub for the release asset | A file named `opencode` is somewhere in the archive. The first match is installed. | `opencode --version` at the end of the line. |
| Droid | `droid` (one binary) | sha256 from the `.sha256` file next to it | The download is the program, not an archive. | `droid --version` at the end of the line. |
| Antigravity | `cli_linux_x64.tar.gz` | sha512 from its manifest | Exactly one file named `antigravity` or `agy` is in the archive. None or two fails the build. | `agy --version` through the wrapper at the end of the line. |
| Muse Code | `https://dev.meta.ai/install.sh` | none (the named unpinned installer) | The script puts a launcher in `/opt/muse/bin`; the program may or may not be fetched at build. | Its sha256 and version go to `/opt/umwayi-os/build-info.txt`. The build does not fail on a missing program. |
| npm and pip packages | one exact version each | the registry | `npm install --global NAME@X.Y.Z`, `pip install NAME==X.Y.Z`. | Pinned by version only, no hashes (see the limits part). |

The Antigravity wrapper bakes in the path found at build time. A new release that moves the program inside the archive fails the build at the `find` step, which is the point.

**A scheduled slice has two hard limits** (read by `tests/test_g0313_g0314.py`): the container time limit is `TIMEOUT_S = 19800` seconds, which is the slice length `SLICE_S = 18000` (5 hours) plus 1800 seconds, and the day cap of the self project is `daily_cap_uu = 300` UU in `deploy/projects.json`. The schedule `0 */6 * * *` starts at most 4 slices a day, so a day holds at most 4 slices of 5 hours. The deploy run summary prints these values on every deploy: the step `The cost stops` of `.github/workflows/deploy.yml` writes the container time limit (the slice length from `deploy/modal_projects.py` plus 1800 seconds) and, for each enabled project, its schedule and daily cap, read from the files of the deployed commit (`tests/test_g0313_g0314.py` reads the step as text).

#### Sign-in of each helper (G-0304 PR 4)

At every slice start the container runs each installed helper's own read only status command as the project's user, keeps only the exit code and prints one line: `signed in`, `not signed in (repair: ...)` or `sign_in_unchecked`. Before the loops start, each clear answer prints `Sign-in check: NAME signed in|not signed in|not known` (G-0585) and feeds the readiness record (G-0578): a CLI that is not signed in marks all its agents `sign_in` with one line `Sign in check: NAME is not signed in: ...`, a signed in answer clears such a mark, and a late, refused or missing answer (Droid, Antigravity and the route CLIs have no status command) leaves it as it was. No value is printed. The names of the commands are from each CLI's own help on the owner's Mac (2026-12-17).

When a helper command could not be started at all (G-0330), the `not signed in` line ends with `(could not run: KIND)` and the OpenCode import prints `opencode import could not run: KIND`. `route_help` prints `the help did not answer: could not run: KIND` in the same words. KIND is the Python error class and, for an operating system error, its number (for example `FileNotFoundError errno 2` or `TimeoutExpired`), never the error message. The first real slice (2026-12-18) printed `not signed in` for Claude, Muse and Codex with no reason: each command raised before it ran, because `runuser` was looked up on a PATH without `/usr/sbin`. The two runners (`_run`, `_capture` in `deploy/container.py`) now put the found path of `runuser` in front. Nothing is proven until a slice runs again.

| Helper | In the image | Status command | What carries the sign-in | State |
| --- | --- | --- | --- | --- |
| Claude Code | yes, `2.1.346` | `claude auth status` | A token variable: `CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token` (the help says it needs a Claude subscription), set by the Secret `umwayi-cli-signin`. | The container side is built. **Owner decision, not built:** umwayi's own Claude gate (`umwayi/agents.py`, [the sign-in note](seatbelt-signin-design.md)) refuses `CLAUDE_CODE_OAUTH_TOKEN` unless the Claude agent in the project's `agents.yaml` has `token_env: CLAUDE_CODE_OAUTH_TOKEN` and `confine: true`. `agents.yaml` is the owner's file, so I did not touch it. Whether `confine: true` works on Modal (gVisor may not offer Landlock) and whether `claude auth status` reads the variable are unverified. |
| Codex | yes, `0.178.0` | `codex login status` | Login files (the sign-in with a ChatGPT plan). Its only variable is an API key, which is not used. | From the private Volume, once its user has signed in there (steps below). |
| Muse Code | yes, by its own installer (the one unpinned line, see below) | `muse usage` | Login files (`muse login`). Its launcher script uses the OIDC device code grant (read in `~/.local/bin/muse` on 2026-12-17, not run), so a sign-in needs no browser callback. | From the private Volume once its user has signed in there. Whether the program is in the image depends on whether the launcher can fetch it without a sign-in at build time (unverified). |
| OpenCode | yes, `2.3.0` (the release file of `deploy/imagecmds.py`, sha256 checked) | none (`opencode auth list` exits 0 with no account) | Login files. | From the private Volume once its user has signed in there. With no status command it is reported as `sign_in_unchecked`, so the panel counts at most 2 of 3 platforms in a container. |
| Copilot CLI, Kimi Code, Amp | yes: `@github/copilot` `1.0.128`, `@moonshot-ai/kimi-code` `2.10.1`, `@sourcegraph/amp` `0.0.1797508834-gd564a8` (npm, exact) | none was read | Login files in the folders that exist on the owner's Mac by name (`~/.copilot`, `~/.config/github-copilot`, `~/.kimi-code`, `~/.config/amp`, `~/.local/share/amp`). No file was opened. | Route CLIs of G-0304 PR 1. Reported `sign_in_unchecked`. |
| Droid, Mistral Vibe, Antigravity (`agy`) | yes: Droid `1.36.0` and Antigravity `1.6.0` (checked downloads), `mistral-vibe` `3.2.4` (pip, exact) | none was read | Login files: `~/.factory` and `~/.vibe` exist on the owner's Mac by name. For `agy` the owner confirmed on 2026-12-18, after the first sign-in in a container, that it keeps its login under `~/.gemini` (the folder is named after Gemini, but Gemini CLI is not in the image), so that is its whitelist entry. Whatever else lives in that folder is copied with it, under the same size and symlink limits. | Route CLIs of G-0304 PR 1. Reported `sign_in_unchecked`. |

Gemini CLI (`@google/gemini-cli` `0.74.1`, npm, exact) is in the image since G-0689d (e2e34 marked its agents `not_installed`); no key is set and it signs in later through the owner's normal sign-in. Not used at all: Kiro CLI. It was not among the CLIs the owner confirmed installed on the Mac, so it is not in the image, the whitelist, the status table or the helper list.

#### How the helpers get into the image (every line pinned and checked)

Every line that installs a program in `deploy/modal_projects.py` is one of three kinds, and a test (`tests/test_g0304_logins.py`) refuses anything else: an `npm install --global PACKAGE@VERSION` or a `pip install PACKAGE==X.Y.Z` of one exact version, or a download that is written to a file, compared with a checksum kept in `deploy/imagecmds.py` (`sha256sum -c`, or `sha512sum -c` where the publisher gives sha512), and only then used. Never `curl ... | sh` or `| bash`, never `latest`, never a range. One named exception is Muse Code (below).

- **Node.js 24.24.0** replaces the apt Node 18: the exact tarball, with the checksum from the `SHASUMS256.txt` that nodejs.org publishes for that version. Kimi Code needs Node 24.15 or later (its npm `engines`). Claude Code and Codex run on it too (their `engines` say Node 18 or later and Node 16 or later).
- **Claude Code 2.1.346, Codex 0.178.0, Copilot CLI 1.0.128, Kimi Code 2.10.1, Amp 0.0.1797508834-gd564a8**: npm at those exact versions. Amp releases a new version several times a day; the pinned one existed on the registry on 2026-12-17.
- **Mistral Vibe 3.2.4**: `pip install mistral-vibe==3.2.4` (it needs Python 3.12 or later and the image has 3.12). Only the top package is pinned; its dependencies are not.
- **OpenCode 2.3.0**: the release file `opencode-linux-x64.tar.gz` from the project's GitHub release, with the checksum GitHub shows as the file's `digest`. The npm package `opencode-ai` is not used: its newest release (1.x) is older than the owner's.
- **Droid 1.36.0**: the binary of that version from `downloads.factory.ai`, with the `.sha256` file Factory publishes for that exact path (the path Factory's own install script uses). The checksum comes from the same host as the file, so it shows the file was not damaged, not that Factory is honest.
- **Antigravity 1.6.0** (`agy`): the Linux file from Google's storage bucket, with the `sha512` of the manifest that Antigravity's own install script reads. The Mac has 1.5.32; the Linux manifest served 1.6.0, so the image is one release ahead.
- **Muse Code, the one unpinned installer.** This line is unpinned by the owner's decision 2026-12-17: Muse's launcher follows a moving channel (`muse-stable`) and publishes no checksum we can pin. The line downloads `https://dev.meta.ai/install.sh` to a file (no pipe), checks it against a sha256 pinned in `deploy/imagecmds.py` (`MUSE_INSTALLER_SHA256`, the script as read on 2026-12-17, so a changed script fails the image build and the owner reads it before the pin moves), runs it from that file as the unprivileged user `museinst` (not root) with `MUSE_NO_MODIFY_PATH=1` so no shell profile is edited and its install folder set to `/opt/muse/bin`, tries to have the launcher fetch the program (`MUSE_LAUNCHER_INSTALL=1`), and writes the script's sha256 and the output of `muse --version` into `/opt/umwayi-os/build-info.txt` inside the image. A wrapper in `/usr/local/bin/muse` starts the launcher with `MUSE_NO_AUTO_UPDATE=1`, so a slice never tries to write into the root-owned folder. Where the program lands: next to the launcher, in `/opt/muse/bin`, in the image, not in the home. The sign-in stays in `~/.config/muse` and goes through the login Volume, never the snapshot, so a snapshot restore needs no download. **Unverified:** whether the launcher can fetch the program at build time without a sign-in (its help says the program comes after sign-in). If it cannot, the image has the launcher but no program: `muse` then says the installed binary is missing, the status check reads it as not signed in, and nothing starts on Muse until the owner decides how to bring the program in.
- **Hermes Agent is the second named exception (owner's yes 2026-12-21, G-0403).** The line downloads `https://hermes-agent.nousresearch.com/install.sh` to a file, checks it against a pinned sha256 (`HERMES_INSTALLER_SHA256`, read 2026-12-21), and runs it as the unprivileged user `hermesinst` with `--commit` set to the commit of git tag v1.0.6 (the Mac's version), `--skip-browser` and no gateway service. The tools and Python packages the script fetches are not pinned, and the vendor publishes no checksum for them. Hermes keeps its dependency state in one data root, `/opt/hermes/home`: `/usr/local/bin/hermes` is a wrapper that fixes it and sets `HERMES_DISABLE_LAZY_INSTALLS=1`, and the build runs `hermes auth list` as the installer and as `nobody` (`--version` and `--help` prove nothing: they return before the dependency check). A slice hands `/opt/hermes` to the project user and prints `Hermes: install handed to NAME` (G-0404). The PyPI package is 0.19.0 and is not used. **Cursor Agent 2026.12.15-99da7c2** is a checked download (`.sha256` from `downloads.cursor.com`, linked as `agent`), and **Grok 1.0.116** is the npm package `@xai-official/grok`. The Cursor and Hermes lines are guarded: a failure leaves the program absent, writes `NAME not installed at build` to the build info, and the image still builds.
- **Not used at all: Kiro CLI.** The owner confirmed the CLIs installed on the Mac: Claude Code, Codex, Muse Code, OpenCode and the route CLIs agy, vibe, kimi, hermes, amp, droid and copilot. Kiro CLI was not among them. Gemini CLI is installed since G-0689d (see the table note above); the tests still need the words "Gemini CLI" here.
- Every helper command the container knows (`claude`, `codex`, `muse`, `opencode`, `copilot`, `kimi`, `amp`, `droid`, `vibe`, `agy`) is installed by one of those lines; `tests/test_g0304_logins.py` checks that for each one.

The checksums were read on 2026-12-17 over HTTPS from nodejs.org, GitHub's API, Factory's download host and Antigravity's manifest. Nothing was installed or built: no installer ran, and no image was built, so whether the OpenCode archive holds a file named `opencode` at its top level, whether the Antigravity archive holds a file named `agy`, whether the Droid binary runs on the image's Debian, and whether Claude Code and Codex run on Node 24 here, are unverified.

#### Where the login files live: one private Volume, a folder per user (the owner decided 2026-12-17)

The sign-in files of Codex, Muse Code, OpenCode and the route CLIs (and the files of Claude Code, if it has any) are kept on one Modal Volume, `umwayi-cli-logins`, and never in a project's snapshot. Signing in by hand inside a slice's container and leaving the sign-in in the snapshot is not an option any more: a snapshot holds the whole home, so it would have put the sign-ins on every project's Volume.

**The admin's subscriptions are the admin's alone.** Login state is per user. The Volume has one top-level folder per user, named by the user's id (the id of `umwayi/accounts.py`: exactly 16 hex characters; anything else, a `..` or a slash is refused), and inside it a mirror of the home: `/logins/<user id>/.codex/...` is what `~/.codex/...` should hold. A project says who owns it with the optional key `owner` of its entry in `deploy/projects.json` (the same id). A slice copies in only the folder of that owner. A project with no `owner`, or whose owner has no folder, gets no sign-in file from anyone, and a CLI that needs one is reported not signed in. There is no fallback to the admin's folder. Each non-admin user signs in to each CLI and each tool on their own. Making that fast for a user (a page in the accounts app, a one-click flow) is **left for later and not built**; until then only a user who can open `login_shell` can put a folder on the Volume, which is the admin.

What a slice does (`deploy/logins.py`, `deploy/container.py`):

1. It looks at the owner's folder only and prints one line with CLI names only (`codex present, muse absent, ...`).
2. After the project's user exists and the snapshot is restored (the snapshot keeps the three codex thread state files `snapshot.STATE_FILES`, which the install and the refresh back leave alone, Q-1091), it copies the login files into the home: folders mode 0700, files mode 0600, owned by the project user. For a CLI whose credential file is known it copies **only that file** (the list `snapshot.LOGIN_FILES`: `.codex/auth.json`, `.config/muse/auth.json`, `.config/opencode/export.json`, `.factory/auth.v2.file`, `.factory/auth.v2.key`), not the folder around it. Those folders also hold sessions, logs and caches, and the first real slice (2026-12-18) refused Codex and OpenCode because such a folder had more than 64 files or a file over 1 MiB (the owner raised the folder rule on 2026-12-18, see below). The names come from Codex's docs (**unverified** on the image), from the owner's own Muse login output (`Credential saved to .../.config/muse/auth.json`), for Droid from the owner's own listing of `.factory` on 2026-12-18 (the two `auth.v2` files, which `droid doctor` read as the stored credential), and, for OpenCode, from the owner's own listing of 2026-12-18: its login is inside the database `.local/share/opencode/opencode.db`, which also holds session history and is never copied, and no `auth.json` exists (the name that G-0323 first took from public docs was wrong). OpenCode's file is therefore an export the owner makes once with `opencode auth export`, and the slice loads it into the project user's own database with `opencode auth import --standalone FILE` as that user, then deletes the copy (`deploy/container.py`, `import_opencode`). One line says `opencode credentials imported (exit N)`, and on a failure also the scrubbed first line of the command's output. Every other CLI keeps the folder rule of `snapshot.LOGIN_PATHS`: a folder with a symlink, a file over 8 MiB, files that add up to more than 64 MiB or more than 256 files is refused whole (`MAX_FILE`, `MAX_TOTAL`, `MAX_FILES` in `deploy/logins.py`; the owner raised them from 1 MiB and 64 files on 2026-12-18; the total cap is mine, so the copy and the call to `save_logins` stay bounded). A refusal is named by CLI and by one fixed word: `symlink`, `too_big`, `too_many`, `kind` (not a file or folder) or `missing_file` (a CLI whose allowlist names several files and has only some of them, for example Droid with one of its two), for example `codex refused (too_many)`. A symlink named like the credential file is refused with `symlink`. G-0438: right after a good import the slice runs `opencode models` once as the project user (30 s limit, never fatal) so the background catalog is loaded before the first agent starts; the line is `OpenCode catalog: N models listed` with a count and no name.
3. It checks the sign-in again with each helper's status command, now that the files are there. With none signed in, nothing starts. When a status command (`claude auth status`, `codex login status`, `muse usage`) says not signed in, the line also shows `status_head`: the exit code and a redacted head of the first output line, at most 120 characters. The command is run a second time with its output kept, only after a failure. The head is built from an allowlist (G-0321): only ASCII letters, digits, spaces and the punctuation `. , : ; - _ / ( ) ' " ! ? = +` survive, every other character is dropped, email addresses, `Bearer` values and anything after a colon that follows the word token, key or secret are removed first, and every run of 20 or more letters, digits, `_` or `-` becomes `<redacted>` whatever it looks like (three such runs joined by dots, as in a JWT, become one placeholder). When the scrub removed more than half of the line, only the exit code is shown. Every status command also gets one line that names the variables it was given (names only, never a value), so a lost variable shows. For Claude Code, when the token variable is set but `claude auth status` fails, one fallback call runs as the project user with the same environment, for at most 90 seconds, exit code only: `claude -p "reply ok" --no-session-persistence` (`CLAUDE_FALLBACK` in `deploy/container.py`). Both flags are in the text of `claude --help` read on 2026-12-18; `--max-turns` is not in that text, so it is not used. Exit 0 counts as signed in. The call runs at most once per project per slice (the answer of the first is reused by the second report of the same slice), and when it runs one fixed line prints: `project ID: claude fallback call ran (exit N)`, so the use of the subscription is visible. **Unverified:** whether `claude auth status` exits non zero when only the token variable is set, and whether `runuser -u` keeps the variable (the code passes it in the environment of the `runuser` call; the new names line shows what the call was given, not what `claude` received).
4. When the driver ends it keeps what a CLI refreshed (a file that already exists in the owner's folder and now differs) through the function `save_logins`, the one function that has the Volume writable, and only in that owner's folder. Only existing files are written (for a CLI with a known credential file, only that file), each under a temporary name and then renamed, at most 8 MiB per file and 256 files per folder, no symlink followed or written, a path with `..` or an absolute path refused.
5. It deletes every copy from the home before the snapshot is written, and again on any way out (an error, an exit, a SIGTERM). The snapshot code also leaves the same paths out when it writes and when it unpacks, so a snapshot made before this change loses them on restore.

Nothing prints, logs or returns what a login file holds or its name. A report says only which CLI folders were present, absent or refused, the fixed reason word of each refusal, and two counts for a refresh.

The Volume is mounted in `deploy/modal_projects.py` only: read only in each project's slice function (`with_mount_options(read_only=True)`, Modal SDK 1.4.3 and later; the workflow pins 1.7.1), writable in `save_logins` and `login_shell`. It is not mounted in `modal_web.py`, in `probe_container`, `set_flag` or `shell_project`. A slice mounts the whole Volume, so other users' folders are present in its container, read only; the code reads only the owner's. That is a rule of the code, not a wall (see the limits page of the same number).

**The first sign-in, by hand (owner steps; the admin's folder).** Each helper's sign-in is typed by its user. Nothing here signs in for anyone.

1. `modal volume create umwayi-cli-logins` (the first deploy creates it too).
2. `modal shell deploy/modal_projects.py::login_shell`. This container has the Volume and no Secret. Then run `python3 -m deploy.signin_assist` (G-0596): it finds your folder and checks every CLI by one real tiny call of the CLI itself (never by a login file, owner 2026-12-24; each call is one subscription run or a few tokens of that CLI's own plan, OpenCode is pinned to the free `opencode/big-pickle`, nothing is probed against Bedrock credits), offers each failing CLI in turn with your own keyboard (deleting its stale login files first, on your yes), probes again, closes the folder to the group and prints what is left; `--check` only reports. A slice that finds a CLI signed out prints one line that names this command. Vibe signs in with the device code of its own wizard, and the slice sets `VIBE_TOKEN_STORE=file` so the sign in lives in `~/.vibe`.
3. In that shell: `export HOME=/logins/<your user id>` (make the folder first with `mkdir -p`), then sign each helper in as its own help says, so each writes into your folder:
   - Codex: `codex login --device-auth` (the option is in its help). No browser callback is needed.
   - Claude Code: no login file. On your own machine run `claude setup-token` and put the printed token in the Secret `umwayi-cli-signin` as `CLAUDE_CODE_OAUTH_TOKEN`.
   - OpenCode: in the login shell, `opencode auth login`, choose OpenCode Console, approve the code in the browser; then make the export once with `umask 077; opencode auth export > $HOME/.config/opencode/export.json` (it holds secrets: never print or paste it). It has no status command, so the import line is the proof. The file name `auth.json` is wrong for OpenCode.
   - Muse Code: `muse login` (its launcher uses a device code grant, read in `~/.local/bin/muse`, not run).
   - Copilot CLI, Kimi Code, Amp, Droid, Vibe, Antigravity: each CLI's own `login` or first start. No help text was read for a device code option, so each may need a browser callback that a container cannot receive: **unverified**.
   - Cursor and Grok Build (G-0346): their folders `.cursor`, `.config/cursor` (Cursor's `auth.json`, seen on the Volume 2026-12-21, G-0406) and `.grok` are login paths like the others, so a snapshot leaves them out and a slice copies them from your folder on the Volume. Sign in inside `login_shell` with `HOME=/logins/<your user id>`: `agent login` (Cursor, flag UNVERIFIED) and `grok login --device-auth` (documented). Both folders are whole folder paths, so `.cursor/mcp.json` and `.grok/config.toml` come from the Volume too (owner said yes 2026-12-19: keep the whole folder). Owner step: set up the Cursor and Grok design tools through the login shell (`HOME=/logins/<your user id>`) so the settings land on the Volume, not in the project home. Grok's token folder is UNVERIFIED on Modal. The image installs both since G-0403 (Cursor `agent`, Grok `grok`), and Hermes too. Sign in with `NO_OPEN_BROWSER=1 agent login` (headless: UNVERIFIED), `grok login --device-auth`, and `hermes auth add nous --type oauth` (the Hermes wrapper keeps its state in the image's data root. In the login shell run `chown -R root:root /opt/hermes` first, then `hermes auth add nous --type oauth`, then `hermes model` and pick the free Nous model, then copy the state once: `mkdir -p $HOME/.hermes/shared && cp /opt/hermes/home/auth.json /opt/hermes/home/config.yaml $HOME/.hermes/ && cp /opt/hermes/home/shared/nous_auth.json $HOME/.hermes/shared/ && chmod -R go-rwx $HOME/.hermes`. Never copy `.env`. G-0408: a slice places `auth.json`, `config.yaml`, `shared/nous_auth.json`, `state.db` and the newest 40 files of `sessions/` from there and keeps changes; UNVERIFIED on Modal), each with `HOME=/logins/<your user id>`. A slice copies it back after a refresh. G-0442: the session stores of Muse (`.local/share/muse/sessions`) and Cursor (`.cursor/chats`) are kept between slices like the others (proven by folder names on the owner's Mac; a resume on Modal is unproven until a run).
   A browser callback to a local address cannot reach a container: use a device code option where the list above names one.
4. Confirm each with its own status command, still with the same `HOME`: `codex login status`, `muse usage`. Claude Code is checked with `claude auth status` in a slice. OpenCode and the route CLIs have no status command, so a slice reports them `sign_in_unchecked`.
5. `chmod -R go-rwx /logins`, then `exit`. Then `modal volume ls umwayi-cli-logins /` must show your folder (names only). **Unverified:** whether Modal commits the Volume when a shell ends. If the folder is missing, run `sync` before `exit` and tell me. Whether a Volume keeps file modes is what `modal run deploy/modal_projects.py::probe` reports as `volume_keeps_owner`.
6. Put your user id in the `owner` key of the project in `deploy/projects.json`.
7. After signing in, send the folder names only: `ls -A /logins/<your user id>` (no `cat`, no contents). They show where Cursor and Grok keep their sign in (`.cursor`, `.grok` are unverified paths, G-0346), so the paths are fixed from facts.
8. Cursor, Grok and Hermes are installed by the image (G-0403, not yet seen working on Modal). A slice reports one missing if its guarded build line failed: read `/opt/umwayi-os/build-info.txt` in the project shell for `NAME not installed at build`. For a tool the image does not hold, the owner downloads the script, reads it, then runs the vendor's documented command, and never pipes a downloaded script into a shell.

**Probe each signed-in route inside the container (Q-0816).** `modal run deploy/modal_projects.py::probe_routes` runs the model sweep of `agent probe NAME --sweep` for each route CLI whose sign-in is in the owner's folder of the login Volume (the owner is the `owner` key of the `self` project). The Volume is mounted read only, the function has no Secret and no project Volume, and the whitelisted login folders are copied into the home of a throw away user, `umwayi-probe`, made with `useradd --create-home` so HOME and the passwd home are the same real folder (G-0324: the first probe failed with `mkdir '/home/umwayi-probe'`). The scratch folder around its cwd is mode 0711, so the user can walk to its own folder and nobody can list the scratch folder. The home is emptied before the function returns. The sweep runs as that user, one route at a time, and every copy is deleted before the function returns. It prints one line per CLI: `probe_routes: codex: ok, working model default`, `probe_routes: copilot: failed`, or `... no login in the owner's folder, skipped`, or `... login folder refused (too_many), skipped`. After a `failed` line it prints, for each try, `probe_routes: kimi: attempt model=default exit=1 timed_out=False shape=many lines limit_signal=False seconds=1.3`, and up to THREE masked lines of what the first try printed (`probe_routes: kimi: output line 1: "..."`, then `output line 2` and `3`; each at most 120 characters, an e-mail address or a key shaped run removed, and a line skipped when the scrub removed more than half of it; G-0328). A wrong flag, a missing library and a missing login then read differently. No file name or content is printed. The CLIs probed are those with a route in `umwayi/routetable.py`: Codex, Copilot, Kimi, Amp, Droid, Vibe and Antigravity (`agy`). The image has `libsecret-1-0`, because Amp's native keyring module and Droid's keytar refuse to load without it (G-0324). A route counts as answered (G-0328) when it exits 0 and the last non empty line, after a line that starts with `Reading API keys`, is at most 80 characters and holds the word `ready`. **The platform probe (G-0328).** Muse, OpenCode and Claude Code are agent platforms, not routes, so the sweep does not cover them. The same command, after the routes, runs one turn of each as the probe user in the same home: `claude -p PROMPT --no-session-persistence`, `muse exec` with one model step and the shell, write and web tools off (the flags of `umwayi/muse.py`), and `opencode run --standalone -m opencode/big-pickle PROMPT` after `opencode auth import` of the owner's export file (deleted after). It prints `probe_platforms: claude: ok` or `failed`, and after a failure `probe_platforms: NAME: attempt exit=1 timed_out=False seconds=2.0` and up to three masked output lines; a platform with no sign in prints one `skipped` line. For this the probe function has the Secret `umwayi-cli-signin`: its `CLAUDE_CODE_OAUTH_TOKEN` goes to Claude Code alone, and the other variable of that Secret (`UMWAYI_ADMIN_OWNER`) and every other CLI's environment are never passed on. The platform probe tests the sign in and one answer, not the gate: umwayi starts OpenCode as `opencode acp` and Claude Code with its settings file. The result is printed, not stored: `.umwayi/probes.json` of the scratch folder is deleted with it, and the route table stays disabled until the owner adds the `accept` line. The sweep itself is the code the owner ran on the Mac (`umwayi/routeprobe.py`); only the place it runs is new. **Unverified until the first run:** that each CLI accepts its copied login as another user, and that `runuser` and `useradd` work in this image (`probe_container` reports the same two).

**What counts as an answer, and what the probe prints now (G-0331).** A route or a platform counts as answered when its exit code is 0, it did not time out, and one line of its output is the word `ready` alone, in any case, with an optional `.` or `!`. A line that only ends with the word counts when it is at most 40 characters and holds neither `not` nor `already` as a word. Lines before and after do not matter: Vibe prints a key reading notice first, and Copilot prints a `Changes` and an `AI Credits` footer after its answer. The `ok` line of a platform names the model that answered (`probe_platforms: opencode: ok, model opencode/big-pickle`). The OpenCode import builds its `runuser` command with the found path, and an exit code that is not zero is never silent: an exception prints `could not run: KIND` and a negative exit code prints `was stopped by signal N`. When `runuser` is in none of its known folders, one fixed line says `runuser not found in known folders`. The first line of `route_help` is `route_help: runuser at PATH` (or `not found`), so the deploy summary shows where it was found.

**Print the flag lines of the route CLIs (G-0327).** `modal run deploy/modal_projects.py::route_help` runs `CLI --help` for each route CLI inside the image as the throw away user and prints only the lines that show the options a route passes (`--model`, `-p`, `--prompt`, `-x`, `--effort`, `--reasoning-effort`, `-r`, `exec`), at most six per CLI, each line through the same allowlist scrub as every other printed CLI line (a line that is mostly secret prints as a fixed line instead). It reads no login, no Secret and no Volume. Use it after a deploy to see that a flag has not drifted from the pinned version. The deploy workflow runs it in the Deploy to Modal step after the deploy, into a file, keeps the exit code of `modal run`, shows the output in the run summary and the log, and prints a `::warning::` line on the run page when the code is not 0. It never fails the deploy.

**Revoking a sign-in.** (1) Sign out at the provider (its own page of signed-in devices or sessions). (2) Delete the folder from the Volume: `modal volume rm umwayi-cli-logins /<user id>/.codex -r` (the folder name is one in `snapshot.LOGIN_PATHS`). To remove one user's whole set: `modal volume rm umwayi-cli-logins /<user id> -r`. To remove everything: `modal volume delete umwayi-cli-logins`. (3) To rotate, sign in again with the steps above. A slice that finds no sign-in says `not signed in` and starts nothing.

**The Claude token reaches the admin's projects only, in the container.** The Secret `umwayi-cli-signin` sets `CLAUDE_CODE_OAUTH_TOKEN`, and Modal gives every project function every Secret, so the variable is present in every container. `deploy/container.py` drops it from the child environment and from the status command of every project whose `owner` is not the admin. The admin is named by the variable `UMWAYI_ADMIN_OWNER`, which you put in the same Secret with your own user id (never in this repository); with it unset, no project gets the token. This is a code rule, not a Modal boundary: code that runs in a non admin container can still read the variable from its own process environment before the rule drops it, until the Secret itself is per project.

**The push guard.** The guards (`umwayi/blocklist.py` and `deploy/safety.py`) have no built in list: they refuse only the words of the owner's Secret `umwayi-blocklist`. Add the login folder names to it, one per line: `.codex`, `.claude.json`, `.config/muse`, `.config/opencode`, `.local/share/opencode`, `.copilot`, `.config/github-copilot`, `.kimi-code`, `.config/amp`, `.local/share/amp`, `.factory`, `.vibe`. A word on the list also refuses a push whose text mentions it, so a project whose files talk about these folders would be refused too. A built in default would need an edit of those two files and was not made.

What this does not do is in the limits page of the same number (cooperative, not enforced).

#### Owner decisions that remain (G-0304 PR 4)

1. The Claude gate (built, G-0402, owner word 2026-12-21): on a cooperative Modal container a Claude agent with `token_env: CLAUDE_CODE_OAUTH_TOKEN` and no `confine` takes that one variable, by name, in its gate check and its start. The slice sets `UMWAYI_COOPERATIVE_CONTAINER=1` for the admin's project only; elsewhere `token_env` still needs `confine: true` and a Seatbelt start. Cooperative means no confinement: the Claude child holds the owner's subscription token and nothing stops it reading it.
2. The Claude token in `umwayi-cli-signin` is dropped for a non admin owner by code, not by Modal (see above). Add `UMWAYI_ADMIN_OWNER` to that Secret. Until the Secret is per project, do not enable a project owned by anyone else.
3. One Volume with a folder per user (built), or one Volume per user mounted only in that user's slice (a wall, not a rule of the code).
4. Whether to add the login folder names to the Secret `umwayi-blocklist`, or to give the two push guards a built in list.
5. Muse Code is the one unpinned installer, by the owner's decision of 2026-12-17. Whether to keep it so, or to pin it when Meta publishes a versioned file with a checksum.
6. Making each user's own sign-in fast (a page in the accounts app): left for later and not built; queued as Q-0803.

### Not built, not proven

- **No real run on Modal yet.** `deploy/modal_projects.py` was never imported by a real `modal`: the names of its options are from Modal's documents and may need a change at the first run.
- **The helpers in the image are not proven.** Claude Code `2.1.346` and Codex `0.178.0` are pinned and both versions exist on the npm registry (read 2026-12-17), but no image was built with them, so whether they install on the image's Node 24 and sign in headless is not shown. The same holds for every other helper in the image.
- **The panel has never run a real judge.** Every test uses made up answers. `goal_merge` is Ask me first until the owner writes a Yes rule.
- **The proof harness has not been run.** `proof-results.jsonl` does not exist until the owner runs it.
- **A task cut by a dying container goes on from the newest snapshot** ([goals page](goals.md#a-task-whose-supervisor-ended-goes-on-g-0256)). A snapshot is written every half hour while a slice runs and at its end, so at most that much is redone. A snapshot of a running slice was never restored for real.
- **Landlock on Modal.** Modal containers run under gVisor, which may not offer Landlock; the `landlock` suite finds out. Nothing here is called enforced or confined.
- **The spend.** umwayi's budget governor counts UU of the AI helpers. It does not count what Modal charges for the containers.
- **Weeks of unattended running** are not shown by any test here.
- **A hackathon project.** The lane is the same code with kind `hackathon` (the licence, the public check, the blocklist that must be there, the deadline). The real projects file holds none: `deploy/projects.example.json` shows three with place holder repos, because the real repos are the owner's to name.

### Keeping on: no slice started by hand

The owner, 2026-12-12: a slice is not started or restarted by hand. `python3 -m deploy.driver keep PROJECT` is started once. It runs rounds of slices (`run --slices 24`), and when a round ends it waits (`--pause-seconds`, 600 when not given, 60 to 3600) and starts the next.

- **What it picks up by itself.** New task rows, an answer of the owner, a merged pull request, a main goal that grew, a new day after the cap was reached.
- **What ends it.** The stop flag (`python3 -m deploy.driver stop PROJECT`, also seen during the wait), a project that is not enabled or past its deadline, or six rounds in a row that ended on a failed loop. Then one line says a person has to look.
- **What it does not change.** Every gate of a slice holds in every round: the day's cap, the rules, the panel, the never list.
- **Known limit.** It runs while its terminal and the laptop run. It is not started at sign-in and does not come back after a restart of the laptop; away from the laptop the Modal schedule does this, and that waits for the owner's go.

**The wait ends when something moved** (the owner, 2026-12-13: "the 10 minute pause is a huge waste of time unless it is for good reason"). The good reason is a root in which nothing can move: rounds would only spin. So during the wait the driver looks every 15 seconds at the root's tasks, the plans that wait, the open decision rows and the kill switch (`pause_mark`), and every 120 seconds at whether the panel has something to do. It ends the wait and says why as soon as that state is not what it was when the wait began (a goal was approved, an answer was given, a task was planned or merged), or the panel got work it did not have then (the checks of a pull request ended). Work the last round already saw and left ends no wait. Spend alone ends no wait. A root that cannot be read waits the whole time.

### CI is waited for in the background

The owner, 2026-12-12: a CI run takes many minutes, and the work does not stand still for it.

- **The loop goes on.** A task whose pull request is open is in review. The loop plans and builds the next task meanwhile.
- **The judges read it while its checks run** (the owner, 2026-12-13, `Driver.vote_early`, `shadow.judge_early`). The judges read the diff, not CI, so both vote at once on the head the pull request has. What they said is kept with that head in `panel-votes.jsonl` in the home. No shadow row is written and nothing is merged.
- **One vote for one head.** When the checks have ended, the shadow step and the merge step read the kept vote (`shadow.vote_at`) and ask no judge again. A kept vote is used only at the very same head, and only when its seed still draws the same judges for the same builder. A new head (a fix, a merge of main) gets a new vote.
- **Two accepts wait for the checks.** The merge step reads the checks, the head, the 20 rows and the owner's rule again, every time. Red checks never merge, and checks that still run never merge.
- **A vote that is not two accepts does not wait.** The merge step is asked in the same pass and sends the work back: the fix try starts while the old checks still run.
- **Where the ideas come from.** A commit queue runs its checks beside the review and reuses a result for a tree that did not change. A merge queue still tests the exact head it merges. Both are kept here.
- **Before this.** First (until 2026-12-12) a pull request was judged while its checks ran, the merge step voted again and refused it for the checks, and the pull requests behind it were not looked at. Then (until 2026-12-13) nobody read it until its checks had ended, and the shadow step and the merge step each took a vote of their own: pull request 393 was voted on three times.

### The panel acts during a slice, not only after it

The owner, 2026-12-12, from the first run of `keep`: a task was in review with green checks, the loop had nothing else to do, and it sat out the whole slice because the panel only acts after a slice.

- **The driver looks every minute** (`Driver.panel_work`, read only; two minutes until 2026-12-13): is there a pull request in review whose checks run and that has no vote kept at its head, or whose checks have ended and that is not judged, or that the merge step has not been asked about at this head? A plan that waits with no vote? A task that needs the owner with no vote?
- **If so, the loop ends after the work in hand**, the steps after the slice run (judge, merge, vote), and the next slice starts at once.
- **Each thing counts once.** A vote is a shadow row. A pull request the merge step refused is remembered with its head in `merge-asked.json` of the home and is not asked about again until the head moves. Before this the same refused pull request was voted on again after every slice, two helper runs each time. One refusal ends sooner: a refusal for the checks (`ci_not_green`, `checks_not_passed`) is forgotten once GitHub says every check ended well at that same head, so a rerun that passes is followed by the merge step, with the kept vote and no helper run (pull request 402 stayed green and open for 40 minutes before this; `Driver.refused_here`).

### Plans that never go to the panel (G-0344 point 5, the self project seats a panel since G-0369)

The panel votes on a plan, and with `panel_approves` and `panel_after` it can approve one alone. These always go to the owner, with one line that names the reason (`umwayi/panel.py` `never_delegated`, `deploy/panelstep.py` `PLAN_OWNER_REASONS`):

- **A plan whose tasks list a file the owner alone decides.** The words in the log are `owner_file` (`rules.yaml`, `autonomy.yaml`, `guidance.yaml`, `units.yaml`, `agents.yaml`, `credits.yaml`, `jobs.yaml`, or any other `*rules*.yaml`), `workflow` (`.github/`), `guard_list` (the guard modules `umwayi/watched`, `guidance`, `rules`, `kill`, `enforce`, `confine`, `scope`, `autonomy` and `panel`, everything under `tools/` except the three CI lists, `.kiro/steering/`, and the watched files), `mode_file` (`.umwayi/`), `budget` (`budget.py`, `goalbudget.py`, `units.py`, `credits.py`), `safety_file` (`deploy/safety.py`, `container.py`, `modal_projects.py`, `modal_app.py`, `projects.py` and `projects.json`), `secret` (`.env`, `.pem`, and any name with secret, token or credential in it), `spec` (`.kiro/specs/`), `main_goal` (`main-goal.md`), and `path_unclear` for a path that is not a plain relative path.
- **A plan that does one of these things:** raise a budget (`budget_raise`), raise a spend cap (`spend_cap_raise`), change a secret (`secret_change`), set the enforced flag (`enforced_flag`), publish outside (`publish_outside`) or submit outside (`submit_outside`).
- **A plan the panel cannot settle.** `shadow_not_enough` (fewer than `panel_after` agreeing shadow rows so far), `approve_refused`, `needs_person`, `gate_asks`, `judges_split`, `judge_silent` and `judges_refuse` send the plan to the owner with the plain sentence. A refusal by both judges stops the goal.
- **Every slice prints `Panel: N votes this slice`.** Each vote costs helper allowance, so the count is said.

### A watchdog, a restart rate and whole state files (2026-12-13)

From the scan of 2026-12-13 (queue rows Q-0378, Q-0382, Q-0380).

- **Watchdog.** Every five minutes the driver compares what a slice can change (`Driver.mark`). When nothing changed for 30 minutes and no task is running, the loop ends after the work in hand and the next round starts (`Driver.stuck`, reason `watchdog`). A task that is being built is never cut. Before, a loop that could move nothing held its slice to the end.
- **Restart rate.** `MAX_RESTARTS` counts the restarts of the last hour, not of the whole slice.
- **State files.** `fix-wanted.json`, `merge-asked.json`, `merge-wait.json` and the main goal state are written to a temporary file and renamed. A kill in the middle leaves the old file.

### The main goal of a project

The owner, 2026-12-12: the owner's job is to say where a project is headed; umwayi builds. So each project root may hold one file of the owner, `main-goal.md`:

```
# Main goal
What this project is for.

## Where this ends
What is true when we are there (the eventuality). Needed: without it "are we there" has no answer.

## Context
Anything that helps: the rules of a hackathon, its dates, what a judge looks at. This part may grow.
```

- **How the file is made: a talk with the panel.** `python3 -m deploy.maingoal ROOT --talk DRAFT --panel A,B,C` at the owner's terminal. The owner brings a draft in the shape above. Each of the three panel members reads it and says whether it can be built (yes, partly or no), why, what it would change and what it asks. The owner answers with a line the panel reads in the next round, or changes the draft file, which is read again each round. `agree` creates `main-goal.md`; `stop` ends the talk. The file is written only when both sides agree: at least two members say yes or partly, all three answered, and the owner types `agree`. What the panel said is written into the file under "What the panel said". At most 6 rounds, three helper runs each. The draft and the replies go to all three helpers, so nothing private belongs in them. The owner may still write or add to the file by hand: it is the owner's file.
- **The question.** Before a slice, when fewer than 2 open task rows can be planned, the driver asks the guide of the newest goal once: are we there, and if not, what is left? (`Driver.ask_main_goal`, `deploy/maingoal.py`.)
- **The answer feeds the queue.** Each thing the guide names as left becomes a task row titled `Main goal: ...`, at most 5 an answer. `goal next` plans them and the loop builds them, with every gate of a task. A gap or an error the guide sees is a task too.
- **It grows with the file.** The same question (the same file and the same rows) is never asked twice. When the owner adds to the file, or the rows are built and closed, it is asked again. At most 6 questions a day.
- **When we are there.** One line says so and nothing is added. The work ends there until the owner adds what comes next.
- **By hand.** `python3 -m deploy.maingoal ROOT` prints the file and says whether its shape is right. `python3 -m deploy.maingoal ROOT --ask GUIDE` asks once.
- **The tree grows on its own.** `python3 -m deploy.maingoal grow --auto` runs one grow pass when one is due, with the settings of the root itself (flags, environment, the projects file, agents.yaml). The driver no longer runs it: start the grow runner with `python3 -m deploy.maingoal keep` in the root. It runs a due pass every 15 minutes until `python3 -m deploy.maingoal stop` sets the stop file; `go` removes it.
- **The same for every kind.** A hackathon project and the self build read the file the same way.
- **What it cannot do.** The answer is a helper's text. It only adds task rows through the queue's writer. It closes, approves and builds nothing. A plan or pull request that changes `main-goal.md` goes to the owner (the never list, word `main_goal`). The file may wait uncommitted in the root, like a credit reading. Cooperative: the question itself stops nothing.
- **Not shown yet.** Tests use a made up guide. No real guide has answered the question.

## The driver runs the newest code by itself

The owner, 2026-12-12. The driver fast forwards the root to the main of origin at every slice start, but Python loaded the driver's own modules once, when the command started. So after a merged pull request the files were new and the running driver was still the old one, until someone stopped it and started it again.

- **`keep` starts itself again.** Before every round the root is fast forwarded. When that moved the root to another commit than the one the process started on, the same command is started again in the same process, and one line says so. Between two slices of a round the same check ends the round early, with no pause.
- **Only for the self build.** It applies when the driver's code is the root's own. A hackathon project's root is another repository, and a new commit there changes nothing in the driver.
- **What carries over.** The stop flag, the veto window (`merge-wait.json`), the refused merges and the main goal state are files of the home, so nothing is lost.
- **Limits.** A plain `run` does not start itself again. If starting again fails, one line says so and the driver goes on with the code it has. The run script does not pull before the first start; `keep` does it in its first seconds.
- **The merge tool is always the newest too (Q-0542, 2026-12-14).** A task branch cut before the merge-tool fix ran its own old copy in its worktree and stopped on the `number:` line again, while main's copy passed. Every task-worktree merge (the tester merge, `goal publish`, the merge of an open pull request) now runs the copy of the root that umwayi itself runs from, with the task's worktree as the folder it works in. The argument list stays fixed: no word of a packet, a goal or a helper is in it.

## Probes in the slice

A helper counts as in use only when something shows it works. The slice does not wait for the owner to run a probe by hand (G-0355).

- **When.** After the sign ins are installed and before the goal loop, a slice probes each signed in route CLI (codex, copilot, kimi, amp, droid, vibe, agy, and cursor and grok when installed) that has no FRESH record in the project's `.umwayi/probes.json`. Fresh means younger than 7 days (`PROBE_FRESH_S`). The probe is the same real one the owner's `probe_routes` command runs (`umwayi/routeprobe.py`), run as the project user in its own home.
- **Caps.** At most 3 CLIs per slice (`PROBES_PER_SLICE`), none when under 300 seconds of the slice are left (`MIN_LEFT_S`), and together at most a third of the slice. The driver gets the seconds that are left. Each CLI gets at most 4 model tries of 60 seconds. G-0405: a session probe turn has its own wall time (45 s for a route CLI, 90 s for Claude and Muse) and a helper that times out gets no second turn; an only-this run gives the session probe two thirds of the slice; each helper the time did not reach prints `Session probe: NAME skipped (the probe time is used)`.
- **Cost.** A probe uses the owner's subscription requests. The budget governor does not count it. One line says so before the first probe.
- **The word.** `UMWAYI_PROBE=0` turns it off, `UMWAYI_PROBE=1` turns it on. With no word it is on inside a Modal container (`MODAL_IS_REMOTE=1`) and off anywhere else.
- **Lines.** `probe NAME: works (model M)` or `probe NAME: did not work (WORD)` with one fixed word: `missing`, `timed_out`, `not_signed_in`, `limit` or `no_answer`. Then one line `helpers in use: N working (...), M signed in and not probed (...), K not signed in (...)`. A CLI with no status command (Antigravity, Droid) counts as working once its probe worked, and so does a CLI whose session probe worked in the last week (G-0433). Cursor is found by its program `agent`. A CLI the owner switched off and a CLI whose program is absent end the line as `N switched off (...)` and `N not installed (...)`. `umwayi agent caps` shows the helpers whose fresh probe got an answer.
- **What the owner still does.** A working route CLI (copilot, droid, agy, codex) joins the shuffle only with the owner's line `accept NAME` in `.umwayi/routes-accepted.txt`, after a probe that answered; then it takes a seat when a helper reaches a usage limit (`umwayi/routeswitch.py`). Copilot, codex, droid, vibe and antigravity are agent platforms since G-0387 and G-0388 (cooperative, no hook; rows in `docs/helper-sessions.md`, `Copilot agent rows`; copilot sits in OpenCode's places, OpenCode is benched); the other route CLIs are declared platforms that a start refuses as `not built yet (REASON of its smoke)` (auggie and qwen: `not built yet (no session shape)`). The slice prints one line for each working route CLI that is not accepted.

## Session probe (G-0370)

**Who makes the id (owner, 2026-12-20).** umwayi never invents a session id for a CLI (Claude Code and Muse keep the ids their helper sessions already hold). The first turn of every other CLI carries none, the CLI makes its own id, the probe reads it from the output of that turn and keeps it in the helper session record (`cli_id`). The next run resumes with that id and the CLI's resume words. A CLI that prints no id says `created, session id not readable from its output, probed in a fresh turn`. Muse runs in the agent's workdir because it resumes only in the workspace it was made in. An only-this run probes every model row, the CLIs taking turns; a normal run stops at 12 rows and says `the row cap is used`.

Before the seed pushes, Boot and the goal loop, a slice runs the session probe only when its switch is on or the only-this run
asked for it (off by default: [Spend switches](#spend-switches-g-0375)). Every installed, signed in helper (all of them,
not three) resumes its one project session when the project holds an id, or creates it. It answers the probe prompt as that
session's turn, and the answer decides which helpers are used. A newly created session that answered then gets the context and
the code map as its next turn. A resumed session already holds them. A helper that did not answer gets nothing.

Each CLI has its own session words, read from its `--help` (`umwayi/clisession.py`). Claude Code, Muse, Copilot, Vibe and
Grok are given the project's session id. OpenCode makes its own `ses_` id (a UUID of ours was refused on Modal), so like Codex, Droid, Amp and Cursor (the program `agent`, `agent create-chat`) it cannot be given one, so the id is read (OpenCode: `sessionID` of `run --format json`),
kept in the project's session record and passed back next time. Kimi and Agy resume by id but print none that is searched for, so
they are probed in a fresh turn and their line says `session id not readable from its output`. A resume that does not answer is created again (`resume failed, created again`), and a
session word the CLI refuses is probed in a fresh turn (`its session flag was refused`), so a wrong flag never removes a
working helper from the shuffle. Each helper is tried at most twice a UTC day, and once a day when it worked. The turns use the
owner's subscription requests, which the budget governor does not count. The step is off until the owner turns its switch on (below).

Where a CLI prints the id of a new session is not confirmed by any help text. On Modal only Claude's history folder is kept in
the snapshot (Q-1016), so the other CLIs may create their session again each slice until that row is built.

To test only this on Modal, open the project shell, set the flag, leave, and run one slice:

```
modal shell deploy/modal_projects.py::shell_project
python3 -m deploy.container session-probe-now self
exit
modal run deploy/modal_projects.py::once --project self --slice-seconds 600
```

That slice does the session probe, saves the snapshot and ends with `Session probe only: the seed pushes, Boot and the goal
loop were not started`. The flag is cleared by that slice. Read the `Session probe:` lines and the `Session probes:` summary.
G-0417: the same slice then runs the JUDGE PROBE by itself (switch `judge_probe`, on in an only-this run, off in a normal slice unless its flag is set): one fresh turn per helper that can judge, with the real plan vote prompt on a fake plan. Lines: `Judge probe: NAME verdict ok (accept)`, `silent (why WORD)`, `failed (WORD)` or `skipped (...)`, then `Judge probes: N ok, N silent, N failed` and `Spent: judge_probe N requests`. No reply text is printed and no kept session is touched. G-0423: an only-this run then also runs the ACP PROBE (`UMWAYI_ACP_PROBE=0` turns it off): `opencode acp` twice as the project user, `session/new` then `session/load` of its id. G-0428: stdin stays open 12 s (the program ends with its stdin before it answers); a silent judge is asked once more; `closed_early` is a run that ended after `initialize`. Lines: `ACP probe: opencode created (works)`, then `loaded (works)`, `load failed (WORD)`, `load not advertised` or `skipped (WORD)`, and `Spent: acp_probe N requests`. No id, path or reply text is printed.

G-0377 (Modal run 2 of 2026-12-20): one run is ONE try of a helper, not one per turn. Until the probe works, the owner's only-this run
(`session-probe-now`) is never skipped by the day cap: the slice clears the day record itself first and prints `Session probe only: day record
cleared, ...`, so you can run it as often as you need, with nothing to type; `--again` is still accepted and does the same. The cap of two tries a
day (`skipped (tried twice today)`) holds only for runs that are not only-this, whose switches are off by default; it is for after the probe works. The model rows have their own third of the slice and each row turn has 40 seconds, so a slice of 600 seconds
reaches about 14 rows; to probe all 30 rows in one run use `--slice-seconds 1500`. A failed line now names its reason: the notice
line `Reading additional input from stdin` is skipped and the first line that looks like an error is shown. Every helper turn is
started with its stdin closed.


### Sign-in checks and model rows (G-0373)

Before the session probe the slice prints `Sign-in check: NAME signed in|not signed in|not known` for Cursor (`agent status`), Droid (`doctor --checks auth --json`), OpenCode (`auth list --format json`), Agy (`usage --json`), Amp (`usage`) and Grok (`models`). It is advisory and decides nothing. After the sessions the slice probes each model of OpenCode (10), Grok (2), Agy (8) and Codex (12) alone and prints `Model probe: CLI:MODEL works|did not work` and one `Model rows:` line. No model is free until you set its row to `free` in `FREE_MARKS` of `umwayi/modelrows.py` after reading your plan. The real sign in words are in the hints: `copilot login --device-code`, `kimi login`, `amp login`, `agy login`; the help of droid and vibe shows none.

### What went wrong in the first run, and what the next run prints (G-0374)

The first real run (2026-12-20) showed Muse, Kimi and Amp failing with `no_answer`, Vibe `not_signed_in`, and OpenCode and Copilot
refusing the session word. Every failed turn now adds one line, `Session probe: NAME first turn failed (exit N: the first line it
printed)`, scrubbed to the allowlist and 80 characters (an id becomes `<redacted>`), so the next log says why. Muse retries a failed
session turn as its plain turn (`session turn failed, probed in a fresh turn`). Copilot, Vibe and Gemini retry once with the session
word alone, without their optional flags. A `Sign-in check: NAME not known` line carries the exit code and the first line the status
command printed. Droid's check reads the `auth` entries of `doctor --checks auth --json`. The model rows have their own third of the
slice and start at a different row each UTC day, so the Codex and Agy models are reached.

Session files are not encrypted and they keep the chat text. Never paste a key or a password into a helper chat on Modal.

The owner command that clears the sign in lock writes one audit line (`{"at": time, "what": "cleared"|"none"}`) to
`accounts/signin-clear-audit.json` each time it runs.

## The story as a video

The owner's switch (2026-12-12) is the `video` line of the root's `units.yaml`, with a cap per video and a cap per day, in UU:

```
video:
  mode: on        # on or off; off, or no video line, means no video
  per_video: 50   # the most one video may cost (its estimate, said before it is made)
  per_day: 100    # the most the videos of one day may cost together
```

Turn it on and off as you see fit; the next pull request and the next slice read it (`units.video_gate`, `goalpr.video_word`). A cap of 0 is off. `units.yaml` is your file: no helper and no panel changes it. The video follows the owner's video parameters for a short video (VP-1 to VP-9 of 2026-12-12).

- **What it costs.** 0 units, so a story video is always within the caps while they are above 0. The caps bind a render that costs something; none is built. The script is made by fixed code from the story the builder already wrote, and the clip is rendered on this computer. No helper runs for it. Each render says its estimate first ("estimate 0 units (local render, free)") and writes one logbook entry with counts only.
- **The script.** With the switch on, a pull request umwayi opens carries a `## Video script` part under its story: a title and up to five scenes, each the first two sentences of one paragraph of the builder's story (`umwayi/goalpr.py`, `video_script`). The first scene is what was missing and the last what the change does not do. The pull request also carries one line: `Video: on`, or `Video: none` with the reason (videos are off in units.yaml, no usable story, a word that may not be on screen).
- **The clip.** After a slice, the driver makes the clip of one pull request in review that has none yet (`deploy/driver.py`, `make_clip`; `deploy/storyclip.py`). A pull request never waits for it. The clip is `story-videos/pr-NUMBER.mp4` in the project's home folder: vertical, 1080 by 1920, 30 frames a second, about 25 to 55 seconds. The words are cut into cards of at most seven words, large, one card about every 1.5 seconds with its own colour and a moving bar, then the pull request and its link. A generated tone track plays under it; there is no voice. By hand: `python3 -m deploy.storyclip NUMBER --root ROOT --out DIR`.
- **The gate.** Every clip is measured before it is handed over, with 8 audit checks that match the limits of the owner's `tools/video_audit.py`: length (VP-1), frame rate (VP-2), changes a minute (VP-3), still share (VP-3), motion in the first 3 seconds (VP-4), mean volume (VP-8), size (VP-7) and bitrate (VP-2). VP-1, VP-2, VP-3, VP-4, VP-7 and VP-8 are measured by the storyclip audit. VP-5, VP-6 and VP-9 are not measured by the storyclip audit. A clip that fails stays in the work folder as `refused.mp4`, and one line names the failed checks. To measure any file: `python3 -m deploy.storyclip --audit FILE.mp4`.
- **The scans.** Before a render the words on screen are scanned. The words enforced, sandboxed and confined, a home path, an email address, the name of this computer's user, and a name on the blocklist each refuse the clip. "Made with AI" and the pull request number are on every frame. The builder's words are written to text files that the show script only prints; they are never part of a command, and control characters are taken out.
- **What it needs.** `vhs` (with `ttyd`), `ffmpeg` and `ffprobe`: the tools of the video pack. They are your tools, not dependencies of this repository. Without them the cards, the show script and the tape are still written, and one line says how to render later.
- **Limits.** The recorder captures about 25 pictures a second at this size; the file is 30 a second because frames are repeated. The bitrate floor is met by making every frame a key frame; text on a flat colour needs far less. The clip is text cards: it does not show the real command output of the change, a fix running, or a friction point (VP-5), and it has no voice. Only the short vertical kind is made, not the wide one. The video line has no kind and no line for one pull request: only the short kind is made, and one pull request cannot be turned off by itself. The audit proves the numbers, not that the video is good: look at the first frame and listen before you post. The words are an AI helper's and are not checked against the code.
- **What it does not do.** It posts nothing and attaches nothing to the pull request. Posting a video is your act.

## Decisions log
- 2026-12-08 (owner, G-0170): deploy umwayi-os on Modal, test it and record it; `modal run` only, no standing deploy; the owner signs in once and the builder never handles a token.
- 2026-12-08 (this page): steps 1 to 3 (smoke, the goal suite with fake helpers, Landlock) are built as one file with a fixed list of suites; the real goal is a later owner stop.
- 2026-12-11 (owner, G-0256): built as one pull request outside the goal loop, because the runner the loop would need did not exist. Projects are Linux users. Secrets are created by the owner and named here only. The working files stay on the container's disk and the Volume holds snapshots, which answers Q-m1.
- 2026-12-11 (owner): the goal loop keeps its rule of starting no process. The starter is `deploy/driver.py`, outside the goal system.
- 2026-12-19 (owner, Q-0940): automation first: the driver starts the first planning goal itself. It writes no approval except the first plan of a project with no approving panel, under Q-m6 below. The root also excludes `.umwayi/` in its own `.git/info/exclude` (Q-0939).
- 2026-12-19 (guide recommended in G-0332, owner decision open: no queue row records a yes): the first plan of a project with no approving panel is approved by the driver when no task lists a file; the switch is `UMWAYI_BOOT=0` (Q-m6). The marker of the day is lost with a rebuilt Volume, so the start can run twice in a day, inside the cap.
- 2026-12-19 (owner said yes, Q-0970): `.cursor` and `.grok` stay whole folder login paths. Their tool settings (`.cursor/mcp.json`, `.grok/config.toml`) come from the logins Volume, not from the project snapshot, so the design tools of those two helpers are set up through the login shell.
- 2026-12-25 (owner decision in chat: sign in flow, G-0647): umwayi triggers the sign in, waits, and goes on by itself when the probe passes; a step that needs an answer uses ntfy for now. Built in `deploy/signinwatch.py`: one notice per helper per 6 hours with the command `python3 -m deploy.signin_assist --only NAME`, a probe at most every 10 minutes, and a one word reply `done` or `skip` read from the topic named by `UMWAYI_NOTIFY_REPLY_TOPIC`. A reply is data only. The loop is never blocked.

## Open questions

- **Q-m1.** For the real goal, does the whole root live on the Volume, or is it cloned fresh from GitHub each run? Recommendation: on the Volume, because the logbook and the worktrees are the state a restart needs.
- **Q-m2.** If Landlock is missing on Modal, which confinement there? Recommendation: bubblewrap if the container allows it; otherwise say cooperative and run only public goals.
- **Q-m3.** `probe` reports whether `useradd` and `runuser` work in the container, whether `flock` works on its disk and on a Volume, and whether a Volume keeps a file's owner and mode. If `useradd` fails, projects cannot be separate users there and the design needs the owner's word.
- **Q-m4.** Which AI helper signs in headless on Modal, and with which variable? Recommendation: try the one the self project already uses, with one small goal capped at about 300 UU.
- **Q-m5 (answered, built).** A person's terminal session in a project's root is `deploy/container.py shell`, inside `modal shell ...::shell_project`. Not proven on Modal: that the Volume is committed when that container ends, which is what makes the session's snapshot last.
- **Q-m6 (recommended by the guide in G-0332, owner decision open: no queue row records a yes).** The driver approves the first plan itself when the project has no approving panel and no task of the plan lists a file (plan 20 UU, goal 280 UU, once a day). The plan is a planning goal that changes no file, and the approval goes through `goal approve` and the owner's rules, with one logbook row. Recommendation: keep it, because a stuck first slice costs a day and the goal changes nothing. The one switch is `UMWAYI_BOOT=0` in the driver's environment: with it set, the driver starts no first goal at all. If the Volume is rebuilt, the `boot-DATE` marker in `.umwayi/` is lost (the folder is excluded from git and lives only on the Volume), so the start can run twice in one day. The second start is still inside the day cap, because the cap counts spent UU in the logbook, not the marker.
- **Q-m7.** Which of the owner's services (GitHub, Modal, AWS) need the same notice and answer path? Recommendation: after the Bedrock agents replace the CLI helpers, only those three stay; add them to `signinwatch` by name when the owner confirms the probe for each.

The personal root files reach a project through the seed step: see [seed and sync](modal-seed-and-sync.md) and [bring an existing project](onboard-existing-project.md). When the seed places `agents.yaml`, a `workdir:` that names a folder missing in the container is rewritten to `<home>/agentwork` (`workdirs rewritten N` in the slice log). G-0419: a staged `panel-shadow.jsonl` is not placed in the root. It is MERGED into `<home>/panel-shadow.jsonl`: the staged rows first, then the rows already there; a row whose key the project has is left out; a line that is not a JSON object is dropped. The slice prints `seed shadow rows: added N, already there M, dropped D` (counts only). The owner's script is `umwayi-shadow-copy` (dry run, then `--go`). G-0422: a staged `approval-template.json` is placed in `.umwayi/` of the root by its own rule (never over a root that has an approved goal; replaced when its stamp is newer) and prints `seed approval template: placed|kept|refused (reason)`.

The task builders of a project are seated by the loop (`UMWAYI_SEATS=1`, set by the driver): see [builder seats](builder-seats.md).
A UI workflow with free design tools as helpers is designed, not built: see [UI workflow](ui-workflow.md).

A scribe beside each task builder maps the build and writes handover notes with no model call: see [builder scribe](builder-scribe.md).

## Spend switches (G-0375)

Four steps of a slice spend the owner's subscription requests, which the budget governor does not count. Each has its own switch,
OFF until the owner turns it on, and every slice prints one `Switch: NAME off|on (... up to N requests a slice ...)` line for each.
A switch that is off changes nothing else: Boot and the goal loop run as before.

The owner turns on one switch at a time, session_probe first, and only after the owner says go. Each is off unless set to `1` (the word in
the environment or the flag file), so a slice that nobody turned a switch on for spends none of these requests.

| Switch | What it spends, at most, per slice |
| --- | --- |
| `session_probe` | 2 requests per helper (the probe turn, and the orientation turn of a new session): up to 24 for 12 helpers |
| `model_rows` | 12, one turn per model row (a row is tried at most twice a day) |
| `seed_goal` | 1, the one grow pass of a seeded main goal |
| `seed_queue` | 10, the `goal next` starts of the open task rows |

The ceilings above are computed from the limits in the code. The slice also prints the MEASURED count, in one line after the seed steps:

```
Spent: session_probe N requests, model_rows N, seed_goal N, seed_queue N (measured this slice)
```

A request here is one turn of a helper: a probe turn, an orientation turn, a retry, a model row turn, a warm turn of the seeded main
goal, its one grow pass, or one `goal next` start. The turns inside a goal that was started are the goal's own and the budget governor
counts them. The first slice with one switch on gives the real numbers; compare them with the ceilings before turning on the next.

Turn one on or off from the project shell (a flag file next to the snapshots, read at the next slice):

```
python3 -m deploy.container switch self session_probe on
python3 -m deploy.container switch self session_probe off
```

For a local run the environment word does the same: `UMWAYI_SESSION_PROBE`, `UMWAYI_MODEL_ROWS`, `UMWAYI_SEED_GOAL` or
`UMWAYI_SEED_QUEUE` set to `1` is on, and `0` is off and beats the flag. The only-this run (`session-probe-now`) is the owner's
own go for the session probe and the model rows in that one run and works with both switches off.

Agy probes use plain text prompts. The probe and model row turns of Agy also carry `--mode plan`, and the Agy route carries it for a
role that does not write, but plan mode is not proven read only: its help lists the modes (accept-edits, auto, plan) and says
nothing more, and no run has shown a write refused. Do not rely on it as a guard until a real probe shows one.

### Which names each child gets (G-0376)

A child of the slice gets the names below and no other. A secret name that is not listed (an API key, a password, a cloud secret) is
absent from every child, and a test sets such names and checks that none reaches a child.

| Child | Names it gets |
| --- | --- |
| `goal next` (the queue goal starts, `deploy/seedqueue.py`) | `PATH`, `HOME`, `USER`, `LOGNAME`, `LANG`, `LC_ALL`, `TMPDIR`, `TERM`, `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_CACHE_HOME`, `GH_CONFIG_DIR`, `GH_HOST`, `MODAL_IS_REMOTE`, `PYTHONDONTWRITEBYTECODE`, `PYTHONPATH`, the tokens `GH_TOKEN`, `GITHUB_TOKEN` and `CLAUDE_CODE_OAUTH_TOKEN` when set (`CHILD_TOKEN_NAMES`), and each `UMWAYI_` name whose own text holds no `KEY`, `SECRET`, `PASSWORD` or `TOKEN` |
| sign-in check and status commands | `PATH`, `HOME`, `USER`, `LOGNAME`, `LANG`, and for Claude alone `CLAUDE_CODE_OAUTH_TOKEN` when the project is the admin's |
| a probe, session or model row turn | `PATH`, `LANG`, `TERM`, `HOME`, `TMPDIR`, plus `USER` and `LOGNAME` of the project user, and for Claude alone `CLAUDE_CODE_OAUTH_TOKEN` when the project is the admin's |

### Where the child names are defined (G-0379)

| List | File and line | Who may read it |
| --- | --- | --- |
| `CHILD_TOKEN_NAMES` (`GH_TOKEN`, `GITHUB_TOKEN`, `CLAUDE_CODE_OAUTH_TOKEN`) | `deploy/container.py:35` | only the `goal next` child of the queue goal starts (`seedqueue.child_env`) |
| `HELPER_VARS` (`CLAUDE_CODE_OAUTH_TOKEN`) | `deploy/container.py:38` | the Claude status check and the Claude turn, and only when the project is the admin's |
| `CHILD_ENV_NAMES` (the plain environment names) | `deploy/seedqueue.py:111` | the `goal next` child |

`umwayi/agents.py:205` holds a different list with the same name, `CHILD_ENV_NAMES`, for the helpers a goal run starts. It is not the
list of the slice's children. A test reads each line above and fails when a definition moves, so the table cannot go stale.
`GH_TOKEN` and `GITHUB_TOKEN` reach the `goal next` child and no other child. The Claude token reaches the Claude status check and
the Claude turn of the admin's project, and no other CLI. No other secret name reaches any child.

### The first line of a slice and the expected count (G-0379)

Every slice prints one line first, before anything else: `Switches: session_probe off, model_rows off, seed_goal off, seed_queue off`
(each word is `on` or `off`). The four `Switch:` lines with the request ceilings still follow later. An only-this run
(`session-probe-now`) prints a second line before it starts anything: `Expected requests this run (ceiling): up to N session probe turns and M
model row turns`. N is five turns for each helper name (a second line, `Session probe ceiling: ...`, counts the names of agents.yaml before the probe), the longest path of one (G-0381): a Muse record tries two folders, is dropped and made again, then the orientation turn and a plain turn; copilot and vibe take the resume, the create, the retry without optional flags, a fresh turn and the orientation turn. It counts the second attempt of an older Muse record. M is one turn for every model row: an only-this run is not held to the 12 row cap. The flag that makes a run only-this is
written by `session-probe-now` and by nothing else: not the seed, not a default, not a name in the environment.

**Exactly one session per helper CLI and project, the role told per turn (G-0382, the owner's decision of 2026-12-20; a mode: since G-0390 every agent has its own session by default and the switch `shared_sessions` turns this one on).** Every agent The owner switch `limits_paused` is on by default while testing (G-0396): the Boot daily ceiling is counted and not enforced; `python3 -m deploy.container switch self limits_paused off` returns it.

**The CLI switches (G-0427, the owner, 2026-12-21).** Each CLI can be switched off and on: `python3 -m deploy.container cli PROJECT list`, `... enable NAME`, `... disable NAME`, `... reset NAME` (the default is on; kimi, amp and the text route bedrock are off by default and the free rule still refuses kimi and amp; the two Bedrock harness switches bedrock-opencode and bedrock-aider are on by default since the owner's order of 2026-12-24). A switched off CLI is not probed, counted, warmed or started; an agent of it gets one fixed line and the loop takes the next. The change is read at the next slice.
platform of `helpersession.PLATFORMS` (Claude Code, Muse, Kiro: `SHARED_PLATFORMS`) has exactly one session per project, whatever the
agent names: one record, one lock, one session id, named `shared-PLATFORM`. There is no second slot, no second record and no
branching. The one session is locked into the role of the moment. Every turn starts with the fixed line `Role: AGENT_NAME` and the
fixed scribe duty (`SCRIBE_LINE`: keep notes on what you build and keep the code map current as you go). The scribe is no separate
agent: the session takes the notes and builds the code map in the same turn. The context and the code map go only to a NEW session.
The session serves one turn at a time under the record lock. A turn that finds it locked waits for the lock (a bounded wait,
`helpersession.WAIT_S`), then the run is not started and one fixed line says the helper was busy (`LINE_SKIPPED`). It never gets a second
session and never a one off fresh turn. The seats redirect, when it is on, hands a busy role to another helper CLI, never to a second
session of the same one. A probe turn carries the role line alone, because it asks for one word. Old per-agent records are ignored,
never deleted, so the first run after this change creates the shared session and gives it the context and the code map. The `cwd`
word stays on the record. Muse resumes a session only in the folder it was made in, and Claude Code finds a session by its working
folder, so the agents of one project must share one workdir; when a Muse session is refused for its folder it is dropped and made
again. **One session for all roles is unproven on Modal**, and the first run after this change is the first time the four Claude
agents and the three Muse agents share a session. Claude Code documents `--fork-session`, and no help of Muse or Kiro documents a
branch; none is used. The tests of `tests/test_g0382_modal_test_6.py` show one record per CLI whatever the agent names, a role line
that changes per turn, the scribe duty in every agent turn, and a lock that refuses a second concurrent turn.

**Nothing stops a builder and a tester sharing one session (G-0383).** By the owner's decision one session of a helper CLI serves every role of it, one turn at a time; only the `Role: AGENT_NAME` line, taken from the agent name of `agents.yaml` alone, tells the roles apart. An orientation refresh adds no request. The seventh Modal run and its fixes (`.codex/sessions`, agy conversations, folder name lines after a failed resume, `fault NameError: name 'x'`) are in `docs/helper-sessions.md`.

**The context and the code map are given again (G-0382, the owner's decision of 2026-12-20).** A session does not get them once. Before each
turn the pure rule `orient.decide` says `full`, `refresh` or not due, from what the record holds: the hashes of the context, the code map
and the main goal text that were last given, the date and the turn count of that moment (names and numbers only, never the text). A new
session, or a record that is corrupt or has no hashes, gets everything (`new`). A hash that differs gets a refresh with the changed part
(`changed`, or `goal changed` when the main goal is one of them). Every `REFRESH_TURNS` (60) turns or `REFRESH_DAYS` (6) days since last given,
whichever comes first, it gets everything again (`periodic`). The two numbers are a stand-in: we cannot measure how well a session
still grasps them, so age and turns stand in, and the owner may change them. The start line says `context and code map given (new|changed|goal changed|periodic)`
or `context and code map not due`. A refresh turn is one fenced update block inside the turn's own prompt that says it is an update of
what the session already holds, so it adds no request: the expected ceiling counts turns only.

**CLI versions the new flags were read from (G-0382, guide G-0351 point 5).** One trivial prompt each on the owner's Mac on
2026-12-20: copilot 1.0.128 (`-p`, `--output-format json`), vibe 3.2.4 (`-p`, `--output json`), agy 1.5.32 (`-p`, `--output-format json`;
the container ran 1.6.0), amp 0.0.1797508834 (`-x`, `--stream-json`). Every other flag is read from `--help` only, and `kimi` 2.10.1 fails
on that Mac too. A flag of a version that is not named here is unverified.

**Session ids read from the first turn (G-0381).** Shapes seen on one real prompt each on the owner's Mac (ids made up here): copilot
`-p PROMPT --output-format json` prints JSON lines, the first is `session.start` with `data.sessionId`, the reply is the `content` of the
`assistant.message` line; vibe `-p PROMPT --output json` prints an array whose messages each carry `sessionId`, the reply is the last
message with the role `assistant`; agy `-p PROMPT --output-format json` prints one object with `conversation_id` and `response`; amp
`-x PROMPT --stream-json` prints JSON lines with `session_id` (`T-` and a UUID) and a final `result` line, and `amp threads continue ID -x
PROMPT --stream-json` continues it. The probe judges the reply field, never the echo of the prompt. Kimi `-p PROMPT --output-format
stream-json` fails on the owner's machine as well (exit 1, `Prompt turn ended with reason: failed`, its log names no cause): it is not a
Modal fault and it is not fixed. A Muse session whose resume the CLI refuses because it was made in another folder is dropped, made again in
the agent's folder in a new generation and given the context and the code map (`muse session dropped (made in another folder), created
again`). None of this is proven on Modal until a run.
Every `UMWAYI_` environment name the code reads, with who sets it and its default: [environment](environment.md).
