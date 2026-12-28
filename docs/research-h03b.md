# Research h03b: time wasting code in the driver

## Purpose

Lane h03b (batch e50) takes the time wasters of `deploy/driver.py`: serial work that can be parallel, repeated reads and noisy logs (Q-1798, Q-1799, Q-1800, Q-1826, Q-1830). Where in the flow: the driver runs the panel steps after the loops of a slice (goals from the core up, tasks built in parallel and merged in order). The fixes make the CI wait, the judging of own pull requests and the state reads cheaper, so the merge of a green pull request is not late. In shadow mode the same steps stand in for the owner.

## Current state

- Q-1798: `deploy/ghbatch.py`. One `gh pr list --state open --json number,state,isDraft,mergeStateStatus,statusCheckRollup` answers every pull request for 5 s (`PrBatch`). A number not in the list is asked once with `gh pr view`. `drop()` runs after a judge or merge step in `own_pr_pass`. A reader replaced on `shadow` by a test is honoured. Test: a fake runner counts 1 call for 4 pull requests; the old way counts 4; the batch answers equal `shadow.ci_running` and `shadow.own_pr_facts` on the same JSON. Live line: none new; the count of `gh` calls per poll falls from N to 1.
- Q-1799: `judge_new` picks the pull requests to judge in order, then runs the judges through `votepool.run` (`UMWAYI_VOTE_PARALLEL`, default 2). Lines keep the pull request order. Test: a fake judge records 2 live at once.
- Q-1800: `rootstate.read` keeps its answer while the stat data (mtime ns, size, inode) of `LOGBOOK.md`, `queue.md`, `main-goal.md`, `units.yaml`, `rules.yaml` and every file under `.umwayi` is unchanged. A file changed in the last 2 s is never trusted. Switch: `UMWAYI_ROOTSTATE_SNAPSHOT=0`. Test: mtime or size change, new inode, racy file, other day, copy returned.
- Q-1826: `deploy/quietlog.py`. `_read` prints a child line once per key (halted goal, handled digest, goal budget, blame trace) and counts the repeats; one `Log: N repeated line(s) with no change were left out.` follows the loop of a slice. A changed text prints. In the e2e49 log, 27 halted lines for 15 goals become 15 plus the changed ones. Not covered: `Session: ... resumed` lines (21 and 13 repeats), the six identical `enforcement for guide` lines.
- Q-1830: the nine silent minutes (08:02 to 08:11) are not the nearby tests. The line before is `waiting for the checks of pull request #593 (pending) ... 660 s of the slice are left`; `_wait_for_checks` then polled silently up to 600 s. It now says `still waiting for the checks ... N s so far, at most M s more` every `CI_SAY_S` (120 s). The nearby tests (267 s, 07:31 to 07:36) ran 15 modules by design: `umwayi/nearby.py` says "when the plan says FULL SUITE only the first two lists run" (the text pins and the tests that pin the changed files), and `docs/research-g0714a.md` says the same. The line `(the CI plan says FULL SUITE: only the tests that pin the task files and the old text ran)` is true but easy to read as "the full suite ran". Wording left as is; suggestion: `(the CI plan says FULL SUITE, which CI runs; here only ...)`.

## Decisions log

- 2026-12-28: no edit to `deploy/shadow.py`; `ghbatch` copies the 10 line parse of `own_pr_facts` and a test pins that both agree. Reason: shadow.py belongs to lane h02b.
- 2026-12-28: the snapshot is on by default with a switch, as git trusts its index.
- Sources. Git racy timestamps, https://git-scm.com/docs/racy-git (fetched): "Git can incorrectly think files in the working tree are unmodified even though they actually are." Emulated: stat data as the key, and files changed in the last moment are not trusted. Not emulated: git's content compare for racy entries (a racy file is simply re-read). GitHub CLI `gh pr list`, https://cli.github.com/manual/gh_pr_list (fetched): "`-L`, `--limit <int> (default 30)`" and `--json <fields>`; one list call carries `statusCheckRollup` for many pull requests. Kubernetes work queue method for the vote pool is in `deploy/votepool.py` (unfetched here). Merge queues (GitHub, Zuul, Bors) wait for required checks: unfetched.

## Open questions

- Q-1801 (per goal locks, Sweep-05) is not started. Smallest safe first step: name every shared write path of the loop (`goalloop.py` claims, `queue.md`, `LOGBOOK.md`) in one table, then add a `fcntl` lock file per goal under `.umwayi/goals/<goal>/lock` taken only by writers of that goal's task files, with the goal loop (h03a) as the single caller. Recommendation: wait for h03a to land, since the loop is its file.
- Q-1803 (single logbook writer) is not started. `umwayi/logbook.py` is a guard file. Smallest safe first step: the vote pool already hops worker writes to the main thread (`logbook.MAIN_HOP`); extend that hop to the goal loop lanes before any new writer process. Recommendation: owner decision, because the logbook is a guard file.
- Should the nearby line say `FULL SUITE` at all? Recommendation: yes, with the added words above.
