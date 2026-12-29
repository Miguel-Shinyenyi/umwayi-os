# Research n25: parking and reading order

## Purpose
Q-1905: gap rows were parked `gap_goal_halted` after about 10 minutes over 8 passes while the run only waited for CI of its own pull request (e2e55, Q-M0627, Q-M0628, Q-M0592). Q-1910: `goalfiles.order_map` made a goal that only reads a file wait for the goal that writes it (G-M0200 on G-M0203 for docs/enforce-audit-design.md; G-M0213 on G-M0211 for tests/goal/test_goal_loop.py).

## Current state
- A: `goal.park_stale_rows` skips the count for a pass in which a task is in review (fact from the logbook view, no network). `gapfeed.stale_wait` moves the row record to now, so the wait time is not counted. Line: `Gap rows wait with no count: ...`. Where in the flow: tasks built in parallel and merged in sequence; the one PR slot stays.
- B: a context file that is a doc or a test (`goalfiles.reference_only`) is no prerequisite; imports and code context still order. Line: `Order: goal X starts beside goal Y: it only reads ...`. Where in the flow: unrelated goals in parallel (goals from the core up keep the code order).
- Both e2e55 B cases were context only (log lines 163, 646). Reading answer: the reader works on a tree copy taken at its start, so the writer cannot change what it reads; the reader needs the writer's result only when its code imports it.

## Decisions log
- 2026-12-29: A uses the in-review state, not a new network call. A row with no record keeps none. The lease of 3600 s moves with the record.
- 2026-12-29: B is narrow: docs/, tests/, docs-parts/ and .md, .txt, .rst context. Code context stays a prerequisite (`tests/test_g0672o_order.py` pins it).
- Source 1, fetched: Zuul gating, https://zuul-ci.org/docs/zuul/latest/gating.html: "Zuul then starts immediately testing all of the changes in parallel." Emulated: changes start in parallel, the order only decides merge. Not emulated: speculative merge of the changes ahead.
- Source 2, fetched: Bazel hermeticity, https://bazel.build/basics/hermeticity: "For given input and output, the build system can construct a graph of all actions to calculate efficient and parallel execution." The page does not speak of reader and writer conflicts. Emulated: an edge only for a real input (an import). Not emulated: a hash of inputs.

## Open questions
- Should a test file that the reader imports as a helper (cmdsupport.py style) order? Recommendation: yes, it is code, an import (kept now).
- Should the wait line also cover a task queued for the PR slot, not yet in review? Recommendation: add if e2e56 shows a park in that state.
