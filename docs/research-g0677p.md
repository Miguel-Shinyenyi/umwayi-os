# Research for G-0677p (silent judges, waits and the draw)

## Purpose

Modal run e2e32 showed judges ending exit 3 with 0 chars (`Another umwayi run holds the run lock`), a fault where only one helper was ready, and a draw that handed out agents that could not start. Each fix copies a proven pattern. Automation first: every case recovers by itself, with one fixed log line, and a refusal that umwayi caused itself never cools, marks or skips a helper. The search used the free `deploy.websearch` tool; the items were stored with `umwayi/research.py` append (topic `judge lock`) in a temporary store.

## Current state

| Problem | Choice | Sources (https) | Verdict |
| --- | --- | --- | --- |
| Judges refused for the run lock (exit 3, 0 chars) | A read only ask takes the root run lock shared; a builder or writer stays exclusive. Readers are isolated from writers (bulkhead) and coordinate through a shared lease | https://learn.microsoft.com/en-us/azure/architecture/patterns/bulkhead and https://kubernetes.io/docs/concepts/architecture/leases/ | Confirms. Many readers may go together; one holder is for the role that changes state |
| A lock refusal that still happens | One more start after a short wait with jitter (5 to 10 s), one fixed line, no verdict and no mark | https://aws.amazon.com/blogs/architecture/exponential-backoff-and-jitter/ and https://www.sevydevy.com/learn/retry-backoff-jitter | Confirms. Retry only errors that can pass, and add randomness so two judges do not retry at the same moment |
| A refusal cools a helper (`exit_2`, `not drawn`) | A lock refusal is not a failure of the helper: no readiness mark, and an earlier real verdict is kept | https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier | Confirms. A host is ejected on real failures it caused (consecutive 5xx), never for a refusal made by the caller |
| One helper ready is a fault | `PanelWait`: one fixed line `the panel waits: only N helper(s) ready (names)`, no fault; the next slice looks again | https://www.golinuxcloud.com/kubernetes-reconcile-loop-explained/ | Confirms. A level triggered loop reads the current state again and waits when it is not yet as wanted |
| The draw hands out an agent whose check failed, or one out of usage | The refusal `agent check NAME did not pass` marks NAME for 10 minutes and ends the tester tries for that builder; a reserve that is marked out does not sit in | https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier and https://learn.microsoft.com/en-us/azure/architecture/patterns/bulkhead | Confirms. A circuit breaker stops calls to a failing party and tries again after a time |

## Decisions log

- 2026-12-25 (G-0677p): `umwayi/agents.py` takes the root run lock shared for a run of mode RUN with `UMWAYI_READ_RUN=1` and an agent with no `writes`. `deploy/shadow.py` `_proc` sets that word for every judge ask. A run without it stays exclusive (the pin `test_a_plain_agent_run_does_not_start_beside_a_goal_helper` stands). The worktree lock is never taken shared by this path.
- 2026-12-25 (G-0677p): `shadow._proc` starts a lock refusal once more after 5 to 10 s and prints `Panel judge NAME: the run lock was busy, so it is started once more ...`. Refused twice, `_agent_run` notes the class `lock_busy`; `judgelog` prints one line, counts no bad run, writes no readiness mark and keeps an earlier real verdict of that judge.
- 2026-12-25 (G-0677p): `panel.PanelWait` (a `PanelError`) is raised when fewer than two helpers can judge; `deploy/driver.py` says `the panel waits: only N helper(s) ready (names)` and no fault.
- 2026-12-25 (G-0677p): `panelstep` reads `agent check NAME did not pass` from the approval lines, marks NAME (`exit_2`, 10 minutes), says `Draw: NAME skipped: ...` and stops the tester tries for a failed builder. `shadow.reseat_next` leaves out an agent with a readiness mark or a usage limit.
- 2026-12-25 (G-0677p): a plan accept refused for no research is printed as `NAME none (no research, counted as none)` in the vote line.

## Open questions

- Seat reasons: a slow start is written to the same file as a usage limit, so the seat word reads `usage_limit`. Not changed here.
- Not verified on a Modal run.
