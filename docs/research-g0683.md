# Research for G-0683 (the six asks of the guide review G-0394 of PR 567)

## Purpose

The guide reviewed the merged PR 567 and left six asks. This page answers each from the code, with the file and line read on 2026-12-26, names the test that pins the answer (`tests/test_g0683_guide_asks.py` unless said otherwise) and says what was changed. Line numbers are those of this branch.

## Current state

### Ask 1: a task with no budget figure in open mode

- `budget_block` returns `None` for a task with no figure in open mode (`umwayi/goalrun.py:7872`, `return None if budget.open_mode(root) else "task"`). It only decides the refill and the loop's wait lists.
- It does not start a run. A start goes on to `reserve_start` (`umwayi/goalrun.py:7893`) and then `step_budget` (`umwayi/goalrun.py:3552`). `Account` is built from the tasks that have a figure (`umwayi/goalrun.py:3036`), so a task without one is missing from it. Then `acct.task_left` raises `KeyError` (`umwayi/goalbudget.py:122`) or `acct.record` raises `ValueError("bad spend")` (`umwayi/goalbudget.py:134`) when the task already has spend. The run ends before any helper starts. I ran it on a real root: `ValueError: bad spend`. So such a task cannot run past a cap: it cannot run at all. The cost is an ugly stop (exit 2 for the run), not a spend.
- Per run cap: with a figure, `step_budget` hands out at most `limits.per_run` in open mode (`open_pass_cap`, `umwayi/goalrun.py:7816`). Pinned: the cap is 100 at `per_run: 100`.
- The 3000 UU worst case: `budget.renewal_worst_case_uu(600, needsyou.MAX_RECHECKS)` (`umwayi/budget.py:281`, `umwayi/needsyou.py:42`, 5 renewals). The renewal count reads the recheck record (`umwayi/needsyou.py:157`), never a budget figure, so a missing figure does not change it.
- Bedrock 5 percent stop: `bedrockgate.check` (`umwayi/bedrockgate.py:111`) is called for every Bedrock start in `_reserve` (`umwayi/agents.py:3253`), before the reservation. It reads credits and the ledger, never a task figure. Pinned at 6 percent left (no stop) and 5 percent left (stop).
- Not fixed: the stop of a task without a figure is an exception, not a said line. Making it say a line needs `account()` to carry a task with no figure, which touches the spend record of every run. Planned tasks always have a figure (`goalbudget.approval_problem` refuses a plan without one), so only a hand edited or damaged packet reaches it.

### Ask 2: the shared run lock

- Readers share, writers are refused beside readers: `umwayi/runlock.py:107` takes `LOCK_SH` or `LOCK_EX` with `LOCK_NB`; a held lock raises `RunLockBusy` (`umwayi/runlock.py:112`). The holder note is written only by an exclusive holder (`umwayi/runlock.py:115`). Pinned with real `flock`: two readers go in, a writer is refused beside one, a reader is refused beside an exclusive holder and the refusal names its pid.
- A judge read that asks for a write seat is not shared: `read_only_run` is true only when `UMWAYI_READ_RUN` is `1` and the agent's `writes` is not true (`umwayi/agents.py:3570`). A writer takes the lock exclusive (`umwayi/agents.py:2955`, `shared=beside or reading`).
- `UMWAYI_READ_RUN` is set in one place: `deploy/shadow.py:372`, the judge ask. The name is read at `umwayi/agents.py:3573` from the environment of the `agent run` process itself. A helper reply is text on a pipe, it cannot change the environment of its parent. An owner's `env_keep` cannot carry a `UMWAYI_` name to a helper (`keep_problem`, `umwayi/agents.py:1274`), and the `enforced` environment passes only the allow list (`umwayi/agents.py:1279`).
- Caveat, not a defect: the deny list builders of an agent start (`claude_env`, `muse_env`, `route_env`, `kiro_env`, `umwayi/agents.py:3754` to `3760`) pass `UMWAYI_*` names on to the helper child. A judge helper therefore holds `UMWAYI_READ_RUN=1` in its own environment. If it started a nested `umwayi agent run`, that run would be a reader only when its agent has no write seat, and it would still take no lock of a worktree shared. No writer can become shared by this.
- `UMWAYI_WORK_READER` is set in one place for a helper: `umwayi/goalrun.py:4050`, for the tester and the check that run side by side, and in `deploy/shadow.py:372` for judges. The builder never gets it.

### Ask 3: reusing an `.outside.patch`

The module is `umwayi/goalpatch.py` (called by `_FixRun.reuse_outside_patch`, `umwayi/goalrun.py:6244`). Before this change:

| Case | Result before | Result now |
| --- | --- | --- |
| protected path or outside the packet scope | refused: the caller's `ok` holds `gp.scope_violations` and `gp.is_protected` (`umwayi/goalrun.py:6256`) | same |
| `GIT binary patch` in a diff | refused (`_REFUSED`, `umwayi/goalpatch.py:15`) | same |
| binary untracked file in the saved folder | copied without a check (gap) | refused `unsupported` (NUL byte or not UTF-8) |
| `..`, absolute path, backslash in a path | refused by `_safe` | same |
| the file in the tree is a link | refused (`no_match`) | refused (`path_refused`, the real path leaves the tree) |
| a folder of the path is a link out of the tree | followed, a write could leave the tree (gap) | refused `path_refused` (`_inside`) |
| untracked copy through a link folder, or from a link | the source link was refused; the destination folder link was followed (gap) | both refused |

Pinned by one test for each case.

### Ask 4: closing halted goals after 24 hours

