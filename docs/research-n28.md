# Research n28: a hard bound on refusals of one call (Q-1925, finishes Q-1911)

## Purpose

The early end of a refused builder run (`repeated_refusal`, `refusal_quiet_over`, the watch loop, `after_stop` in `umwayi/goalrun.py`) waited for 60 s after the LAST refusal with no changed file and no output. The second audit found that every new refusal and every new output line resets that window. A builder that retries a refused call every few seconds, or prints text after each refusal, ran to its cap (e2e55 G-M0211: 1795 s, 272 UU, on `tool_shell (git)`).

## Current state

Two bounds were added next to the quiet window. They need no quiet condition.

- Total bound: `REFUSAL_HARD_N` = 10. One call (the key of `repeated_refusal`: answer, type, command word, rule) refused 10 times in one run ends the run. A changed file or output does not move it.
- Time bound: `REFUSAL_SPAN_N` = 3 refusals of one call within `REFUSAL_SPAN_S` = 600 s, with no `progress` point (a fingerprint change, that is a changed file) after the first of them, and at least `REFUSAL_QUIET_S` (60 s) since that first one. Output is not progress for this bound. The 60 s grace keeps N-27: a burst of three refusals in the first seconds does not cut a run that can still finish.
- The watch now records, for every call (also below 3), the watch second of the poll that first saw each refusal (`refusal_seen`). Times are at most `REFUSAL_POLL_S` (15 s) late.
- The line of `after_stop` names the bound and its numbers (`refusal_bound_text`): the hard bound of 10 refusals, or the time bound with its count and span, or the quiet window with its 60 s. `after_block` is unchanged: it reads the refused call, so the task ends as `tool_blocked_by_rule`.
- The quiet window and `refusal_quiet_over` are unchanged. One n27 test that pinned "output keeps a refused run going" now pins the audit's correct outcome (ended by the time bound); the line test in n27 has the new quiet window words.

Why 10: the e2e55 log (`once-self-e2e50-0616.txt`) has one line for G-M0211 T-01 (03:56:42, "was refused the call tool_shell (git) ... The call is counted"), written at the end of a run of 1795 s. It holds no count of refusals, so the real number cannot be read from it. 10 is a judgement: the first three refusals are the existing trigger, a builder that tries a different form of the call after a hint is refused as a different key only if the command word differs, so 10 of the same key means it is not learning. It is a named constant, easy to move.

Proof: the fixture refuses one call every 5 s with output after each. On a `git archive` copy of HEAD the run goes on to its cap (the child ends at 2000 s, `why` is None). Now it ends at 60 s with the hard bound. Tests: `tests/test_n28_refusal_hard_bound.py`.

## Decisions log

- Time bound with a 60 s grace, not at the third refusal at once: the plain reading would cut the n27 case of three refusals in the first seconds. The grace reuses `REFUSAL_QUIET_S`, so there is no new number.
- A changed file after the first refusal of the three keeps the run for the time bound, as the order says. The total bound ignores progress: ten refusals of one call is a loop, not work.
- No new env name.

## Research

Kubernetes Job `backoffLimit`, fetched 2026-12-29, https://kubernetes.io/docs/concepts/workloads/controllers/job/ : "To do so, set `.spec.backoffLimit` to specify the number of retries before considering a Job as failed." and "If either of the calculations reaches the `.spec.backoffLimit`, the Job is considered failed." The count is of failed Pods; it does not wait for quiet and is not reset by what the Pod prints. Emulated: a failure budget counted regardless of activity (the total bound). Not emulated: exponential backoff delay between retries, and the `activeDeadlineSeconds` deadline (the cap of the run already plays that part). The circuit breakers of Envoy and resilience4j were not fetched.

## Flow

This sits in the builder run of a task (tasks built in parallel, merged in order). The watch ends a run that is refused again and again, then `after_block` hands the task to the fix try (shadow mode: the panel answers the gap row). The step made automatic: ending the stuck run, which only the cap did before. Live line for the next Modal run: "the builder run was ended early: the call ... was refused N times, and the hard bound of 10 refusals" or "the time bound was reached".

## Open questions

- Is 10 the right total? Recommendation: keep 10 until a Modal run logs the real count of a refused builder; the line now prints it.
