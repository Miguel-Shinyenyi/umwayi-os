# Research G-0698b: the loop prints its remaining stops, the start floor and the UU of each run

## Purpose

The owner ordered open budget mode: no limit stops a task, a fix try or a start. The guide (G-0399 asks 1 and 4, Q-1408) asks that the owner can still see spend as it happens and read a cost per task from the log. This note says what the loop prints and where the numbers come from.

## Current state

- Open mode is `budget.limited(u)` False (umwayi/budget.py, `limited`). The stops that remain are the per run cap (`units.limits["per_run"]`), the day cap (`units.limits["per_day"]`), the Bedrock 5 percent credit stop (`bedrockgate.STOP_PERCENT`, `bedrockgate.status`) and the proxy call caps (`RUN_CALLS`, `SLICE_CALLS` in deploy/bedrockproxy.py).
- The start floor is `goalloop.start_floor()`: 420 s (`MIN_BUILD_START_S`) or the median of the runs of the slice, never below `ADAPT_FLOOR_S` (120 s). `build_may_start` refuses when fewer seconds than the floor are left.
- Before this change no line named these stops, no loop line carried a UU total, and the run end line had no UU. The ledger holds micros per run (`Settle.micros`); goalrun counts them per role at `collect_child` (`self.spent[role]`).

## Decisions log

- New module `umwayi/loopspend.py` holds the three texts; no number is written in it. Each number is read at the time: `units.load` for the two caps, `bedrockgate` for the stop and the credits left, `start_floor()` for the floor.
- Proxy caps: `umwayi/` imports no `deploy`, so the driver sets `UMWAYI_PROXY_CAPS` from `deploy/bedrockproxy.py` (`deploy/driver.py`, `_start`). Without it the line says the caps are not named.
- Slice start line (`goalloop._limits_line`): one line, once per loop run and once per slice (`saidmemo.once`).
- Every `Loop:` line of a driver slice ends with ` [UU slice N, day M]`. It is added at the output of the loop context (`goalloop._with_spend_tail`), after the loop compared the raw line, so a changing total never makes a line print again. A plain run (no `UMWAYI_SLICE_ID`) keeps its bytes. The ledger parse is cached on the logbook size and time.
- Q-1408: `goalrun.collect_child` calls `loopspend.note_run(role, run id, UU)`. The run end line gets ` Spent N UU: builder RUNID 5 UU, tester RUNID 2 UU.` appended to the existing line. A fix try has no loop end line, so it gets one new line, `Loop: fix try N of goal G task T ended. Spent ...`.
- Ask 4 test: `tests/test_g0698b_spend_lines.py` drives `build_may_start` with a median of 20 s and 119 s and 120 s left. The floor guard already held; the test pins it. It passes on old code by design.
- Sources (proven systems, named from known documentation, not fetched live in this run): Slurm prints job accounting per job with `sacct` [https://slurm.schedmd.com/sacct.html](https://slurm.schedmd.com/sacct.html); Kubernetes lists the quotas that still apply with `kubectl describe quota` [https://kubernetes.io/docs/concepts/policy/resource-quotas/](https://kubernetes.io/docs/concepts/policy/resource-quotas/).

## Open questions

- The per agent and per platform day limits are not in the line: only `per_day`. Say if the line should name them too.
- The day total is used plus reserved UU of the ledger day; the proxy spend not yet in the ledger is not added.
