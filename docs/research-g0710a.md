# Research G-0710a: a free restart count that lives as long as the task

## Purpose

E38-03, E38-04 and E38-13 (e2e38, Modal, 2026-12-26). A builder run that changed nothing was read as `already_done`. The fix try was not counted, the run printed `free restarts 1 of 3` to `3 of 3`, then `Fix tries: 0 (0 failed)`, and the whole cycle began again at about 100 UU a try (G-M0137 T-01 at least five times, G-M0134, G-M0129, G-M0083). The task stayed failed, so `close_satisfied` never closed it. G-M0134 also had a builder whose every call got a Bedrock proxy 413, and that was called `already_done` instead of `proxy_body`.

Place in the flow: fix try, the step that handles what slips through goal tasks. The fix makes the end of a task that cannot change automatic: a bounded count, a named cause, and a close with no builder run.

## Current state

Research (fetched 2026-12-26): https://kubernetes.io/docs/concepts/workloads/controllers/job/ says "`.spec.backoffLimit` to specify the number of retries before considering a Job as failed", "Failed Pods associated with the Job are recreated by the Job controller with an exponential back-off delay (10s, 20s, 40s ...) capped at ten minutes", and "Once `.spec.backoffLimit` has been reached the Job will be marked as failed". The count belongs to the Job, never to one Pod or one restart. Emulated: one count per task over its whole life (`ALREADY_DONE_FREE`), read from the task's own log and never reset by a `fix_try` event; the doubling wait stays. Not emulated: a separate limit per index, and a limit set by the user. Sidekiq and Celery were not fetched; not cited.

Root cause, read in `umwayi/goalrun.py`:

| Where | Old behaviour | Why it looped |
| --- | --- | --- |
| `_FixRun.move`, branch already_done | free while `satisfied_runs() < SATISFIED_FREE` | `satisfied_runs` counts moves to `failed (empty)`. A task that failed `tests` keeps that reason on the free move, so the count stayed 0 |
| `free_restart_streak` | counts `free_restart` events since the last `fix_try` event | the third free end made a counted try, and the next free end started a new streak of 3 |
| `scope_check` | `satisfied_without_change` ran before `end_on_proxy_body` | a builder with 413 on every call left a clean tree, so it read as satisfied |
| `goal.close_satisfied` | needed reason `empty` and files on the tip of main | the reason was `tests` or `builder`, so no close |

Changes:

| Change | File | Effect |
| --- | --- | --- |
| `ALREADY_DONE_FREE = 3` and `already_done_free_runs()` | `umwayi/goalrun.py` | already_done free tries are bounded per task over all fix try resets; the next try counts with cause already_done and the cap (`fix_cap`) ends the task, last cause already_done |
| `claim_untrusted()`, `untrusted_line()`, cause `already_done_untrusted` | `umwayi/goalrun.py`, `umwayi/goalpacket.py` | when the task last failed `tests`, `tester` or `check`, the claim is not believed: the line names the failed check, the try is counted |
| `end_on_proxy_body` runs first | `umwayi/goalrun.py` | a builder refused by the proxy ends `proxy_body` |
| `PROXY_BODY_LOG` | `umwayi/goalrun.py` | the proxy's own line `Bedrock proxy refused body: status 413 ...` counts as a body refusal |
| `close_satisfied` | `umwayi/goal.py` | any failed task whose last cause is already_done closes (merged, observed) with no builder run when no check failure is recorded (reason not tests, tester, check; no check the tester called fail) and every plain file is on the tip of main or on the task branch |

Tests: `tests/test_g0710a_already_done.py` (9 cases). Without the change, 3 fail and 6 error (the missing names). Checked together with the existing tests of g0687c, g0702a, g0706c, g0703b, g0704b, the fix try runner and `tests/goal/test_already_done.py`.

Live check for the next Modal run: no line `free restarts 4 of 3`, at most three `free restarts N of 3 (already_done)` lines per task, then `Fix tries: 1 (1 failed)` with cause already_done; for a task that failed tests `The claim is not trusted, so this fix try is counted.`; for the 413 builder `ended on the Bedrock proxy's refusal of its request (proxy_body)`; for a satisfied task `is closed as merged (observed) and no builder runs`.

## Decisions log

- Bound the count by the free restart events with cause already_done, not by a new event kind: no log schema change, and the old tests stay as they are.
- Keep `SATISFIED_FREE` as it was; the new bound is added to it with `and`.
- A claim after a tester or check failure is a counted try with its own cause word `already_done_untrusted` (failed, outcome). The builder is not benched: its claim may be true for the files and wrong for the check.
- `close_satisfied` never closes a task whose reason is tests, tester or check, or whose last tester run holds a failed check: the claim does not answer a recorded failure.
- A task whose files are only on its own branch (not on main) is closed `merged (observed)` with the branch tip as the commit, as the order said. See the open question.

## Open questions

- Is a task whose files are only on its task branch really merged? The order says close it; a task branch that was never merged into the goal branch might lose its work. Recommendation: keep as built, because the satisfied claim means the branch tree equals its base, and review the live run.
- Does Aider print the proxy refusal line in its own output? In e2e38 the helper output was not kept for G-M0134. If it does not, the match on `PROXY_BODY_LOG` never fires and the proxy's call count per run is the next source. Recommendation: check the Modal log of the next run for the `proxy_body` line.
