# Research G-0697b: races of the parallel votes, vote faults, silent retry skips, proxy line

## Purpose

Fix what the final auditor proved after builder UU ran the votes of one pass side by side (`deploy/votepool.py`, `UMWAYI_VOTE_PARALLEL`, default 2): a shared outcome dict, an unlocked research id, an unlocked cache count, buffered and skipped bookkeeping, and two silent log gaps (Q-1403, Q-1407).

## Current state

- `deploy/shadow.py` `_LAST` was one process-wide dict. `judgelog._call` forgets it, runs the helper and reads it again, so two parallel judges read each other's outcome (limit swap, retry, bench).
- `umwayi/research.py` `append` read the store, took max id + 1 and wrote, unlocked. `note_topic` read the day's topics and rewrote the file, unlocked.
- `deploy/judgecache.py` `get_accept` and `peek` saved `_REUSED[0]`, called `get`, and restored it, outside `_LOCK`; `get` added one outside it too.
- `deploy/votepool.py` held each job's lines until that job's turn and raised the first fault after all jobs. `deploy/driver.py` (answer and plan batches) then skipped the `done` count and the `later` list.
- `_retry_failed` (`umwayi/goalloop.py`) skipped a failed task with no line when the fix cap was used, when the try for that count was already asked, or when it waited on a busy key. G-M0065 in e2e35 showed no start and no reason.
- Q-1407: `deploy/bedrockproxy.py` `call_done` counts 200 calls per model id (`_fold["calls"][model]`) and `flush_summary` prints `model count` pairs, first five only. The e2e35 line (log line 1707) names `openai.gpt-oss-20b-1:0 23`. The `u-bedrock-aider-gptoss120b` builder ran at log lines 1294 to 1340 (exit 0, no commit, 99 s). No non-200 proxy line exists for it either. So the 120b run reached the proxy with no call: the line is per model and correct. Not a bug in the line. The open point is why the 120b aider run made no call (the aider header shows an empty `Model:`).

## Decisions log

1. Outcome per thread: `_LAST` is a `threading.local` wrapper (`deploy/shadow.py` `_PerThread`). Each judge thread reads what its own run wrote. Source: Python `threading.local` (one value per thread), https://docs.python.org/3/library/threading.html#thread-local-data.
2. Research store: one `threading.RLock` plus `fcntl.flock` on `.store.lock` in the store folder, held over read, choose and write (`umwayi/research.py` `_store_lock`). `fcntl` is already used in `umwayi/budget.py` and `umwayi/decisions.py`, so `umwayi/` gains no new kind of import. Source: flock(2), advisory exclusive lock, https://man7.org/linux/man-pages/man2/flock.2.html.
3. Cache count: save, `get` and restore sit in `_LOCK` (re-entrant), and the `+= 1` in `get` too.
4. Vote pool: the first unfinished job prints at once; later jobs keep lines until every earlier job has ended, then print in ask order. A fault gives `votepool.FAULT` and, with a `faults` list, is not raised. The driver says one fixed line (`LINE_VOTE_FAULT`, type name only), keeps the counts and the `later` list and goes on. Method: an ordered log of parallel jobs, as in a CI build log, https://docs.python.org/3/library/concurrent.futures.html#threadpoolexecutor.
5. Q-1403: `_retry_failed` says one fixed line per task and reason through `note_once` (said once per run and shared through `saidmemo`).
6. Q-1407: no change to the count. A sixth and later model is now named by its count ("and N more model(s) with M call(s)") and not dropped.

## Open questions

- Why did the 120b aider run (e2e35, `u-bedrock-aider-gptoss120b`) make no proxy call? The aider header shows `Model:` empty. Not decided here: it needs the aider config of that seat on the Modal volume.
- `tests.test_g0476_panel_order` `test_four_needs_you_rows_get_their_turn_before_the_plan_and_the_queue` fails on the base branch as well as here (answer order G-0002 before G-0004). It is outside this change. Likely the parallel answers (UU) record events in finish order.
- The driver fault path is pinned by source checks only; a full driver run with a faulting vote was not built.
