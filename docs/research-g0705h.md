# Research g0705h: head of line blocking in the gap wait line, lane width

## Purpose
Close E37-02 (E36-16 seen again in e2e37): `Gap not queued ... 0 of 5 gap rows are open (held by none)` and `waits for a free gap row (0 of 5 open, held by none)` beside a refusal. Look into E36-17 (at most 2 goals build at once with 3 loops).

## Current state
- E37-02 cause: PR 574 made `gapfeed.is_full` False when no row holds a slot. The refusal came from `gapfeed.older_waiter`: an older wait that is never taken again, with fewer than `PASSES_BEFORE_PARK` (8) passes, held the line for every newer wait. `_unfed` aged a head only by pass count, and a head that no pass takes has a count that never grows. The lines then named a full table that was not full.
- Fixed in `umwayi/gapfeed.py`: `take` stamps `last` (the time of the latest pass). With no row holding a slot, a head not taken for `WAIT_STALE_S` (300 s, five passes of `PASS_S`) is skipped at once and dropped from the line (its record is not a deleted wait: it is fed when its own pass runs). A live head, taken a moment ago, still goes first. A refusal by an older wait now says `waits behind older G T (word), which is fed first; it is skipped when it is not taken again for 300 s.` (new `LINE_BEHIND`, `behind()`). `umwayi/goal.py` `_full_text` gives the wait line the same cause. `held by none` no longer stands beside a refusal.
- E36-17 finding (log e2e36, read only): the third loop was not idle. Loop build-3 ran G-M0077, G-M0091, G-M0094, G-M0067 one after the other, each 100 to 130 s, with gaps of 26 s or less. The ready goals that did not start waited on files of G-M0128 (`umwayi/gapfeed.py`, `umwayi/goalpacket.py`) and G-M0091 (`deploy/imagecmds.py`). That is a true file overlap, so two wide was the limit of disjoint work, and a build lane that fails fast hands its slot on quickly.
- Not built: the per lane line `Lane build-2: goal G task T started / ended (s)` and the fix try as a runnable item for a free lane. Both live in `umwayi/goalloop.py` (and `goalfiles.py`), which this lane must not edit (builder DF owns goalloop.py). Existing lines (G-0702c) already name the loop: `starts next. (loop build-N)` and `run ended after N s ... (loop build-N)`.

## Decisions log
- Skip, do not delete, a head of the line that does not come forward. Emulated: a message queue visibility timeout returns a message that its consumer did not handle in time (AWS SQS dead letter queues, https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html, unfetched). Kafka consumer group session timeout (unfetched) ends a stuck member the same way.
- Not emulated: a dead letter queue for the wait record. The record stays and is fed by its own pass.
- Existing tests `test_rb26_a_free_slot_is_kept_for_the_oldest_wait` (tests/test_g0681c_gaps.py) and `test_a_live_older_waiter_still_goes_first` (tests/test_g0694b_gap_waits.py) planted a head taken at clock 1000 and called it live. They now take it again at the real clock, so the head is live, as the rule needs.
- E36-17 sources: Zuul gating, https://zuul-ci.org/docs/zuul/latest/gating.html, "All of the changes are still independent." (fetched by the auditor, not again here). Bazel and make -j job server (unfetched).

## Open questions
- E36-17 queue row text: "Lane lines and the third lane: in umwayi/goalloop.py print `Lane build-N: goal G task T started` and `ended (S s)` for builds and fix tries; count a ready fix try as a runnable item for a free lane; fixture with 3 loops and 3 disjoint goals plus 3 failed goals asserts 3 start. Files: umwayi/goalloop.py, umwayi/goalfiles.py, deploy/driver.py, tests/test_g0672q*.py." Blocker: goalloop.py is edited by builder DF in this round.
- Live check for the next run: no `0 of 5 open, held by none` beside a refusal; either a row is queued or a `waits behind older` line appears.
