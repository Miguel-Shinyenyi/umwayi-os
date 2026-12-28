# Research n01: follow up of the PR 598 audit

## Purpose

An audit of PR 598 found six items that were closed only in part. This page records what was changed, what was copied from systems that already solve the same problem, and what was left open.

## Current state

- Q-1870: `Driver.merge_judged` runs `merge_outside` after a pass that only refused. A fault in it is said with its type and keeps the count of the pass.
- Q-1839: `orient.ensure_map` builds the code map once per process before the first task slice, with `codemap.build` and the file `umwayi map build` writes. No network.
- Q-1817, Q-1843: a test runs the pin checker on the npm and pip install lines that `deploy/modal_projects.py` builds. All are pinned (Grok is `@xai-official/grok@1.0.116`).
- Q-1806, Q-1849: `container._save_on_term` holds the SIGTERM save of `run_slice`. A failure says one line with the exception type.
- Q-1852, Q-1793: in shadow mode `deploy/shadow.py` says only what the panel decided. Outside shadow mode the compare line stays.
- Q-1858, Q-1818: not changed, see the decisions log.

Flow: items 1 and 5 sit at merge in order and shadow mode (the panel stands in for the owner). Item 2 sits at task build, goals from the core up. Item 4 sits under every step, at preemption of the Modal container. Item 3 sits at the image build. Item 6 sits at the fix try.

### n02: guide review notes of G-0417 (PR 600)

- Note 2 (merge once, publish once): `tests/test_g0725a_pipeline_end.py` counted `_publish` calls, but its fake list of ready tasks ran dry after one read, so a second `publish_next` found nothing and was invisible. The list now stays full, and the test counts `publish_next` calls (one, with number 7) and the `publish` entries. A planted double publish in a copy of `Driver.merge_judged` passed the old test and fails the new one (`2 != 1`). A planted skipped publish failed the old test already and still fails (`0 != 1`).
- Note 3 (head moves inside the 5 s of the batch): nothing changed in code. `PrBatch` asks `gh pr list` with the fields `number,state,isDraft,mergeStateStatus,statusCheckRollup`. It holds no head. The merge step (`panelstep.merge` and `panelstep.finish`) never reads the batch: it calls `_gh_head` (`gh pr view --json headRefOid`) right before the merge and refuses with `head_moved` when the head differs from the judged one. Then `_gh_merge` runs `gh pr merge --merge --match-head-commit <judged head>`, so a push in the last instant is refused by GitHub itself. So a head change inside the 5 s costs at most a stale CI or state answer for the wait and the order (a pass that waits too long or looks one pass late). It never merges a head that was not judged. New tests: `tests/test_n02_review.py` (`HeadReadAgain`, `DriverHeadMoved`).
- Note 4 (closed pull request, fail open): when `gh pr list` and `gh pr view` both fail, `PrBatch.state` is None and `Driver.live_pulls` keeps the pull request. The merge step then reads the pull request itself. If that read works, a CLOSED one is refused with the word `closed` before any gate or judge. If it fails too, the word is `unreadable` (also no judge, and the owner is told). So the premise "GitHub unreadable and the closed word" holds only when the batch fails and the single read works. Both are pinned in `ClosedWhenGithubIsUnreadable`.
- Note 5 (Q-1803, one logbook writer): see the table below. The lock is `fcntl.flock` on `.umwayi/logbook.lock`, `_lock` at `umwayi/logbook.py:830` (try `LOCK_EX | LOCK_NB` at line 855, poll `_LOCK_POLL_SECONDS` 0.02 s at line 79, wait `LOCK_WAIT_SECONDS` 3.0 at line 76, `LogbookBusy` raised at line 865, hold note after `LOCK_HOLD_NOTE_SECONDS` 5.0 at line 77). The retry is `goalstate._when_busy` (`umwayi/goalstate.py:1599`, `BUSY_PAUSE_S` 0.5).

