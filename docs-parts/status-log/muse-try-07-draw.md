date: 2026-12-16
pr: none
what: Muse Code try 7, step 17: drawing the queue from the vetted leaves
tests: python3 -m unittest tests.test_muse_try_07_draw

New umwayi/goaldraw.py draws the next queue rows: vetted leaves of the named module in forecast order, skipping queued ids and stopping at the limit, with depends not all done held back under the word depends. Rows carry the node id; queue_line adds the fixed [node NODE-ID] tail and node_of reads it back, and a queue round trip test proves the tail survives the queue writer. plan_limits returns the node area and checks as copies; refuse_plan names the first file outside the area with a fixed line and refuses dropped checks with a second fixed line. The plan parser wiring is not done: the committed purity test pins its imports, so the exact owner change is in the step report. Docs part 468 and this status part added; built with the project docs command.

It is like copying the next jobs off a vetted work plan onto cards: only signed off jobs move, in the order the plan runs them, each card stamped with its line number so the builder knows which line it came from.
