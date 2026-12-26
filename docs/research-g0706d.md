# Research g0706d: slice end lines, container timings, logbook holder, session store passes

## Purpose

Lane L4 of round g0706. It fixes the lines that misread a slice (NEW-A-04, NEW-C-04, E37-20, E37-24, the two line formats), names the unnamed container time (Q-1441, Q-1487), names the holder of a busy logbook lock (E37-11, E36-34), holds scan rows while the gap table is full (NEW-C-08), and says what to do about the 38 to 43 MB session store passes (NEW-C-07, research only). Flow place: the end of a slice and the shadow mode panel window; these lines are what the panel and the auditor read to decide the next slice.

## Current state

Built on branch hub/g0706l4, tests in `tests/test_g0706d_slice_lines.py` (21 tests, 17 fail on the old code).

- NEW-A-04, NEW-C-04: `Driver.spent_line` printed `merged N`, the count of every merged task in the root state (e2e37 line 783: 9 in a slice with 0 merges). It now prints `merged this slice N, total M`; the driver reads the merged pairs at slice start (`merged_keys`, `_merged_before`).
- Q-1460 caller: `deploy/driver.py` imports `umwayi.amend` at module level and calls `amend.applied_lines(self.root)` directly. A test plants a real applied amendment and finds its line on the slice end.
- Two formats: the loop's `Lane NAME busy S s of T s` now ends `(P percent).` like the driver's. The two `Loop: slice end held:` texts now share `N fix try(s) ready, S s left;` and differ only after it (the driver's says when the end is asked).
- E37-20: the panel's `Blocked, the panel cannot free it: goal G task T ...` line and the loop's numbered list of the same name both named a task (e2e37 594 and 620 to 622). `gapfeed.said_blocked` reads the record `said_change` keeps, and `goalloop.blocked_lines` leaves a task out that the panel already said.
- E37-24: `Role not recorded` came from the driver process, which does not hold the loop's run roles. The role word is now put on the reserve entry's Checked line (`; role panel`), read by `parse_ledger` into `Reserve.role`, and used by `new_settle_notes` when the loop's own memory has none. Callers: `deploy/shadow.py` sets `UMWAYI_RUN_ROLE` (`panel` for judge and vote asks, `seat` for seat runs); `umwayi/agents.py` writes it. Goal loop runs keep their own roles (builder, tester, guide).
- Q-1441, Q-1487: `deploy/container.py` times the session store save, the sign in refresh and the snapshot (`timed`, added at the end of the file; `run_slice` calls change in place) and prints one line before the closing line: `project ID: container steps: session store save N s (K times), sign in refresh N s (K times), snapshot N s (K times).`
- E37-11, E36-34: the lock file now holds the step of the holder in a fixed width field after the pid and start time. A busy refusal reads `another umwayi command (PID 1329, step append_with) holds the logbook lock`. `deploy/shadow.py` keeps the holder from that sentence and `deploy/judgelog.py` prints `... after 19.2 s, held by PID 1329, step append_with (no fault of the judge ...)`. `umwayi/logbook.py` is a guard file: the change is two hunks (`_holder`, one `pwrite` line). Note it in the PR body as an owner stop item.
- NEW-C-08: `scan.maybe_scan` returns without scanning while `gapfeed.is_full(root)` and says `Project scan held: ...` once a day. The stamp is not written, so the scan runs in a later pass.
- E36-13: `docs/limits-audit.md` rows refreshed (names beside line numbers; ask renewal, worktree cap and the 4 h bench rows are built; the owner plan cap row now says the driver's `plan_cap` skip still disagrees, queued as E37-22).

Live line for the next Modal run: `Slice spent: ... merged this slice 0, total N`; `Budget: run ... Role panel, agent u-guide.`; `project self: container steps: session store save ...`; `Lane build-1 busy S s of T s (P percent).` from the loop; no second naming of one blocked task.

### NEW-C-07 (research only): session store passes of 38 to 43 MB while the loop runs

Evidence: e2e37 lines 593, 617, 626 to 627: `Session store: saved 5 changed, 137 unchanged, 38307 KB`, a unit `.gemini/antigravity-cli/conversations` of 43296 KB saved alone, four saves in six minutes, pass cap 40 MB with five units waiting. Each pass copies whole files that changed. Recommendation, not built here because `deploy/sessionstore.py` is another lane's file and the save runs on the Volume path:

1. Save a unit whose file is larger than the pass cap alone and at most once per slice minute window (a per unit minimum gap of 10 minutes), not every minute pass. Method of a backup tool that stores only changed chunks (restic, content defined chunks: unfetched, the page could not be fetched here).
2. Keep the one end of slice forced save (`force=True`), so nothing is lost.
3. Print the save seconds (now done by the container timings) and decide with a real number: if the three passes cost under 5 percent of the slice, leave it.

Queue row text for the rest: "Session store: a unit above the pass cap is saved at most once every 10 minutes during a slice and always at the slice end (deploy/sessionstore.py save_changed); proof: the container steps line shows fewer saves with the same bytes".

## Decisions log

- Count merges per slice from a snapshot of merged pairs at slice start, not from the ledger: the root state is what the old line read, so the two numbers share a source.
- Role on the reserve entry, not a side file: the ledger is the one record every process reads, and an entry cannot be changed later, so the role must be known when the run starts. A run with no role word keeps `not recorded` (older rows).
- Blocked said once: the panel's line carries the holders and the parking rule, so it stays; the loop's list drops the pair. Emulates change-only logging: PostgreSQL `log_lock_waits` logs a lock wait once, when it passes the timeout. Source (fetched https://www.postgresql.org/docs/current/runtime-config-logging.html): "Controls whether a log message is produced when a session waits longer than deadlock_timeout to acquire a lock."
- Container timings as named steps with a remainder: emulates tracing spans. Source (fetched https://opentelemetry.io/docs/concepts/signals/traces/): "A span represents a unit of work or operation." Not emulated: nested spans and a trace id.
- Holder step in the lock file, not a new file: the lock file already names the pid; one fixed width field keeps stale text from a longer earlier line away (the field is always the same width).
- Scan hold: a scan that adds rows while 15 failed goals wait for a slot takes the slots; holding it does not stop any task (open budget mode intact).

## Open questions

1. `umwayi/logbook.py` is a guard file. The two hunks need the owner's guard record update (code hash). Owner stop item for the PR body.
2. The slow holder itself (E36-34: why a lock is held 14 to 37 s) is still unproven; the step name will show it on the next Modal run. If the step is `append_with`, the next row is: "append_with parses the whole logbook under the lock: read the checked tail only".
3. NEW-C-07 is a recommendation until `deploy/sessionstore.py` is in a lane.
4. E37-22 (driver `plan_cap` skip) is not in this lane.
