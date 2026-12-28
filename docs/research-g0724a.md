# Research G-0724a: a merge is recorded at once, whoever made it, and main follows origin

## Purpose

Fix three faults of Modal run e2e49. Flow position: goals form PRs, a PR merges, the merge frees the files of waiting tasks. This fix makes the record of a merge automatic: `goal merged` needs the merge commit on the local main, and the driver now brings main there itself. Linked from [panel.md](panel.md).

1. E49-10 (Q-1816): after the panel merged 594 at 09:03:02Z the record failed at 09:03:20Z (`That commit is not on the local main`). Lane B of PR 591 never worked live.
2. E49-08 (Q-1814): PRs 592 and 593 were merged by a person; the record came 28 minutes later at a slice start, and task G-M0172 T-01 was built again (up to 600 UU).
3. E49-04 (Q-1808): `the planning run of goal G-M0177 did not start (main_behind_origin)` eight times in ten minutes, and main moved only at the next slice start.

## Current state

Fetched 2026-12-28.

1. GitHub merge queue, https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue (fetched). Quote: the queue checks "the pull request's changes pass all required status checks when applied to the latest version of the target branch." The page does not say how the queue learns of a merge made outside it. Emulated: work is judged against the latest base, so the driver fetches and fast forwards before it records a merge. Not emulated: the queue's own temporary merge branch.
2. Zuul gating, https://zuul-ci.org/docs/zuul/latest/gating.html (fetched). The page says nothing on a change merged outside Zuul. Closest sentence: "Zuul will merge change A followed by change B, leaving this queue:". No finding is claimed from it. Zuul's event stream (a merged event from the code host) is named from memory and is unfetched.

Findings in the code:

- `Driver.release_after_merge` calls `Driver.record_merged(only=N)`, which calls `panelstep.record_merged`, which runs `umwayi goal merged G T --commit SHA`. That command (umwayi/goal.py) refuses a commit that is not on the local main. The driver fast forwards its root only at a slice start (`care_root`) and the loop only before a task start and when idle (`goalsync.take_main`, `take_main_idle`).
- The merge record ran only at a slice start and after a panel merge. Nothing recorded a merge made by someone else between slice starts.
- The `main_behind_origin` line comes from the plan lane child. The driver only relayed it.

## Decisions log

- New `Driver.catch_up_main(why, take=None)`: one call of `goalsync.take_main` (the existing fetch and `merge --ff-only` with the run lock and clean root checks; no second implementation). Moved: prints `Loop: main was fast-forwarded to origin/main.` Not updated: one fixed line per reason in a slice, `Loop: main could not be updated now (REASON), so WHY. The next pass tries again.` Never raises.
- New `Driver.main_has(sha)`: git `merge-base --is-ancestor`. False only when git says no or the commit is unknown. A root that is not a git repo answers True, so the record asks as before (old tests and fixtures keep working).
- `record_merged` (used by the panel merge release and by the slice start) fast forwards first when the commit is not on main, and skips the record when main cannot move. The retry is the next pass. The `could not be recorded as merged` line is said once for a merge in a slice, not each pass.
- New `Driver.watch_merged`: at every `PANEL_LOOK_S` tick (60 s) of a slice it records each task in review (or needs owner, failed) whose pull request GitHub says is MERGED, whoever merged it. Same path as above. Line: `Loop: N merged pull request(s) recorded in this pass, so the files are free.`
- Plan lane: `_read` sets a flag when the child prints `did not start (main_behind_origin)` and passes that line once for each goal text; the next tick calls `catch_up_main`. Main moves once when no run holds the lock. With a lock held, one line per slice.
- Files: only `deploy/driver.py` changed in code. `deploy/panelstep.py` is unchanged: its record function already returns False for a refusal. `tests/test_g0713e_audit.py` stub gained `main_has` and `_said_once`.
- The move is done by `goalsync.take_main`, which holds the run lock alone. While a goal run holds it the answer is busy (`a goal run is going`), so a root with live builds is not moved under them.

## Open questions

1. A root with builds running all slice never gets main moved by this path (busy), so a record then waits for the slice start or a gap between runs. Recommendation: accept. The `goal merged` rule needs main to hold the commit, and moving main under a running build is what `take_main` refuses by design (G-0084). A later task could record by the commit on `origin/main` instead of local main, but that changes the rule of `goal merged`, a guard command, so it needs the panel.
2. One `gh pr view` per task in review each minute. Recommendation: keep; at most a few pull requests are open (one open own PR at a time).
