# Research n07: the review lane does not block on CI

## Purpose

Q-1885 and Q-1863 (e2e50, e2e51): the review lane waited on the CI of one pull request in series, and the idle vote pass (review pass 2) could not start while pass 1 waited, `idle_vote_due` being gated by `not review_going()`. Q-1874 (rest): the wait looked for waiting answers once, before it began. Q-1898 (e2e52, PR 601): a green accepted pull request stayed open at the slice end, because the wait cap (600 s), the veto window (3 min) and the slice end fell together.

## Current state

- `CiWatch` (deploy/driver.py): one watch per pull request polls the checks every `CI_POLL_S` in a side daemon thread and sets an event when no check runs. With a fake clock (tests) no thread starts and the wait loop calls `step`.
- `_wait_for_checks` looks every `CI_LOOK_S` (5 s) at three things: the watch event (ends the wait, returns False, the merge step runs at once, so the veto window starts as soon as the judged head is green); `_something_waits()` in the review lane (an answer or a plan that arrives during the wait ends it at once, the watch goes on, Q-1874); the cap.
- The cap `CI_WAIT_MAX_S` (600 s) ends the wait only while other work can start (`_ci_other_work_can_start`: something waits, or another pull request has no vote row). One line says so: "the cap of 600 s for the checks of pull request N is reached and other work can start. The pull request is passed over and read again when the checks end." With no other work the wait goes on to the slice end less `CI_WAIT_MARGIN_S`.
- `own_ci_done` reads an ended watch with no new look at GitHub, and skips GitHub for a pull request whose watch thread still runs. `review_steps` closes the watches in its `finally`.
- Q-1863 text: "E50-28: panel waits on CI serially, review wait 1361 of 1520 s, queue rows skipped pull_first; poll checks in a side thread and keep voting". It fits and is built here (the same as Q-1885). The lane thread serves votes and answers the moment they wait, the CI poll runs beside them.

Flow: the issue sits at "tasks merged in sequence, shadow mode panel". The fix makes automatic: answers and votes no longer wait for CI, and a green accepted pull request is merged without the owner or the guide.

Sources, fetched this session:

- Zuul gating, https://zuul-ci.org/docs/zuul/9.4.0/gating.html: it "starts immediately testing all of the changes in parallel". Emulated: the checks run beside the queue, and the work in hand does not wait on them. Not emulated: speculative testing with the changes ahead.
- GitHub merge queue, https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue: "GitHub will merge all these changes into the `base_branch` once the checks required by the branch protections..." (fetched text cut there). Emulated: the pull request lands when its required checks pass. Not emulated: grouped builds.

## Decisions log

- Side thread plus event, not a second process: the lane is one process and the watch needs only one GitHub read per `CI_POLL_S`.
- The cap yields only to other work (Q-1898). A cap that ends an idle wait left PR 601 open for a whole slice.
- The veto window needs no change: the merge step in the same pass opens it when the judged head is green and the wait ended with the checks. No drain hold was added (a guard path; see open questions).
- `tests/test_g0686c_start_publish.py` pinned the old cap with no other work. It now gives other work and expects the cap line.
- New tests: `tests/test_n07_review_lane.py`, 6 of 7 fail on the old code (one is an error: no CiWatch).

## Open questions

- Should `hold_drain` hold the slice end while an own pull request has an open veto window and time is left? Recommendation: yes in a later change with its own test, since `own_pr_pass` already waits up to `OWN_PR_WAIT_S`; not done here to stay out of the drain guard.
- Should the main driver start the idle vote pass while a lane that only waits for CI runs? Recommendation: no, pass 1 now ends within 5 s of a waiting answer, so the gate is met.
