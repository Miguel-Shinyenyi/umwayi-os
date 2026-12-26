# Research g0705j: tighter tests, lossless archive, logbook lock hold, dirty worktree stage

## Purpose

Close Q-1451, Q-1457, Q-1458 (guide asks G-0400 ask 2, G-0401 asks 6 and 7), the day cap docs of Q-1411, E36-34 (logbook lock held 14 s) and the E36-10 residual (who dirties the worktree between tries).

Flow place: tests and docs hygiene sit outside the flow. E36-34 sits under the shared logbook that every parallel lane and judge writes. E36-10 sits at the start of a fix try, after a failed try and before the next builder.

## Current state

Q-1451: `tests/test_progress_page.py` allowlist is now exact (`offending_changes`): the status log, the archive, the one part the test adds and the parts the build deleted. A second set of tests shows an unrelated file, also one inside `docs-parts/status-log/`, fails.

Q-1457: tightened tests.
- `tests/adapters/test_claude_code.py` and `test_kiro.py`: exactly one logbook line holds `rm -rf`, and it must match the full rule entry shape ending in `matched word: rm -rf`.
- `tests/test_g0582_proxycap.py`: the 413 message is asserted equal to `bp.sized(LINES["too_big"], len(body), cap)` and by the regex shape `(N bytes, limit M)`.
- `tests/test_g0703d_ask_renewal.py:84`: `assertRaises(gs.EntryError)`. `tests/test_g0703a_rm_scoped_rule.py` already names `amend.AmendError` (its only assertRaises).
- `tests/test_g0702a_free_restarts.py`: the membership check is replaced by `run_fix_try` driven past the free count: a usage limit end writes no free restart and no failed try.
- `tests/test_g0702f_driver_budget.py::test_every_reason_word_has_a_reader`: each `needs owner` reason word is driven through `flow_counts` and the printed line is asserted, including that only `ask` and `config` say the user keeps the action, and an unknown word prints the gap text.

Q-1458: `tests/test_goaldocs_archive_lossless.py` runs the real `goaldocs.build` on a copy of the docs with 30 new parts and asserts every row (decision rows and owner accepted rows too) is in log plus archive exactly once. A drop-the-first-moved-row mutation fails it. Real audit of PR 574: 551 rows of `docs/status-log.md` at 63afc0fb, 0 missing and 0 doubled in main's log (543 rows) plus archive (85 rows). The ten moved parts (broker-socket-exception-approved, budget-status-units-hint, clearer-private-context-refusal, default-timeout-60, enforced-default-timeline-guideline, honesty-pass-2026-11-23, landlock-abi-probe, planning-prompt-check-rules, utc-day-test, w78h-guard-count): all ten found, each once in the archive, each part file gone. `Pr574Audit` repeats this and skips without the commit (shallow clone).

Q-1411: the KNOWN-LIMITS part `docs-parts/known-limits/G-0313-14-tests.md` now says the day cap of 300 UU is reported only in open budget mode and stops runs in capped mode. `docs/KNOWN-LIMITS.md` is rebuilt.

E36-34: the `umwayi goal` judge line says "after N s", but N is the whole run time of the judge (`took` in `deploy/judgelog.py`), not the lock wait. The lock wait is at most `LOCK_WAIT_SECONDS` (3 s). So the lock was held more than 3 s by another writer. Cause found in code: `append` held the lock while it read, hashed, parsed and chain checked the whole logbook. Measured: 3 MB, 5000 entries, 0.14 s per write, linear, so a logbook ten times bigger with several writers (hook calls, watchers) passes 3 s. Fix: `umwayi/logbook.py` keeps `.umwayi/logbook.verified` (size, hash of the checked part, newest date and Chain value) after each write. The next write hashes the old part again (about 15 ms for 3 MB), and parses and chain-checks only the tail. Any doubt (no note, size, hash, date, chain, bad tail) runs the full check, so every error message is unchanged. Measured: 0.12 s first write, 0.02 s next. A hold over 5 s prints `logbook: the lock was held N.N s by STEP` on standard error. Not proven: the real size of the Modal logbook, and Volume latency. Those stay a WATCH (see the live line below).

E36-10: reproduced on a real worktree (`tests/test_g0705j_dirty_stage.py`). A builder that ends before `git commit` leaves its files in the tree (`?? umwayi/piece1.py`). A tester fail leaves the tree clean. So the writer is the builder step of the earlier failed try. `set_aside` saves and re-applies it by design, which is why `outside-2` and `outside-3` appear after every such try. The fix try now says so in one fixed line. The residual "no outside-2 patches" is not removed: committing a failed builder's partial work onto the task branch would change the flow in `goalrun.py` and needs its own decision (see Open questions).

## Decisions log

- Allowlist: derive moved parts from what the build deleted, not from a folder prefix. Source: golden file checks compare exact sets (not fetched).
- Mutation testing as the method: every tightened test was shown failing under the mutation it guards. Source fetched: https://mutmut.readthedocs.io/en/latest/ : "every test passed with the mutant. These are the ones to look at".
- Logbook: keep the writer's critical section small and let readers and writers not wait on a full scan. Source fetched: https://www.sqlite.org/wal.html : "since there is only one WAL file, there can only be one writer at a time." and "writers and readers can run at the same time." Emulated: one writer, short work in it. Not emulated: WAL itself.
- A stat/hash note beside the data so a full re-read is skipped, as Git does with its index. Source fetched: https://git-scm.com/docs/index-format : the index entry keeps "This is the on-disk size from stat(2)" and the stat times. Not emulated: we compare a content hash of the checked part, not mtime, so a same size edit is still caught.
- Lossless archive: rotated logs keep every line (logrotate man page, unfetched). Emulated as a test, not as code.
- Dirty worktree: Zuul gives each job a clean checkout (https://zuul-ci.org/docs/zuul/latest/gating.html, fetched by the earlier auditor, not fetched by me). Not emulated here: umwayi keeps a failed try's work on purpose.

## Open questions

- E36-10: decide whether a failed builder's uncommitted work is committed to the task branch as a WIP commit before the next try. That removes `outside-N` patches but changes `goalrun.py` and the record of a try. Exact queue row text: "Q: commit the uncommitted files of a failed builder step to the task branch as one WIP commit at the end of the try, so the next try starts clean and no outside patch is made; test: worktree clean after a failed builder step; files umwayi/goalrun.py, goalworktree.py".
- E36-34: live check. The next Modal run must show no `logbook_busy` line, or, if a hold passes 5 s, the line `logbook: the lock was held N.N s by STEP` which names the step. If it still shows with short holds, the cause is the Volume and the row is: "Q: measure Volume fsync latency of the logbook write on Modal".
- `judgelog` prints the run time as the lock wait. A wording fix (`LINE_LOGBOOK_BUSY`) is pinned by tests and was not changed here.