| Log (read only) | lines | logbook busy / hold line | other lock lines (not the logbook) |
| --- | --- | --- | --- |
| ~/Documents/once-self-e2e50-1827.txt | 666 | 0 | plan lock 4, task lock 2, run lock 1 |
| ~/Documents/once-self-e2e50-1516.txt | 832 | 0 | plan lock 1, goal lock 1, run lock 1 |

Both counts are a floor, not a measure. A wait that ends inside 3 s prints nothing, and a hold under 5 s prints nothing. The code has no counter of waits. Smallest counter, to add later (not in `logbook.py` now): in `_lock`, where the first `flock` fails, add one to a module integer `CONTENDED` and the seconds waited to `WAITED_S`, and print one line at the end of a slice (as `HOLD_LINES` does). The same number is available without touching `logbook.py`: count the `LogbookBusy` caught in `goalstate._when_busy`, which is the only case that matters (a wait that ran out).

Flow placement: note 2 sits at merge in order and publish of the next task (goals form PRs, one PR at a time). Notes 3 and 4 sit at merge in order in shadow mode (the panel stands in for the owner). Note 5 sits under every step that writes the record. No step was made more automatic: the changes are pins.

### Loosened assertions of PR 598

Diff read: `git diff 87dfa52a..83160d9a -- tests/test_g0717x_merge_path.py tests/test_g0721a_next_branch.py tests/test_deploy_driver.py tests/test_muse_try_06.py`.

| File | Test | Old assertion | New assertion | Reason and verdict |
| --- | --- | --- | --- | --- |
| tests/test_g0717x_merge_path.py | test_a_green_accepted_pull_request_is_told_to_the_merge_step_once | after the second `merge_watch`, `mergewatch.read` is `[]` | the second call writes PR 7 once more; a third call writes nothing | H-06 writes a head that is still ready again, so a skipped merge is not lost. Justified. The "said once" line check stays. |
| tests/test_g0717x_merge_path.py | test_the_green_first_step_asks_the_merge_step_before_anything_else | second `merge_green_first` returns 0 | returns 1, the third returns 0 | Same cause. Justified. |
| tests/test_g0721a_next_branch.py | test_a_window_that_has_ended_is_told_again_at_the_same_head | after the second `merge_watch`, the file is `[]` | the file holds PR 7 once, with no new line; a third call leaves `[]` | Same cause. Justified. |
| tests/test_deploy_driver.py | test_a_refused_merge_is_not_asked_again_at_the_same_head_and_is_asked_again_when_the_head_moves | pass 1 gives `(1, [7])`, pass 2 gives `(1, [7, 9])` | pass 1 gives `(2, [7, 9])` | A refusal that cost no judge ask goes on to the next pull request in the same pass (H-06). Justified. The next line `(0, [7, 9])` still pins that a refused head is not asked again. |
| tests/test_deploy_driver.py | test_a_merge_refused_for_red_checks_is_asked_again_at_the_same_head_once_the_checks_are_green | pass 1 `(1, [7])`; with `guard_list` pass 2 `(1, [7, 9])`; pass 3 reads `[7, 7]` (GitHub not read for 9, refused for another reason) | pass 1 `(2, [7, 9])`; pass 2 `(0, [7, 9], reads [7, 9])` | The count change is justified. NOT justified: both pull requests now carry `ci_not_green`, so the pin "a refusal for another reason does not read GitHub for its checks" is gone. Restored by the new test `test_a_refusal_for_another_reason_does_not_read_github_for_its_checks` (fails with `reads [7, 9]` on a build that reads for every refusal). |
| tests/test_muse_try_06.py | test_the_merge_step_asks_about_a_needs_owner_task_with_a_green_head | `(1, [7])` then `(1, [7, 8])` | `(2, [7, 8])` | Same cause as the first driver test. Justified. |
| tests/test_muse_try_06.py | test_the_head_is_read_once_per_pull_request_and_pass | pass 1 `1`, asked `[7]`, calls `[7]`; pass 2 `1`, asked `[7, 8]`, calls `[7, 8]` | pass 1 `2`, asked `[7, 8]`, calls `[7, 8]`; pass 2 `0`, asked unchanged | Same cause. Justified. The once per pull request and pass pin (calls) is kept. |

