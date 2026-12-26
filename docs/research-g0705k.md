# Research g0705k: panel vote fallback, deferred votes, platform limits

## Purpose

E37-10: six queue votes ended with no verdict in e2e37 (10:44 to 10:46) because the revote needed a judge of another platform and only the guide was left. E37-12: one slice gave 0 votes. E37-13: a swap drew u-vibe-build while judge u-vibe was at its usage limit.

## Current state

Flow place: shadow mode, the panel stands in for the owner, queue decision rows go to two judges (step: panel chat to main goal to queue rows).

- `deploy/shadow.py` `reseat_fallback`, `reseated_fallback`: after `reseat_next` finds no judge of another platform, shadow mode seats another model of a platform already drawn from the same roster. Closed seats stay closed: builder, seated judges, writers, usage limit, not ready, switched off. agents.yaml is not edited.
- `deploy/shadow.py` `defer_vote`, `deferred`, `undefer_vote`: a vote with no free seat is kept in `.umwayi/votes-deferred.json` with a cause word (`no_seat`, `judge_at_limit`).
- `deploy/panelstep.py` `queue_decisions`: deferred rows are asked first in the next slice; the no seat line is said once per slice; the row line says the vote is kept, not "no verdict".
- Two accepts still come from two platforms when two platforms are free: the fallback runs only after that rule found nobody.
- `umwayi/roleseats.py` `platform_limited`: a usage limit (`mark_out_shared`) also marks the platform and provider; `eligible` and the judge seat check leave all its agents out.

E37-12 reading of the log (10:46 to 10:48): vibe was at its limit, copilot was refused with limit words and put out for the slice (10:40), droid's primer timed out after 90 s (10:48:02), codex and the guide met the logbook lock (19 s, E37-11, 10:43:51 and 10:45:31). The summary line lists every judge that was silent once in the slice. The log gives no per-ask line for codex at 10:46 and 10:48, so that cause is not proven. The fallback seats a free model of a drawn platform instead of stopping at the other-platform rule.

## Decisions log

- Fallback only in shadow mode (owner order: no user). Other modes keep the old text.
- A lone verdict never counts as two. The vote is completed by a second seat or deferred.
- Source (fetched): https://zuul-ci.org/docs/zuul/latest/gating.html : "Any changes beyond this number are held in the queue without running jobs." Emulated: a change that cannot run now is held in the queue, not dropped. Not emulated: Zuul's speculative merge.
- Raft and Paxos quorum, Gerrit single reviewer policy: unfetched, named only as the idea of fewer seats with the same rule.
- Platform bench: a usage limit is of the login, not of the model. Applied to platform plus provider. A slow start mark (share off) does not bench the platform.

## Open questions

- Why codex and the guide were silent at 10:46:20 and 10:48:14 is not in the log; the next run needs a per-ask silence line.
- A platform whose quota is per model (not per login) is benched whole by this rule. If one exists, queue a per-platform exception row.
- Live lines to look for: no repeated `no judge of another platform` for six rows; `Queue decision Q-...: no seat is free to finish the vote` then a verdict in the next slice; no `Limit swap` to an agent of a platform at its limit.

## Addendum E37-15 and E37-16 (e2e37 10:52 to 10:54)

- E37-15: `judges_for` failing (no two platforms free) sent six queue rows to the owner. In shadow mode `shadow.judges_fallback` now seats two free agents of the same roster (two platforms first), and with fewer than two free the row is deferred to the head of the next slice. Other modes keep the owner line.
- E37-16: a reject with a verdict but no reason after the second ask keeps its verdict (G-0702d counted it as unclear and the streak benched u-codex for one hour). The judge is not benched. The risk named by G-0702d, one judge that always says `unsafe`, stays visible in the line `reject without a reason after a second ask, the verdict is kept`.
- Live lines: no `goes to the owner (no panel could be seated)` in shadow mode; no `gave no usable answer 3 times in a row` for a judge that answered reject.
