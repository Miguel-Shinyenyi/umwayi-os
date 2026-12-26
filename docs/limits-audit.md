# Limits audit (G-0700a, E36-13)

## Purpose

Owner order 2026-12-26 (twice): umwayi-os must not be limited to do its work. Shadow mode: the panel stands in for the owner. Only money, secrets and publishing stay human. This file lists every limit that stops work or hands work to a person, re-checked in code, with LIFT or KEEP. A KEEP needs a quoted owner decision. Where none exists the row is LIFT. Research: [research-g0700a.md](research-g0700a.md).

## Current state

Code lines are in `umwayi/` unless a path says `deploy/`. Test column: `tests/test_g0700a_limits.py` (T) or an older pin.

| Limit | Where | Stops or hands to | Call | Owner decision or reason | Status |
|---|---|---|---|---|---|
| File classes (never paths) | panel.py:143-163 | the owner | LIFT in shadow, KEEP outside | "no never panel in shadow mode" (2026-12-25) | done in G-0699 |
| Never actions: budget raise, spend cap raise, secret change, enforced flag, publish or submit outside | panel.py:163 | the owner | KEEP | rules.yaml `No` rules stay: money, secrets, publish (same memory, 2026-12-25) | kept |
| Fix cap 3 tries | goalfix.py:34 | task to `needs owner (fix_cap)` | cap KEEP (ends a runaway), hand off LIFT | none keeps the owner step; "stop saying work should go to me" (2026-12-19) | built: panelstep.py `_chain_end`, T |
| Panel answers per cause (5, fix_cap 2 in shadow) then "goes to the owner" | needsyou.py:165-185, panelstep.py `_rechecks_used` | the owner | LIFT in shadow | same | built with the row above, T |
| Gap row cap 5 | gapfeed.py:23 | gap waits for a slot | KEEP the count, LIFT the stop | none; waits already queue in `.umwayi/gap-waits.json` (gapfeed.py:300-343, serve_waiters) | verified |
| Auditor "held back by the cap" | auditor.py:143 | finding dropped each slice | LIFT in shadow | none | built: waits in `.umwayi/auditor.json`, oldest first, T |
| Owner plan cap 5 | goalloop.py `MAX_OWNER_PLANS` (:135), counted in `_owner_plan_goals` (:2266-2278) | plan lane | LIFT in shadow | "the panel should approve the task" (2026-12-19) | the loop counts 0 in shadow. The driver still skips a plan with the word `plan_cap` (deploy/driver.py:2232 and :2587, e2e37 saw it four times): the two disagree, so the row is NOT done; queued as E37-22 |
| Ready plan cap 3 | goalloop.py `MAX_READY_PLANS` (:133) | plan lane count | KEEP as a lane count | not a stop: no goal waits for a person | verified |
| Worktree cap 8 | goalgit.py:50, goalrun.py `finish("worktree_cap")` (:3732, :6959) | task to `needs owner (worktree_cap)` | LIFT hand off | KNOWN-LIMITS 229 is disk, no owner decision | built: in shadow the task parks as `worktree_cap_wait` and queues again (goalrun.py:2906 `CAP_PARK_CAUSE`, goalloop.py:3892 `_requeue_capped`); after the retries the panel answers no by name (goalloop.py:3536 `LINE_CAP_ENDED`) |
| Bench 4 h on a tool block | goalrun.py `HARD_FAULT_S` (:1681), `AMEND_BENCH_S` (:1679, 20 min), `RULE_SWAP_S` (:1680, 5 min) | builder out of the draw | LIFT for rule blocks, KEEP for a builder that changed nothing | "only the model's usage limits being reached do" swap (2026-12-18) | built: a rule block swaps the builder at once (`swap_on_rule_block`, goalrun.py:4711), a read only call no rule matched benches it 20 min while the panel votes. The 4 h bench stays for a helper that changed nothing |
| Per run cap 600 UU | goalbudget.py:69-82 | one run ends | KEEP | "keep the open budget mode" (2026-12-23); the cap ends a runaway, the day cap is only reported | kept |
| Bedrock stop at 5 percent of credits | bedrockgate.py:20 | Bedrock route | KEEP | owner G-0376 "stop at 5 percent of credits" (2026-12-23) | kept |
| Bedrock model families and price line | memory | route choice | KEEP | "output price <= US$2.50 per 1M tokens" (2026-12-24); allowed list 2026-12-23 | kept |
| One open PR on umwayi-os | goalpr.py `slot` (:580) | next PR waits | KEEP | "run one PR at a time" (2026-12-14) | kept |
| Ask timer: stopped (unanswered), cause `deadline_passed` | goalpacket.py `deadline_passed`, goalstate.py `approval_renewed_entry` (:1268) | task stopped after 24 h plus 6 h panel grace | KEEP as a terminal bound after one renewal | no owner quote for the number. In shadow mode the panel renews the ask once (goal.py:1731 `_panel_renews`, log entry `Approval renewed`, tests/test_g0703d_ask_renewal.py), then the stop is terminal | built; open question 1 asks only whether one renewal is enough |
| Project deadline (driver) | deploy/driver.py:1398 | slice does not start | KEEP | the owner's date in deploy/projects.json (Open Agentic Web Challenge ends 2027-01-11) | kept |
| Judge bench 1 h on silent answers | deploy/judgelog.py `SILENT_OUT_S` (:113) | judge out of a vote | KEEP | none: cost guard; the vote seats a reserve judge, so no work stops | open question 2 |

