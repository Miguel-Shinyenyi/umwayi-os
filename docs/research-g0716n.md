# Research G-0716n: the review notes of G-0409 (PR 581)

## Purpose

The guide row G-0409 (2026-12-27) asked six things after PR 581. Where in the flow: this is the test and log layer under goal loops (tasks, lanes, the pool), not a new step. What it makes automatic: the plan lane backs off after a refused plan, each odd task resume is said with its cause, and the slice end and boot lines show the pool and the owner rules without a person reading files.
Pages fetched on 2026-12-27 (WebFetch). Quotes are cut to the length the fetch tool gave.

## Current state

### Fetched
- Google Testing Blog, Testing on the Toilet: Test Behavior, Not Implementation. https://testing.googleblog.com/2013/08/testing-on-toilet-test-behavior-not.html . Quote (a fragment as the tool returned it): "the actual test itself typically shouldn't need to change if the code's user-facing behavior doesn't change". Emulated: the loosened tests of PR 581 got a companion that pins the real behaviour with the release of uncounted tries left on, instead of mocking it away; the panel sets are exact again, computed from the roster. Not emulated: no rewrite of the old tests beyond what the notes named.
- Kubernetes docs, Pod lifecycle. https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/ . Quote: "After containers in a Pod exit, the kubelet restarts them with an exponential backoff delay (10s, 20s, 40s, …), that is capped at 300 seconds (5 minutes)." Emulated (Q-1687): a plan lane pass after a refused plan waits 10 passes, doubling, at most 120 (the same `PLAN_AGAIN_PASSES` and `PLAN_AGAIN_MAX` the loop run already used); a made plan clears it. Not emulated: no reset after a quiet period; the first made plan resets it.

### Unfetched (hints only, not relied on)
AWS Builders Library, Timeouts, retries and backoff with jitter: the idea of jitter. Not built: one lane asks the guide, so there is no herd to spread.

## The six notes

1. Weak tests. `tests/test_panel.py`: exact judge sets again (author claude-build gives exactly claude-guide and muse-a; the two authors not on the panel give one of exactly two sets). `tests/test_muse_try_06.py` Q0554Step3Tests: three rounds again, the fix is in the plan lane (Q-1687, below). `tests/test_g0716n_review_notes.py`: companions of test_loop_keeps_ready and test_g0658_halt_words with the release not mocked. `tests/test_g0715k_seed_cost.py`: the totals line is a literal text with its derivation.
   Q-1687: the plan lane set `planned` false in every pass, so its backoff never held and a refusing guide was asked in every round. Now `planned` stays true while `plan_fail_hist` is not empty AND a plan already waits, so `_keep_ready` waits (10 passes per miss, doubling) and the fill does not run. With no plan waiting the lane still asks every pass: the give up of Q-0656 (three equal failures end the lane, `Q0656PlanGiveUpTests`) depends on it. My first version backed off in both cases and broke those three tests in a shuffled run; the waiting plan condition fixed that.
2. test_muse_try_06 order and time: see Findings below.
3. Slice end line `Pool: spun up N, discarded M, UU spent U` (`deploy/driver.py` `pool_end_line`; UU from `pool.spent_uu`, which reads the settled ledger rows of pool names, kept in `.umwayi/pool.json` key `born` so a discarded agent still counts).
4. Rules only in the Mac copy: the list is below. Boot line `Rules: N rules, K only in the owner copy` (`umwayi/rulesdiff.py`, `Driver.rules_line`), from the root file and `git show HEAD:rules.yaml`. No rule text is read out or printed.
5. `pool.forget` deletes four files named after one pool name under `.umwayi/sessions` and nothing else. It now returns at once for a name that is not a pool name (a path piece could have reached another file). Pinned by `PoolForget`.
6. Each resume says `Loop: goal G task T was resumed (odd exit, cause X), resume N of 3.` before the task fault line (`goalloop.task_fault`, `goalstate.resumes_of`).

## Rules only in the Mac copy

Read only comparison of `umwayi-self/rules.yaml` with the tracked `rules.yaml` on 2026-12-27: 56 ids, titles only.

