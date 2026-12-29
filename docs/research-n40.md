# Research n40: a task whose pull request was closed is handled in shadow mode (e2e50, PR 595)

## Purpose

The owner: "this is a bug, this PR was closed ages ago". PR 595 (goal G-M0171 task T-01, branch umwayi/g-m0171-t-01) was closed on 2026-12-28 09:23:24Z. The loop moved the task from `in review` to `needs owner` (reason `pr_closed`, `goalci.note_closed_without_merge`, Q-0646). In shadow mode nobody decides, so every slice printed `Panel: pull request #595 is closed, so it is passed over; its task waits for the loop.` and `Panel: goal G-M0171 task T-01 reason pr_closed stays with the owner: the owner decides. No judge was asked, a vote cannot change that.` The task was parked for ever. `deploy/driver.py` said the panel reopens or replaces the pull request, but no code did.

## Current state

Reproduced with a fixture root (tests/test_n40_closed_pr_parked.py): a goal and task in `needs owner` (pr_closed), a fake GitHub saying CLOSED, shadow mode on. Old code: `panelstep.shadow_fix` returns None, so the driver prints the owner line. New code, in order:

1. Check main (option c). `panelstep._closed_pr` reads git alone, as `goal.close_satisfied` does: when every plain file the task lists has the same blob on the tip of main as on the closed task branch (N-43, audit 5 B1), or the task record says already_done, `record_merged` records the task merged (the rules of `panel_merged` apply). Line: `Closed PR #595: goal G task T is closed as merged, the work it lists is on main (commit abc).`
2. Else a gap row (option a). `gapfeed.SHADOW_CAUSES` and `needsyou.SHADOW_ROUTED` gain `pull_request_closed`; `notify.SHADOW_ROUTED` gains `pr_closed`; `gapfeed.shadow_cause` reads the reason alone for `pr_closed`, because tasks parked before this change have no cause fact. `goalci` now writes the cause fact for new parks. The row is titled `G T parked as pr_closed: plan the step that brings the work of the closed pull request to main...`. Line: `Closed PR #595: goal G task T is handed to goal creation (gap row Q-n, round 1 of 6).`
3. No loop. The same title is never fed twice, the line is said once per task and process, and a stopped goal, a dropped task or an unreadable record is not touched (the old line stands for those: the owner stopped them).

`driver.live_pulls` now says `goal G task T is handled as a closed pull request` instead of `its task waits for the loop` for such a task.

## Decisions log

- Why not (b), move the task so the publish path reopens the branch. The table allows `needs owner` to `queued`, `stopped`, `merged` only; `in review` (the state `publish` needs) is not reachable. Queued means a new builder run on a finished branch and a budget grant, and `goal._grant_allowance` and `_room_for_yes` deliberately give no allowance to a `pr_closed` task. A requeue would re-spend UU for work that is done.
- Why (c) first: it is cheap (one git read) and exact. Work that reached main by another pull request needs no plan.
- Why (a) after: it uses the e2e33 pattern (`config`, `leftover`), no change to umwayi/panel.py, a bounded count (one row per title, six rounds), and goal creation plans a replacement.
- Outside shadow mode nothing changes: `pull_request_closed` stays the owner's (`needsyou.TABLE`).
- Tests updated: tests.test_g0681b_owner (the closed pull request is no longer an owner cause in shadow mode) and tests.test_g0702g_lines (the kept cause is `dirty`; `pr_closed` is `panel holds`).

## Open questions

- Should the gap row plan a task that reopens the same pull request (`gh pr reopen`) when the branch still holds the commits? Recommendation: no; the closed pull request was closed by a person or a bot on purpose, and a replacement is plannable. Reopen is a publish action with a rule check; wait for a run to show whether goal creation plans it well.
- Live check needs the e2e57 root: PR 595 files may or may not be on main.

## Research

Gerrit, Introduction to user documentation, fetched 2026-12-29, https://gerrit-review.googlesource.com/Documentation/intro-user.html : "Sometimes during code review a change is found to be bad and it should be given up. In this case the change can be abandoned so that it doesn't appear in list of open changes anymore." and "Abandoned changes can be restored if later they are needed again." Emulated: an abandoned change leaves the open list and is restorable, never silently stuck. Here the closed pull request leaves the open list (`live_pulls`) and its task is either closed (work on main) or restored as a plan (gap row). Not emulated: a one click restore by a person; there is no person in shadow mode. GitHub merge queue behaviour on a closed request: unfetched.

## Flow

Goals form pull requests; tasks merge in order; the fix try handles what slips. A closed pull request is one that slipped: the loop parks the task (`pr_closed`), the panel stands in for the owner. This fix makes that step automatic: main check, else goal creation.

Live lines for the next Modal run: `Closed PR #595: goal G-M0171 task T-01 is handed to goal creation (gap row Q-...)` or `... is closed as merged ...` once, and no `reason pr_closed stays with the owner`.
