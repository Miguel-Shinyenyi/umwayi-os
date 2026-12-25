# Research for G-0679a (close the open rows of PR 562)

## Purpose

Rows RA7, RB10, RB24, RC2, F4, RB18, RC7, RC8 and RC32 of the e2e28 review were partly done. This closes them. Automation first: each case recovers by itself, no step is left to the owner in shadow mode, and each automatic action says one fixed line. The search used the free `deploy.websearch` tool. Two items were stored with `umwayi/research.py` append in a temporary store (R-0001, R-0002).

## Current state

| Question | Choice | Sources (https) | Verdict |
| --- | --- | --- | --- |
| Draw an agent the image has not installed, or whose check failed? | No. Both are marked not ready before the draw (`not_installed` by the helpers in use count of every slice, `exit_2` by the tester loop) and every role skips them | https://kubernetes.io/docs/concepts/scheduling-eviction/taint-and-toleration/ | Confirms. The Kubernetes scheduler skips a node that is not ready before it places a pod, and the node controller marks it again each pass |
| Count a recheck when a judge is silent? | No. The queue row waits for the next slice with one fixed line and no round is spent | https://kubernetes.io/docs/concepts/scheduling-eviction/taint-and-toleration/ | Same idea. A pod that cannot be placed is requeued and spends no retry |
| Say the same wait on every repeat? | One fixed line per case, said once per slice where a store exists | https://www.ibm.com/support/pages/why-am-i-seeing-journal-suppressed-xxxxx-messages-systemslicevaultservice-my-logs | Confirms. journald replaces repeats with one line |

## Decisions log

- 2026-12-25 (G-0679a): `skip_failed_check` in `deploy/panelstep.py` holds the code the tester loop ran inline, so a test can call it with fakes. The loop still stops a builder's turn when the failed agent is the builder.
- 2026-12-25 (G-0679a): a new readiness word `not_installed` (`umwayi/roleseats.py`, `deploy/shadow.py` SEAT_WORDS). `deploy/container.py` `helpers_in_use` marks the agents of each CLI it counts as not installed, with no new line of its own. The draw says `Draw: NAME skipped: not installed in this image`.
- 2026-12-25 (G-0679a): in `queue_decisions` a vote where a judge gave no verdict no longer reaches `queuedecide.settle`. The row waits with `LINE_SILENT_WAITS` and no recheck is counted. A real split still counts a recheck.
- 2026-12-25 (G-0679a): in shadow mode a plan or an answer that does not pass waits for the next panel vote. The lines say so, and no `plan:` or `answer:` message is sent. `ask` joins `notify.SHADOW_ROUTED`. Outside shadow mode the lines and notices are as before.
- 2026-12-25 (G-0679a): RC32 is a test of the existing path. `_settle_gap` does not read the goal id to choose a route, so the same cause with the same gap state gives the same route for every goal.

## Open questions

- A pull request judged in shadow mode still sends `goes to you` (three `_tell` calls in `deploy/panelstep.py`). Not changed: it is a pull request step, not a plan or an answer.

Links: [panel.md](panel.md), [goals.md](goals.md).
