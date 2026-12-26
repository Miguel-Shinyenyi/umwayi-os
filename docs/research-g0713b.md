# Research: main thread writes and the lane order (G-0713b, Y2)

## Purpose

e2e39 showed a panel approval refused in a worker thread (E39-36), the lock holder never named (E39-38), a busy judge counted unclear (E39-44),
plans that waited behind 13 queue rows (E39-37) and a phases line that mislabelled the review lane (E39-41). This file records what was copied.

## Current state

- Source, fetched 2026-12-27: https://docs.python.org/3/library/signal.html. Quoted: "Python signal handlers are always executed in the main Python
  thread of the main interpreter, even if the signal was received in another thread." and "only the main thread of the main interpreter is allowed
  to set a new signal handler." That is why `logbook._held_off` refuses a write from any other thread.
- Emulated: the single owner thread (an actor or event loop owns the resource; workers send it a call and wait for the answer). `votepool.run`
  keeps the model asks in the pool, and a logbook write of a worker is handed to the main thread (`logbook.MAIN_HOP`), which serves the calls
  while it waits for the pool. Order of the writes is the order of the calls; an error goes back to the job that asked.
- Not emulated: a general work queue for every module. Only `logbook.append` and `append_with` hand over.
- Flow: panel step after the loops (plans first, then queue rows). The step made automatic: the approval of a plan voted beside another plan.
- E39-37: a plan voted in a round that still has no vote row goes again before the next queue row, at most `LANE_PLAN_ROUNDS` (2) rounds, then the
  queue is voted as before (a bounded retry, as a scheduler retries a failed job before the queue goes on).
- E39-38: `_command_word` gives the subcommand; `shadow.LOGBOOK_HOLDER` reads `, command WORD`; a child's hold line on its error stream is said
  into the run log (`shadow._say_hold`). E39-44: `busy` is a result word, no fault. E39-41: `review lane (whole lane, N s)`.
- Guard file touched: `umwayi/logbook.py` (the hook `MAIN_HOP`, 2 lines in `append` and `append_with`, and `_command_word`).
- Check: `tests/test_g0713b_main_thread.py`.

## Decisions log

- The write is done during the pool, on the main thread, not after it: the approval needs its own result inside the vote.
- `votepool.run` hands over only when called from the main thread; from another thread nothing changes.

## Open questions

- Other writers that may run in a worker (`logbook.seal`, `recover_torn_tail`) do not hand over; none is called from a vote.
