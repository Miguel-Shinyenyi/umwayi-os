# Research G-0697a: stale test pins and two missed call sites (final auditor of hub/g0693-int)

## Purpose

The final auditor proved four faults on the merged branch. A test hung, two fakes lacked a method, and the combined pull request texts never showed the story fallback. This note says what changed and why.

## Current state

- `tests/test_g0690h_overrun_and_shards.py` looped `while not goalrun.task_cap_crossed(OPEN, ...)`. Since G-0694a `task_cap_crossed` and `fix_cap_crossed` return False in both modes (umwayi/goalrun.py, the two functions after `_say_sweep`), so the loop never ended.
- `_Run.check_start` calls `say_sweep` (umwayi/goalrun.py, G-0696a). The fake `_Run` of tests/test_g0679c_close.py and the namespace of tests/test_g0686c_start_publish.py had no such member.
- `goalcombine.combine_text` (umwayi/goalcombine.py) and `goalbranch.pr_text` (umwayi/goalbranch.py) called `goalpr.pr_text` without `story_fallback` and `source_note`. The per task path (`goalpr.py`, the publish call) passes `story_fallback_used` and `source_note_used`.
- Scan: every test module that names `task_cap_crossed`, `fix_cap_crossed`, `task_budget_spent`, `900 s`, `MIN_BUILD_START_S` or `say_sweep` was run one at a time.

## Decisions log

- Overrun tests: open mode never crosses or stops for a task or fix budget, with every loop bounded by a counter. The capped half is kept (`next_cap` stops at the budget). Source for a bounded retry loop in a test of a limit: [Kubernetes pod backoff and limits are bounded by design](https://kubernetes.io/docs/concepts/workloads/controllers/job/#pod-backoff-failure-policy).
- `say_sweep`: the fakes got the member, and `goalrun._say_sweep` falls back to a plain say, so a caller without the member cannot break a start. Same idea as duck typing: [Python glossary, duck-typing](https://docs.python.org/3/glossary.html#term-duck-typing).
- Combined texts: both now pass the two flags, read from the same event log helpers as the task path. One path, one set of facts.

## Open questions

- None.
