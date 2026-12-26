# Research g0711c T3: logbook lock hold lines, shared check, goal lock wait, judge keeps first verdict, usage mark

## Purpose

Close the e2e38 findings E38-35, E38-36, E38-17 (logbook lock), E38-18 (droid out of usage drawn again), E38-24 (a judge flips inside one vote), E38-48 (u-vibe limit read as sign in), E38-21 (report header names the drawn agents) and E38-37 (pin line names no file). Flow: record writes of a run (logbook and goal lock), the draw step (bench mark), the panel vote step, the goal report. Each fix makes a manual reading of the log unnecessary.

## Current state

- `umwayi/logbook.py` (guard file): the lock file line now holds PID, start, step and command. A hold over 5 s leaves a line in `logbook.HOLD_LINES` (PID, command, step, seconds); the goal loop says each once (`take_hold_lines`, `goalloop._pass_steps`) and standard error keeps its line. `check_writable` first reads under a shared flock (`_shared_check`); only a quiet picture with a verified note takes no exclusive lock. A full check that passes now writes the verified note, so a stale note costs one full parse, not one per writer.
- `goalrun.LOCK_TRIES` is 180 of 0.1 s (18 s), as long as the logbook wait (`goalstate.BUSY_TRIES` 6 x 3 s).
- `roleseats.mark_not_ready(hold_s=)` and `container.usage_hold_s`: a probe that read out of free usage marks the agents for the reset hours it read, else for a day (was 10 minutes, `COOL_S`).
- `panelstep._vote_text`: round 2 asks only a judge with no valid verdict (`_valid_verdict`); a split of two valid verdicts goes to `decide` at round 2 and the tie break.
- `judgelog`: a failed run with usage words, or a refusal for the limit, is told `usage_limit` in the silent ask line (`umwayi/failcause.py` classifies the lines).
- `goal.report_lines`: header says `builder X (ran: Y)` when the newest started run of the role is another agent.
- `goalrun._Run.task_pins`: the line adds the kind and the task file that matched.
- Tests: `tests/test_g0711t3_logbook_lock.py`, `_usage_mark.py`, `_judge_keeps.py`, `_vibe_limit.py`, `_report_ran.py`, `_pin_line.py`. Each fails on the code of 0ebad20f (git archive copy).
- Live lines for the next Modal run: `Logbook: the lock was held N s by STEP (PID n, command umwayi ...).` when a hold is slow; no `Cause of the record failure: the goal lock stayed busy for 100 tries`; droid not drawn for any seat after `droid out of free usage (no reset time given)` for 24 h; at most one verdict line per judge per vote on one subject; `silent ask, cause usage_limit` for u-vibe at its limit; `State: ... builder A (ran: B)`; `test file(s) pin the files of this task, first T:N (imports, matched the task file F)`.

## Decisions log

- Hold lines and shared reads follow PostgreSQL: fetched https://www.postgresql.org/docs/current/runtime-config-logging.html : "Controls whether a log message is produced when a session waits longer than deadlock_timeout to acquire a lock. This is useful in determining if lock waits are causing poor performance." Emulated: a line for a slow lock, with who held it. Not emulated: logging on the waiter side after a timeout (the waiter message already names the holder); the line is the holder's.
- Readers take a shared lock and writers an exclusive one (the reader/writer lock of databases and `flock(2)` LOCK_SH). This is from memory, unfetched; it is the design, not a quoted source.
- The goal lock wait is lengthened to the logbook wait, not given a second retry layer: one number is easier to read in a log than two.
- A judge keeps its first valid verdict: the owner's order for E38-24. The earlier G-0677t rule (the later verdict counts after a recheck) stays for a judge whose first answer was not valid.
- The boot mark with no reset time lasts a day, as the sign in mark (`LOGIN_S`). A run-time usage limit with no time still lasts `COOL_S`, unchanged.

## Open questions

- Hold lines are said only by the process that held. A hold in a child command is on standard error only. Should the driver collect the child lines?
- A day is long for a probe that failed to read a reset time. If a helper returns early the next boot probe clears the mark (`mark_ready` runs only for sign_in marks today).
