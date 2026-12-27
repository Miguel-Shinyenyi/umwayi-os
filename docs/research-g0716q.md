# Research G-0716q: judge gaps of e2e42

## Purpose

Flow place: panel chat, main goal, modules, goals, tasks. This work sits at the judge step of the panel (a vote on a plan, a queue row or an answer) and at the slice end of the driver. Each fix makes a manual read of the log unnecessary: the cause is named, the owner gets no row for a judge, the slice end always prints.

## Current state

See the table at the end. Sources first.

## Sources

- Fetched 2026-12-27: https://docs.python.org/3/library/signal.html. Quote: "SIGINT is translated into a KeyboardInterrupt exception if the parent process has not changed it." Emulated: the driver registers its own handler for SIGINT as it did for SIGTERM, so an owner stop from the Modal CLI (an interrupt) says the end lines. Not emulated: a handler that resumes work. It exits (130 for SIGINT, 2 for SIGTERM).
- Fetched 2026-12-27: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue. Quote: "A merge queue creates temporary branches with a special prefix to validate pull request changes." Emulated: a check is spent on a changed input only. A recheck whose answers were all replayed from stored verdicts stops with the same input line. Not emulated: the page does not say that checks are skipped for an unchanged entry (the fetch said so), so that part is our own rule.
- Fetched, not usable: https://modal.com/docs/guide/timeouts and https://modal.com/docs/guide/lifecycle-functions. Neither names the signal of an app stop. The signal of e2e42 is read from the log (KeyboardInterrupt, line 967), so both signals are handled.

## What changed

| Item | Cause found | Change |
| --- | --- | --- |
| E42-11, E42-31, E42-54 | The judge run itself was refused at start: no rule gives Yes for agent_run of the agent. It was no tool call of the judge. `agents.py` then filed an owner row. | A judge ask (UMWAYI_READ_RUN) files no row and says why and what is allowed. Exit 3 with no matching rule is named `rules`, the cause is `rule_refused`, the judge is out for the slice after one run. |
| E42-12 | The refusal reader took the `Budget:` line as a limit. | `session_corrupt` is read first. The out line says `after one run`, not `twice in a row`. |
| E42-56 | `rule` in the judge's words matched `rules`, the hard set said sign_in. | `interrupted` is read first. No bad run, no bench. |
| E42-13 | A cut judge was replaced and its earlier rejects dropped. | The earlier strict verdict on the same plan text stands. |
| E42-52 | Replays through the accepted plan key were not counted. | A recheck whose answers were all replayed stops with the same input line. |
| E42-53 | The topic held the words `queue decision`, which matched stored research on dead letter queues. | A queue vote's topic is the row's own text. The count line says `not research backed` when no stored id fits. |
| E42-51 | SIGTERM only. | SIGINT too: one set of end lines, exit 130. |
| E42-34, E42-57 | Waiters were not ordered by age. Each lane forgot what another saved. | Order by passes waited. A unit another lane saved less than 30 minutes ago and that moved under 2 MB waits. |
| E42-32 | The veto notice of a rule that needs the owner's Yes. | No veto notice in shadow mode. Stays open: the logbook entry in `umwayi/amend.py` still says "waits for the owner's veto" (guard file, owner stop). |

## Decisions log

- 2026-12-27: no guard file is changed. A judge's refused start is handled in `umwayi/agents.py` (not a guard file) and in `deploy/`.
- 2026-12-27: SIGINT exits 130, SIGTERM stays 2.
- 2026-12-27: a recheck stops early only when answers were replayed and none was really asked, so fakes of older tests that ask nothing are not affected.

## Open questions

- `umwayi/amend.py:556` writes "waits for the owner's veto" into the logbook for an amendment of an owner file. Owner stop. Exact change: for a `new_rule` aimed at rules.yaml write "waits for the owner's Yes in an open question" instead.
- The judge roster rows u-bedrock-read-* have no Yes rule for agent_run in the Modal rules.yaml (owner file). Until it has, each is out for the slice after one run.

## Live lines the next Modal run must show

- `Panel judge u-bedrock-read-...: silent ask, cause rule_refused` and `is out for this slice after one run (cause rule_refused)`; no new `Added queue item` row from a judge.
- `cause session_corrupt` for a damaged copilot session; `its run was interrupted` for a stop.
- `its earlier verdict on the same input stands`.
- `Automatic answer counted: queue row ... not research backed`.
- On an owner stop: `Slice spent`, `Top 3 cost`, `Pool:` lines after the stop.
