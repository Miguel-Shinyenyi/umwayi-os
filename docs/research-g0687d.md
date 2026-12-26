# Research G-0687d: the shadow ask deadline and the worktree cap wait

## Purpose

In shadow mode there is no person. Two waits of run e2e34 still behaved as if one would answer. An ask waited 24 h (plus the panel's extra time) before it ended. A task held by the worktree cap filed a gap row that cannot free a worktree. The owner decided both in chat on 2026-12-26. This file records what the code did, what changed, and the proven system each change copies.

## Current state

- The deadline of an ask is `now + wait_hours * 3600` (umwayi/goalstate.py, `change_state`, the `needs owner` branch). `wait_hours` is the goal's value, default 24 (umwayi/cli.py:176 `--wait-hours`, `goalstate.start_goal`, umwayi/goalwatch.py:17 `WAIT_HOURS`).
- After the deadline the panel has `PANEL_GRACE_S` (6 h, G-0686b) before the task is denied (`goalstate.grace_s`, `with_panel`, `deny_expired`).
- `gapfeed.SHADOW_CAUSES` held `worktree_cap` under `leftover`, so a capped task got a gap row (umwayi/gapfeed.py). A row holds one of five gap slots and frees no tree.
- The loop's sweep (`goalrun.free_worktrees`, `reclaim_worktrees`, `sweep_idle`) gave trees back at the start of a run. `goalloop._clear_leftover_task` does not retry a `worktree_cap` wait: it clears only the kinds `folder`, `registration` and `task-branch`, and the cap is kind `cap`. So after the drop of the row the task had no retry path.

## Decisions log

1. Shadow ask deadline of 2 h (owner chat 2026-12-26). `goalstate.SHADOW_WAIT_HOURS = 2` and `goalstate.wait_hours_for(root, goal)` give `min(goal wait_hours, 2)` in shadow mode (`panelbackup.shadow_on`), else the goal's own hours. `change_state` and the repair path use it. The 24 h default and the non-shadow pins stay. The loop line when an ask passes it (`goalloop._hand_to_panel`) is fixed: `waited 2 h for an answer (shadow mode, no user). It is not stopped: it goes to the panel for 6 h more ...`, said once per task. The panel's extra time stays at `PANEL_GRACE_S`; then the task is denied by `deny_expired` unless the panel works on it (`gapfeed.panel_holds`). A shorter goal value (`--wait-hours 1`) is kept. Source: a Kubernetes Job ends at `activeDeadlineSeconds` with no operator: https://kubernetes.io/docs/concepts/workloads/controllers/job/#job-termination-and-cleanup
2. No gap row for `worktree_cap` (owner chat 2026-12-26). `worktree_cap` is out of `gapfeed.SHADOW_CAUSES`. `gapfeed.cap_held` is true in shadow mode when the cause of the task's last state entry is `worktree_cap`; `gapfeed.feed` returns None for it, and `panelstep._hand_to_goal_creation` returns `waits` and writes no row. `needsyou.SHADOW_ROUTED` keeps `worktree_cap`, so the wait is not on the owner list.
3. The retry path. `goalloop._requeue_capped` runs each pass after `_clear_leftover`: for a shadow task that needs an answer with the cap as cause and automatic answers left (`needsyou.recheck_left`, up to `MAX_RECHECKS`), it runs `goalrun.free_worktrees`; if `goalrun.worktrees_full` is then false it queues the task again (`owner_answered_yes` move, queue row closed) and says one fixed line: `Loop: goal G task T waited for a free worktree (worktree_cap, shadow mode). Trees were given back, so it is queued again. No gap row was made.` Each retry is counted (`needsyou.bump`). After the limit the task waits for the 2 h deadline and the panel's 6 h, then is denied. Source: the Kubernetes scheduler keeps a pod that does not fit in an unschedulable queue and tries it again when the cluster changes: https://kubernetes.io/docs/concepts/scheduling-eviction/scheduling-framework/
4. Pins changed on purpose. `tests/test_g0644_unanswered_ask.py` advanced 24 h in shadow mode; it now advances `SHADOW_WAIT_HOURS` (comments in the file). `needsyou.TABLE["worktree_cap"]` text no longer names `SHADOW_CAUSES`; the pin of G-0681b (`PANEL`, no `owner chooses`, `SHADOW_CAUSES` subset of `SHADOW_ROUTED`) still holds.

Tests: tests/test_g0687d_shadow_wait.py (10 tests; 8 fail on the code before).

## Open questions

- The URLs above are the documentation pages of the named systems. I did not fetch them in this run, so the quotes are from memory of their content, not checked text.
- The retry limit for a capped task is `MAX_RECHECKS` (5). The owner may want a smaller number.
- The 2 h deadline is a constant, not a rule in `rules.yaml` or `units.yaml` (not edited by me). Proposed text if the owner wants it there: `shadow ask deadline: 2 h`.
- A task capped outside shadow mode still gets a gap row as before (a person may be there).
