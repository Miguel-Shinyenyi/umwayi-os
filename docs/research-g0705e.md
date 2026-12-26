# Research for G-0705e (slice end lines: top cost, votes, lanes, fast failure raw reading, worst case wording)

## Purpose

Answer guide asks G-0400 1 and 3 and G-0401 8, and close Q-1450, Q-1452, Q-1459, Q-1410 and the driver part of Q-1442 and Q-1460. In shadow mode and in open budget mode no task is stopped for cost, so the slice end lines are the only waste signal the owner and the panel read.

## Current state

Flow place: shadow mode, slice end. The panel and the owner read where UU went; the fix makes the reading automatic.

- `deploy/driver.py` `note_line` reads each loop end line (`Loop: goal G task T run ended after S s: STATE. Spent N UU: builder RUN 5 UU ...` and the fix try line) with `budget.run_rows`. `spent_line` ends with `budget.top_line`: `Top 3 cost: TASK run RUN ROLE HELPER UU in S s (CAUSE)`. The helper comes from the ledger reserve of the run. The seconds are those of the whole attempt, because the loop line gives one figure for it.
- `Votes: N judge runs for M asks in V votes.` N is the larger of the program count and the slice file count. M and V come from `Panel vote of ...; K asks` lines, counted once in the driver's printer (the review lane lines pass through it too).
- `Lane NAME busy S s of T s (P percent).` one line for each loop, from the `ended after S s ... (loop NAME)` lines against the loop seconds of the slice.
- Amendments: `slice_end_lines` calls `umwayi.amend.applied_lines(root)` (builder DD, branch hub/g0705d) through a guarded import. Nothing prints if it is missing.
- Q-1452: `units.fast_failure` now writes `raw reading N micros` into the reading's why. `budget.settle_checked` puts the why in the Checked line of the same settle entry, so one entry holds the tag and the cut figure (Added) and the raw figure (Checked). `settle_note` prints `Fast failure cut: raw X UU to Y UU, tagged T.` The spend line adds `Fast failures cut: N, raw X UU cut to Y UU`. The ledger regex of the settle row is unchanged, so old logbooks still parse.
- Q-1410: the open worst case line no longer says that a yes starts the fix tries again. `tests/test_g0698c_open_chain.py` proves the counted tries are not given again. Also fixed: `docs/budget-governor.md`, `docs/research-g0690h.md` (c), and the pin in `tests/test_deploy_driver.py`. Not done: `docs/KNOWN-LIMITS.md` day cap entries (Q-1411, docs lane).

### Table: runs of the tasks of PRs 569, 571, 573 (G-0400 ask 1)

The task records and the run entries of Modal goals G-M0090, G-M0117 and G-M0118 are in the Modal logbook. The logbook at `~/workspace/umwayi-self/LOGBOOK.md` (read only) holds none of them (G-M0117 and G-M0118: 0 entries, G-M0090: one queue row). The ledger rows (`Reserved run`, `Settled run`) carry no task, and the log lines before PR 574 carry no run ids. So the per run table cannot be built here. What the logs of e2e35 and e2e36 (`~/Documents/once-self-e2e3*.txt`) do show:

| PR | task | per task UU (e2e36 line 1859) | runs seen in the logs |
|---|---|---|---|
| 569 | G-M0090 T-01 | 900 of 420 (over) | no run line in e2e35 or e2e36 |
| 571 | G-M0117 T-01 | 400 of 149 | e2e35: run ended after 124 s, failed (outcome); fix try 1 started; merged e2e36 07:24:37 |
| 573 | G-M0118 T-01 | 730 of 149 (over) | e2e35: run ended after 153 s failed (outcome), limit swaps agy to hermes to codex, fix try 1; e2e36: fix try 2 builder u-opencode-build from 07:30:39 to 07:38:45 (about 486 s), passed; cap 600 UU |

Per run UU, helper and run id for these tasks need the Modal logbook. Command for the owner or the next run: run `python3 -m deploy.driver` slice with this branch; the end of the slice prints `Top 3 cost:` for the runs of that slice. For the three old tasks read `.umwayi/goals/G-M0118/T-01.events.jsonl` and the logbook on Modal.

### Bedrock ledger total since 2026-12-23 (G-0400 ask 3)

`python3 -m deploy.bedrockreport ~/workspace/umwayi-self` (read only, on the Mac): credits 12000 UU = US$120.00 read 2026-12-23, Bedrock ledger spend since the reading 0 UU = US$0.00, no usage files. The Mac logbook holds no Bedrock settles; the Bedrock runs were on Modal. The AWS estimate of 2026-12-26 (2.26 USD) cannot be compared with a ledger figure from here. The same command on the Modal root gives it.

### Deploy results for PRs 564 to 574

Only knowable after a run. The live lines to read in the next Modal log are listed below.

## Decisions log

- Parse the loop's own end lines, as a scheduler dashboard reads job events, instead of adding a task field to `loopspend.note_run` (that call is in `goalrun.py`, another lane). Result: task, run, role, seconds and cause with no change outside the driver. Emulates the idea behind sorted top consumers (`kubectl top`, unfetched). No fetched source: this is our own accounting.
- Keep the raw figure in the Checked line of the same entry, as a double entry ledger keeps the original amount and the adjustment together (unfetched). Not emulated: two linked entries, because a second entry would change the strict ledger regex.
- Q-1410 is our own text corrected. No external source.

## Open questions

1. Q-1441, session store save and image log timings. They run in `deploy/container.py` (`keep_flag` thread, the forced save after the driver, the sign in refresh and the snapshot, e2e36 08:04:05 to 08:05:46), in a process that starts the driver and runs after it. The driver cannot time them. Queue row text: `Shadow: Q-1441 time the session store save, the sign in refresh and the snapshot in deploy/container.py and print them as one line after the driver ends (docs pin line numbers of container.py: add the lines at the end of a function)`.
2. Q-1442 item 2 (panel beside the loops). The owner project already has `lanes: true` (deploy/projects.json), so the review lane runs beside the loops. The 378 s window of e2e36 is the panel steps after the loop. Not changed: a no lane project still ends the loop for panel work, pinned by `tests/test_deploy_driver.py::LaneTests`. The goalloop part is builder DF.
3. Per task attribution of the Top 3 line needs the task on `loopspend.note_run` only if the loop line is ever dropped.

## Live lines for the next Modal run

`Top 3 cost:` at the end of `Slice spent:`; `Votes: N judge runs for M asks in V votes.`; `Lane build-1 busy S s of T s (P percent).` for build-1..3 and plan-1; `Fast failures cut:` and `Fast failure cut: raw` for a run that failed in under 5 s with an unknown reading; `Amendment A-NNNN applied:` or `Amendments applied: none.` once DD is merged.
