# Research for G-0677u (honest labels and quieter draw lines)

## Purpose

Modal run e2e32 printed a slow start as a usage limit, named exit 2 for a helper that exited 3, repeated seven identical skip lines per draw, repeated the seat block in every pass, left Cursor and Grok out of the Helpers line, and never drew the Claude Code builder again after one good run. Each fix copies a proven pattern. Automation first: each case recovers by itself and says one fixed line. The search used the free `deploy.websearch` tool; four items were stored with `umwayi/research.py` append (topic `log noise draw rotation`) in a temporary store.

## Current state

| Problem | Choice | Sources (https) | Verdict |
| --- | --- | --- | --- |
| Identical lines repeated (seven skip lines per draw, the seat block in every pass) | One line per reason with the names grouped, and a line already said in the slice is not said again unless its state changed. The seat memory is a small file keyed by the slice, because the loops and the panel are separate programs | https://www.mdmhost.com/guides/journald-rate-limit-suppressed-messages and https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-commands | Confirms. journald drops repeated lines and says one suppression line; a CI log groups repeated output in one entry |
| A helper that succeeded is never drawn again (busy helper sorts last for ever) | Aging: a helper that last held a seat of the kind six or more seats ago goes first, once per helper and kind, with one fixed line. The reserve rule and the usage limits stay | https://www.kernel.org/doc/html/latest/scheduler/sched-design-CFS.html | Confirms. A fair scheduler always runs the task that ran least so far, so no task waits for ever |
| A slow start shown as a usage limit | The mark file stays shared, the true word is read from the slow start file and kept in the seat line and the revote line | none needed: it is a label bug of our own | Fixed by reading the second file |
| `exit_2` for a helper exit 3 | The helper's real code is kept in the mark and named once in the seat line | none needed | The word `exit_2` is the fixed word of umwayi's own exit; the real code is now beside it |

## Decisions log

- 2026-12-25 (G-0677u): `roleseats.skip_lines` gives one line for each reason (`Draw: A, B skipped: REASON`); one name gives the old text. `panelstep` passes `once=True`, so a line is said once per slice process.
- 2026-12-25 (G-0677u): the timeout skip reads `Draw: skipped N builders: their timeout is under the M min this goal needs (names)`. The old words said the builders had timed out. Pins in `tests/test_g0599_timeout_fit.py` and `tests/test_g0614_draw_lines.py` changed on purpose.
- 2026-12-25 (G-0677u): `shadow.seat_words` has the word `slow_start`; `panelstep._revote_line` has its own line for a slow start. The slow start mark is still written to the usage limit file, so the helper stays out for one hour.
- 2026-12-25 (G-0677u): `roleseats.mark_not_ready` keeps the real exit code (`code`) of an `exit_2` mark; the seat line reads `exit_2 (the helper exited with code 3)`. The `(exit 2)` that `agents.py` prints after `exited with code 1` is umwayi's own exit and is parsed by `refusalnote`; it is not changed (159 uses in tests).
- 2026-12-25 (G-0677u): the seat lines are said once per slice (`.umwayi/seat-said.json`, keyed by the slice stamp) and through `shadow.SAY`. `Driver.panel_steps` sets `SAY` and tags every `Panel` line with `[project]`.
- 2026-12-25 (G-0677u): `container.helper_versions` also reads `agent` (Cursor), `grok` and `hermes`; Cursor and Grok are named `not found` when missing.
- 2026-12-25 (G-0677u): `roleseats.aged` and `roleseats.lru`: aging at `STARVE_TICKS = 6` seats. Tester runs of u-vibe were already counted under the agent: the draw count of e2e32 (`tester vibe 3`) counted drawn seats, and the goals that drew it failed before any tester ran. No change in `agentresults`; a test pins it.

## Open questions

- Is six seats the right wait before aging? It is a guess from one run.
- Not verified on a Modal run.
