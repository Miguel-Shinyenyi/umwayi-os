# Research g0702g: refusal names, gap counts, owner routing

## Purpose
Fix three faults of the e2e36 run: the refusal line printed `agent <redacted>` (E36-30), the gap line said `0 of 5 open, held by none` while a refusal read a larger total (E36-16, E36-31), and nine waits showed as `needs owner` in shadow mode (E36-19).

## Current state
- Refusal line: `umwayi/refusalnote.py` `describe` scrubbed the whole line, and `scribe._KEYISH` masks any token of 20 or more characters, so `u-bedrock-opencode-gptoss120b` was masked. Now an agent name of the shape `u-` plus lower case words is placed after the scrub; every other name and all cause text stay masked.
- Gap count: `gapfeed.is_full` refused at a total of 10 rows (`MAX_OPEN + MAX_WAITING`) even when no row held a slot, and `holders` printed `none`. Now no holder means not full (aging then applies as before: `_unfed`), and when the total refuses, `holders` names the held rows, the rows whose plan waits and the total.
- Owner routing: `worktree_not_made` joins `needsyou.SHADOW_ROUTED` and `gapfeed.SHADOW_CAUSES` (a gap row, no person). The steps line (`deploy/driver.py` `_flow_names`) shows `panel holds N` for shadow routed reasons (`notify.SHADOW_ROUTED`) and keeps `needs owner` for the rest.
- Kept with a quoted owner decision (`needsyou.TABLE`): `budget_said_ask` ("money is the owner's"), `agent_exit_3`, `worktree_not_clean` ("uncommitted work may exist only there"), `broker_lost`, `guard_file_changed`, `unchecked_tool_call`, `provenance_not_recorded`, `agent_cannot_be_gated` ("a set up of the owner's"), `pull_request_closed`.

## Decisions log
- Mask known secret values, not names (GitHub Actions secret masking, https://docs.github.com/en/actions/security-for-github-actions/security-guides/using-secrets-in-github-actions, unfetched). Emulated in part: names of a fixed shape skip the mask.
- A wait is not full when nothing holds the slot (bounded concurrency with a pending queue, as in `gapfeed.held_rows`). Kubernetes Job (https://kubernetes.io/docs/concepts/workloads/controllers/job/, unfetched this round): a limit ends work, it does not leave work waiting on a count nobody can see.
- Shadow mode: the panel stands in for the owner; only money, keys and publishing stay human. Not emulated: moving `worktree_not_made` to a failed try, because `queued` may not move to `failed` (`goalpacket.TRANSITIONS`).
- Touched beside the assigned files: `umwayi/needsyou.py` line 51 and the table text of `worktree_not_made`, `deploy/driver.py` `_flow_names` and its caller, `umwayi/gapfeed.py` `SHADOW_CAUSES`, `is_full`, `holders`. `umwayi/goalpacket.py` and `scribe.py` are unchanged.

## Open questions
- `main_behind_origin` (stale) stays `loop`: two such tasks did not move in e2e36. Check the next run for the cause (is `root_now_current` reached?).
- `agent_cannot_be_gated` in shadow mode still waits for the owner; decide whether a gap row fits.
