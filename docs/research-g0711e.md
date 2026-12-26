# Research g0711e: a repair of a task file ahead of the logbook is logged and counted

## Purpose

Guide G-0403 asks 1 and 2 about PR 576. A repair that cuts a task file back to the logbook left no trace of its own, and its test only round tripped the cause word. Flow: record writes (logbook first, then files), the repair at the start of a writing command, the slice end lines. The fix makes a manual reading of the log unnecessary: each repair is one line, and the slice says how many.

## Current state

- `umwayi/goalstate.py`: `repair` writes `repair_entry` (`Goal G task T: repair, file position N, logbook position M, logbook won`) before it cuts the file back, then parks the task as `needs owner (unclear)` with the cause `file_ahead_of_logbook`. `repairs_logged(root)` counts these lines. The shape is read by `parse_entry` and ignored by the state view. `logbook.py` is unchanged.
- `deploy/driver.py`: `slice_end_lines` prints `Repairs: N (a task file ahead of the logbook; the logbook won).` when N is above 0. N is the growth of `repairs_logged` since the slice began.
- Tests: `tests/goal/test_repair_cause.py` (real logbook in a scratch root: parked state, cause word, gap row title, one named line, idempotent), `tests/test_g0705e_slice_end.py`.
- Live line for the next Modal run: `Goal G-... task T-..: repair, file position` in the logbook and `Repairs: N` after `Votes:` in the slice end lines.

## Decisions log

- Fetched https://www.postgresql.org/docs/current/wal-intro.html : "changes to data files (where tables and indexes reside) must be written only after those changes have been logged". Emulated: the log is the truth and files follow; the repair is itself logged first. Not emulated: replay of the log into the files (the repair copies the logbook state, it does not redo steps).
- The count is the growth of the logbook lines over a slice, as `Same platform votes` counts printed lines, so a restart of the driver does not lose it.
- The line is printed only when N is above 0, like the other optional counters.

## Open questions

- The count uses the whole logbook read once at slice start and once at the end. Is that cost fine on a long logbook? It is one read the driver does anyway.
