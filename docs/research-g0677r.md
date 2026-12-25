# Research: shadow mode waits, gap row cap, session store, Copilot check (G-0677r)

## Purpose

Run e2e32 showed five faults: Needs you notices in shadow mode (no owner), gap rows at 8 of 5, a session store that re-saved a 16 MB unit
every pass, a Copilot check line with no text, and a cost line with no reason. This file records what proven systems do and what was copied.

## Current state

- Shadow mode: `gapfeed.feed` feeds `config` (helper_denied, agent_exit_64), `leftover` (worktree_cap) and `unclear` waits as gap rows;
  `goal.handled_gap` reads them as handled; `deploy/notify.py` sends no owner notice for them (or for failed tasks) in shadow mode.
- Gap rows: `gapfeed.is_full` bounds held rows (MAX_OPEN) and waiting rows (MAX_WAITING); a row first seen a day ago with no change is parked at once.
- Session store: units that waited for the pass cap go first next pass; a file over the file cap is named once.
- Copilot check line ends with the scrubbed first output line (120 characters at most). Cost line names the open budget mode.

## Decisions log

- Auto-remediation first, a person last. PagerDuty Event Orchestration triggers automation actions before a responder is paged:
  https://docs.pagerduty.com/ai-automation/aiops/event-orchestration . Copied: a shadow wait becomes a gap row (an action), not a page.
- Mute what the system handles. Alertmanager inhibition mutes alerts that another alert explains: https://prometheus.io/docs/alerting/latest/alertmanager/ .
  Copied: a handled wait sends no owner notice; the owner list shows only what no row handles.
- Retry budget then dead letter. SQS moves a message to a dead-letter queue after maxReceiveCount receives:
  https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-dead-letter-queues.html . Copied: a gap row with no change for 3 rounds is parked.
- Age out stale items. actions/stale closes inactive items after a set time, and activity restarts the counter:
  https://docs.github.com/en/actions/tutorials/manage-your-work/close-inactive-issues . Copied: one day without change parks the row at once.
- Skip unchanged data by metadata first. restic compares file metadata, and reads bytes only when it differs:
  https://restic.readthedocs.io/en/stable/040_backup.html . Copied: the store already did this (size, mtime, digest); the fix is fair order under the pass cap, not more hashing.
- Each automatic action prints one fixed line: the gap queued line, the parked line, and the one line per oversized file (once).

## Open questions

- A failed task whose gap row is open still sits on the owner list; only the notice is silenced. A drain for old failed goals is not built here.
- Closed old rows are only parked when the stale record file survives between slices.
- The row cap cannot stop a waiting-plan row from returning to a slot when its plan is approved; the total is bounded instead.

## Links

- Linked from `docs/panel.md`.

## Round two (RC9, RC19, old goals, stale record)

- A failed task is on no owner list in shadow mode: `goal.shadow_failed` says the panel holds it (gap row open, or queued next slice). Source for the idea: the PagerDuty auto-action and SQS dead letter pages above.
- A cost over cap gets a `cost` gap row in shadow mode (`gapfeed.feed_cost`), no budget or mode change.
- Halted goals close after one day (`shadowresolve.STALE_HOURS` 24, equal to `gapfeed.OLD_ROW_S`), as actions/stale closes inactive items: https://docs.github.com/en/actions/tutorials/manage-your-work/close-inactive-issues . The close keeps its backup and the revert command, nothing is deleted.
- `root/.umwayi/gap-stale.json` lies in the home snapshot (only logins and `root/.umwayi/opencode` are left out); a test saves and restores it. Metadata-first change checks as in restic: https://restic.readthedocs.io/en/stable/040_backup.html
