# Research G-0716w: the ledger that could not be read (e2e43)

## Purpose

Close E43-01 to E43-05, E43-20 to E43-24 and E43-29, and design (not build) E43-02. In e2e43 the project root's ledger could not be read, so no loop started (exit 3). The cause text was dropped in three places and the amendment lane ran 447 s with every judge refused at its reserve. Where in the flow: panel chat -> main goal -> modules -> goals -> tasks; the fault sits at slice start and at the panel steps. The fix makes the cause visible and stops lanes that cannot work.

## Current state

| Item | Fix | Test |
|---|---|---|
| E43-01, E43-03 | `budget.cause_of` (type plus 120 characters of a UmwayiError; an OSError adds the system reason; other classes give the type only). Used in `stale goals could not be stopped (...)` and the ask line. A logbook error names a state, an entry number or a command and never quotes an entry. | `CauseWords`, `StaleGoalsLine` |
| E43-04 | The ask line adds `logbook verify:` with the first problem of `logbook.verify` (read only). End word `ledger_unreadable` (exit 3, like `daily_cap`: not in ENDED, so `keep` treats it the same). The panel line says `ledger cannot be read` and not `daily cap reached`. | `BrokenRoot` |
| E43-05, E43-23 | `Driver.ledger_lane_blocked`: the amendment lane is skipped with one line per slice that names the cause. A run refused at its reserve prints the refusal words (`agents.py`). | `AmendLaneSkip`, `ReserveRefusal` |
| E43-22, E43-29 | `amendvote._reseat` gets the subject, `note_silent` is called, two rounds with no verdict raise `LaneStop`; the lane stops for the slice (`amendvote.BREAKER_KEY`). | `AmendVotes` |
| E43-20 | Pool end line says `UU spent not known (the ledger cannot be read)` with the real counts. Slice spent, Top 3 cost and Run table print `not known` or `not shown` with the cause. | `EndLines` |
| E43-21, E43-24 | `start_vote` asks through `JudgeLog` when no `run` is given, so Judge runs, slow_start, timeout and Votes count. A reseat that seats an agent already seen in the vote counts as `twice`. | `AmendVotes` |

### E43-02 design: which states could a supervisor recover alone

Read from `umwayi/logbook.py` (`_judge`, `_classify`, `recover_torn_tail`, `seal`). The owner rule: `recover` and `seal` are owner commands.

| State (word) | What it means | Safe for the supervisor? |
|---|---|---|
| `completed`, `not_written` (with intent) | the file equals the state after or before the intended write | Already safe: reads as OK, the next write finishes or drops it. Nothing to do. |
| `torn` | the file ends with a strict prefix of the intended entry; the hash record is the one it started from | Safe in principle: the cut is exact and logged (`recover_torn_tail` checks length, prefix and record). Still an owner command; recommend a one line ask with the exact command, not an automatic cut. |
| `mismatch` (no intent) | the file changed by something that was not a umwayi write | Not safe. It may be a hand edit or a restore from an old copy. Needs a person. |
| `tamper`, `bad_intent`, `record_bad`, `unsealed`, `logbook_missing` | files disagree or are missing | Not safe: sealing accepts the file as it is. |
| format problem or broken chain | an entry is wrong | Not safe. |

Recommendation: the supervisor may only DIAGNOSE (this PR: verify, first problem, cause). For `torn` it may open one owner question that carries the command and the verify output. It never runs `recover` or `seal`. A snapshot restore that leaves an older LOGBOOK.md with a newer hash record (or the reverse) looks like `mismatch`; the safe fix there is to restore both files from the same snapshot, which is an owner step too. Not built.

## Decisions log

- 2026-12-27 (G-0716w): the cause is cut at 120 characters (task order). `ledger_unreadable` is a new end word; `tests/test_deploy_cap_refusal.py` and `tests/test_deploy_driver.py` pin it now.
- 2026-12-27: the amendment votes use `JudgeLog` with its default retry, like plan votes, so a silent judge is asked once more before it is replaced. The breaker counts rounds in which every seat was silent.
- 2026-12-27: `Judge seats` counts a vote once at its draw; a reseat adds only to `twice`.
- Live lines for the next Modal run: `the ledger cannot be read (cause: ...; logbook verify: ...)`, `Slice spent: not known (...)`, `the amendment lane does not run this slice`, `no judge gave a verdict in 2 rounds`, `Panel vote of amendment A-...`.

## Open questions

- Which of the eleven causes hit e2e43 is still unproven; the first live line will say. Recommendation: read the new `cause:` text before any repair.
- Should `torn` get an automatic owner question with the recover command? Recommendation: yes, one row, no automatic cut.
- The reserve refusal test reads the source text, not a refused run. A run level fixture is open.

## Sources (fetched 2026-12-27)

- PostgreSQL, WAL introduction, https://www.postgresql.org/docs/current/wal-intro.html. Quote: "in the event of a crash we will be able to recover the database using the log: any changes that have not been applied to the data pages can be redone from the WAL records." Emulated: a diagnosis of an interrupted write from its intent (`_classify`). Not emulated: automatic redo by the supervisor.
- SQLite, write ahead logging, https://www.sqlite.org/wal.html. Quote: "If the last connection to a database crashed, then the first new connection to open the database will start a recovery process. An exclusive lock is held during recovery." Not emulated: recovery by a reader. Here a read never recovers; only the owner command does. The page does not give replay or checksum detail (it links to the file format page, not fetched).
