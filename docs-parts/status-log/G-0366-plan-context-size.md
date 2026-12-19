date: 2026-12-20
pr: none
what: a task context over 200 KB is trimmed once before the guide is asked again (G-0366)
tests: tests/test_g0366_plan_context_size.py

On the first planning goal on Modal (G-M0004), the guide named three large test files in the context of task 1. The total was 242 KB and the limit is 200 KB, so umwayi asked the guide a second time, which used the whole plan budget. The check lives in `goalpacket.parse_plan`. It is on the files the guide names, not on a prompt that umwayi builds. This change drops, largest first, the context entries that the task also lists in its own files, only while the context is over the limit and never the last entry. It prints one fixed line with the sizes. A total that still does not fit is refused as before, and the second ask stays as the fallback. The limit does not move. The `defines:` and "a file the task does not list" lines are judge facts and are unchanged. Queue row: the plan context size gap found on 2026-12-19.