- `shadowresolve.STALE_HOURS` is 24 (`umwayi/shadowresolve.py:89`).
- A goal with any task in `queued`, `running`, `needs owner` or `in review` is never closed (`umwayi/shadowresolve.py:120`). Those, with `merged`, `failed` and `stopped`, are all the task states (`umwayi/goalpacket.py:50`). A goal with no failed or stopped task is skipped.
- The age is the youngest record of the goal: `min` of the age of `goal.json` and every `T-??.json` (`umwayi/shadowresolve.py:127`). Every owner action (approve, answer, stop) and every state change writes one of those files, so a touch in the last 24 hours keeps the goal. A goal that the owner touched only through the queue file is not protected by this check (see Open questions).
- The close takes a backup first and returns before the stop if the backup fails (`umwayi/shadowresolve.py:133`). The line names the backup id and the revert command (`panelbackup.revert_text`). The revert itself is pinned in `tests/test_g0646_shadow_no_user.py` (`test_closed_with_a_backup_a_line_and_a_revert`). Not changed.

### Ask 5: four weak tests, tightened in place

| Test | Weak assertion | Now |
| --- | --- | --- |
| `tests/test_g0677u_labels.py` `DrawLines` (the guide's `test_u_draw_lines`; no test has that name) | `until > 0` compared to `True`, a variable that nothing read | after the cool window the same names are drawn again: `skip_lines` is empty at `now + COOL_S + 60` |
| `tests/test_muse_try_06.py` `test_a_branch_only_leftover_names_the_branch` | only "is parked as" in a line | the kept ref exists at the tip of main and the line names the old and the new branch |
| `tests/test_g0674b_loop.py` `test_a_failed_task_with_no_free_gap_row_is_handled_not_an_owner_step` | the owner list is empty | with shadow mode off the same task is an owner step, so the empty list is the rule, not an empty fixture |
| `tests/test_g0671m_display.py` `test_every_panel_pass_has_a_header` | called the private `_panel_steps` | calls the public `panel_steps`; the header carries the project tag |

### Ask 6: Hermes installer pin

- `HERMES_INSTALLER_URL` is `https://hermes-agent.nousresearch.com/install.sh`, with no commit in it (`deploy/imagecmds.py:136`). The bytes are pinned by `HERMES_INSTALLER_SHA256` (`deploy/imagecmds.py:137`). The checkout the script makes is pinned by `--commit HERMES_COMMIT` (`deploy/imagecmds.py:169`). The packages the script fetches are not pinned (known, `docs/KNOWN-LIMITS.md`).
- The script is downloaded to a file, hashed, and run from that same file, so it cannot change between the check and the run. A mismatch prints the expected and the real hash, writes `hermes installer sha256 changed` to the build info and ends the chain with `false` (`deploy/imagecmds.py:160` to `:174`). `guarded` then removes Hermes and writes `hermes not installed at build`; the image still builds. Pinned by running the real check in a shell on a wrong and a right file.
- How the owner refreshes the hash:
  1. Download `https://hermes-agent.nousresearch.com/install.sh` to a file. Do not run it.
  2. Read it. Look for `eval`, base64, a pipe into a shell, and any download that is not pinned by a hash or a commit. Check that the flags in `deploy/imagecmds.py` (`--commit`, `--dir`, `--hermes-home`, `--non-interactive`, `--skip-browser`, `--skip-computer-use`, `--no-gateway-service`) still exist.
  3. Run `shasum -a 256 install.sh` and replace `HERMES_INSTALLER_SHA256`, with the date and the byte count in the comment.
  4. The pins are `tests/test_g0403_cursor_grok_hermes_image.py` (`HermesAndGrokTests`), `tests/test_g0666c_seed_signin.py` (`HermesBuildTests`) and `tests/test_g0683_guide_asks.py` (`Ask6HermesPin`). None of them fetches the script, so none fails when the vendor changes it; the build does.
- `docs/modal-deploy.md` is at 599 of 600 lines and was not touched. No shorter doc owns Hermes, so the refresh steps live here only.

## Decisions log

- 2026-12-26 (G-0683, ask 1): no code change. The fail closed stop of a task without a figure is kept; a said line would need a change to the spend record. Pinned by `Ask1NoFigureTask`.
- 2026-12-26 (G-0683, ask 2): no code change. Pinned with real locks and real source reads in `Ask2SharedLock`.
- 2026-12-26 (G-0683, ask 3): `umwayi/goalpatch.py` got `_inside` (the real path of a file must be under the real path of the tree) in both plans, and the untracked plan refuses a binary file. Two real gaps; the existing tests of `PatchReuseTests` use text files and do not meet them.
- 2026-12-26 (G-0683, ask 4): no code change; `Ask4StaleGoals` pins the 23 hour and 25 hour cases, the fresh record, the three kinds of unfinished work and the backup line.
- 2026-12-26 (G-0683, ask 5): the four assertions were tightened in place. The first was found as `DrawLines` in `tests/test_g0677u_labels.py`.
- 2026-12-26 (G-0683, ask 6): no code change; the existing pins only read the chain text, so `Ask6HermesPin` runs the real hash check in a shell.
- Run: only `python3 -m unittest tests.test_g0683_guide_asks`, and each of the four tightened tests once. No other module was run, so a pin elsewhere on `goalpatch` was not checked here; CI is the check.

## Open questions

- Ask 1: should a task with no figure get a said line and the per run cap instead of an exception? It needs `Account` to hold a task without a budget.
- Ask 2: should `UMWAYI_READ_RUN` and `UMWAYI_WORK_READER` be removed from the environment of a helper child? Today they are harmless, because a writer is never shared.
- Ask 4: the age reads the goal records only. An owner action that writes only the queue file does not keep a goal open. Whether it should is the owner's choice.
- Ask 6: the owner has not refreshed the Hermes hash since 2026-12-25. Nothing here fetched the live script.
