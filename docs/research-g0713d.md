# Research: words of the e2e39 log that told the reader something false (G-0713d)

## Purpose

Reader A and reader C of run e2e39 found lines that said the wrong thing: a wait for an owner in shadow mode, a cost list of reserves, a proxy summary
that hid refusals, a hand over cause that was always a usage limit, boot lines that contradicted each other, a halt line printed while a fix try ran,
a task budget with no word on open mode, a report state that hid the panel answer, and slice end counters that vanished at zero.

## Current state

- Source, fetched 2026-12-27: https://prometheus.io/docs/practices/instrumentation/ ("Avoid missing metrics"). Finding quoted: "To avoid this, export a
  default value such as `0` for any time series you know may exist in advance." Emulated: a counter that was checked and is zero is still said, in one
  line (`Proof lines not printed this slice: ...`), so a reader can tell "zero" from "forgotten". Not emulated: a printed line for each zero counter.
  `Amendments applied` is not named in that line: its own line already says `none`.
- Where it sits in the flow: the log lines of the loop, the panel and the slice end. No step is added; each line now states what the step did.
- Changes: `deploy/panelstep.py` (`WAIT_SHADOW`), `umwayi/budget.py` (`top_line`), `deploy/bedrockproxy.py` (413 count), `umwayi/handover.py` and
  `umwayi/goalrun.py` (`cause_words`), `deploy/container.py` (off helpers, panel sentence), `umwayi/goalloop.py` (`running_fix`), `umwayi/taskuu.py`
  (`open_mode`), `umwayi/goal.py` (`_state_word`), `deploy/driver.py` (`LINE_ZERO`). Check: `tests/test_g0713d_lines.py`.
- Live lines the next run must show: `The panel decides next.`; `Top N cost (settled): ... Reserve rows apart (...)`; `; N answered 413 (body over cap,
  largest body B bytes)`; `Hand over: X did not start;` after a re-draw; `Sign-in check: muse switched off`; `halted after the running fix try`;
  `In open mode this budget is not a limit`; `State: waiting (answered by the panel, ...)`; `Proof lines not printed this slice:`.

## Decisions log

- E39-16 (copilot only ever reserve) is a likely BUG, not changed. Proof by reading `deploy/shadow.py` (judges_for, about line 1197): the seats are marked
  in the order judge1, judge2, reserve, and `rolerotation.mark_used` gives each the next tick, so the reserve always holds the newest tick. The draw sorts
  by oldest tick first, so with exactly three helpers in the pool the order stays judge1, judge2, reserve for ever and the third helper never judges.
  `prefer_informed` (a judge without the main goal gives its seat to the reserve) pushes the same way for copilot. No failing test was built through the
  real draw, so no code was changed. A fix would mark the reserve first. It is queued as a task, not built here.
- E39-18 is fixed for muse (off by the owner), kimi and amp (off by default) and the panel sentence. Not fixed: hermes counted as working before the probe
  and `not known` after it (no status command; the count uses a session probe), and gemini counted as not signed in with no login line. Open.
- E39-20: the halt line says `halted after the running fix try` only when another lane holds the claim of the fix try (`running_fix`). A try that is
  running from an earlier pass of the same lane keeps the old words.
- E39-40: a try with two run ids and the same task, role, seconds, cause and reserve is one row. Two builder runs of one try with different UU stay two rows.
- E39-43: only the plan approval refusal at `panelstep.py` 1871 changed. The `shadow_not_enough` sentence still says owner outside shadow mode.

## Open questions

- Should the reserve be marked first, so a pool of three helpers rotates (E39-16)? Recommendation: yes, with a test through `shadow.judges_for`.
- Should hermes be counted as `not known` before the probe, like the check says (E39-18)?
