# Research for G-0677s (RB5 goal creation one row per pass, FLOW 8 absorb with no README)

## Purpose

In e2e 32 goal creation made 2 goals in 9 minutes while 12 gap rows waited, and absorb of an existing project started only when a README.md existed. Both choices below were searched with the free tool (`python3 -m deploy.websearch`) and stored with `umwayi/research.py append` into a temporary store. Nothing here comes from memory.

## Current state

| Row | Choice | Source (https) | What was taken |
| --- | --- | --- | --- |
| RB5 | Several rows are taken in one pass, rows that share a file never together | https://viveksb.dev/notes/2026/03/kubernetes-workqueue-concurrent-reconciling/ | Controller workers process different resources in parallel, and one resource is never held by two workers. A row's files are its key: `umwayi/rowpass.py` `batch` skips a row that shares a file with one already taken. |
| RB5 | The cap is the plan lane's own limit, no new rate limit | https://www.golinuxcloud.com/controller-runtime-performance-tuning/ | More workers need independent work and a budget, or throttling follows. `batch` takes the cap from the caller (`goalloop._max_ready_plans`), and `run_batch` bounds the pool at it. |
| RB5 | One fixed line per pass with the counts | https://alivedise.github.io/backend-engineering-essentials/concurrency/producer-consumer-and-worker-pool-patterns | A bounded queue with a fixed pool gives flow control and predictable throughput; the pass line `Goal creation pass: took N row(s), M waiting.` shows the queue depth. |
| FLOW 8 | No README: the file tree and code map are the context | Same code map as the README case (`umwayi/codemap.py`) | `absorb.due` is true for a README or for code files, and `main-goal.md` or a draft already there means nothing is due. |

## Decisions log

- 2026-12-25 (G-0677s): the batch and its pass line are built and tested in `umwayi/rowpass.py`. The planning call itself stays in `umwayi/goal.py` and `umwayi/goalloop.py` (owned by other builders in this run), and the plan lock `.umwayi/goal.plan.lock` (G-0120) allows one planning run per root. The wiring needs a change there and is not made here.
- 2026-12-25 (G-0677s): `absorb.due` is the one test of "absorb now". `deploy/driver.py` `shadow_flow` still tests README.md itself and must call `absorb.absorb_if_due` instead (a guarded p file, not changed here).

## Open questions

- Should the plan lock become one lock per goal id so planning runs can overlap, or should one planning run take several rows? The first changes G-0120.
