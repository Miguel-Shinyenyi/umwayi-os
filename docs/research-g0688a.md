# Research G-0688a: leftovers of the final audit

## Purpose

The final auditor of the g0686 and g0687 work found cheap leftovers: a test with a skippable assertion, a source text pin, stale hours in two docstrings, one uncounted try path with no bound of its own, and two call sites with no loop level test. Check: `tests/test_g0688a_leftovers.py`.

## Current state

- A fix try that ended with exit 0 and no change was not counted and benched its builder (`umwayi/goalrun.py` `_FixRun.move`, the `no_commit` branch). It was bounded only by the pool and the UU budget.
- The shadow wait is `goalstate.SHADOW_WAIT_HOURS` (2 h), `umwayi/goalstate.py:1976`; two docstrings in `umwayi/goalloop.py` still said 24 h.

## Decisions log

- Bound: `NO_CHANGE_FREE = 3` free tries per task, as `SATISFIED_FREE = 2` bounds the satisfied tries. Each free try writes one `no_change_free` event (`umwayi/goallog.py`) and one fixed line; the count is read from the task's own log (`_FixRun.no_change_runs`). The next try counts as before. Source: a retry policy with a limit, then the job fails: https://kubernetes.io/docs/concepts/workloads/controllers/job/#pod-backoff-failure-policy
- The test `test_the_shadow_grace_after_the_24_h_wait_is_bounded` is renamed `..._after_the_shadow_wait_is_bounded` (its behaviour is unchanged).
- `tests/test_g0644_unanswered_ask.py`: the open gap row is set up in the test, so the assertion always runs.
- `tests/test_g0686d_judges_limits.py`: the source text pin of `pool_line` is replaced by a behaviour test of `_note_guide`.
- R2-26 and R1-13 are pinned at the loop and answer level (`RefreshOriginLoopTests`, `AnswerLinesTests`).

## Open questions

- In shadow mode the allowance note still says "It is added by the next yes, once the task can start" beside "the loop starts it by itself". No person gives a next yes there. Should the note say the loop adds it at the start? (Wording only; not changed.)
