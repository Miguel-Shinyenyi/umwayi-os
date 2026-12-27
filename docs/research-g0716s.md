# Research G-0716s: a judge whose end record met the logbook lock, and a gate refusal told as sign in

## Purpose

Close E42-61 (a lock that silenced three judges at 10:06:21Z) and E42-60 (a refusal by the gate told as `sign_in`). Where in the flow: panel chat -> main goal -> modules -> goals -> tasks. Both sit at the panel vote of the shadow panel, which stands in for the owner. The fix makes one step automatic: a judge that met a busy lock is asked once more, and a still busy judge is replaced like a silent one.

## Current state

| Item | Cause found | Fix |
|---|---|---|
| E42-61 holder | The log has no `the lock was held N s` line, and `logbook._lock` prints one above 5 s. So no single hold lasted 20 s. The `20.4 s` of the judge line is the length of the whole ask (`took`), not the hold. The holder PID 3194 is the `goal` command itself, taking the lock again and again (step `check_writable`, then `append`) while its judge runs ended. Each hold was short; the end record of a judge lost the 3 s waits (three tries, 1 s and 2 s apart) to a holder that kept taking it. The lock code is a guard file (`umwayi/logbook.py`) and is not changed. | Not a slow holder of ours; no change to the holder. The wait is moved to the caller. |
| E42-61 judge | A judge whose end record met the lock was told `logbook_busy` and left the vote at once. The revote then seated it again on the same subject (`note_silent` skipped busy judges), which met the lock again, and the vote ended with no seat. | `judgelog`: one more ask after `logwrite.RETRY_WAIT_S` (1 s, `logwrite.pause`). Still busy: told as `busy`, nobody benched, and noted for the subject so the revote seats another judge. |
| E42-60 | Words of a refusal by agent run that are no rule (`gate`, `kill_switch`, `run_lock`, `stopped`, `not_started`) were not in `WORD_CAUSE`, so the judge fell through to `hard` and the table said `sign_in`. Builder Q fixed the rules, session and interrupt words only. | Those words map to the cause `refused` (already a word of `agentresults.CAUSES`; added to `judgeslice.CAUSE_WORDS`). |

## Decisions log

Each row has a test (`tests/test_g0716s_busy_judges.py`) that fails on c0540e56 and passes now. Live lines for the next Modal run: `logbook_busy, ... it is asked once more after 1.0 s`, then either a verdict line or `silent ask, cause busy`; no `cause sign_in` for a gate refusal (`cause refused`).

## Open questions

- The cause of the repeated lock takes by the `goal` command is not proven from the log alone (no hold line). If a judge still meets the lock after the retry, a fair wait queue in `umwayi/logbook.py` (guard file, owner stop) is the next step.
- The retry asks the model again; the first answer is lost with the exit 2. Keeping the reply of a run that ended with a lost end record would save the ask (`deploy/shadow.py`, not built).

## Sources (fetched 2026-12-27)

- SQLite, sqlite3_busy_timeout, https://www.sqlite.org/c3ref/busy_timeout.html. Quote: "The handler will sleep multiple times until at least "ms" milliseconds of sleeping have accumulated. After at least "ms" milliseconds of sleeping, the handler returns 0 which causes sqlite3_step() to return SQLITE_BUSY." Emulated: sleep and try again, then give up. Not emulated: the handler is inside the library; here the caller retries once.
- Go, sync.Mutex source, https://raw.githubusercontent.com/golang/go/master/src/internal/sync/mutex.go. Quote: "If a waiter fails to acquire the mutex for more than 1ms, it switches mutex to the starvation mode." Emulated: none yet (a waiter that keeps losing needs a hand off). Not emulated: a fair lock in `logbook.py`, left as the open question.
