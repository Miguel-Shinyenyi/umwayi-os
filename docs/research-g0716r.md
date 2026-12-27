# Research G-0716r: open rows of the live run e2e42

## Purpose

Close E42-04, E42-09, E42-01, Q-1641 and the lost settle of E42-03. Where in the flow: panel chat -> main goal -> modules -> goals -> tasks. Items 1, 4 and 5 sit at the task run (a fix try, a builder run, the settle). Item 2 sits at goal creation (the plan lane). Item 3 sits at the panel draw. Each fix removes a stop that the loop could not clear by itself.

## Current state


| Item | Cause found | Fix |
|---|---|---|
| E42-04 | A task found satisfied had used its free tries (`SATISFIED_FREE`, `ALREADY_DONE_FREE`), so the third already_done try counted and ended in `fix_cap`. | `_Run.satisfied_on_main`: every listed file is in main, no check failed, the claim is trusted. Then no bound applies and the loop's `close_satisfied` closes the task as merged (observed). The checks must really have run: `satisfied_without_change` still requires at least one passing check. A claim with files only on the branch counts as before. |
| E42-09 | `step_rules` ended the plan with the word `unlogged` and dropped the logbook failure. | The reason of the decision travels in `Outcome.note`; `goal start` prints `Refused plan of goal G: the rules check of the plan start could not be logged: ...`. |
| E42-01 | The judge draw knew only the one hour mark. | `agentresults.slow_starts` counts judge slow starts over the file; `shadow.rank_judges` orders by that count, read only rows first, and gives such an agent the newest seat tick so it sits last inside its helper. |
| Q-1641 | The 413 was read only in `end_on_proxy_body`. In e2e42 the run ended on a refused shell call first, so the cap was never learned and no `Aider fit` line printed. The repo map is already off (`--map-tokens 0`). | `_Run.learn_413`, called from `after_stop`: every run with a 413 line learns the cap (overshoot plus 8 KB) and prints the fit line, once per size and model. |
| E42-03 | A settle lost after the retry held the reserve in full. | The entry is kept in `.umwayi/settle-pending/` only for a busy lock (nothing was written) and an ended process; the next `_reserve` writes it at its tag (measured or declared) and prints which. |

## Decisions log

Each row above is built with a test that fails on a0d0a4fd. Live lines for the next Modal run: `Aider fit after the 413`, `settled late at the`, `Refused plan of goal ... could not be logged`, a task of the already_done kind closing with `closed as merged (observed)` and no `fix_cap`.

## Open questions


- A settle lost for a reason other than a busy lock still counts in full until `settle-lost`: a partial write cannot be excluded there.
- The slow start rank does not lengthen the mark with each repeat.

## Sources (fetched 2026-12-27)

- SQLite, Write-Ahead Logging, https://www.sqlite.org/wal.html. Quote: "If the last connection to a database crashed, then the first new connection to open the database will start a recovery process." Also: "there are some obscure cases where a query against a WAL-mode database can return SQLITE_BUSY, so applications should be prepared for that happenstance." Emulated: a settle that met a busy lock twice is kept in a journal file and written by the next start (`logwrite.keep_pending`, `agents._flush_settles`). Not emulated: SQLite replays the log inside the library; umwayi replays at the next run's reserve.
- Envoy, outlier detection, https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier. Quote: "An ejected host will automatically be brought back into service after the ejection time has been satisfied." Repeated ejections lengthen the time up to a maximum. Emulated: a judge cut for `slow_start` is ranked after its helper's other agents, more so for each recorded slow start (`shadow.rank_judges`). Not emulated: Envoy lengthens the ejection time; umwayi keeps the one hour mark and changes the draw order.
- Kubernetes Job backoffLimit: unfetched, named from memory; it is the model of `ALREADY_DONE_FREE` and needs no new claim here.
