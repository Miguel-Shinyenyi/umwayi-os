# Research: try economy after run e2e39 (G-0713c)

## Purpose

Run e2e39 spent units on tries that said nothing about the work: a refused request body (Bedrock 413) used all three fix tries with one agent, a check that met the logbook lock counted as a failed try, a rule block of one run was blamed on another run, and a goal was made for a row whose file another open goal held. This file records what was copied and what was not.

## Current state

- Source, fetched 2026-12-27: https://kubernetes.io/docs/concepts/workloads/controllers/job/ (Pod failure policy). Quoted: "`Ignore`: use to indicate that the counter towards the `.spec.backoffLimit` should not be incremented and a replacement Pod should be created." and "excludes Pod disruptions from being counted towards the `.spec.backoffLimit` limit of retries."
- Emulated: a failure whose cause is not the workload (here the route's body limit, the logbook lock) does not count against the retry limit and starts again. Done with the existing free restart ledger (`FREE_RESTARTS`, 3 for a task), so a loop still ends.
- Not emulated: a declarative policy file with rules by exit code. The causes stay fixed words in code.
- Where it sits in the flow: tasks built in parallel, fix try handling (step: goals form PRs). Made automatic: the swap of the agent after a proxy refusal, the free restart, the real size and limit in the next prompt, and the hold of a gap row on a file another open goal holds.
- Code: `umwayi/goalrun.py` (`end_on_proxy_body`, `proxy_body_sizes`, `own_entries`, `cause_of_exit`, `plan_only_gap_text`, role env), `umwayi/goalfix.py` (`proxy_body_lines`), `umwayi/goallog.py` (`proxy_body` event), `umwayi/goal.py` (`_file_holder`, record retry). Check: `tests/test_g0713c_try_economy.py`.

## Decisions log

- First proxy_body of a task: not counted, the agent and every Bedrock agent are out of the draw for 30 minutes, the next prompt names the bytes sent and the limit. A second one counts only when its agent differs from the earlier ones.
- A tester or check that ends on the logbook (`log_fault`) is a free restart. The task reason is kept, so the builder's later already_done claim is not read as untrusted.
- A rule block entry that names no run is dropped when more than one run is active. A hook with no run id in its environment cannot be stamped here; codex has no hook adapter.
- Gap rows of every cause (marker `Stuck task`) refuse a plan that lists only gapfeed or goalloop text, docs, and new test files. No plan path can add a task to an open goal, so a gap row waits for the goal that holds the file.
- A plan that ends on `record` runs once more on the same goal.

## Open questions

- The Sources check (E36-36) stays as it is, owner decision pending. Only its line now names the builder and the refusal number.
- After a check log_fault the free restart starts the whole try again; the check is not run alone at once.
- E39-33 stays open: the overlap check holds four goals for two different reasons under one hold, and no lane names or splits the two reasons.
