# Research G-0684d: closing the rows the final audit of PR 568 graded PARTIAL or thin

## Purpose

The final auditor of PR 568 (ledger9, 2026-12-26) found one false claim (RC-07), one untimed line source (N7-C5, RA-7, RC-19), five weak pins and one rule that was prose only (F-6). This file says what each fix copies and what is left.

## Current state

| Row | Fix | Proven system | Source |
| --- | --- | --- | --- |
| RC-07 | A judge ask the run lock refused is kept in the slice file (`judgeslice.refuse`, key `refused`). The next vote of that judge in the slice asks again, once, with one line (`judgelog.LINE_LOCK_REASKED`). A slice end line says it was not re-asked (`judgelog.unasked_lines`, said from `deploy/driver.py` beside `counts_line`). | client-go workqueue: a failed item is requeued with a count and then forgotten, so a retry is bounded | https://pkg.go.dev/k8s.io/client-go@v0.18.4/util/workqueue |
| N7-C5, RA-7, RC-19 | `gapfeed.say` writes `YYYY-MM-DDTHH:MM:SSZ line` (`gapfeed.stamped`). `umwayi/` does not import `deploy`, so the stamp is written in `umwayi/gapfeed.py`, in the format of `deploy/shadow.py` `_stamped_print`. A line that has a time keeps it. | RFC 5424 syslog: every line carries an RFC 3339 time | https://datatracker.ietf.org/doc/html/rfc5424 |
| F-6 | `deploy/absorb.py` `draft_text` lists, first in the Refactor module, `- task: Pin the current behaviour of FILE with tests before any change` for each file that is both big and has no test (at most `PIN_MAX` = 5, biggest first). | Characterization tests (Feathers): pin what the code does now, then refactor | https://www.infoq.com/news/2007/03/characterization-testing |
| N7-B4, RB-15, RB-23, RB-26, RB-29 | Pins run the behaviour: `goal.plan_not_started_line` (new small function, same text), `judgeprime.before_vote` with a fake turn, `flow_counts` with a line for failed goals (`Failed goals: N with a fix try ready, M with all 3 fix tries used`), `gapfeed.take` keeps one record per wait, one answer then one `goalloop.run_loop` pass. | Characterization tests as above | https://www.infoq.com/news/2007/03/characterization-testing |

Tests: `tests/test_g0684d_closing.py`. Two older tests changed: `tests/test_g0681b_owner.py` (source text search replaced by a call) and `tests/test_g0681d_judges.py` (a comment that points to the new behaviour test).

## Decisions log

- 2026-12-26 RC-07: the re-ask is the judge's next ask of the slice, flagged by one line. It is not a new vote. The mark is used up when taken, so there is no loop.
- 2026-12-26 N7-C5: only the time is added, as in `_stamped_print`. No project tag, because `gapfeed` has no project id. The driver relays lines and keeps a time that is already there (`deploy/driver.py` `_stamped`).
- 2026-12-26 F-6: the pin tasks are lines of the draft module. The grow pass reads the module text, so the guide sees them first. The rest of `absorb.py` is not refactored.
- 2026-12-26 RB-26: read as one record per goal, task and reason, and one word per record, whatever the number of passes.

### Bare prints left as they were

`umwayi/goalpr.py:1019` (advice line), `umwayi/orient.py:660` (a dry run notice), `umwayi/goal.py:147` and `umwayi/up.py:131` (default printers of a command run by hand), `deploy/notify.py:259` (notify stamps its own lines), `deploy/modal_app.py:78` (a suite result for a person), `deploy/modal_projects.py` prints (commands run by hand). The driver stamps every relayed line (`deploy/driver.py:246`), and `deploy/maingoal.py`, `deploy/seedgoal.py` and `deploy/first_goal.py` take `out` from the driver in a run.

## Open questions

- Should `gapfeed.say` carry the project tag too? The driver adds it when it relays the line.
- The RC-15 driver order pin is builder H's (G-0681c row), not changed here.
