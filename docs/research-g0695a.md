# Research G-0695a: a leaf sent back must not block a shadow run for ever

## Purpose

GAP 2 of `docs/research-g0694f.md`. In shadow mode a leaf goes to `back` after two refusals or a merge conflict (`umwayi/goalback.py:134-142`). `back` is not `done`, so `grow_due` stopped at `open_leaves` (`deploy/maingoal.py`, the check after `_advance_hook`) for ever. The grow pass that vets a back leaf again (`umwayi/goalgrow.py:1602`, `1661`, `1710`, states `draft` and `back`) was only started by `grow_due`. e2e35 stayed on its old module with 35 open leaves. The owner rule: a blocker of a hands-off shadow run is built now, not queued.

## Current state

- `grow_due(make_tree=True)` is the shadow driver call (`deploy/driver.py:1686`). `make_tree` is the shadow marker, as its docstring says. The owner `--auto` path (`_grow_due_recorded`) and a call without `make_tree` keep the old wait: the owner decides for a leaf that came back. The pin `tests/test_g0694f_owner_flow.py::test_open_gap_a_leaf_sent_back_keeps_grow_due_at_open_leaves` now pins only that half.
- New `maingoal._back_gate` (`deploy/maingoal.py`, before `grow_due`). It lets the pass run when every open leaf is `back` (a leaf that is draft, vetted, queued or building still blocks, so a leaf with an approved or running goal keeps the wait).
- For each back leaf it closes the open queue row that carries the leaf (`taskqueue.close`, reason `leaf_sent_back`) and prints `Main goal: leaf N was sent back; the grow pass vets it again (try K of 3).`
- The count of re-vets is kept in `.umwayi/back-revets.json` (`BACK_FILE`), one integer per leaf id. It is raised only after a pass ran (`stopped` is empty or `same`), so a pass stopped by a day bound costs no try.
- After `BACK_REVETS = 3` re-vets a back leaf is dropped from the tree (`goalgrow._drop`) and one queue task row `Stuck leaf N: title` is added with `taskqueue.add_once`; goal creation plans it again with a smaller aim. One line is printed: `Main goal: leaf N was sent back 3 times and is closed as stuck (queue row Q-nnn).` With no back leaf left the module is no longer blocked.
- Two supporting changes were needed, or the cycle (back, vetted again, drawn, built) would not close:
  - `umwayi/treedraw.py` `queued_nodes` skips closed rows. Before, the closed row of the failed goal still carried the node, so a leaf vetted again was never drawn.
  - `umwayi/treesync.py` `collect` skips refused and conflict events of a goal whose queue row is closed. Before, the old failed goal sent the re-vetted leaf back at once. A `merged` event is still taken from a closed row (a merged goal's row is closed by goal creation).

## Decisions log

- **Dead lettered work is retried a bounded number of times, then parked with a record.** SQS redrive moves a message to a dead letter queue after `maxReceiveCount` receives, and Kubernetes stops a Job after `backoffLimit` retries and marks it failed, while the rest of the system goes on. Same here: 3 re-vets, then the leaf is closed as stuck and a queue row keeps the work visible. Sources: https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html and https://kubernetes.io/docs/concepts/workloads/controllers/job/#pod-backoff-failure-policy
- **Count outside the tree.** `goaltree.NODE_KEYS` is a fixed list the validator enforces (`umwayi/goaltree.py:44`); a new key would change the tree format for every file that reads it. A small file under `.umwayi/` has no such cost and a lost file only gives one more try.
- **Only back leaves open the gate.** A draft leaf is the grow pass's own work in progress and a vetted, queued or building leaf has a goal that is approved or running. Letting the pass run over those would race the builders.
- **Shadow mode only.** Outside shadow mode the owner decides for a back leaf, as before.

Checks: `python3 -m unittest tests.test_g0695a_back_leaf` (5 tests: back leaf re-vetted in shadow mode, still blocked outside it, a queued leaf still blocks, bounded after 3 with a queue row, the re-vetted leaf is drawn again). The URLs above were named from memory of the vendor docs and not fetched in this run (no web tool in this build).

## Open questions

- The grow pass vets back leaves with the same title and aim. A refusal for a cause that the re-vet does not change (a failing check in the code base) will use the 3 tries and close the leaf. Should the re-vet pass carry the refusal reason (`reason` on the node) into the vote prompt? Not done: it changes the judge prompt of `goalgrow`.
- The stuck row has no gap mark (`gapfeed.MARK`), so it does not count against `gapfeed.MAX_OPEN`. Is that wanted?
- A dropped parent whose only child was dropped becomes a draft leaf; the next grow pass splits it again. A real run should show whether that loops.
