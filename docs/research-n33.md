# Research n33: a closed silent judge seat is reseated at once, and spun up agents are learners (Q-1931, Q-1932, E56)

## Purpose

In e2e56 the run pull request #608 had green checks at 09:35 and never merged. Only one live judge answered (u-opencode). The other seat, u-codex-tester5, was seated on #608 eight times. Its first run was refused by a rule at 09:07, it was out for the slice, and from 09:21 the log said `primer skipped, it is out until 10:07`. The retry kept the dead seat. Q-1932: the pool said `judge 2 drawable (2 base, 4 spun up)` while the 4 spun up agents had failed warm up with `needs_rule` (08:00:40 to 08:00:52), yet `judge_roster` seated them.

## Current state

Q-1931. `shadow.vote_at` reads the newest silent row of the head and calls `_vote_retry` with the row's judges. `_vote_retry` reseated only when two or more rows existed, used `_reseated` (another helper only), never `reseated_fallback`, and never asked whether the silent seat was closed now. `panelstep._revote_seats` already did it right. Now `_vote_retry` asks `closed_reasons` (the same set as `_closed_for_judges`, each name with its reason word) and reseats every silent seat that is closed from the first retry. A silent seat that is open is still asked again with the same judges. The seat goes to the next judge of another helper, else to any other free agent of the roster (`reseated_fallback`). One line per reseat: `Panel: judge A sat on pull request N and is closed now (out for this slice), so B takes its seat.` With nobody free the seat stays and no line is said. The two judge quorum is not changed.

Q-1932. `pool.learner_names(root)` lists the rows of `.umwayi/pool.json` that are not voters: warm up has not passed (`primed` is not true) or the rules hold no Yes for `agent_run` of the name (`pool.rule_yes`, read only through `rules.check`, no log entry, no rule written). `shadow.judge_roster` leaves them out. The pool line says `Pool: judge 2 of 6 drawable, 4 learners (names)` when a role has learners. The spin up decision is unchanged, so learners still count against the floor and the pool does not spin up more while they wait.

## Decisions log

- 2026-12-29: reasons are found by asking each source of `_closed_for_judges` once more. A hold until a time has no own getter without a side effect (`hold_due` only reads, but names no time), so it says `out of the draw now`.
- 2026-12-29: the fallback runs for every silent seat that is moved, also after two rows, so a retry never ends with the same dead seat while another agent is free.
- 2026-12-29: learner is decided by the pool row (spun up agents only). Base agents of agents.yaml are voters as before.
- 2026-12-29: no rule is written. The owner's rules.yaml stays the one place of a Yes.

## Research

etcd learner design, fetched 2026-12-29: https://etcd.io/docs/v3.5/learning/design-learner/. Quote: "This learner node can neither vote nor count as quorum." Quote: "Only after its log has caught up to leader's can learner be promoted to a voting member." Emulated: a new member joins as a non voting learner and is promoted only after a check passes (warm up and a Yes rule). Not emulated: automatic promotion by a command; here the next pool pass reads the two facts again. Seat replacement of a dead voter by a free member is the scheduler habit already used by `panelstep._revote_seats`.

## Flow

Shadow mode: the panel merges the pull request, so it needs two judge answers at the head. Judge seats are drawn from the roster. The fix sits in the step where a vote at a head is asked again after silence (a silent seat that is dead now is replaced), and in the roster (a spun up agent without a Yes rule is not drawn). Both make the merge of a green pull request automatic when two live judges exist.

## Open questions

- Should the pool spin up agents only after a Yes rule for their template exists? Recommendation: yes, but it is an owner file change (rules.yaml), so it goes to the open questions section; until then learners wait and the line says so.
- A hold until a time shows the generic reason word. Recommendation: add a read only getter to `judgeprime` in a later task.
