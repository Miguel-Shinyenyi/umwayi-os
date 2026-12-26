# Research G-0686e: log lines of e2e34

## Purpose

Fix the log lines of the Modal run e2e34 that were repeated, untimed, untagged, contradicting, cut off, or told a person to act in shadow mode. One mechanism where possible. Ids: R1-01, R1-07, R1-10, R1-11, R1-12, R1-14, R1-18, R1-27, R1-28, R2-10, R2-11, R2-12, R2-13, R2-22, R2-30, R2-32, R3-08, R3-15, R3-16, R3-18, R3-19.

## Current state

- Four forms of the project tag existed: `project self:` (the container), `Project self:` (the driver's panel steps), `[self]` (the loops) and none. Container lines and credential proxy lines carried no time (`deploy/container.py` `out=print`, `deploy/bedrockproxy.py` stderr write).
- `umwayi/saidmemo.py` keeps a per-slice memory but only `goalloop` used it; `goal.py` order lines, report blocks and `goalrun._say_open_pass` printed at every start.
- `signin_report` lines were printed again after the login files were installed (`deploy/container.py` run_slice, second report loop).
- `settle_notes` compared against the run ids one loop saw at its start, so a run another loop settled looked new to each loop.
- `last_line_words` replaced `/` by a space and cut by slice.

## Decisions log

- D1 One line form. New `umwayi/logline.py` (`tagged`, `proxy_form`, `cut_words`). The driver default printer, the container default printer and the proxy default log use it. A test collector passed as `out` is untouched, so no pin moved. Proven system: a CI log line is time, job, message. Source: https://docs.github.com/en/actions/monitoring-and-troubleshooting-workflows/using-workflow-run-logs (cited, not fetched here).
- D2 Say once, count the rest. `saidmemo.gate` and `saidmemo.once` (a driver slice only, so a plain run keeps its bytes) with a `(the same line was left out N times)` suffix after 1800 s. Used for order lines, the open mode budget line, report blocks of a goal, the plan lane line, settle notes. Source: https://www.freedesktop.org/software/systemd/man/latest/journald.conf.html (rate limiting suppresses repeats and reports a count).
- D3 Shadow mode has no owner words: fix try, boot advice, summary and run end lines say the panel; the answer prints the queue line and one allowance line. A pending allowance no longer prints an earlier one or "stops at once".
- D4 `(over)` in open mode only above the per-run cap.
- D5 Session store: each unit named once, the cap line only when the waiting set changes, a "saved now" line, a line for a single unit larger than the pass cap.
- D6 Cut at a word with `...`; the log line keeps `/`; the stored refusal word (`_LAST_OK`, pinned) does not.
- D7 Backups made in earlier slices are counted in one line, not named (R1-10).
- D8 The early and late sign in reports print a line once; the 402 helper has one line, which names the draw.

## Open questions

- R1-27: the 1000 UU held as unknown by two Bedrock rows is not measured. The proxy usage file holds bytes per run word, but it sits in a root only folder the project user cannot read, so `agents._bedrock_report` cannot use it. A fix needs the proxy to write the run total where the run can read it. Not done.
- R2-10: a fix try that is not counted (`check_unclear`) can still be followed by a rerun that stops for the task budget. Only the contradicting lines were fixed.
- R1-01: the double print of the first report is fixed by line identity; no test drives `run_slice` end to end.
- Dedupe memory keys are per slice id; two slices share nothing by design.
