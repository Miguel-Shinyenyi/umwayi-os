# Research: the judge roster from agents.yaml, agent level when helpers are short (G-0713a)

## Purpose

Owner order 2026-12-26: umwayi-os continues at the agent level when helpers run short (usage limit or errors). Normal case helper first, short
case agents, helper diversity wins in the short case. Run e2e39 (E39-09) showed that judge draws could never reach the agent level: the roster
was the nine names of `deploy/projects.json` `panel`, one agent per helper. This file records the fix and what was copied.

## Current state

- Source, fetched 2026-12-26: https://kubernetes.io/docs/concepts/scheduling-eviction/kube-scheduler/. Quoted: "The filtering step finds the set
  of Nodes where it's feasible to schedule the Pod. In the scoring step, the scheduler ranks the remaining nodes to choose the most suitable Pod
  placement." Also: "If none of the nodes are suitable, the pod remains unscheduled until the scheduler is able to place it."
- Emulated: the candidate set is every node that is feasible (here: every agent of agents.yaml with the judge role, signed in, not benched,
  `roleseats.eligible`), not a short list typed by a person; the ranking then picks (the existing `panel.pick`: helper first, agents in the
  short case). With no feasible agent the vote waits and is kept, as before.
- Not emulated: node scoring weights, preemption. The existing rotation ticks stay the score.
- Where it sits in the flow: panel chat to plans, queue votes, answers, amendments, pull request votes. The step made automatic: the roster of
  every judge draw (`shadow.judge_roster`, used through `Driver.judge_names` and the grow draws of `deploy/maingoal.py`).
- The projects.json panel names come first (the owner's explicit panel); the other eligible agents follow. The file is never written. The cap of
  ten stays for typed names (`names_after`, projects.json parser, `panel_problem` on a typed list); a roster built by `judge_roster` is not capped.
- Also fixed: E39-14 (`panelstep.builder_helper_last`: the tester of the builder's helper sits last), E39-15 (`goalloop._guide_turn` no longer
  skips a candidate with no past goal of its helper; the repeat line needs the same agent), E39-13 (`goalrun.redraw_benched` respects 1.5 times
  the task size against `timeout_minutes`), E39-17 (the second ask of a judge was the Sources re-ask of `_sourced`; it now says
  `Panel: judge X is asked once more: ...`).
- Check: `tests/test_g0713a_judge_roster.py`. Live lines for the next run: `Panel seats: judges` naming an agent that is not in the projects panel
  while panel names are benched; no `no seat of the roster was free` with free sibling agents; `is asked once more` before any second ask of one
  judge on one plan; `Draw: tester independent: yes` while another helper is free.

## Decisions log

- The roster is built at the call site (driver) and not inside `judges_for`, so hand typed rosters and every existing test keep their behavior.
- More than ten names pass `panel_problem` only as part of a roster that `judge_roster` returned in this process (`shadow._ROSTERS`).
- E39-15: the reader's cause (a helper never planned is skipped) is a real branch but was not proven to be the live cause of the constant guide;
  the fix is kept as safe. The live cause needs the next run's log.
- `tests/test_panel_approves.py` pinned a same helper tester; it now expects the other helper (the owner order).

## Open questions

- Is the guide constant in e2e39 caused by the guide pool (unproven platforms take one seat a day) rather than `_guide_turn`? Check the
  `Draw: guide seat` line and `guides-tried.json` in the next run.