Every `needs owner` cause in `goalpacket.CAUSES` (goalpacket.py:121-152), classified. Who answers comes from `needsyou.TABLE`.

| Cause | Reason word | Call | Why |
|---|---|---|---|
| rules_said_ask, tool_blocked_by_rule | ask | LIFT (panel yes once for a read only call) | needsyou.py:60; the rules stay the owner's |
| budget_said_ask | ask | KEEP | money; "never raise budget" (never actions) |
| agent_exit_3 | ask | KEEP | the helper's own Ask me first |
| result_unparsed, result_incomplete, packet_changed, tip_moved, check_unclear, guide_unclear | unclear | LIFT (panel yes once when every tester verdict passed) | needsyou.py:54-59 |
| broker_lost, unchecked_tool_call, guard_file_changed | unclear | KEEP | a security control ended or saw what it could not check |
| run_lock_busy | busy | LIFT (a retry) | needsyou.py:53 |
| worktree_not_clean | dirty | KEEP | uncommitted work may exist only there |
| worktree_leftover | leftover | LIFT (clean tree removed, else gap row) | needsyou.py:50 |
| worktree_cap | leftover | LIFT (loop reclaims, queues again) | see the worktree row |
| main_behind_origin | stale | LIFT (loop queues again, Auto-7) | no decision is left |
| provenance_not_recorded | config | KEEP | the owner's own setting |
| agent_cannot_be_gated, worktree_not_made | config | KEEP | a set up of the owner's |
| agent_exit_64, helper_denied | config | LIFT in shadow (gap row; the denied builder is benched, no flag set) | the allow flag itself stays the owner's (G-0626) |
| fix_cap | fix_cap | LIFT in shadow | built, T |
| pull_request_closed | pr_closed | KEEP | a closed pull request is the owner's decision |

Stopped causes: kill_switch, owner_stop, owner_answered_no, rules_said_no are the owner's own words (KEEP, nothing waits). deadline_passed: see the ask timer row.

Totals: main table 17 rows: LIFT or LIFT-in-shadow 9 (file classes, fix cap hand off, panel answers then owner, gap stop, auditor stop, owner plan cap, worktree cap, bench on rule blocks, ask timer renewal), KEEP 8. Built: all but the owner plan cap, where the driver's `plan_cap` skip still disagrees with the loop (E37-22). Cause table 25 causes: LIFT 14, KEEP 11. Line numbers move with every change: a name in code ticks is the stable pointer, a number is the place at the time of writing (2026-12-26).

## Decisions log

- 2026-12-26 fix cap: the cap stays (it ends a runaway, as a Kubernetes `backoffLimit`). The hand off to the owner is replaced by one named panel answer, no, after the allowed automatic answers: line `Chain end: goal G task T cause C used its N panel answers, so the panel answers no ...`. Gates stay: rule `panel_answer`, day gate, owner causes (money, keys, guard files, closed PR) never reach it. Outside shadow mode the old line stays.
- 2026-12-26 auditor: in shadow mode findings the cap holds wait in `.umwayi/auditor.json` key `waiting`, served oldest first. Line: `(N waiting in .umwayi/auditor.json: queued oldest first when a slot frees)`.
- Flow position: these limits sit between "goals" and "tasks built and merged". The change makes the step after a task's retries automatic: the goal halts, and goal creation replans from the gap row.

## Open questions

1. Ask timer (`deadline_passed`): the panel renews the ask once in shadow mode (built). Keep one renewal, or allow more? Panel recommendation: one, then the terminal stop, which hands to nobody.
2. Judge bench 1 h (judgelog.py `SILENT_OUT_S`): keep as a cost guard? The vote seats a reserve judge either way.
3. Per run cap 600 UU: raise? Owner decision 2026-12-23 keeps open mode; the number is the owner's.
4. Not done (queue row text): "Owner plan cap in shadow: the driver skips a plan with `plan_cap` (deploy/driver.py:2232, :2587) while the loop counts 0 owner plans in shadow; make the driver count the same, so no plan waits for a person (E37-22)". The worktree cap and the 4 h bench rows of the earlier version of this list are built (see the table).
