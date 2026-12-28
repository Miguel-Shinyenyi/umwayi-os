# Research n05: the review lane does not wait for CI while answers wait

## Purpose

In run e2e51 the review lane waited 616 s (15:48:27 to 15:58:43) for the checks of PR 599 inside `merge_judged`, `checks_still_run` and `_wait_for_checks`. Six overdue panel answers waited. The answers for G-M0191 and G-M0175 ran 24 minutes late, and build-2 and build-3 idled. This page records the fix (Q-1874), the wording fix (Q-1872) and what was copied from systems that already solve the problem.

## Current state

- `Driver._wait_for_checks` returns at once ("still running", no sleep) when the review lane is active (`_in_review_lane`) and `_something_waits()` is true (a plan waits for approval, or a task needs an answer). One line says so: "not waiting for the checks of pull request N (pending): an answer or a plan waits for the panel. It is read again when the checks end."
- `checks_still_run` then passes the pull request over and records its head in `_passed_over`. `own_ci_done` (read at most every `CI_POLL_S` through `pull_waits_in_lane`) reports it when its checks end and it has no vote row, and `review_steps` starts another round that reads it first. Nothing was added there; a test pins it.
- With nothing else waiting, or outside the review lane, the wait is as before (poll every `CI_POLL_S`, at most `CI_WAIT_MAX_S` 600 s, stop `CI_WAIT_MARGIN_S` 60 s before the slice end).
- Wording (Q-1872): the start line says "at most N s of waiting for the checks" with N the cap actually waited (600), not "660 s of the slice are left".
- Q-1863 and Q-1885: the brief gave no text for them. They are covered only as far as the e2e51 evidence above. See the open questions.

Flow: the fix sits at "panel answers first, tasks in parallel, merged in sequence". The answers (panel chat and shadow mode votes) no longer wait behind the CI of one pull request. The merge of that pull request stays in sequence: it happens in the round that reads it after its checks end. The build lanes get their answers and go on, so they do not idle.

Sources, fetched this session:

- Zuul gating, https://zuul-ci.org/docs/zuul/latest/gating.html: queued changes run their jobs in parallel and one queue does not block unrelated queues. Emulated: the review pass does not block on one pull request's CI. Not emulated: speculative testing of changes in order.
- GitHub merge queue, https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue: groups are built concurrently and a failing entry leaves the queue. Emulated: a pending entry is passed over and read again when its checks end. Not emulated: grouped builds.

## Decisions log

- Gate on `_in_review_lane` and `_something_waits()`. `_something_waits` is the existing reader that counts plans and tasks that need an owner answer (`needs owner`). Queue decisions are not in it, so a queue row alone does not stop the wait. Kept small on purpose.
- `_in_review_lane` is set once by `review_steps` and not cleared. So the skip also holds for later callers in the same slice (the own pull request pass, the slice end merge) while something waits. That is the wanted effect: those callers also would block the answers.
- No change to `own_ci_done` or `pull_waits_in_lane`: they already re-read a passed over pull request when its checks end.
- Assertions changed in old tests: none. `git grep -l "_wait_for_checks\|checks_still_run\|CI_WAIT" -- tests` lists test_deploy_driver, test_g0501_loop_slice, test_g0717x_merge_path, test_g0719a_stops, test_g0722a_scan_inefficient, test_h03b_driver_time, test_panel_votes_kept, test_up. Each was run alone and passed. Their drivers have no `_in_review_lane`, so the new branch is not taken.
- New tests: `tests/test_n05_ci_wait.py`. Two fail on the old code (the pass takes the answers at 600 s instead of 0 s; the wording line says "660 s of the slice"). Two pin what does not change (the wait with nothing else waiting; the re-read by `own_ci_done`).

## Open questions

- Q-1863 and Q-1885 were named in the brief without text. Recommendation: the main session sends the rows, or confirms that the e2e51 evidence is all of them.
- Should queue decisions count as "something waits" for the CI wait? Recommendation: no for now. The queue step already ends when `pull_waits_in_lane` is true, and a longer list of waiters would skip the wait more often and make merges later.
- Should `review_steps` clear `_in_review_lane` in `finally`? Recommendation: yes, in a later change, with its own test, because its docstring says "False outside the lane". Left alone here to keep the change local (n03 and n04 edit the same file).
