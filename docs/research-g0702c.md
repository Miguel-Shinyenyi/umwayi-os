# Research g0702c: halted goals, goal creation, lanes, file line, log repeats

## Purpose

Fix the e2e36 faults of lane C (E36-03, E36-14, E36-15, E36-17 with E36-20 and E36-54, E36-50 with E36-39, E36-06 with E36-37 and E36-38, E36-11). Flow place: modules to goals (the grow pass and goal creation), then tasks in parallel by shared files. Every halted goal must end its leaf so the next module can start.

## Current state

- `umwayi/treesync.py` sent a leaf back only for a `failed` task with two failed fix tries or a conflict row. A `stopped` task (six goals `stopped (unanswered)` in e2e36) and a stopped goal changed nothing, so the leaf stayed `queued` and `deploy/maingoal.py` `_back_gate` kept "the goal tree still has open leaves".
- `treesync.run` counted an already back leaf again each pass, so the loop said "1 sent back" every pass, and no line said what the grow pass did with the leaf.
- `goalloop._fill_ready` printed "Goal creation pass: took N row(s)" before the gates that stop planning (no fresh plan, failed plan, open pull request, runnable goals at the cap).
- `goalfiles.busy_files` and `earlier_files` kept the files of a task in `running` state, also when its runs failed again and again (G-M0128, 11 minutes, four goals waited). The same wait line was said each pass.
- Fix try start and end lines carried no lane name. The `Audit:` line was memoed on the whole text, so a changed `Gaps queued` tail printed it again.

## Decisions log

1. A stopped task, or a stopped goal that is not fully merged, sends its leaf back (`treesync.HALT_COUNT`). `failed (budget)` needs no special case: open mode already starts a fix try with the per-run cap, and after the fix tries are used the existing rule sends the leaf back. After `BACK_REVETS` re-vets the leaf is closed stuck with a queue row (G-0695a). Emulated: Zuul gating, "if one fails, then changes that were expecting it to succeed are re-tested without the failed change" (https://zuul-ci.org/docs/zuul/latest/gating.html, fetched). Kubernetes Job (https://kubernetes.io/docs/concepts/workloads/controllers/job/): a Job ends Complete or Failed and its controller acts on that. The exact activeDeadlineSeconds sentence was unfetched (page truncated).
2. A leaf already back is not a change: `treesync.run` skips an event that leaves the tree equal. The loop says one line for each leaf sent back. The grow pass says `Main goal: leaf N vetted again (count K of 3), now <state>.` after it ran (`maingoal._vetted_again_lines`).
3. The pass line says `took` only when a plan can follow. Else one line `Goal creation pass: held, N row(s) wait, no goal is planned now: <reason>.` per reason (`goalloop._fill_hold`, `rowpass.held_line`). Emulated: journald drops repeats inside an interval, "all further messages within the interval are dropped until the interval is over." (https://www.freedesktop.org/software/systemd/man/latest/journald.conf.html, fetched). The cap already counted only runnable goals (`_runnable_goal_count`), so no change there.
4. A task whose last two runs both ended `failed` holds no file line while it runs or waits (`goalfiles.lets_go`, `FAIL_RELEASE` 2). A task in review holds as before. The skip line is said once per blocker. Emulated: Zuul re-tests the changes behind a failed change without it. A Kubernetes Lease taken over from a holder that makes no progress was unfetched.
5. Fix try lines carry the loop name, and the end line says seconds (E36-54). Build start and end lines already did.
6. `Audit:` head is gated on its own words, the gaps tail is a separate line, said only for new gap ids (E36-06). E36-38: the fetch line names the lock cause. E36-37: four different goals, not a repeat.
7. E36-11: `tests/test_g0702c_flow_scenario.py` runs the planted package flow: two unrelated goals building at once beside a three task goal, one combined pull request, tree sync, and a halted goal that does not hold the module.

## Open questions

- E36-17: the lane busy share (about 77 percent) cannot be read until a Modal run prints the new lane lines. The picker fixture shows three lanes fill once a failing goal releases its line.
- E36-37: the later add of an allowance has no line (`umwayi/goal.py`, outside this lane). Queue row: "Allowance: say once when the allowance was added after a not added yet line, for the same goal and task."
- E36-50 criterion "no builder for N seconds" is not built: the failed streak is the signal. Queue row: "File line: release the line of a task with no builder running for 10 minutes."
- Live lines for the next Modal run: `Main goal: leaf ... vetted again`, `Loop: leaf ... is back`, `Goal creation pass: held, ...`, `... no longer holds the file line (2 failed tries in a row)`, `... ended after N s. (loop build-N)`.
