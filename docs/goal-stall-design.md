# The stall stop should say what ran: name the last command

## Purpose

A goal task is stopped as stalled when its work tree does not change for 30 minutes (rule W9.R10). On 2026-11-26 G-0007 T-01 was stopped that way after 32 minutes, and nobody could say from the logbook what had run during them. The best guess was the full test suite, which the rules allow; the session transcript would prove it. This note gives options and recommends one. Docs only: nothing is built.

## Current state

- **The rule.** `docs/goals.md` (W9.R10): a builder is stopped after 30 minutes with no change of the work tree, or after two identical errors in a row. The task goes to `failed` with the reason word `stalled` and the cause `no_progress`.
- **What the stop records.** One logbook entry that the task went to `failed (stalled)`, the counts of the run and the budget settle. It does not name the last tool call, how long it ran, or whether a command was still running.
- **What the gate already records.** Every tool call of a builder has a check entry with its action type and, for a shell command, its command word (for example `tool_bash`, `python3`). The entries have times in order, so the last one before the stop is known to the logbook.
- **A long command is not no progress.** A test run of more than 30 minutes changes no file, so it looks like a stall. The owner's own earlier ask, to run the full suite inside a goal, runs into this rule.

### Options

1. **Name the last command in the stall entry.** The stop entry and the report add one fixed line: the last tool call's action type and command word and the minutes since it started (counts and words only, no command text, no output). For: the owner and the guide can tell a hang from a long test run. Against: a small change in the supervisor and the report, so an owner stop.
2. **Raise the limit for a builder that is running an allowed test command.** For: a long suite is not stopped. Against: a hung command would then run longer; and the rule becomes harder to read.
3. **Keep the rule and the entry as they are.** For: nothing to build. Against: a stop that cannot say what ran for half an hour.

### Recommendation

Option 1 now. It changes no behaviour, only what a stop says. Leave the limit at 30 minutes; the advice for long tests is to run them in CI, not inside a goal (the plan's checks name the only test modules to run, as G-0008 did).

## Decisions log

- 2026-11-26 (the guide, G-0128): add to the design note queue that the stall rule should name the last command, so a stop says what ran for 30 minutes.
- 2026-11-26 (this note): options and a recommendation; nothing built. The cause of the G-0007 stall stays likely, not proven.

## Open questions

- **Q-s1.** Should the report also give how long the last command had run when the stop came? Recommendation: yes, in whole minutes.
- **Q-s2.** Should a stall that ends a task also write the last three tool calls? Recommendation: no, one is enough; the check entries hold the rest.
