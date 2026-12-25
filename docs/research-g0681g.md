# Research G-0681g: the money line, the store churn and the proxy noise

## Purpose

E2E 33 showed three kinds of noise and one unclear figure: 35 proxy lines `call N ... 200` in five minutes, a 16 MB session file saved every 3 to 5 minutes for about 100 KB of change, a Budget line that printed a cap the open mode lifts, and a cost gap row queued in open mode. This file keeps the sources and the choices.

## Current state

- Proxy: a call answered 200 is counted; one line per 300 s says the count per model (`deploy/bedrockproxy.py`, `call_done`, `flush_summary`). A call that is not 200 prints at once. The usage file still holds every call.
- Store: a unit over 1 MB that moved by less than 2 MB waits 30 minutes; the slice end saves it anyway (`deploy/sessionstore.py`, `QUIET_GROWTH`, `QUIET_EVERY_S`).
- Budget line: in open mode it says spent, the parts, the mode, that the cap does not hold a run, the metered figure, and that unknown work counts until the day ends (`umwayi/budget.py`, `cap_split_words`).
- Cost gap row: not queued in open mode (`umwayi/goalcost.py`, `feed_over`). The cost line still prints.
- Unknown spend: a settled run with no reading is charged at `unknown_worst_case`. The ledger counts per day, so it ends with its day. It is not stuck, it is a charge.
- Copilot `events.jsonl` (20510 KB) stays over the 20 MB file cap. It is an append only log: it cannot be compacted or rotated by a copy. The cap stays (a pass is 40 MB; one such file is half of it). The line naming it prints once.

## Decisions log

- Log folding: journald drops repeats beyond a burst in an interval and says how many were dropped. We fold instead of drop, so no fact is lost. Source: [journald.conf](https://man.archlinux.org/man/journald.conf.5.en).
- Incremental backup: rsync copies a file when size or modification time differs, and says that this misses edits that change neither. We keep the signature check and the content hash, and add a size threshold for big units. Source: [rsync man page](https://man.archlinux.org/man/rsync.1.html), [rsync, Wikipedia](https://en.wikipedia.org/wiki/Rsync).
- Unknown usage: billing systems charge an estimate and settle against the true figure later. Source: [Oracle estimated usage](https://docs.oracle.com/en/cloud/saas/subscription-management/fasmq/how-can-i-bill-using-estimated-usage.html). We keep the estimate (the worst case) and let the day end close it. A true up for a run whose proxy usage is known is not built: the ledger takes one settle per run.

- Settle note: the loop line `run ended after N s` is now followed by the `Budget: run R reserved ... released` line of each run settled during it (at most four), inside a driver slice only (`umwayi/goalloop.py`, `settle_notes`).
- Allowance: it is not added while the worktree cap is met or a leftover blocks the start, and the next yes adds it (`umwayi/goal.py`, `_cannot_start_now`).
- Agent results: a task that finishes before `after_exit` (a rule blocked a tool, a denial, a stop) now leaves a line for each role that ran (`umwayi/goalrun.py`, `_note_unrecorded`). This was the cause for the G-M0128 builder: `after_block` finished the task first.

- Copilot `events.jsonl` (N7-E4, RB-17, RC-21): a `.jsonl` log over the 20 MB file cap is saved as its last 8 MB, cut at a line start, and said once (`deploy/sessionstore.py`, `TAIL_BYTES`, `_copy_tail`). A log is read line by line, so the tail keeps what a resume needs; any other file over the cap is still left out. The guide's `.claude/projects` unit goes first in every pass (`FIRST_UNITS`).
- Proxy line time (N7-E6): a call's label takes its time when the line is written (`late_label`), so a call that ends late prints its end time and the log stays in order. A line that is not 200 carries the `Bedrock proxy:` tag.
- Task budget with no history (RB-28): `taskuu.SIZE_FALLBACK_UU` gives 150, 300 and 500 UU for the size classes 1-3, 4-8 and 9+, never under the floor and never over the ceiling. Pin changed on purpose: `tests/test_g0509_task_uu.py` no history case (was the floor, 30).

## Open questions

- A Bedrock aider run with no `Tokens:` line settles as unknown (worst case). The proxy usage file would price it, but the launcher runs as root and the project user cannot read that file (`deploy/proxylaunch.py`, `separated`). A usage reply from the proxy would change its guard (POST only), which is an owner decision. Not built.
