# Research G-0687e: reject reason word, a daily cap on new research topics, proxy token totals, pins in the fix prompt

## Purpose

Decision record for four owner-accepted recommendations (2026-12-26) after Modal run e2e34. Rows: R3-12, R3-11, R1-27 and the fix builder prompt. Owner stop: yes, because this changes the panel vote path, the research step, the credential proxy launcher and the fix prompt.

Risk first.

- The proxy writes a new file in a folder the project user can read. The file holds run words and two integers per run. It holds no key, no token, no path of a secret. The usage file stays in the root-only folder.
- A day cap that is too low makes votes abstain. The default is 20 new topics a UTC day. One constant (`research.DAY_TOPIC_CAP`) changes it.
- A 30 day age rule makes votes abstain when the web search fails and only old items exist. The owner chose this: research is mandatory, so a vote without fresh sources abstains.

## Current state

- A judge reject printed `Panel judge X: answered with a verdict (reject, unsafe) on S. Its reason is kept in the private note.` The reader saw a code and no cause (`deploy/judgelog.py`, `_say`; reader report e2e34_readC R3-12).
- `research.matching` returned every item that shares a word with the topic, whatever its age (`umwayi/research.py` `matching`). `needs_collect` looked only at the newest item. No cap existed on how many topics a day start a web collection (`deploy/researchstep.py` `ensure`).
- The proxy recorded bytes and calls per run word in `usage.jsonl` (root only, `deploy/proxylaunch.py`). `umwayi/agents.py` `_bedrock_report` read only the run's own printed counts, so a run without them settled as `unknown` (R1-27: 1000 UU held by two rows).
- `fix_builder_prompt` called `builder_prompt` without pins, so a fix try had no `Tests that pin these files` section (`umwayi/goalrun.py`).

## Decisions log

- D1 A judge reject names one word of `verdictwhy.REASON_WORDS` (secret, guard_file, push, deletes, network, runs_code, tests, no_research, off_goal, outside_scope, other, no_reason). Code picks it from the scrubbed reason by fixed keyword rows. The text never reaches the log. Proven system: a Kubernetes condition has a machine readable one word `reason` and a separate free `message`: https://github.com/kubernetes/community/blob/master/contributors/devel/sig-architecture/api-conventions.md#typical-status-properties . Copied: the one word. Not copied: the free message in the log. Test: `ReasonWord`.
- D2 A vote counts at most `research.DAY_TOPIC_CAP` (20) new topics per UTC day (`research.topic_cap_hit`, `note_topic`, file `.umwayi/research/caps.json`). `researchstep.ensure(..., capped=True)` is used by the votes in `deploy/panelstep.py`. At the cap it prints `research.LINE_TOPIC_CAP` once and returns False, so the vote abstains through the existing zero research rule. A topic already counted that day is never refused. Stored fresh items are used first (`needs_collect` runs before the cap check). Proven system: a daily quota that resets at a fixed UTC boundary: https://cloud.google.com/docs/quotas/overview . Test: `DayCap`.
- D3 `research.matching(root, topic, today)` leaves out items older than `MAX_AGE_DAYS` (30). `block` and the vote's research count pass the day. Callers that pass no day behave as before. Proven system: a stored response is fresh only for its max age: https://www.rfc-editor.org/rfc/rfc9111#name-freshness . Test: `Stale`.
- D4 The proxy adds the input and output tokens of each answer to a per run word total and writes `{"RUN": [in, out]}` to `tokens.json` in its own folder (`umwayi-tokens-*`, mode 0755, file 0644), by rename. Tokens come from the last 4096 bytes of the answer (`bedrockproxy.tokens_of`: the Converse `usage` or the stream's metadata event). Only status below 400 counts. The launcher passes the path in `UMWAYI_BEDROCK_TOKENS_FILE`. `proxyaccess.run_tokens` reads it. `_bedrock_report` uses it when the run printed no count. Proven system: a proxy that meters usage per key and request: https://docs.litellm.ai/docs/proxy/cost_tracking . Test: `ProxyTokens`.
- D5 The fix builder prompt gets the same section and cap as a task prompt. A test file that holds a failed CI test named in the fix packet is always in the list and first (`pinning.with_failed`, kind `failed`). Source as `docs/research-g0687a.md` D1: https://circleci.com/docs/guides/optimize/incremental-bazel-builds/ . Test: `FixPins`.

Sources of D1 to D5 were cited from what is known of those pages, not fetched in this run.

## Open questions

- The cap counts topics, not asks. Is 20 right for a hands-off day with many goals? Change `research.DAY_TOPIC_CAP`.
- The token regex reads `inputTokens` and `outputTokens` only. An invoke answer of a model family that names its usage in other keys gives no total, and that run stays `unknown`. Which families need a reader? Not seen in a real answer yet.
- The tokens folder is made by `tempfile.mkdtemp` in the container user's temp folder. On Modal the project user needs that path readable. This was not run on Modal.
- Old tests that store research with a fixed past date and then vote with the real clock will go stale after 30 days. `tests/test_g0657_research.py` `Judge` stores with `TODAY = 2026-12-25`. See the report for what was changed.
