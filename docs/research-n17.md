# Research n17: guards of the slice end hold, the satisfied try and the pending allowance

## Purpose

Guide row G-0421 notes 1 to 4, on code merged in PR 605 (`deploy/slicehold.py`, `Driver.veto_hold`, `umwayi/goalrun.py` `publish_kept_satisfied`, `umwayi/goal.py` `settle_pending_allowance`). Four questions: does the hold fit the Modal function timeout, does an accepted pull request that gets a veto or is closed release the hold, can the new satisfied path hide a real failure, and does a repeated start add the allowance twice.

Flow placement: the last step of "tasks built in parallel and merged in order, goals form PRs, shadow mode panel stands in for the owner" (the hold and its releases), and the fix try (notes 3 and 4). The fix makes the release of a hold on a dead pull request automatic, so the slice no longer waits up to 15 minutes for a merge that cannot happen.

## Current state

Note 1, the numbers (read from the files, no Modal call made):

- Function timeout: `deploy/modal_projects.py` line 51 `TIMEOUT_S = SLICE_S + 1800`, `SLICE_S = 18000` (line 50), so 19800 s. Used once, at line 133, `@app.function(... timeout=TIMEOUT_S ...)` in `_make`. No wrapper sets another limit. `once` passes any `slice_seconds` to the same function, so a shorter slice only has more room.
- The container ends the driver at `slice_s + MARGIN_S` = 18600 s after the driver starts (`deploy/container.py` line 1953, `MARGIN_S = 600` line 56). The hold ends at the slice deadline plus `KILL_SLACK_S` = 480 s at the latest (`deploy/slicehold.py`), 120 s before that end. The driver's deadline is `driver_s` = `slice_s` less the seconds the probe steps used (container lines 1899 and 1923), so with probes on the deadline is about 18000 s after the container started, whatever the start steps took.
- Order after the driver (container lines 1957 to 1985): snapshot before the end steps (`live.before_end`, skipped when one is under 60 s old), session store save (forced), sign in refresh, snapshot. Observed in e49 (research-g0724e): snapshot 96 s, session store 73 s over 52 saves, sign in refresh 11 s: about 210 s. Inside the driver after the hold: the scans (`maybe_scan`, `maybe_scan_dead`) are code only, and the 120 s before the driver end covers them.
- Worst case: 18000 + 480 (hold) + 120 (driver steps after it) + 210 (end steps) = 18810 s of 19800 s, 990 s spare. With no probe step the start steps (restore, login copy) add to that: the spare covers up to about 990 s of them. A start that long is far beyond the 35 s boot and the restore seen in e49. Decision: it fits, no clamp. The margin is `container.MARGIN_S` (600 s): 18000 + 480 + 600 = 19080 of 19800, pinned by `tests.test_modal_projects` (`test_the_slice_end_hold_and_the_end_steps_fit_inside_the_function_timeout`). A change that raises `KILL_SLACK_S`, `MARGIN_S` or lowers the timeout fails that test.

Note 2: the hold already released on the STOP flag, the kill switch and the owner's `STOP-MERGE` file. Findings on how a veto is recorded: the owner's veto is the `STOP-MERGE` file in the root (`panelstep.VETO_FILE`), the panel's withdrawal is the removal of the entry from `merge-wait.json` (`Driver.merge_judged` pops an entry when its head moved or the pull request is closed and writes the file back). There is no other veto record. New in `slicehold.hold_for_veto`:
- (a) an entry that leaves `merge-wait.json` before its window ended is a withdrawal. Line: `Slice end released: veto, the veto window of pull request #N was withdrawn before its end (its entry left merge-wait.json; held S s)`. Before, it said the generic `no pull request is inside its veto window any more`.
- (b) a pull request that GitHub says is CLOSED (or MERGED by hand) while its entry still stands. The entry stays in the file until a merge pass pops it, so the old hold waited to the end of the window and then asked the merge step. Line: `Slice end released: pull request #N is closed, so its veto window has nothing to finish (held S s)`. GitHub is read through `Driver.pr_batch().state` (one cached list read) at most every `CLOSED_LOOK_S` = 15 s. A pull request that cannot be read stays (fail open).

Note 3: no code change. `_FixRun.move` is the one place a try is counted. A try ends free only for the cause `already_done` with the swap flag, inside `SATISFIED_FREE` / `ALREADY_DONE_FREE` or with the files on main. `publish_kept_satisfied` does not end the try: it returns True and the tester and checks judge the branch, so a real failure there ends with its own cause (`tests` and so on), which the free rule does not cover. An untrusted claim (a check failed last) ends `already_done_untrusted`, counted, and is never published. Tests go through `gr._FixRun.move` and `gr._Run.publish_kept_satisfied` (`tests/test_n12_already_done_allowance.py`, `Q1858`).

Note 4: no code change. `settle_pending_allowance` adds once: `_grant_allowance` writes `budget_uu = spent + added`, so a second grant finds `spent < budget` and adds nothing, and the grant removes the mark under the same goal lock. If a cut falls between the grant and the removal, the next start finds the mark again, the grant returns nothing, and `_pending_note(..., False)` removes the stale mark. Two tests (plain and renewal marks) prove one allowance, an unchanged budget and an unchanged `allowances` list.

## Decisions log

- No clamp to the function timeout: the numbers fit with 990 s spare and a test pins them. A clamp would need the driver to know the function start, which it does not. Open question 1.
- A withdrawal is read from the file, not from a new veto record: adding a record would be a second place to keep in step with the pop in `merge_judged`.
- Closed detection reads the list `Driver.pr_batch` already holds, so no new `gh` call shape.
- Sources, fetched this session: Kubernetes pod termination, https://kubernetes.io/docs/concepts/workloads/pods/pod-termination/: "When the grace period expires, if there is still any container running in the Pod, the kubelet triggers forcible shutdown." Emulated: the hold stays inside the grace period (the time limit) and is released early when its work is gone. Not emulated: a second grace period for the end steps. GitHub merge queue, https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue : a queued pull request that is closed leaves the queue. Unfetched in this lane beyond that summary; the rule emulated is that a closed entry leaves the wait at once.

## Open questions

1. Should the container pass the function's remaining seconds to the driver so the hold clamps to them? Recommendation: no, 990 s spare and a pinned test. Revisit if a run shows `container steps` over 600 s of end steps.
2. Should a head that moved (not a removed entry) also release the hold? Recommendation: no. A moved head makes `merge_judged` drop the window and judge again, which may open a new window the hold should wait for.