- `cc-yes-websearch`: Claude Code may search the web to read
- `cc-yes-search-tool`: Claude Code may run the search tool of umwayi
- `oc-yes-search-tool`: OpenCode may run the search tool of umwayi
- `auto-yes-opencode-search`: OpenCode may use its read only search tool
- `oc-read-more`: OpenCode may list folders and keep its todo list
- `builder-no-chain`: A builder shell command runs one command only
- `builder-no-git-output`: A builder git diff writes no file
- `builder-write`: A builder may write files in a goal worktree
- `builder-shell`: A builder may run five commands in a goal worktree
- `builder-shell-bare`: The same five commands with nothing after them
- `builder-unittest-nobytecode`: A builder may run the tests with python3 -B
- `builder-unittest-nobytecode-bare`: python3 -B -m unittest with nothing after it
- `builder-git-read`: A goal helper may read the history in a goal worktree
- `builder-git-read-bare`: git log, git show and git ls-files with nothing after them
- `goal-agents-run`: The named goal agents may start
- `goal-agents-start`: The named goal agents may work on goals
- `goal-budget-check`: Budget checks of goal runs are allowed
- `serve-read`: The local web page may read the state
- `publish-umwayi-os`: Finished task branches of umwayi-os may be published as draft pull requests
- `allow-tool-agent`: A helper may use a sub agent
- `allow-ls-read`: A helper may list a folder in a goal worktree
- `owner-lets-panel-approve`: The panel may approve a plan
- `owner-lets-panel-answer`: The panel may answer a retry
- `owner-lets-panel-merge`: The panel may merge docs, tests and code pull requests
- `owner-lets-queue-answer`: A caller with no terminal may answer a queue row
- `owner-lets-panel-record-merge`: The driver may record a pull request that is merged
- `builder-read-commands`: A goal helper may search and read with six shell commands in a goal worktree
- `builder-read-no-secrets`: A shell command never names a secret file
- `builder-repo-tools`: A goal helper may build the docs and check the CI map in a goal worktree
- `muse-build-read`: A Muse agent may read and search
- `muse-build-write`: A Muse builder may write inside a goal worktree
- `muse-no-guard-edits`: A Muse agent never edits the files that guard it
- `muse-no-secrets`: A Muse agent never touches secret files
- `muse-build-no-chain`: A Muse shell command runs one command only
- `muse-build-shell`: A Muse builder may run five commands in a goal worktree
- `oc-build-write`: An OpenCode builder may write inside a goal worktree
- `oc-build-write-filepath`: An OpenCode builder may write inside a goal worktree (filePath field)
- `oc-no-guard-edits-filepath`: OpenCode never edits the guard files (filePath field)
- `oc-no-secrets-filepath`: OpenCode never touches secret files (filePath field)
- `oc-build-no-chain`: An OpenCode shell command runs one command only
- `oc-build-shell`: OpenCode may run five commands
- `allow-ls-bare`: A helper may list the folder it is in, in a goal worktree
- `muse-build-read-commands`: A Muse helper may search and read with the same shell commands as Claude Code, in a goal worktree
- `muse-build-bare-commands`: A Muse helper may run ls and the two repo tools as Claude Code may, in a goal worktree
- `muse-build-no-git-output`: A Muse helper never writes a file through a git option
- `muse-build-read-no-secrets`: A Muse shell command never names a secret file
- `oc-build-read-commands`: An OpenCode helper may search and read with the same shell commands as Claude Code
- `oc-build-bare-commands`: An OpenCode helper may run ls and the two repo tools as Claude Code may
- `oc-build-no-git-output`: An OpenCode helper never writes a file through a git option
- `oc-build-read-no-secrets`: An OpenCode shell command never names a secret file
- `oc-perm-build`: OpenCode permission requests to edit or run are fine in a run
- `bedrock-agents-run`: The Bedrock agents may start
- `bedrock-agents-start`: The Bedrock agents may work on goals
- `bedrock-harness-run`: The Bedrock harness agents may start
- `bedrock-harness-build`: The Bedrock harness builders may build goals
- `bedrock-readers-start`: The Bedrock readers may guide, test and check goals

## Findings: order and time of test_muse_try_06

Method: a runner outside the repo loads every test of `tests/test_muse_try_06.py` (431 tests that run), shuffles them with a seed and runs them in one process; the clock (`time.time`, `datetime.now`, `date.today`) can be moved by N days. Read: three runs of the final code.
- seed 11, clock as is: 431 run, 0 failed.
- seed 33, clock moved +400 days: 431 run, 0 failed.
- seed 44, clock moved -400 days: 51 errors, all the same cause: `logbook: the date 2025-11-22 is before the date of the last entry (2026-11-06). Dates never go backwards.` The product refuses a date that goes back, and the fixture holds a fixed later entry. That is the logbook rule at work, not a flaky test; a clock that goes back is no scenario to fix.
- A first run with my first version of the Q-1687 backoff failed 3 tests of `Q0656PlanGiveUpTests` in two different random orders. That was a real defect of my change (found by the shuffle and fixed, see note 1), not an order effect.
Result: no order dependence and no forward time dependence found. The one failure of the auditor run could not be reproduced in 3 shuffled runs plus the plain runs of this lane, so its cause stays unknown. Suspects, not proven: the file system lock waits of `Q0629AnswerLockWaitTests` and the plan lane rounds under load (the Q-1687 asks per round gave a different count of new goals on a slow run). No change was made for it beyond Q-1687.

## Decisions log

2026-12-27: the pool name list `born` is kept (cap 512) so a discarded agent's UU is still counted.

## Open questions

Should the owner copy rules above move into the tracked template so a fresh clone has them? Recommended: no, they hold owner decisions (the file is an owner file); the boot line shows the gap every slice.
