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

## Open questions

- Should a Bedrock aider run with no token report be re-priced from the proxy usage file by run word? It would turn unknown into measured. It needs the settle code in `umwayi/agents.py`.
- The settle note `Budget: run R reserved ...` prints in the run's result lines. The driver log does not forward a goal build's result lines, so it never shows there.
- The builder run of G-M0128 was missing from the agent results table. The record code and the table round trip pass in a test; the cause in the Modal run is not found.
