# Research G-0715k: the seed, amendments, cost lines and Bedrock refusals of run e2e41

## Purpose

Findings of run e2e41: E41-45 (Q-1668), E41-52 (Q-1671), E41-33 (Q-1676), E41-48 (Q-1672), E41-51 (Q-1673), E41-08 (Q-1652), E41-17 and E41-18. They sit at the end of the owner's flow (goals, tasks, PRs, slice). The step made automatic: after the seed, an applied amendment is checked against rules.yaml; a 413 teaches the cap; a 400 is a free restart; the cost lines say what they rank.

## Current state

- Seed: `deploy/seed.py` `REPLACE_TRACKED` replaces rules.yaml with the owner's Mac copy every time it is staged. `umwayi/amend.py` kept the record as `applied` and nothing compared it with the file. The 06:07 refusal of tool_search proved the rule was gone.
- 413: `aiderbedrock.learn_cap` needed `limit < cap`. For qwen3-next both are 1024000, and the body was 1039619. The fit line printed only when a file was left out.
- 400: `bedrockproxy` logged `NOT_RETRIED_400`; `goalrun` had a class for 413 only, so an exit 0 with no change was benched 4 hours and counted.
- Cost: `top_line` was the tail of `Slice spent`; rows apart came from the loop log, `not settled` from the ledger.
- Session store: units are already skipped by size and mtime signature and by content digest (`save_changed`). What was missing is one line that says the totals.

### Built (the code now)

- `amend.recheck_applied` (called by `Driver.recheck_amendments` after `seed.place`): kept / reapplied / re-proposed, one line every slice, also at 0 with the reason. A missing rule is written again from the record's stored text only when the record carries the owner Yes of Q-1626 (`owner_yes`, stored by `apply_in_shadow`, or an unused Yes row for the exact text, which is consumed). Otherwise `owner_question` files the question again (one row). A backup of the seeded file comes first.
- `aiderbedrock.learn_cap(..., body)`: a body over a limit that equals the cap lowers the cap by the overshoot and 8 KB. `end_on_proxy_body` prints `Aider fit after the 413: body N bytes, limit M bytes, over by K bytes; ... before, ... now` on every 413 end.
- `goalrun.proxy_400`: cause word `input_too_long` or `rejected`; same end as the 413 (`proxy_body` cause, free restart once, agent out of the draw); `learn_cap_400` lowers the cap by a quarter so the next prompt is fitted. The proxy line keeps 300 characters and names the cause.
- `budget.top_line`: measured first, declared second, each row labelled; own line (`Driver.top_cost_line`); rows apart count the ledger's unsettled reserves, as the spend line does.
- `sessionstore.LINE_TOTALS` at the slice end. `goalloop.settle_notes(own=)` names only the lane's own runs. `container.run_slice` reads the lease before the boot lines.

## Decisions log

No built-in default. `rules.decide` answers only from rules.yaml; every Yes comes from that owner file, and since Q-1626 a panel write needs the owner's Yes. A Yes in code would be a second, invisible rule source and would skip that gate. A-0004 already proposes `auto-yes-opencode-search`; item 1 now keeps it in force. Open question text for the owner: "Add the read only Yes rule auto-yes-opencode-search (platform opencode, type tool_search) to the Mac copy of rules.yaml, so the seed carries it. Recommended: yes; it only reads, the always owner stop and the No rules stay."

## Sources (fetched 2026-12-27)

- Kubernetes declarative config (https://kubernetes.io/docs/tasks/manage-kubernetes-objects/declarative-config/): "The `kubectl apply` command calculates this patch request using the configuration file, the live configuration, and the `last-applied-configuration` annotation stored in the live configuration." Emulated: the amendment record is the last applied state, rules.yaml the live state; a difference is corrected from the record. Not emulated: a field level merge.
- Terraform resource drift (https://developer.hashicorp.com/terraform/tutorials/state/resource-drift): "By default, Terraform compares your state file to real infrastructure." Emulated: compare record with file at every slice and say the result. Not emulated: a refresh-only apply that silently rewrites the record; here a missing rule needs the owner's Yes.
- MDN 413 (https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Status/413): "The server might close the connection or return a `Retry-After` header field." Emulated: a 413 and a 400 are the server's limit, not the client's fault; the try is not counted and the next request is smaller. RFC 9110 section 15.5.14 itself was not readable through the fetch (truncated); unfetched.
- Git racy-git (https://git-scm.com/docs/racy-git): "it also compares the contents with the object registered in the index entry to make sure they match." Emulated: the session store already compares stat data first and content only when it is ambiguous; no change needed there.

## Live lines the next Modal run must show

- Boot, after the seed: `Amendments applied: N (kept after the seed), reapplied M, re-proposed K` (with `(no amendment is applied)` at 0).
- A 413: `Aider fit after the 413: body ... limit ... over by ...` and, for qwen3-next, `the body cap of qwen.qwen3-next-80b-a3b is now 1000189 bytes`.
- A Bedrock 400: `ended on the Bedrock proxy's refusal of its request (upstream 400, cause input_too_long)` and `this try is NOT counted`; proxy line `... not retried by the proxy ... (cause input_too_long)`.
- Slice end: `Top 3 cost (settled, measured first, then declared): ... UU measured, settled in ...` as its own line; its reserve rows equal the `not settled` count.
- Slice end: `Session store: P pass(es), S unit(s) saved, K skipped ..., T s.`
- A second container: one line `another container holds the lease` and no boot block. Lane settle notes carry no judge run ids.

## Open questions

1. rules.yaml of the Mac must carry A-0004's rule, or the seed drops it every slice and the panel writes it again from the record. Recommendation: add it to the Mac copy (text above).
2. The real session store cost is the Volume write of whole growing units. Appending only a delta to a log is not atomic; not built. Recommendation: wait for the new totals line to show whether it matters.
