# Research G-0715i: loop and lane robustness

## Purpose
Nine findings of e2e41 on lanes that died or idled. E41-30, E41-46, E41-47 (Q-1669, Q-1670): one task that ended as `running` (unlogged) ended the whole build loop, the lane sat idle 30 minutes and the slice exited 2 (a Modal failure). E41-31 (Q-1674): a try that was not counted was never started again in the loop run. E41-36 (Q-1679): a queued task waited with no reason. E41-32 (Q-1675): ten `could not write its record` sites had no cause line. E41-34 (Q-1677): a rule of platform opencode was blamed on the codex builder. E41-35 (Q-1678): run seconds and agent names in the table disagreed with the log. E41-09 (Q-1654): a gap row was lost on a busy logbook.
Flow place: tasks built in parallel (lanes), then the goal loop. The fixes make the lane keep going, the retry restart itself and the log say why.

## Current state
- `goalloop.odd_exit` and `task_fault`: a run that ends with exit 2 and state `running`, or with the word `unlogged` or `record`, is a fault of that task. `goalstate.mark_lost_one` puts it back to `queued` (`resumed`, at most 3 times, then `stopped (supervisor)`), `taskqueue` gap `task_fault` names the cause, one line says it, and `_after` returns None. The loop exit stays 0, so `deploy/driver.py` `once` (`worst`) stays 0 and Modal sees no failure. A task that really failed still ends the loop as before (test pinned).
- `goalloop._release_uncounted`: after `fix_run`, when the count of fix results did not change, the key `("retry", g, t, failed)` is given back (at most 3 times a loop run).
- `goalloop.wait_reason`: the line of a queued task no pass started ends with `reason window`, `order`, `earlier_task`, `files` or `no_blocker`.
- `goalrun.say_record_cause`: every `RECORD_FAILED` site prints `Cause of the record failure: the write of STEP failed (Class: text)`. The planning run's `log` stop printed nothing; it prints now.
- `goalrun.blame_trace` and `_stamped_for_another_run`: one `Blame trace:` line with the entry's rule, run id and platform and the five conditions of `_rule_is_other_platform`. Likely cause fixed: a block entry that names a run id that is not this run's AND a `Matcher fields: platform` of another platform is another run's, even when that run reserved nothing in the ledger (`several` was false and every older filter kept the entry).
- Seconds: `budget.run_rows` gave every run the seconds of the whole attempt. `loopspend.note_run` now keeps each run's own seconds (`builder RUN 5 UU in 40 s`). Names: not traced to a line (the reserve names the agent the CLI was started with); `collect_child` prints `Run RUN of the ROLE: goalrun drew agent X, the ledger reserve names agent Y` when they differ, so the next run shows the case.
- `GoalRun.queue_gap`: one more try after 3 s (outside the goal lock) before the `could not add the queue row` line.

## Decisions log
- Restart the failed task, not the worker. Kubernetes: https://kubernetes.io/docs/concepts/workloads/controllers/job/ (fetched 2026-12-27): "The Job object will start a new Pod if the first Pod fails or is deleted". The Job keeps running; `backoffLimit: 4` bounds it. Emulated: a bounded retry (`MAX_RESUMES` 3, `RELEASE_MAX` 3) and a worker that stays. Not emulated: exponential back off of the restart (the free restart wait of `goalrun` already doubles).
- systemd: https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html (fetched): "If set to `on-failure`, the service will be restarted when the process exits with a non-zero exit code". Emulated: the supervisor (the driver) restarts on a real fault only; a task fault is not a driver fault, so exit 0. Not emulated: `StartLimitBurst` windows (`MAX_RESTARTS` per hour exists already).
- Celery: https://docs.celeryq.dev/en/stable/userguide/workers.html (fetched): "For production deployments you should be using init-scripts or a process supervision system". A task error is the task's; the worker is supervised by another layer. Same split here: loop (worker), task (job), driver (supervisor).
- A new gap word `task_fault` instead of reusing `lost`: the cause word must be on the row. `tests/test_taskqueue_gap.py` pins the registry and changed.
- Pins changed: `tests/test_taskqueue_gap.py` (registry), `tests/test_g0714c_body_hold_ci.py` (the fake env gets `sleep` for the retry).

## Open questions
- Agent name mismatch (E41-35): the code that reserves a run under another agent than the one drawn is not traced. Recommend reading the new `goalrun drew agent` line on the next Modal run, then fix the one site.
- The `declared 10 UU` charge of a run whose CLI was off is not traced; the same line shows it.
- Live lines the next run must show: `ended in a way the loop did not expect (exit 2, state running, cause unlogged)`, `the fix try ... was not counted ... its key is released`, `reason no_blocker` or another reason word, `Cause of the record failure: the write of`, `Blame trace: rule`, `in N s` after a run's UU.
