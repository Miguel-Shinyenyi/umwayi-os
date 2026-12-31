# Research n57: the Bedrock route is its own helper in the panel quorum

## Purpose

Owner order 2026-12-30: "yes, edit umwayi/panel.py for the Bedrock route key". A read only Bedrock reader judge (platform `opencode`, provider `amazon-bedrock`, owner switch `bedrock-judges`, see research-n56.md) was the same helper as `u-opencode`, so one Bedrock voice and one `u-opencode` voice gave one helper and no quorum. Now the route counts as its own helper, `bedrock-opencode`, so one Bedrock voice plus any other helper give two helpers.

## Current state

- `roleseats.helper_key(agent)` returns `bedrock-opencode` for an OpenCode row on `amazon-bedrock`, else the platform word. One function, one place.
- `shadow.platforms_of` returns that key (it is the helper of each name). Every panel count reads it: `panel_problem`, the author's helper, one judge per helper, the pool (`judge_pool`, `JUDGE_ORDER` has the new key), the short case over agents, the reserve and the stand in, the roster line of the driver, the supply lines.
- `shadow.cli_platforms_of` returns the real platform (`opencode`) for code that starts or repairs a CLI: the session repair, the resume test (`JUDGE_RESUME_PLATFORMS`), the readiness mark `cli=`, the limit window, the error words and the short prompt block (`judgeprime.cap_data`).
- `umwayi/panel.py`: one line changed, `PANEL_PLATFORMS`, and two comment lines added above it (see the report for the diff). `platforms_problem`, `pick` and `_by_agent` are unchanged: they count the words they are given.
- Helper marks: `roleseats.out_today`, `roleseats.return_time` and `modelturn.mark_helper_after_judge_limit` read and write the helper mark by `helper_key`. A usage limit of `opencode` marks `opencode` only. A limit of the Bedrock route marks `bedrock-opencode` only. The login mark (`platforms-at-limit.json`) was already keyed by platform and provider. A route pause and a credit floor close only the Bedrock rows (`route_paused_names`, `bedrock_judge_words`).
- Author rule: a Bedrock voice may judge a plan of `u-opencode`, and the reverse. The two share no provider and no model (the key `opencode` has other providers than `amazon-bedrock`), so they differ by model by construction. The existing rule stays: the author's own helper gives no judge, so a Bedrock author is judged by other helpers.
- Live line: `Judge supply: Bedrock reader judges are on (N rows, cheapest model X, credits left Y UU); bedrock (V voices) counts as its own helper`, and the roster line `Judge roster: N agents of H helpers, K outside the projects.json panel.` counts H with the route as one more helper.

## Decisions log

- Emulated: Kubernetes scheduler topology spread, a failure domain is a named key and pods spread over keys, not over node names (https://kubernetes.io/docs/concepts/scheduling-eviction/topology-spread-constraints/, unfetched). Here the key is the login and quota behind a judge. Not emulated: weighted domains.
- The route key is derived in one function (`roleseats.helper_key`) from the two facts the platform limit mark already uses (platform and provider), so the quorum and the usage marks cannot disagree.
- `platforms_of` keeps its name and now means the helper, because 20 call sites count helpers. Nine call sites need the CLI and read `cli_platforms_of`. A test patches neither.
- No change to `umwayi/logbook.py` or `umwayi/amend.py`. `amend.py` and `deploy/amendvote.py` test `in panel.PANEL_PLATFORMS` and accept the new key.
- n60 (e2e61): the probe record is read by the row's CLI too. `roleseats.cli_route(platform, provider)` is the one place; the Bedrock readers read `bedrock-opencode`, no longer the not working `opencode`. `roster_left_out` counts the pool by `helper_key` and says `not_in_roster_unknown` for an unexplained row (the word `not_eligible` is gone).
- n60 (e2e61, 25 of 51 agents `not_working`): the record is `.umwayi/session-probe.json` row `opencode` (or a route probe), carried on the Volume; no session probe ran in that slice, and `probecount.recorded` counted a row of any age while `worked` needs a fresh one, so an old row closed the CLI for good. Fixed: a record outside the freshness window is no record. New line: `Judge roster: CLI X is not working by its probe record: <where>, day D, did not work, N tries.`
- Not done: Bedrock Converse (`bedrock`) and Aider on Bedrock (`bedrock-aider`) keep their own platform words, as before.

## Open questions

- Should a Bedrock voice with the same model family as the author be excluded? Recommendation: no change now. The rows differ by provider, and the allowed families are not used by `u-opencode`. Revisit when an OpenCode row on another provider runs a Bedrock family model.
- Should the key appear in a project panel list typed by the owner? Recommendation: yes, it is allowed (`panel_problem` accepts it), but the judge roster adds the voices itself when the switch is on, so the owner need not.
