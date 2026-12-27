# Research G-0716v: fewer CI rounds (Q-1724, Q-1725)

## Purpose

PR 582 needed four CI rounds. Two causes: the fix loop fixed only the tests CI named and CI then named the next sibling (E42-62), and the nearby run covered about 12 of 380 test modules (E42-63). Where in the flow: tasks built in parallel, then the goal PR. The fix makes two steps automatic: ranking and batching of the nearby run before the push, and a sibling search with the packet of a fix try after a CI failure.

## Current state

- `umwayi/siblings.py` (pure): `words` (names and old words of the diff), `rank` (words first, then names, imports, guard; modules that fail on the base left out), `groups` (tests that share a helper module or the asserted phrases of a failing test), `fix_lines` (the packet tells the builder to fix every cause group before the single push), `line` and `batches`.
- `GoalRun.ranked_nearby`, `_run_batches`: up to 40 modules (`UMWAYI_NEARBY_MODULES`), batches of 12, one `unittest` process after the other, inside the one time cap. Printed once: `Nearby tests: N of M candidate modules ran, K left out (cap)`.
- A fix try after CI: sibling lines in the prompt, sibling modules in the nearby run and in the test files the try may change.

## Decisions log

- One process at a time, in batches. The cooperative rule is one test process; a second process would not shorten the cap. The cap rises from 12 to 40 modules instead, and the time cap still bounds the run.
- A later batch that times out keeps what ran. A timeout of the first batch is as before: free, no failed try.

## Open questions

- A batch per core would shorten the run. It needs the owner's word on parallel test processes.
- The word rank reads each candidate once (300 kB cap); on 380 modules this is a read of the test folder per run.

## Sources (fetched 2026-12-27)

- Machalica et al., Predictive Test Selection (Facebook), https://arxiv.org/abs/1810.05286. Quote: "over 99.9% of faulty changes are still reported back to developers" while the system runs fewer tests. Emulated: run the tests most likely to fail first and report how many ran. Not emulated: a trained model on history; here the rank is words and file relations.
- Meta engineering blog, https://engineering.fb.com/2018/11/21/developer-tools/predictive-test-selection/. Quote: "During training, our system learns a model based on features derived from previous code changes and tests." Emulated: the feature idea (the change and the test share names). Not emulated: learning.
- Bazel user manual, https://bazel.build/docs/user-manual. Quote: "Specifies a filter that the test runner may use to pick a subset of tests for running." (the page does not describe selection by changed targets, so only the filter idea is taken). Emulated: a subset picked before the run. Not emulated: a build graph.

