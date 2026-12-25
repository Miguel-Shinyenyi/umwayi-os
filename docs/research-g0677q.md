# Research behind G-0677q (builds, locks and leftovers of Modal run e2e32)

## Purpose

Show which proven systems the five fixes copy. Rule: a failure recovers by itself. A needs-owner outcome is allowed only when no
automatic path exists, and the log line then says which path was tried.

## Current state

| Fix | Proven idea copied | Source |
| --- | --- | --- |
| A fix try after a `no_commit` goes to another builder (`goalfix.last_try_no_commit`, `_pick_rotated_builder`) | Nomad reschedules a failed allocation and prefers a node that did not host a previous attempt. Kubernetes Jobs retry up to a backoff limit and anti-affinity steers a retry away from a node. | https://developer.hashicorp.com/nomad/docs/job-specification/reschedule, https://kubernetes.io/docs/concepts/workloads/controllers/job/, https://kubernetes.io/docs/concepts/scheduling-eviction/assign-pod-node/ |
| A busy goal lock is a wait with backoff and jitter, not a failed candidate (`goal._approve_locked`, `lock_backoff`) | A non blocking lock fails at once, so the caller retries. Retry schedulers back off. | https://stackoverflow.com/questions/29067893/, https://buildkite.com/docs/pipelines/configure/retry |
| A leftover branch of a task whose tip main holds is parked under a kept name at the start (`_Run.park_leftover_branch`); a branch with work main lacks stays and is said | CI cleanup removes stale workspaces by rule. Safe branch cleanup checks for unmerged work first. | https://plugins.jenkins.io/ws-cleanup/, https://how2.sh/posts/how-to-git-version-control-clean-stale-branches/ |
| The worktree cap gives trees back up to 3 rounds before it ends the start | Same garbage collection idea: collect under pressure, look again. | https://plugins.jenkins.io/ws-cleanup/ |
| The no commit line says tree changed yes or no and whether umwayi commits for the platform; the last line is the helper's last 3 lines without the budget footer | Show the fact that tells the cause, fold the noise. | (none needed) |
| An agy build run that changed nothing is cut at 300 s, and the first denial line ends it | Cut a stuck job at a time limit, retry on another worker. | https://buildkite.com/docs/pipelines/configure/retry |
| Saved changes of a failed try are applied to the next try's tree (`goalpatch`) | The retry starts from the work of the failed attempt, as a CI cache restores a workspace. | (own design, checked by tests) |

## Decisions log

- 2026-12-25: a branch is never deleted. It is moved to `umwayi/kept/...` with plumbing that already exists, so no commit is lost.
- 2026-12-25: only a branch whose tip main holds is parked. A branch with commits main lacks stays: no automatic path exists for it.
- 2026-12-25: the allow flag of agy is not changed. A denial ends the run at once and says the word.
- 2026-12-25: Refill follows open mode for a task with no budget figure. A task whose budget is spent still waits (G-0666a).

## Open questions

- Should a branch with unmerged commits of a failed task be parked too after a fixed age (for example 24 h)? Jenkins workspace cleanup and
  branch cleanup guides use an age rule. Not done: the age would be a new rule.
- The 300 s cap of an agy run is a constant (`AGY_BUILD_RUN_CAP_S`), not a unit or agents.yaml value.

## Age rule for a leftover branch with unmerged work (added)

- `LEFTOVER_PARK_AFTER_S = 24 h`. Jenkins' workspace cleanup (https://plugins.jenkins.io/ws-cleanup/) and the branch cleanup guides
  (https://how2.sh/posts/how-to-git-version-control-clean-stale-branches/, https://stackoverflow.com/questions/3184555/cleaning-up-old-remote-git-branches)
  clean by an age rule and check unmerged work first. Here the work is not deleted: after 24 h the branch is moved to `umwayi/kept/...`,
  one line names it with `git branch BRANCH KEPT` to restore it, and a gap row (reason `leftover`, `gapfeed.feed`) asks the panel.
- Why 24 h: a day lets the loop's own retries and the panel rounds use the branch, and a dead branch does not hold a slot a second day.
- Until 24 h: the loop's own leftover recheck (G-0518, up to its MAX_RECHECKS) retries the task. Starting a fresh worktree on the branch tip
  as the base, after a scope check of tip against main, is not built: it would change the start path of a first build. Open.
