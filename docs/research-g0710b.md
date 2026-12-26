# Research g0710b: plan approval refused for 95 pairs (E38-16)

## Purpose

Fix E38-16 of the Modal run e2e38. At 14:53:54 both judges accepted the plan of goal G-M0144. The approval was refused for every builder and tester pair (95 lines). Each line said `it needs a terminal on standard input and output`. The Yes rule for `panel_approve` was in the rules. Earlier plans in the same run were approved by the same path.

Place in the owner's flow: panel chat, main goal, modules, goals (the plan approval step). In shadow mode the panel stands in for the owner. The fix makes the refusal say its real cause and ends the useless tries.

## Current state

Cause found. `goal approve` calls `goal._owner`. With no terminal it asks the rules for the panel's Yes through `rules.check_and_log`. That call must write one logbook entry. If it cannot (the logbook lock is held by other umwayi commands, or a log fault), `check_and_log` turns Yes into Ask me first. `_panel_yes` then returns False and `_owner` raised the terminal sentence. The log shows the same fault near the time: 14:22 `log_fault` (logbook lock held, PID 2484), 14:32 `logbook_busy`, 14:50 two votes with `the vote could not be written to the logbook`. The cause is the same for all 95 pairs, because the check comes before the pair is looked at.

Hypotheses: (a) a missing tty flag: no, the panel context never has a tty and the earlier approvals passed. (b) Missing Yes rule: no, the rule is the same file that approved G-M0139 at 14:13. (c) Different command shape: no, the text is the `_owner` text, which comes before the template code. Hypothesis "logbook write fails" is the one the reproduction shows.

Reproduced locally with a fixture that makes `logbook.append` fail for the panel_approve check (tests/test_g0710b_panel_approve_refusal.py). On the old code (umwayi/goal.py and deploy/panelstep.py stashed) it printed 18 lines with the terminal sentence, one per pair. On the new code it prints one line.

## Decisions log

- `_panel_yes` keeps the reason when the entry was not written. `_owner` raises `NOT_LOGGED` ("The panel's Yes to this action was not given: it could not be logged (...)"). A root with no Yes rule keeps the old sentence.
- `deploy/panelstep.py _approve_as_before`: a refusal that is about the command (either sentence) is not said per pair. The pairs stop after the same refusal came 3 times. One line per goal names the first reason and the number of pairs tried.
- The reason word stays `approve_refused` (the words are fixed, Q-0590). The plan waits for the next panel vote and tries again then. Not built: a retry of the lock inside the same call. The lock wait is 3 s (`logbook.LOCK_WAIT_SECONDS`); a longer wait would block the slice. The next vote is the retry.
- Sources fetched 2026-12-26: https://kubernetes.io/docs/concepts/workloads/controllers/job/ : "A Job creates one or more Pods and will continue to retry execution of the Pods until a specified number of them successfully terminate." Emulated: a bounded retry count (backoffLimit) instead of an endless loop. Not emulated: exponential delay. https://docs.github.com/en/actions/using-workflows/workflow-commands-for-github-actions : "Creates an error message and prints the message to the log." Emulated: one error line with the cause. Both pages were only partly read.

## Open questions

- Why the lock was held for minutes in e2e38 (other commands running in parallel). The new line shows the holder text; the next run says who. Live check on the next Modal run: the line `refused by the command itself: ... could not be logged (...)` once per goal, and no `could not be the tester` lines with the terminal sentence.
- The approval could take the lock wait longer for the panel only. Owner decision.