Count (n03, read from the diff above, guide G-0418 note 4): the exact number is eight old assertions whose expected value changed, in six tests. PR 600's body said seven; the guide said eight and was right. The eight, in order: (1) test_deploy_driver refused-merge test, pass 1 `(1, [7])` to `(2, [7, 9])`; (2) test_deploy_driver red-checks test, pass 1 `(1, [7])` to `(2, [7, 9])`; (3) the same test, `(0, [7, 9], [7, 7])` to reads `[7, 9]` (the one the table calls not justified, restored by a new test); (4) test_g0717x watcher test, `read == []` to `[7]`; (5) test_g0717x green first test, `0` to `1`; (6) test_muse_try_06 Q0582 test, `(1, [7])` to `(2, [7, 8])`; (7) test_muse_try_06 Q0506 test, `go == 1` to `2`; (8) the same test, the second `go == 1` to `0`. The one PR 600 missed is (8): the table row names it only as "pass 2 `0`". Four old assertion lines were also deleted, not changed: the second pass of the two driver tests, the second pass of the Q0582 test, and `(asked, calls) == ([7], [7])`. The g0721a row is not a loosening: its old assertion stays and two assertions and one pass were added, so the table has seven rows for six loosened tests.

Source for note 3: https://cli.github.com/manual/gh_pr_merge (fetched; `--match-head-commit`: "Commit SHA that the pull request head must match to allow merge"). Emulated: GitHub's own head match on merge. Not emulated: a merge queue that rebuilds on the queue head; the loop has one driver and one open pull request at a time.

## Decisions log

- Emulated: the GitHub merge queue keeps going when one entry fails. Source: https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue ("the merge queue automatically removes pull request #1 from the merge queue", and the next entry is rebuilt). So a refusal or a fault in one step does not stop the next step.
- Emulated: Kubernetes sends SIGTERM and waits a grace period before it kills. Source: https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/ ("first sending a TERM (aka. SIGTERM) signal, with a grace period timeout"). The delta save inside the grace stays, and a fault in it is now visible.
- Not emulated: a queue with a lock service. The loop has one driver, so a returned count is enough.
- Item 6 not done. `finish("already_done")` at the scope check means the files are in the task's tree and its checks pass. A fix try works on the branch, not on main. Marking the task done there would call a task done that no merge holds. When the files are in main, `satisfied_on_main` already closes it with no counted try and no bound (G-0716r). Before that, the free tries are bounded by SATISFIED_FREE and ALREADY_DONE_FREE. Past those bounds the task is not on main, so a counted try is right.
- Item 3 found no unpinned install, so nothing was changed in the image.
- n02: no code change for notes 3, 4 and 5; the merge step already re-reads the head and names it in the merge command. Only tests were added. No counter was added to `logbook.py` (guard file, and the brief forbids it).

## Open questions

- Should a task whose branch has the files and passing checks, but main lacks them, be merged as is by the loop? Recommendation: no. The merge step already decides it with the panel, and a close without a merge would hide the missing change.
- Should `ensure_map` also rebuild when HEAD moved during a long process? Recommendation: not now. One build per slice process matches the slice length; add a HEAD stamp if the next Modal run shows `not in the map` lines for files that exist.
- Should `logbook._lock` count contended waits and print the count at the end of a slice (Q-1803)? Recommendation: yes, as a later task by the owner of the guard file. Until then, count `LogbookBusy` in `goalstate._when_busy`, which needs no guard file change. The two e2e50 logs show 0, but they cannot show waits under 3 s.
- Should the merge step say `closed` when it cannot read the pull request at all? Recommendation: no. It cannot know; `unreadable` is true and it tells the owner.
