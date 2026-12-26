# Research G-0696a: story lines, blocked line, research count, repeated lines (e2e35)

## Purpose

Run e2e35 (shadow mode, no person) showed a story line that readers took for a refusal with no fallback, a blocked tool line with no builder, a research count above the daily cap, and the same lines at every pass. This note says which are bugs and what changed.

## Current state

- S2-03. The four lines (log 1245, 1252, 1334, 1623) are `goalpr.STORY_ONE_ADVICE`, said by `story_check` through `goalpr.story_advice` (umwayi/goalrun.py, the branch after the refusal branch). A refusal says "The task goes to a fix try with a fresh builder" and writes a `story_refused` event; none of the four lines has that suffix. The task went on to review. The fixed story after two refusals (`STORY_REFUSALS_MAX`, `story_check`) was never due. Not a bug. The advice line did read like a refusal, so it now ends with "This is advice only".
- S2-04. `goal._fix_blocked_line` named the builder and platform only for the "no rule matched" forms. The named-rule form (log 1569) used no `by`. Fixed in umwayi/goal.py.
- S2-08. `research 24` in `say_builder_context` is `len(research.load(root))`, the items in the store. The cap `DAY_TOPIC_CAP` (umwayi/research.py) counts topics in `caps.json`. An item is one source of a topic, so 24 items can be 3 topics. Not a breach. The line now says "stored item(s)".
- S3-04, S3-17. Repeats that remained after G-0694b: `Panel: 0 votes this slice` (a per Driver memory), `CI waits ... not finished` (two loop processes, each with its own first look, 5 s apart), the worktree sweep line, `[self] [self]` (a line tagged by its maker and tagged again), and `did not start` after a `starts next` line that the run's first output had released. `Vote skipped` and `Gap not queued` were fixed in G-0694b/e. The two lines `Answered by the panel` and `Panel (shadow mode, no user)` are two facts (the rule answer, the routing), not a repeat. `Fix try 1 of 3 starts` twice (1465, 1513) follows a record failure and is a real second start.
- S3-16. The sweep (`goalrun.free_worktrees`) gives back only clean trees at the branch tip, or saves dirty work beside the task file, and never deletes a branch. Eight sweeps in 15 minutes came from nine or more tasks against eight slots, and the existing back off (2, 4, 8 passes) already bounds the retries. No state is lost; the churn is the cap working. Only the noise was a fault.
- S3-20. `Session store: saved 3 changed, 125 unchanged` counts changed units. The 17 MB opencode store grew between saves (17288 KB, then 17484 KB), so it is a changed unit. The agy store (42 MB) exists because agy ran earlier in the run. Not a bug; the cost is clock.

## Decisions log

- S2-03: no code fault; the advice line says it is advice. Source for one fixed line per event kind with a cause: [Kubernetes events API](https://github.com/easeway/kubernetes/blob/v1.6.0-alpha.0/docs/design/event_compression.md).
- S2-04: one rule, one form: the blocked line always names builder and platform when they are known (umwayi/goal.py `_fix_blocked_line`). Pins of tests/goal/test_g0542_blocked_line.py updated for it. Same source as above: an event names its object.
- S2-08: wording only, "stored item(s)". Same source (counts of events are not counts of objects).
- S3-04, S3-17: repeats go through `saidmemo.once`, a memory shared by the processes of a slice, as client-go compresses identical events into one with a count ([event compression](https://github.com/easeway/kubernetes/blob/v1.6.0-alpha.0/docs/design/event_compression.md)). `Panel: N votes` (deploy/driver.py `_say_votes`), CI pending (umwayi/goalci.py), the sweep line, and a double tag collapsed in `logline.tagged`. A plain run, with no `UMWAYI_SLICE_ID`, keeps every line.
- S3-17 start line: when the run's first output already released `starts next`, the later line reads "did not start after all (the start line above began no run)". The race of two lanes for one task lock is not removed; the lock is the guard and it held.
- S3-16: said once with the same memo; no new bound on the sweep, because the evidence shows no lost state and the back off exists.
- S3-20: no change.

## Open questions

- Line 1649 of the log has no `[self]` tag and no stamp form `Gap not queued ...` (a printer that is not `_tagged_print`). Not found in this task.
- Two lanes still pick the same task at the same second. A claim before the pick would remove it. Owner decision: is the wording fix enough?
- Whether the 120b aider builder routes to the 20b model (proxy shows only 20b calls) was not looked at; it is not one of these ids.
