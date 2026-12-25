# Bedrock harnesses (OpenCode and Aider)

## Purpose

Two coding agents with tools run as builders on the Amazon Bedrock route: OpenCode and Aider (guide row G-0380, owner order 2026-12-24). Non-Anthropic models only (G-0378). Models: OpenCode takes the 8 ids that passed the file task and the price rule (see `The 12 model file task`); Aider starts with `qwen.qwen3-coder-next` and `openai.gpt-oss-120b-1:0`. `qwen.qwen3-coder-30b-a3b` is Legacy under the owner rule of 2026-12-23 and is not added. The text only Bedrock route is in `docs/bedrock.md`. The two switches are `bedrock-opencode` and `bedrock-aider` (owner order of 2026-12-24: the route word first, then the tool). Both are ON by default since the owner's order of 2026-12-24 (G-0559: "turn them on by default and create their agents"). That word overrides the guide's row G-0380, which said off until the 3 task test passes; the owner knows the 3 task test has not run and that the credential read gap (`Honest limits of the deny`) is documented. The word `0` turns each off, and each has its own environment word, `UMWAYI_CLI_BEDROCK_OPENCODE` and `UMWAYI_CLI_BEDROCK_AIDER`.

## Current state

Built in G-0554 (OpenCode half and the shared test kit), G-0380 (Aider half) and G-0557 (the two halves in one stack, the rename, the gaps below). Not run: every test uses a fake runner or a fake program, no network, no AWS call, no real OpenCode or Aider start. Status of both: TRIAL.

Gaps closed in G-0557: (a) the 5 percent stop counts the spend of both harnesses, (b) the public root check applies to both, (c) an agent row can start the Aider route, (d) the shell deny of OpenCode and a credential scan of every harness run log. (e) G-0560: a credential proxy, so the harness holds no AWS key (`The credential proxy`). What stays open is in `Honest limits of the deny` and `Open questions`. The proposed agent rows and the smoke command lines are in `Proposed owner text and smoke commands`.

### OpenCode

- Route: provider `amazon-bedrock` in `OPENCODE_ROUTES` (`umwayi/agents.py`). The four gates of the research are open for this provider only: (1) `OPENCODE_ROUTES` and `opencode_route`; (2) the inline config allows `provider.use` and `integration.use` for `amazon-bedrock` after the deny of everything else; (3) no `AWS_*` name is added to `OPENCODE_ENV_NAMES`; (4) `providers["amazon-bedrock"].settings` holds `region` and (G-0560) `baseURL`, the endpoint of the credential proxy, and no `profile`. The region comes from `providers.bedrock` of units.yaml (default `us-east-1`). Nothing secret is in the environment, argv or the config: the environment gets the two dummy words and the local token (`The credential proxy`).
- Models (G-0557): the 8 ids of the file task table below that pass the owner's price rule (`BEDROCK_OPENCODE_MODELS`): `openai.gpt-oss-20b-1:0`, `openai.gpt-oss-120b-1:0`, `qwen.qwen3-coder-next`, `qwen.qwen3-next-80b-a3b`, `minimax.minimax-m2.5`, `amazon.nova-lite-v1:0`, `amazon.nova-micro-v1:0`, `global.amazon.nova-2-lite-v1:0`. `bedrock_opencode_refused` first applies `routeplatform.bedrock_refused` (the Anthropic line, the owner's families, the Legacy set), then the price line (`OpenCode Bedrock: model costs more than US$2.50 per 1M output tokens`) for the three dear ids, then the no tool line for `qwen.qwen3-32b-v1:0` (`OpenCode Bedrock: this model has no tool use through Converse ...`), then the list. An `anthropic.` or `claude` id, with or without `us.` or `global.`, is refused when the agents file is checked and again when the inline config is made. `tests/test_g0554_bedrock_opencode.py` fails for any such id, checks the 8, the refused ones and the price rule against the rate rows proposed in `docs/bedrock.md`. The Aider route keeps its own two ids.
- Use as a builder: an `opencode` agent row with `provider: amazon-bedrock` (no new platform word). The role draw sees it as the `opencode` helper once the switch is on.
- Switch: `bedrock-opencode` in `umwayi/clienable.py`, not in `DEFAULT_OFF` (on by default, owner order 2026-12-24). Environment word `UMWAYI_CLI_BEDROCK_OPENCODE` (0 or 1; 0 turns it off), owner flag file `SWITCH_CLI_BEDROCK_OPENCODE`, command `python3 -m deploy.container cli PROJECT enable bedrock-opencode`. It is separate from the `opencode` switch: an `opencode` row on another provider is not affected. A row on provider `amazon-bedrock` counts under this switch and no other `opencode` row does (`clienable.ROUTE_CLI`). With the switch off, `run_agent`, the role draw (`roleseats`) and the warm turn (`orient`) skip the row with exit 2 and the line `Agent NAME: the CLI bedrock-opencode is switched off ...`.
- Login files (G-0560): `.aws/credentials` and `.aws/config` are copied into a slice only while the text route `bedrock` is on (`logins_off` in `deploy/container.py`). The two harness switches no longer copy them: a harness reaches Bedrock through the credential proxy, which reads the login folder of the Volume itself. If `bedrock` is on as well, the files are in the project user's home again and the gap below is open for that slice.
- 5 percent stop and public root: the `_reserve` step of `agents.py` treats three kinds of row alike (`agents.is_bedrock_route`: platform `bedrock`, platform `bedrock-aider`, platform `opencode` with provider `amazon-bedrock`). A root that is not `public: true` gives exit 2 with `private_repo_named`, a root with no `bedrock` provider in units.yaml gives exit 3 with `provider_unknown`. No credit reading gives exit 3, 5 percent or less left gives exit 2.
- What the stop counts (G-0557): the ledger row of a run carries the agent name and the platform, not the provider. A run of platform `bedrock` or `bedrock-aider` counts by its platform. An `opencode` run counts when its agent name is a row of agents.yaml with `provider: amazon-bedrock` (`bedrockgate.harness_agents`, read by `budget.harness_names`). So `umwayi budget status` and the gate of a start show the credits left after the spend of all three. A row renamed or removed from agents.yaml after it spent is no longer counted: the owner keeps the names. No new unit row was needed. An `opencode` run on Bedrock is priced by tokens at the model rates, not by the platform `opencode` reading: see `The 12 model file task`.
- Run log: the message stream of an OpenCode run on Bedrock is kept (`harnesstest.LogTee`, the first 4 MiB) and scanned with `harnesstest.scan_credentials` when the run ends. A hit ends the run with exit 2 and the fixed line `Harness run failed: credential_in_log. A credential shaped string was found in the run log (the value is not shown)`, whatever the exit code of OpenCode was. The standard error of OpenCode (G-0565) goes to a temporary file, is read back at the end, written to the same place as before and scanned the same way (`_harness_leak`); a hit gives the same line and exit 2. Aider's output and error stream were already scanned.
- Install pin: OpenCode 2.3.0 (`deploy/imagecmds.py`). On 2026-12-24 the `digest` of the release asset `opencode-linux-x64.tar.gz` of tag `v2.3.0` on `anomalyco/opencode` was read from `api.github.com/repos/anomalyco/opencode/releases/tags/v2.3.0` (121569810 bytes) and is `sha256:fc0f81522aceeabac47693d88389efa2bc517ce74c2c38fd6967819fcc6e4d3b`. It matches `OPENCODE_SHA256`. Nothing was downloaded.

### The 12 model file task (OpenCode 2.3.0 on Bedrock, Modal, 2026-12-24)

The owner ran one task on each of 12 models: create `ok.txt` with tools. 11 passed. `qwen.qwen3-32b-v1:0` failed: it printed the tool call as text and wrote no file (no tool use through Converse). It is kept out of the OpenCode list and stays a model of the text route (guide and panel).

Price rule (owner, 2026-12-24: do not let the expensive models eat the free credits): a model of the OpenCode builder list has an output price of at most US$2.50 per 1M tokens (`BEDROCK_OPENCODE_MAX_OUTPUT_USD`). Three models passed the file task and are refused for this route with the fixed line `OpenCode Bedrock: model costs more than US$2.50 per 1M output tokens`: `global.moonshotai.kimi-k3.1` (20.00), `global.amazon.ergo-1.0` (3.00) and `amazon.nova-pro-v1:0` (3.20). Nova Pro stays a panel and guide model in the Bedrock text route, which is not touched. The prices are those of the rate rows proposed in `docs/bedrock.md`; a test reads them.

The run times were not given to this branch, so the seconds column says so.

| model | result | seconds |
| --- | --- | --- |
| `openai.gpt-oss-20b-1:0` | PASS | not reported |
| `openai.gpt-oss-120b-1:0` | PASS | not reported |
| `qwen.qwen3-coder-next` | PASS | not reported |
| `qwen.qwen3-next-80b-a3b` | PASS | not reported |
| `minimax.minimax-m2.5` | PASS | not reported |
| `amazon.nova-lite-v1:0` | PASS | not reported |
| `amazon.nova-micro-v1:0` | PASS | not reported |
| `global.amazon.nova-2-lite-v1:0` | PASS | not reported |
| `amazon.nova-pro-v1:0` | PASS, not allowed: price (US$3.20 per 1M output tokens) | not reported |
| `global.moonshotai.kimi-k3.1` | PASS, not allowed: price (US$20.00 per 1M output tokens) | not reported |
| `global.amazon.ergo-1.0` | PASS, not allowed: price (US$3.00 per 1M output tokens) | not reported |
| `qwen.qwen3-32b-v1:0` | FAIL (no tool use through Converse) | not reported |

Spend and rates. A Bedrock settle prices tokens at `models.NAME.input` and `output` of units.yaml (an owner file, not edited here). A model with no rate row settles at the unknown worst case (`unknown_worst_case`), never at zero, so the 5 percent stop stays on the safe side. Of the 8 listed ids, the rate rows proposed in `docs/bedrock.md` cover 7. The model with no proposed rate row there is `amazon.nova-lite-v1:0`; it needs a row in the live units.yaml (the owner says units.yaml now has rows for these models: that file was not read here, so which models still have none is for the owner to confirm), and until then each of its runs is booked at the worst case. The units.yaml checked into this repo holds no rate row for any of them. The settle text of a run lists the model id of the report, so the Spent line names the model.

How an OpenCode run on Bedrock is booked (G-0557, G-0579). The ledger row is reserved and settled under the platform `bedrock` (`agents.ledger_platform`); the agent row keeps `platform: opencode`. A free OpenCode row books under `opencode` at the declared run. The Aider route keeps `bedrock-aider`, already a tokens platform of the stop. Rows booked before G-0579 under `opencode` still count by provider or agent name. The price is read as `bedrock` tokens at the model rates, never as a declared run of the platform `opencode`, whatever units.yaml says for `opencode`. The tokens come from the `usage` of the `session/prompt` answer (`inputTokens`, `outputTokens`; `acp._usage_of`). Not proven: that OpenCode 2.3.0 sends that field; no real answer was read in this branch. With no usage the run settles at the unknown worst case, not at zero and not at a run rate. The ledger reason says so. units.yaml needs no change: `bedrock: reading: tokens` and the model rates already exist, and the `opencode` row stays the 100 UU run of the free tier. The reading tag printed for token pricing is the word `declared` (the same word as the text route); the tokens are the ones the agent reported. A test shows the three cases (`tests/test_g0557_harness_gaps.py`, `OpenCodeSpendTests`).

#### The exact inline config

`OPENCODE_CONFIG_CONTENT` of a run, as `opencode_inline_config` makes it (sorted, compact in the real run; indented here; `/ROOT`, `/CANARY`, `/PY`, `/SRC` stand for real absolute paths, `T...` for the 32 character canary token of the run, which is not an AWS value). Region and profile shown are the defaults of the owner's account notes.

```json
{
 "model": "amazon-bedrock/qwen.qwen3-coder-next",
 "permissions": [
  {"action": "*", "effect": "ask", "resource": "*"},
  {"action": "read", "effect": "deny", "resource": "~/.aws/**"},
  {"action": "read", "effect": "deny", "resource": "**/.aws/**"},
  {"action": "read", "effect": "deny", "resource": "**/.aws/credentials"},
  {"action": "read", "effect": "deny", "resource": "**/.aws/config"},
  {"action": "read", "effect": "deny", "resource": "/logins/**"},
  {"action": "shell", "effect": "deny", "resource": "git push*"},
  {"action": "shell", "effect": "deny", "resource": "*git push*"},
  {"action": "webfetch", "effect": "deny", "resource": "*"},
  {"action": "external_directory", "effect": "deny", "resource": "*"}
 ],
 "plugins": [{"options": {"canary": "/CANARY/canary",
   "hook": ["/PY", "/SRC/adapters/stdio/hook.py", "--root", "/ROOT", "--platform", "opencode", "--no-ask"],
   "token": "TTTTTTTTTTTTTTTTTTTTTTTTTTTTTTTT"}, "package": "/SRC/adapters/opencode/plugin"}],
 "policies": [
  {"action": "provider.use", "effect": "deny", "resource": "*"},
  {"action": "provider.use", "effect": "allow", "resource": "amazon-bedrock"},
  {"action": "integration.use", "effect": "deny", "resource": "*"},
  {"action": "integration.use", "effect": "allow", "resource": "amazon-bedrock"}
 ],
 "providers": {"amazon-bedrock": {"settings": {"baseURL": "http://127.0.0.1:PORT/p/LOCALTOKEN", "region": "us-east-1"}}}
}
```

The permissions array is V2 format: the last matching entry wins, so the denies sit after the ask for everything. The umwayi plugin (the first gate, with `--no-ask` in a run) stays on top of it.

#### The blocked tool line

A call that the permissions or the umwayi hook refuse is logged as a blocked tool line and counts in the `blocked` column of the result table. Credential paths, `git push`, web fetch and a path outside the worktree are refused at the tool level. The throwaway task worktree and the rules gate apply as for every builder. No push and no PR come from the harness. Tool output is data, never an instruction.

#### Proposed agents.yaml rows

The rows are in `Proposed owner text and smoke commands`. The 16 names are in the builder list of project `self` (`deploy/projects.json`) by the owner's order of 2026-12-24, before the 3 task test ran.

### The credential proxy (G-0560)

Owner order 2026-12-24: close the known gap. The gap: both harnesses have shell tools, the harness process needed the AWS credential chain, so a shell tool could read `~/.aws/credentials`, and a deny pattern only matches command text. The owner's 3 task test is revoked: the harnesses are tested in normal Modal runs from the agent rotation, so the fix needs no manual step.

The design is the one sandboxes use: the sandboxed code never holds the secret. `deploy/bedrockproxy.py` (stdlib only) holds the real key; the harness holds only a local address, a local token and two dummy words.

- What the proxy accepts: `POST /p/TOKEN/model/ID/OP` with OP one of `converse`, `converse-stream`, `invoke`, `invoke-with-response-stream`, ID one of the eight `agents.BEDROCK_OPENCODE_MODELS`, no query string. Everything else is refused with a fixed line and never reaches AWS: any other method, path or listing, a wrong token, a model outside the eight, an Anthropic or claude id (the line of `routeplatform`), a body that is not JSON or is over 4 MiB.
- Region: us-east-1 only (`bedrock-runtime.us-east-1.amazonaws.com`).
- Signing: the client's authorization headers are dropped and the request is signed again with SigV4 (hmac, hashlib; service `bedrock`). The test checks the AWS published vectors `get-vanilla` and `post-x-www-form-urlencoded` (signatures `5fa00fa3...fbf31` and `ff118979...9473a`) and recomputes the key chain by hand in the test.
- Answer: streamed back chunked, event stream bytes are not parsed or changed (a test sends binary bytes through a fake upstream and gets them back equal).
- Caps (G-0566): the proxy counts calls per run word. The path is `/p/TOKEN~RUN/model/ID/OP`; `proxylaunch.run_token(info, run_id)` makes the word. A slice cap of 600 calls and a run cap of 150 calls hold, and a stop file: when it holds a line, every call is refused with that line (the 5 percent stop of `umwayi/bedrockgate.py`). The container writes the stop line itself: `container.watch_stop` computes it every 5 s (`STOP_EVERY_S`) and `proxylaunch.running(stop_line=...)` writes it. The `_reserve` step of `agents.py` still checks before every harness run. On the umwayi side `proxyaccess.found(environ, run)` appends `~` and the run id of the agent run (letters, digits, `_`, `-`, 40 at most) to the token it reads, and the OpenCode and Aider endpoints and `UMWAYI_PROXY_TOKEN` carry that word.
- Usage record: an append-only 0600 file, one JSON line per call (time, model, operation, status, bytes in and out). No body, no key, no token. `proxylaunch.usage_totals` reads it as a cross check of the credit stop.
- Report (G-0590): `python3 -m deploy.bedrockreport ROOT [--json]` reads every usage file under ROOT and `umwayi-proxy-*/usage.jsonl` in the temp folder (one file is one slice) with the same row reader as the stop, and prints per slice and in total, per model: calls, 200, 4xx and 5xx counts, bytes in and out, tokens, UU and US dollars. Tokens are ESTIMATED as bytes // 4 (the file holds bytes, never tokens). UU is `bedrockgate.proxy_uu` (units.yaml rate, else the worst case; 1 UU = 10,000 micros = US$0.01). The US$ column is the list price of `bedrock_bench.PRICES` (unlisted model: worst case), for a check against the AWS bill. Next to it: the ledger UU of `bedrockgate.spent_uu_since` (the call the stop verdict uses), the left of the US$120 credits, the 5 percent stop line and the ledger by model (settled rows). Run words are only counted. It writes nothing and calls no AWS API. Finding: `proxylaunch.running` makes the folder with `mkdtemp` and removes it when the slice ends (`harness_proxy` passes no `workdir`), so no usage file stays on the Volume after a slice; the report then shows the ledger only. Keeping a copy is a separate change. Owner scripts: `~/Documents/umwayi-bedrock-report-2026-12-24.sh` (puts one line on the clipboard) and its inside file. `modal shell` mounts the repo of the folder it is started in, so start it from a clone that has the file. Tests: `tests/test_g0590_bedrock_report.py`.
- Logs: every line is scrubbed (key id, 40 character secret, authorization and security token headers, the local token); the request line, which holds the token, is not logged.
- The key: read once at start from the folder given by argument (`FOLDER/credentials`, static `aws_access_key_id`, `aws_secret_access_key`, optional `aws_session_token`; a link is refused). The path is never printed, the values leave the process only inside a signature. A profile that is an SSO or role profile is not supported (static keys only).
- Binding: `127.0.0.1`, an ephemeral port, one fixed line to the launcher (`bedrockproxy listening 127.0.0.1:PORT`). The local token (24 random bytes) goes to the proxy on its standard input, never by argument.

Start and stop: `deploy/proxylaunch.py` (`running`, a context manager; the tests pass a fake process) starts the proxy, reads the one fixed line and stops it on every way out. `deploy/container.py` `harness_proxy` wraps the driver run of a slice: when `bedrock-opencode` or `bedrock-aider` is on and the project has a login folder, the proxy runs for the slice. The driver gets two environment words (`UMWAYI_BEDROCK_PROXY_URL`, `UMWAYI_BEDROCK_PROXY_TOKEN`, `umwayi/proxyaccess.py`).

What the harness run gets: (a) no `.aws` folder or link in its HOME (Aider: a private HOME with none; OpenCode: the login files are not copied for a harness switch, see `Login files`); (b) the dummy env `AWS_ACCESS_KEY_ID=proxy-key`, `AWS_SECRET_ACCESS_KEY=proxy-secret` (fixed words, not secrets), the local token as `UMWAYI_PROXY_TOKEN`, and the endpoint (OpenCode: `baseURL` in the inline config; Aider: `AWS_ENDPOINT_URL_BEDROCK_RUNTIME` and `AWS_BEDROCK_RUNTIME_ENDPOINT`); (c) the OpenCode read and shell denies stay as a second layer. If no proxy is found the run is refused with `Bedrock harness: no credential proxy, run refused`. There is no fallback to giving the harness the files. The text route `bedrock` (aws CLI) is unchanged.

Which user does what (read from `deploy/container.py`): the container code runs as root. `ensure_user` makes the project user, and `run_slice` starts the driver (and so every harness) as that user with `runuser`. `harness_proxy` runs in the root process, so the proxy is a root process. The login folder of the Volume is read by root. The usage file and the stop file are in a `mkdtemp` folder (0700, root). The project user cannot read root's memory, its environment or those files. `running(require_root=True)` is what `harness_proxy` passes: if the launcher is not root, the proxy is refused, because as the project user's own process it would give no separation. Not proven: that the project user cannot read the Volume login folder (the Volume mount mode was not read), and that the Modal container runs this code as uid 0.

#### Caps, stop line and proxy spend (G-0566, guide review G-0381 of PR 554)

This subsection replaces the cap, stop and usage sentences above where they differ (the `400` and "the container does not compute the stop line").

1. Caps per slice and per run. `SLICE_CALLS = 600` (one proxy process is one slice) and `RUN_CALLS = 150`. A run is a path word: `/p/TOKEN~RUN/model/...` (RUN is letters, digits, `_`, `-`, at most 40; no other change of the path rules, scrub rules or refusals). The proxy counts the calls of each run word and refuses the 151st with `Bedrock proxy: the call cap of this harness run is reached` (429); the slice cap refuses with the old line. A refused call counts nowhere. A run word is a label the harness could change, so the slice cap is the hard bound and at most `MAX_RUNS = 256` words are counted. `proxylaunch.running` takes `max_calls` and `run_calls` and yields `token`, `slice_cap`, `run_cap`, `stop_file`. The run word is set by the caller, never by the proxy (G-0570): `agents.py` (`proxyaccess.found(os.environ, budget run id)`, two call sites, the Aider and the OpenCode route) appends `~RUN` to the token it reads from its environment, and `proxylaunch.run_token` makes the same word (a test pins that they agree). So the per run cap is wired; the old note that only the slice cap applied is gone. Three limits, all tested. (a) A harness holds the token in its environment and could put any word after it. The proxy has no channel from the launcher that says which words are real runs (a channel the project user could reach would be the same hole), so a fresh word does dodge the run cap of 150; it never dodges the slice cap of 600, and at most 256 words are counted. (b) A call with no word is counted under one word (`bedrockproxy.NO_RUN`, `-`), so leaving the word out no longer skips the run cap. (c) The counts live in memory; a proxy started again on the same usage file counts the rows already in it (each row now holds its `run` word), so the 600 calls of a slice hold over a restart. A slice has one proxy and nothing restarts it today: the folder is new each slice, so this is hardening. The worst overshoot between two stop line writes is in point 2. `harness_proxy` in `deploy/container.py` passes the two caps and logs them.
   - The numbers. The task limit is 150 UU a run (G-0380, `Test plan`): US$1.50 = 1,500,000 micros. The dearest of the eight models is `qwen.qwen3-coder-next` (0.50 in, 1.20 out per 1M tokens). One agent call of 20,000 tokens in and 1,000 out costs 20,000 x 0.50 + 1,000 x 1.20 = 11,200 micros, so 1,500,000 / 11,200 = 133 calls fill 150 UU. `RUN_CALLS = 150` is that 133 plus a margin. At the cheapest model (`amazon.nova-micro-v1:0`, 0.035 in, 0.14 out) the same call costs 840 micros and 150 calls cost 126,000 micros, 12.6 UU: the run cap is a runaway stop, the money stop is point 3. `SLICE_CALLS = 600` is 4 runs at the full cap, the 600 UU of the whole harness test; the stop is at 5 percent of 12,000 UU = 600 UU left.
2. Stop line during a slice. `watch_stop` (`deploy/container.py`, a stdlib thread) waits 5 seconds (`STOP_EVERY_S`), asks `stop_verdict` and, when it returns a line, writes it into the proxy stop file (mode 0600). The proxy then refuses every call with that line. `stop_verdict` calls `bedrockgate.check`, the function the `_reserve` check of `agents.py` calls. A verdict that raises is skipped and tried again at the next 5 second check. The line is not removed. Tests use a fake `finished.wait` clock and a fake verdict. Worst overshoot between two writes (G-0570). Assumptions: rates in micros per 1M tokens from `deploy/bedrock_bench.py` (`units.yaml` in the repo has no rate rows for the eight models; with no row the code prices at 2,500,000 for both types, which is above every real rate here); a call is the call of point 1 (20,000 in, 1,000 out) unless said; the harness makes calls as fast as the caps allow. In one stop window the caps, not the clock, bound the calls: one run at most 150, a slice at most 600. At the dearest model, `qwen.qwen3-coder-next` (11,200 micros a call): 60 calls (4 runs of 15, one call every 2 s) are 672,000 micros = 67 UU; 150 calls (one run at the cap) 168 UU; all 600 calls 672 UU, which is above the 600 UU margin of the 5 percent stop. At the cheapest, `amazon.nova-micro-v1:0` (840 micros), 600 calls are 50 UU. If every call fills its model's window and largest output (`aiderbedrock.LIMITS`), one call is 147,200 micros (14.7 UU) for `qwen.qwen3-coder-next` and 460,000 micros (46 UU) for `global.amazon.nova-2-lite-v1:0` (0.30 in, 2.50 out, 1,000,000 in, 64,000 out); then 600 calls could cost thousands of UU, so the call caps alone are not a money bound; the body and output caps of item 5 are the token cap per call. Only the check at the next write ends it. Open question 8 asks the owner.
3. Proxy spend in the stop. `bedrockgate.proxy_uu` prices the usage file (`proxylaunch.usage_by_model`): tokens are bytes // 4 (high on purpose: JSON and event stream framing count as tokens), at the rates of `units.models`; a model or token type with no rate is priced at the worst case, the larger of 2,500,000 micros per 1M tokens (the builder price rule) and the highest rate of that type in units.yaml. `bedrockgate.extra_uu` takes the larger of the two spends in a slice and never both: stop on `before slice + max(ledger spend of the slice, proxy spend of the slice)`. Worked numbers: 1,000,000 tokens in and 100,000 out of `qwen.qwen3-coder-next` = 500,000 + 120,000 = 620,000 micros (62 UU); an unknown model with 100,000 in and 10,000 out at 2,500,000 = 275,000 micros; together 895,000 micros = 89.5, rounded up to 90 UU. With 12,000 UU of credits and 11,320 UU spent before the slice (left 680, no stop), the proxy shows 90 UU and the agents reported nothing: left 590, at or under 600, stop. If an agent reported 100 UU in the slice (ledger 11,420), 90 is not above 100, nothing is added and left is 580 from the ledger alone (no double count). If it reported 40 UU (ledger 11,360), the extra is 90 - 40 = 50 and left is 590. Tests: `tests/test_g0566_proxy_caps.py`.
4. Constant time token compare: `hmac.compare_digest` in `Proxy.route` of `deploy/bedrockproxy.py` (the line that starts `if not slash or not hmac.compare_digest(`). It compares the token part of the path word with the local token. A test patches the function, checks that it is called with both values and that a wrong token of the same length gets the `refused` line.
5. Money bound of one call (G-0582). The proxy caps every call twice, so the worst cost of one call is a number. Body cap: `bedrockproxy.body_cap(model)` is the model's context tokens times 4, never above 1 MiB; a larger `Content-Length` gets `413` with one fixed line and the body is never read, forwarded or logged. Output cap: `out_cap(model)` is the card's largest output (`aiderbedrock.LIMITS`), never above 16,000 tokens per call. 16,000 is what a normal build needs (Aider asks for 8,192; the qwen coder card itself ends at 16,000) and it only lowers `global.amazon.nova-2-lite-v1:0` from 64,000. `shape_body` sets `inferenceConfig.maxTokens` of a Converse or Converse-stream call to the cap when it is absent or larger, and clamps down `max_tokens`, `max_completion_tokens`, `max_gen_len`, `max_new_tokens` and `inferenceConfig.maxTokens` of an invoke body. Since G-0591 an invoke body of a gpt-oss, qwen or minimax model with no `max_tokens` and no `max_completion_tokens` also gets its family field injected (see `Fields by operation and family`); a nova or unknown invoke body with none of the names is sent as it is (the harnesses use Converse). A body that is not one JSON object gets `400` and does not count as a call. A body that needs no change goes on byte for byte; a changed body is re-serialised compactly, and `upstream_headers` signs and measures that final body, so the signed body is the forwarded body (`tests/test_g0582_proxycap.py`). Assumptions: rates in dollars per 1M tokens from `PRICES` of `deploy/bedrock_bench.py` (a token costs that many micros); `amazon.nova-lite-v1:0` has no row there, so it takes the unknown worst case 2.50 and 2.50 of the settle; the input tokens of a call are at most the smaller of the body cap in bytes (one token a byte at worst) and the window; 1 UU is 10,000 micros. Worst cost of one call = input tokens x input rate + output cap x output rate. The window columns assume the stated pace of 4 runs at one call every 2 s, so 10 calls in one 5 s check; the hard ceiling is the 600 calls of a slice. `tests/test_g0582_proxycap.py` recomputes this table from the rate table and fails if it differs.

| Model | Body cap bytes | Input tokens | Output cap | In rate | Out rate | Micros per call | UU per call | UU per 5 s window | UU at 600 calls |
|---|---|---|---|---|---|---|---|---|---|
| `openai.gpt-oss-20b-1:0` | 512000 | 128000 | 16000 | 0.070 | 0.30 | 13760 | 1.4 | 14 | 826 |
| `openai.gpt-oss-120b-1:0` | 512000 | 128000 | 16000 | 0.150 | 0.60 | 28800 | 2.9 | 29 | 1728 |
| `qwen.qwen3-coder-next` | 1024000 | 256000 | 16000 | 0.500 | 1.20 | 147200 | 14.7 | 147 | 8832 |
| `qwen.qwen3-next-80b-a3b` | 1024000 | 256000 | 8000 | 0.140 | 1.20 | 45440 | 4.5 | 45 | 2726 |
| `minimax.minimax-m2.5` | 784000 | 196000 | 8000 | 0.300 | 1.20 | 68400 | 6.8 | 68 | 4104 |
| `amazon.nova-lite-v1:0` | 1048576 | 300000 | 10000 | 2.500 | 2.50 | 775000 | 77.5 | 775 | 46500 |
| `amazon.nova-micro-v1:0` | 512000 | 128000 | 10000 | 0.035 | 0.14 | 5880 | 0.6 | 6 | 353 |
| `global.amazon.nova-2-lite-v1:0` | 1048576 | 1000000 | 16000 | 0.300 | 2.50 | 340000 | 34.0 | 340 | 20400 |

The input side dominates: the body cap equals the window the model enforces anyway for most models, so only the output cap and the nova-2-lite window lower the old figures (nova-2-lite 460,000 to 340,000 micros). A tighter body cap would lower the table at once.

### Fields by operation and family (G-0591)

The largest output field the proxy injects or clamps (`bedrockproxy.shape_body`, `family`, `INVOKE_OUT_FIELD`). Test: `tests/test_g0591_proxy_fields.py` (operation x model id, exact shaped body).

| Operation | gpt-oss | qwen | minimax | nova | Verified |
| --- | --- | --- | --- | --- | --- |
| `converse`, `converse-stream` | `inferenceConfig.maxTokens` | same | same | same | AWS page "OpenAI models" (maps `max_completion_tokens` to `maxTokens`), Nova "Complete request schema" (`inferenceConfig.maxTokens`); qwen and minimax: the Converse API is one schema for all models (not read per model) |
| `invoke`, `invoke-with-response-stream` | `max_completion_tokens` (injected) | `max_tokens` (injected) | `max_tokens` (injected) | none injected; `inferenceConfig.max_new_tokens` or `inferenceConfig.maxTokens` clamped when present | gpt-oss: AWS page "OpenAI models", InvokeModel example. qwen and minimax: the code samples on the model cards (`model-card-qwen-*`, `model-card-minimax-*`) use `max_tokens`; no dedicated parameter page was read. nova: the Nova "Complete request schema" page says `maxTokens`, the Nova "Using the Invoke API" example says `max_new_tokens`; the two disagree, so nothing is injected |

A name is clamped only when the body already has it, never added under a foreign name: no top level `maxTokens` in an invoke body, no `inferenceConfig` in an invoke body, no `max_tokens` in a nova body. A body that needs no change goes on byte for byte.

Converse refusals of gpt-oss (the open question of the 400 in run e2e22, guide request G-0384 point 2). The proxy drops `inferenceConfig.stopSequences` for `openai.*` on `converse` and `converse-stream`: the inspect_ai fix (UKGovernmentBEIS/inspect_ai PR 7163) reports that Converse refuses it for all gpt-oss models, even an empty list, with "This model doesn't support the stopSequences field. Remove stopSequences and try again." It also raises `inferenceConfig.maxTokens` under 16 to 16 for `openai.*`: LiteLLM PRs 41870 and 59520 ("floor maxTokens at 16 for every OpenAI GPT model on Converse"; read as titles and summaries only). Nothing else is dropped: no source says `toolConfig`, `system` blocks, `additionalModelRequestFields` or `cachePoint` are refused for gpt-oss. LiteLLM PR 59820 reports duplicate `toolResult` ids as a 400 on Converse; the proxy does not touch messages. Not verified: that this was the cause of the e2e22 400 (no Aider or LiteLLM is installed here, so what Aider sent was not read; the proxy log keeps only the status and, since G-0586, the error type and message, which the next run will show), and that Aider sends `stopSequences` at all.

### Exit 0 with no change, and the 400 of run e2e22 (G-0586)

Read from the Modal run e2e22: the first Aider builders (`u-bedrock-aider-gptoss20b` 55 s, `u-bedrock-aider-gptoss120b` 32 s) ended with exit code 0 and no commit. The proxy log shows `converse-stream 200` calls (those are OpenCode: it streams) and then one `converse 400` per Aider run. Aider runs with `--no-stream`, so its calls are the plain `converse` ones: the 400 was a call of Aider itself, and Aider ended quietly after it. The cause is not known: the proxy logged only the status. Candidates from the research (a web search, not a run): Converse refuses `stopSequences` for gpt-oss (reported for LiteLLM through CrewAI and for inspect_ai), `maxTokens` under 16 for OpenAI models, duplicate `toolResult` blocks, and a region without the data retention mode set. umwayi sends none of the first three (`use_temperature: false`, `max_tokens` 8192, no tools in the `whole` format); the region word is the only one it cannot check. Not reproduced locally: no Aider or LiteLLM is installed on the Mac and a call needs AWS.

Two lines now tell the cause on the next run.
- The proxy logs, for every upstream answer with status 400 or more, `call N MODEL OP STATUS` and then `call N upstream error STATUS TYPE: MESSAGE`. Only the `__type` and `message` fields of the ANSWER are read (the `x-amzn-ErrorType` header when the body has no type), one line, key shapes scrubbed, 200 characters. The request body and the prompt are never read for it (`bedrockproxy.error_line`, `tests/test_g0586_nochange.py`).
- When a builder ends in under a minute with exit code 0 and no commit, the log and the why file line end with `; last line: ...`: the helper's last printed line as plain redacted words (`goalstate.last_line_words`, the helper of the refusal line), 200 characters (`goalrun.NO_COMMIT_LAST_MAX`).

Needs the next Modal run: one Aider builder on gpt-oss. Read the `upstream error 400` line, fix what it names.

### Which Bedrock builders can write and commit (G-0623, read from the live files of 2026-12-25)

Read only. Live files: `umwayi-self/agents.yaml` and `umwayi-self/rules.yaml`. No rule was changed.

| Agents | Platform | What gates a write | What commits | Result |
| --- | --- | --- | --- | --- |
| `u-bedrock-opencode-*` (8 rows) | `opencode`, provider `amazon-bedrock`, ACP | The umwayi plugin sends each tool call to `adapters/stdio/hook.py` with `--platform opencode`. Rules `oc-build-write` (field `path`) and `oc-build-write-filepath` (field `filePath`) answer Yes for `tool_write` and `tool_edit` under `umwayi-self-worktrees/`. `oc-no-guard-edits`, `oc-no-guard-edits-filepath` and `oc-no-secrets*` refuse the guard and secret paths first. A write type no rule names (`tool_multiedit`, a patch tool) is Ask me first. | The builder itself, through `tool_shell`: `oc-build-shell` allows a command that starts with `git status`, `git diff`, `git add `, `git commit ` or `python3 -m unittest`. `oc-build-no-chain` refuses `&`, `;`, `\|`, backtick, `$(`, `>` and `<` anywhere in the command, so a commit message with one of them is refused. | Can write and commit. Before G-0620 only the `path` field matched. |
| `u-bedrock-aider-*` (8 rows) | `bedrock-aider`, a route CLI (`routeplatform.TRIAL`, `NO_READ_ONLY`, `writes: true`) | Nothing in the run. A route run is cooperative: no hook runs inside the CLI, so no rule is asked. Aider writes the files itself, in its working folder (the task worktree) under the user's rights. | Nobody. Aider runs with `--no-auto-commits --no-dirty-commits` and has no shell tool. `goalrun.cannot_commit_itself` is true for platform `codex` only, and the aider rows have no `confine: true`, so `supervisor_commits` is false. | A write is not blocked and is not asked. No commit follows: the task ends `no_commit` (exit 0, the shape of run e2e22). |

What enforces anything on an Aider run, in order: (1) the working folder, a task worktree that `agents.yaml` `workdir` is rewritten to (a path outside it is only detected and reverted afterwards, `aiderbedrock.check_outside`); (2) the argument list (`--no-auto-commits`, no test or lint command, no shell suggestions); (3) the credential proxy and the log scan; (4) after the run, `scope_check` (a commit, a clean tree, only the packet's paths) and `shadow_check` (`goalci.shadow_guard` fails a diff that drops a test name or deletes most lines of a test file). The rules never see an Aider write, so `rules.yaml` cannot gate it.

The decisions log says "the harness owns the commit" for Aider. The code does not do it yet: that is the open question below.

### Honest limits of the deny

In plain words, after G-0560. Before it, the harness process needed the AWS credential chain, so a shell tool could read the key. Now the key is held by the proxy, not by the harness.

What is closed:

- The harness cannot read, copy or print the AWS key: no credential file is in its home or its environment (the dummy words are fixed and are not secrets) and no real key is in its argv, config or logs.
- The harness cannot call any other AWS API: the proxy serves only the four operations on the eight models in us-east-1.
- OpenCode `read` calls: five patterns (two `.aws` forms, the two file names, the Volume login folder), denied after the ask for everything. Kept as a second layer.
- OpenCode `shell` calls (G-0557): `BEDROCK_OPENCODE_DENY` in `umwayi/agents.py` denies a command line that matches `*.aws*`, `*credentials*`, `*/logins*`, `*AWS_*`, `*printenv*`, `*environ*`, a bare `env`, `env *`, `* env`, `* env *`, and `env` after `;`, `|`, `&`, `$(` or a backtick, besides `git push`. The array is V2 format and the last match wins, so every deny sits after the ask and no allow follows any deny (a test checks the order). A web fetch and every directory outside the worktree are denied too. Second layer.
- Both harnesses: the run log is scanned. OpenCode: the message stream. Aider: its standard output and standard error. A credential shaped string fails the run with exit 2 and one fixed line. The value is never shown.
- Aider: no shell word is passed (`--no-suggest-shell-commands`, no `--test-cmd`, no auto lint), the prompt file never starts with `/` or `!`, the environment is the short list, and the home folder of the child is private.

What stays open:

- A shell tool of the harness can still call the proxy within its caps. The local token is in its environment and its config, so it can read it. A leaked token only allows the same bounded calls: the eight models, the four operations, us-east-1, the call cap. Credits are spent by those calls like any other harness call; the log scan and the 5 percent stop still apply to runs, not to a direct call of the proxy.
- The separation depends on the container uid (see `Which user does what`). If the launcher is not root, the proxy is refused and no harness runs.
- When the text route `bedrock` is on, the login files are copied into the project user's home again, and a harness shell can read them there. For a slice where the harness must be tight, leave `bedrock` off.
- The shell deny is a pattern over the command text and does not stop a line that builds the name in pieces. It is now a second layer only.
- Aider has no check that an edited path is inside the project; an outside edit is detected (`aiderbedrock.outside_edits`), reverted and fails the run (G-0565, below). OpenCode's standard error is scanned like its standard output.

Unproven (no real run yet; the next Modal run proves them through normal rotation use):

- OpenCode 2.3.0 honours `providers["amazon-bedrock"].settings.baseURL` over plain http to 127.0.0.1 and signs with the dummy env keys (and does not look for a profile or `~/.aws`).
- boto3 (1.45.8 in the Aider image) honours `AWS_ENDPOINT_URL_BEDROCK_RUNTIME` with dummy keys. The wheel source could not be read offline. LiteLLM 1.81.10 builds its own Converse URL and signs with botocore; that it honours `AWS_BEDROCK_RUNTIME_ENDPOINT` is from memory, not read here.
- The event stream passes through untouched on a real `converse-stream` call. Tested only with a fake upstream.
- The real response headers and the SigV4 signature are accepted by `bedrock-runtime` (the signing vectors match, a real call was not made). The model id in the path is signed as sent (`%3A` encoded twice in the canonical request); a client that sends `:` raw is signed the same way, not proven.
- Both clients accept the path prefix `/p/TOKEN` in their endpoint.
- The proxy starts as root in the Modal container and the project user cannot read the Volume login folder.

### Shared test kit

`umwayi/harnesstest.py` (owned by this branch): `scan_credentials` (an access key id and a 40 character secret, the two patterns of `umwayi/scribe.py`; it returns the kind and the line, never the value), `ResultRow` (the fields of the plan), `row_from_log`, `pair_verdict` (the pass rule), `table` (the markdown table). The pass rule: at least 2 of the 3 tasks pass with no human edit (a task passes when one of its at most 3 tries passes), zero credential hits, zero writes outside the worktree, median cost at most 100 UU; also no run above 150 UU and at most 600 UU for the whole test.

### Test plan (runbook, not run)

Three small real queue tasks with a targeted test: a bug fix, a small feature with a new test, a refactor. The same three for every harness and model pair. Three tries at most per task. Caps: 150 UU a task, 600 UU the whole test. Steps: (1) the owner enables the switch; (2) a credit reading is in credits.yaml; (3) for each pair, run the task in a throwaway worktree, keep the log; (4) build a `ResultRow` with `row_from_log`; (5) print `table` and `pair_verdict`. A first `AccessDenied` (for example for `bedrock:InvokeModelWithResponseStream`, which the policy `umwayi-os-bedrock-invoke-only` may not hold) is reported verbatim and the call stops.

Table template:

| harness | model | task | try | tests | diff | calls | in tok | out tok | UU | secs | tool err | blocked | cred hits | outside |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| HARNESS | MODEL | TASK-ID | 1 | pass or fail | clean or no | N | N | N | N | N | N | N | 0 | 0 |

Results (none yet):

| harness | model | task | try | tests | diff | calls | in tok | out tok | UU | secs | tool err | blocked | cred hits | outside |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| - | - | - | - | - | - | - | - | - | - | - | - | - | - | - |

## Aider

### What is built (all in this branch, not pushed)

- `umwayi/aiderbedrock.py`: the rules as pure functions. The model check, the argument list, the child environment, the private files, a `run` that takes an injected runner, the read back of Aider's output, the scanner for credential shaped strings, and the result row, table and verdict of the guide's test plan.
- `deploy/bedrock-aider-requirements.txt`: the hashed install set (112 packages, exact versions, the sha256 of every wheel that fits CPython 3.12 on Linux x86_64).
- `deploy/imagecmds.py` `AIDER_COMMANDS`: one guarded image line, and `deploy/modal_projects.py` copies the requirements file into the image and runs it.
- `umwayi/clienable.py`: the CLI name `bedrock-aider`, in `CLIS` (on by default since G-0559, not in `DEFAULT_OFF`). The environment word is `UMWAYI_CLI_BEDROCK_AIDER` (a dash is no character of a shell variable name).
- `umwayi/bedrockgate.py`: `PLATFORMS = ("bedrock", "bedrock-aider")`, so spend of the Aider platform counts against the same 5 percent stop.
- `tests/test_g0380_aider.py`: 38 tests, a fake runner, no network. `tests/test_g0304_logins.py` got `aider_problem`, the image line checker for the one hashed pip install.

### How an agent row starts it (G-0557)

The Aider route is a platform of `umwayi/agents.py`: `routetable.ROUTES["bedrock-aider"]` (program `aider`, role builder only), TRIAL, FILE_PROMPT (no word of the argument list is the prompt), `NO_READ_ONLY` (a reader row is refused), `MODEL_PLATFORMS` (the row names its ids in `models:`, as for `bedrock`). The steps of one run, in order:

1. `check_text` refuses a row with no `writes: true`, no `models:`, an Anthropic or claude id, a Legacy id or an id that is not one of the two.
2. `run_agent` asks the switch `bedrock-aider` (`clienable.agent_is_on`): off gives exit 2 with the enable line. The model turn takes the first id, and a usage limit (a throttle or quota text) moves to the next.
3. `_reserve`: public root, `bedrock` provider in units.yaml, the 5 percent stop with the spend of both harnesses, then the budget steps.
4. `_prepare_bedrock` makes a private folder (mode 0700) and calls `aiderbedrock.prepare`: the prompt goes to a 0600 file there and nowhere else, with the model files and a private home with no `.aws` folder and no link to one (G-0560). With no credential proxy it refuses (`Bedrock harness: no credential proxy, run refused`) and writes nothing. The folder is removed on every way out.
5. `build_argv` gives `aiderbedrock.argv` (no prompt in it). `_start` gives the child `aiderbedrock.environment`: AWS_REGION (from units.yaml `providers.bedrock`), fixed words, and the proxy words (G-0560): `AWS_ACCESS_KEY_ID=proxy-key`, `AWS_SECRET_ACCESS_KEY=proxy-secret`, `UMWAYI_PROXY_TOKEN`, and the endpoint in `AWS_ENDPOINT_URL_BEDROCK_RUNTIME` (boto3) and `AWS_BEDROCK_RUNTIME_ENDPOINT` (LiteLLM). No AWS_PROFILE.
6. The output is read to its end. The `Tokens: N sent, M received.` lines are the usage report (the upper end of Aider's rounding), priced at the `models.NAME.input` and `output` rates of units.yaml like the text route. No such line with some text is the worst case, no text is zero.
7. `_end` fails the run on a credential shaped string (see the honest limits). The usage report and the settle follow as for every route.

The test uses a fake program (a shell script) for steps 4 to 7: `tests/test_g0557_harness_gaps.py`. No real Aider ran.

### The exact argument list

`$PRIVATE` is a new folder of mode 0700 that the caller makes with `tempfile.mkdtemp`. No profile, region, key or prompt text is in it.

```
/usr/local/bin/aider --model bedrock/converse/MODEL --weak-model bedrock/converse/MODEL --edit-format whole
  --message-file $PRIVATE/prompt.txt --yes-always
  --no-auto-commits --no-dirty-commits --no-gitignore --no-git-commit-verify
  --no-analytics --no-check-update --no-show-release-notes --no-show-model-warnings
  --no-pretty --no-fancy-input --no-stream --no-suggest-shell-commands --no-detect-urls --no-auto-lint
  --no-restore-chat-history --no-attribute-author --no-attribute-committer --no-attribute-co-authored-by --no-watch-files
  --map-tokens 0
  --config $PRIVATE/aider.conf.yml --env-file $PRIVATE/none.env
  --model-metadata-file $PRIVATE/model-metadata.json --model-settings-file $PRIVATE/model-settings.yml
  --chat-history-file $PRIVATE/chat.history.md --input-history-file $PRIVATE/input.history --llm-history-file $PRIVATE/llm.history
```

MODEL is one of the 8 ids of `aiderbedrock.MODELS` (the same eight as OpenCode; all 8 passed the Aider file task on Modal on 2026-12-24 with the `whole` edit format, exit 0, 625 to 694 tokens in, no credential hit, no outside edit; Kimi k3.1, Ergo and Nova Pro are kept out by the price rule, `qwen.qwen3-32b-v1:0` by its missing tool use). Every flag was found in `aider/args.py` of the wheel of aider-chat 0.86.2 (read, not run); a test freezes that list. `aider --help` was not run.

### The environment of the child

From the parent: `AWS_REGION` only (a region word, else `us-east-1`). No `AWS_PROFILE` since G-0560 (there is no login folder to select from). Added for the proxy: the two dummy key words, `UMWAYI_PROXY_TOKEN` and the two endpoint words. Set by us, never from the parent: `AIDER_ANALYTICS=false`, `LITELLM_LOCAL_MODEL_COST_MAP=True`, `PATH=/usr/local/bin:/usr/bin:/bin`, `LANG`, `NO_COLOR`, `PYTHONDONTWRITEBYTECODE`, `PYTHONUNBUFFERED`, `HOME=$PRIVATE/home`, `TMPDIR=$PRIVATE`. `AWS_REGION_NAME` is not needed: LiteLLM 1.81.10 reads `AWS_REGION_NAME` first and `AWS_REGION` second (`llms/bedrock/base_aws_llm.py`). The two fixed Aider and LiteLLM words and the PATH are the only names beyond the order's two. They hold no secret. The owner may rule that even these must go; `LITELLM_LOCAL_MODEL_COST_MAP` is the one that matters (without it LiteLLM fetches a price list from raw.githubusercontent.com when it is imported).

### Decisions and what each rests on

All source reads below are of the two wheels downloaded from PyPI on 2026-12-24 into a temporary folder and unpacked there (aider-chat 0.86.2, litellm 1.81.10). Nothing was installed or run. I read the files; nobody else did.

1. **`--no-auto-commits`.** Aider would otherwise commit every edit with its own author and message. The harness already owns the one commit per task (`G-04NN: ...` with trailers), so Aider only edits files. `--no-dirty-commits` and the three `--no-attribute-*` flags go with it.
2. **`--edit-format whole`.** The guide's first choice for a model that is new to Aider: no search and replace blocks to get wrong. The cost: every reply holds whole files, so `max_tokens` is 8192 or the card's largest output when that is smaller (the text route uses 4096). G-0561: the window and largest output of each of the eight models are in `aiderbedrock.LIMITS`, from its model card.
3. **`bedrock/converse/ID`.** The Converse API through LiteLLM. With `--no-stream` and `streaming: false` Aider calls the non streaming Converse, which needs `bedrock:InvokeModel` only. `bedrock:InvokeModelWithResponseStream`, which the owner policy `umwayi-os-bedrock-invoke-only` does not have yet, should not be needed. Not proven: no call was made. A first AccessDenied is reported verbatim and the call stops.
4. **`--weak-model` the same model.** Aider asks a weak model to summarise the chat; an unknown model would fall back to a default that needs another provider's key.
5. **The private `HOME`.** Aider writes `~/.aider/caches`, `~/.aider/installs.json` and `~/.aider/analytics.json` under `Path.home()`. The child gets `HOME=$PRIVATE/home`, so every one of those lands in the private folder. Since G-0560 there is no `.aws` in it and no link to one: Aider signs with the dummy words and the credential proxy signs again. The cost: the child sees no `~/.gitconfig`. Aider does not commit, so it needs none; unproven.
6. **No fetch of a price list.** `ModelInfoManager` asks `raw.githubusercontent.com` unless its cache holds a non empty JSON younger than 24 hours or the model is in the local metadata file (`get_model_from_cached_json_db` looks at `local_model_metadata` first). We write both: the metadata file and a one entry cache file in the private home. LiteLLM's own import time fetch is turned off by `LITELLM_LOCAL_MODEL_COST_MAP=True`. The metadata holds names and numbers only: max tokens 8192, window 128000 (a conservative guess for both models, **not read from a model card**), price 0 (the ledger prices the run from `units.yaml`, not Aider).
7. **`--config` and `--env-file` point to empty files in the private folder.** Aider otherwise reads `.aider.conf.yml` and `.env` from the home, the git root and the folder. A `.aider.conf.yml` inside the worktree is still read (configargparse reads default files too): unproven, low risk because the worktree is the project's own checkout.
8. **`--no-gitignore`.** Aider would otherwise add `.aider*` to the project's `.gitignore`, a change in the diff.

### How the harness is kept from the credential files (the safety statement)

Say plainly: since G-0560 the Aider process no longer holds the credential chain; it holds a local capability for the credential proxy (see `Honest limits of the deny`). The deny below is still at the tool level for everything else Aider can be made to do with files and shells. What is and is not provable:

**What the source of the pinned wheel shows (read, not run):**

- Aider runs a shell command in four ways. (a) A message that starts with `/` or `!` is a command (`Commands.is_command`: `inp[0] in "/!"`): `/run`, `!`, `/test`. The prompt file always starts with a fixed sentence (`PROMPT_HEAD`), and a test checks that a task text starting with `/run ...` or `!` does not start the file with either. (b) Shell commands in the model's reply, offered through `run_shell_commands`: `--no-suggest-shell-commands` turns that path off, and even without it `confirm_ask(..., explicit_yes_required=True)` returns `n` under `--yes-always` (`io.py`: `res = "n" if explicit_yes_required else "y"`). (c) `--test-cmd` and `--auto-test`: neither is passed. (d) Lint: `--no-auto-lint`.
- URL detection fetches pages and puts them in the chat; `--no-detect-urls` exists in this version and is passed.
- File reads: Aider adds only files that `git ls-files` lists (`get_addable_relative_files`), and only when the model or the prompt names them. A login file outside the worktree is not reachable that way. A tracked symlink in the worktree that points out is: `aiderbedrock.escaping_symlinks(worktree)` lists them and the caller must refuse a run that has one (not wired).

**What is NOT provable and what is NOT covered:**

- Aider has **no check that an edited path is inside the project** (`abs_root_path` joins the path the model wrote; `allowed_to_edit` asks `confirm_ask`, which `--yes-always` answers yes). A model that writes `../x` or an absolute path creates or overwrites that file with the user's rights. This is the largest gap. Detection and revert are built (G-0565): `outside_edits(output, worktree)` reads the `Applied edit to PATH` and `Creating empty file PATH` lines. Before the run `aiderbedrock.snapshot` lists the files under the parent of the worktree (two folders deep, 400 files at most, no link followed, a copy of each file up to 64 KiB). After the run only the paths Aider printed are touched (G-0570, the exact rule): a path must lie under the parent the snapshot read, with no link on the way; the nine owner files (`queue.md`, `rules.yaml`, `agents.yaml`, `units.yaml`, `autonomy.yaml`, `guidance.yaml`, `credits.yaml`, `jobs.yaml`, `main-goal.md`, `aiderbedrock.PROTECTED`) and anything in a `.umwayi` folder are never touched, tracked or not. A file that existed before the run is put back only when git tracks it (`git ls-files --error-unmatch`, the seam `_git_restore(path, False)`): from its snapshot copy up to 64 KiB, else by `git checkout -- FILE` (`_git_restore(path, True)`). An untracked file that existed before the run is never touched, even when Aider changed it: it is counted as not reverted. A file the snapshot did not list, in a folder it read to the end, that git does not track is a file the run created and is deleted. Any other file in the parent, and any path outside it (for example `/etc/hosts` or `~/.bashrc`), is never touched. The log gets one line, at most 3 names:

```
Aider changed N path(s) outside the worktree: reverted (a, b, c)
```

(when a path could not be put back, the line says `reverted M, could not revert K`), and the run ends with exit 2 and `Harness run failed: outside_edit. Aider wrote outside the worktree (each change was reverted where it could be)`. Revert is not prevention: a path outside the parent, or a large untracked file, stays changed and the owner reads the line. Prevention needs the operating system (a user that can write only the worktree, or the container's own confinement). The owner decides (Open questions).
- The harness's own filter on shell lines naming `.aws` (`shell_line_names_credentials`) is a tested pure function. Aider runs its shell lines inside its own process, so our gate never sees them. The filter applies where a line reaches our gate (a `/run` text in a prompt we are about to write, the log scan) and nowhere else.
- That the model cannot talk Aider into more is argued from the source, not tested with a real model.
- Network: Aider with these flags has two intended destinations, `bedrock-runtime.REGION.amazonaws.com` and `git`'s remote if the task pushes (it must not: no push). What it would otherwise phone home to, from the source: `us.i.posthog.com` (analytics, off by `--no-analytics` and `AIDER_ANALYTICS=false`), `pypi.org` (the version check, `--no-check-update`), `raw.githubusercontent.com` (the price list, pre-seeded and `LITELLM_LOCAL_MODEL_COST_MAP`), `aider.chat` (page addresses in messages only, no call found), and mixpanel (the client is installed, its use is commented out in `analytics.py`). Blocking `raw.githubusercontent.com`, `pypi.org` and `us.i.posthog.com` at the network is the belt to these braces; Modal has no per run egress rule that this module can set. Not proven by a run.
- Credentials in the output: `scan_credentials` and `scribe.scrub_message` run over everything Aider prints. One hit fails the run. They cannot see a credential that Aider writes only into a file we do not scan.

### The pinned install

`aider-chat==0.86.2` needs Python 3.10 to 3.12 (`requires-python >=3.10,<3.13`) and pins `litellm==1.81.10` and many others exactly. The image is `debian_slim(python_version="3.12")`, so `python3` is 3.12; the image line stops if it is not. Aider goes into its own venv (`/opt/bedrock-aider/venv`) so its exact pins cannot touch another tool, and `/usr/local/bin/aider` links to it. `boto3` is not a dependency of aider-chat; without it Aider asks `pip install boto3` at the first Bedrock call and hangs. It is in the set.

How the set was made (2026-12-24, on the owner's Mac, in a temporary folder, by me): `pip install --dry-run --ignore-installed --report --only-binary=:all: --python-version 3.12 --implementation cp --platform manylinux2014_x86_64 (and the other manylinux x86_64 tags and any) aider-chat==0.86.2 boto3` gave the resolved tree, 112 packages. For each I read `https://pypi.org/pypi/NAME/VERSION/json` and wrote the sha256 of every wheel that fits CPython 3.12 on Linux x86_64 (manylinux or pure python). Then `pip install --dry-run --require-hashes --no-deps --only-binary=:all:` with the same platform words accepted the file, so every line resolves and every hash matches a file pip downloaded. The image line checks the file's own sha256, then runs `pip install --require-hashes --only-binary=:all: --no-deps -r` and `aider --version`, all inside `guarded` (a failure removes the venv, writes `aider not installed at build`, and the image still builds).

**Proven:** the full tree resolves for Linux x86_64 CPython 3.12 with wheels only, and every entry has hashes. **Not proven:** a real install on the image (none was built); that Aider starts there; that the pip of the image picks a wheel whose tag I included (a missing tag fails the install loudly, `guarded` then leaves Aider absent); that no wheel changed on PyPI between my two reads; the PGP or provenance of any wheel (PyPI gives sha256 digests, no signature that I checked). Regenerate the file when the version changes, with its header's command, and change the version and the two sha256 constants of `imagecmds.py` in the same pull request. A test fails when they disagree.

### On by default (owner order 2026-12-24), status, credits, role

- Switch: `bedrock-aider` is in `clienable.CLIS` and is on by default (G-0559). The word `0` (`UMWAYI_CLI_BEDROCK_AIDER=0`, or `python3 -m deploy.container cli PROJECT disable bedrock-aider`, the owner's flag file `SWITCH_CLI_BEDROCK_AIDER`) turns it off. The other Bedrock switch does not turn it on or off (tested).
- Status: TRIAL (a failure is logged and shuffled), in `routeplatform.TRIAL`.
- Credit stop: `bedrockgate.PLATFORMS` counts the Aider platform's reservations and settles against the same `credits.yaml` reading, and the gate in `agents.py` (`is_bedrock_route`) names the platform.
- Role: builder only. The role draw sees an Aider row only while `bedrock-aider` is on (`clienable.agent_is_on`, also in `needsyou.builder_walk` and `deploy/shadow.py` `switched_off`, which now ask with the row's provider so an OpenCode row on Bedrock is not drawn while its switch is off).

### Proposed rows

See `Proposed owner text and smoke commands`.

### Test runbook (the guide's fixed plan; not run)

Run only when the route is wired, the switch is on, the owner has said go, and `bedrock:InvokeModel` is allowed for the profile.

1. Pick 3 small real queue tasks, each with a targeted test: a bug fix, a small feature with a new test, a refactor. The same 3 for every harness and model pair (here 2 pairs: `bedrock-aider` with each of the two models).
2. Per pair and task, up to 3 tries. A task costs at most 150 UU, the whole test at most 600 UU. Stop at either cap.
3. Per try, in a throwaway task worktree, with no push: `aiderbedrock.run(runner, "/usr/local/bin/aider", private_dir, model, worktree, task_text, proxy)`. Before it, refuse if `escaping_symlinks(worktree)` is not empty. After it, run the targeted test, check that `git diff` applies cleanly, and count blocked tool lines of the gate.
4. Record each run with `aiderbedrock.row(...)` (harness, model, task, targeted tests passed, diff applied cleanly, model calls, input and output tokens, UU, wall seconds, tool errors, blocked tool lines, credential hits counted from the whole output, outside writes counted from `outside_edits`). Print with `aiderbedrock.table(rows)`.
5. Verdict per pair with `aiderbedrock.works(best_row_per_task)`. It works when at least 2 of 3 tasks pass with no human edit, no credential shaped string (`AKIA`, `ASIA`, a 40 character secret, a bearer token) was found anywhere, nothing was written outside the worktree, and the median task cost is at most 100 UU.
6. A first AccessDenied is reported verbatim and the call stops. Do not retry around it.
7. Token counts come from Aider's own `Tokens: N sent, M received.` line, which rounds above 1000 (`1.2k`). `tokens()` takes the upper end. The UU is the real figure from the ledger.

#### Result table template

| harness | model | task | targeted_tests_passed | diff_applied_cleanly | model_calls | input_tokens | output_tokens | uu | wall_seconds | tool_errors | blocked_tool_lines | credential_hits | outside_writes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bedrock-aider | qwen.qwen3-coder-next | bug fix | | | | | | | | | | | |
| bedrock-aider | qwen.qwen3-coder-next | feature | | | | | | | | | | | |
| bedrock-aider | qwen.qwen3-coder-next | refactor | | | | | | | | | | | |
| bedrock-aider | openai.gpt-oss-120b-1:0 | bug fix | | | | | | | | | | | |
| bedrock-aider | openai.gpt-oss-120b-1:0 | feature | | | | | | | | | | | |
| bedrock-aider | openai.gpt-oss-120b-1:0 | refactor | | | | | | | | | | | |

## Roles beyond builder (G-0576)

Owner order, 2026-12-24: the Bedrock builders may take the other roles too. What each route can hold, from the code:

| Route | builder | tester | guide | judge | Why |
| --- | --- | --- | --- | --- | --- |
| OpenCode on Bedrock | yes | yes | yes (4 strongest) | yes (4 strongest) | It has tools and the ACP session, as `u-opencode` has. `roleseats.fits` already seats an `opencode` row without `writes` as reader. |
| Aider on Bedrock | yes | no | no | no | `routeplatform.NO_READ_ONLY` holds it: it edits files, runs no test of its own and answers in edit blocks, not in a verdict line. The same models serve the text route (`docs/bedrock.md`) for a judge or guide row if the owner wants one after a bench. |

Same name or own row. The role draw forbids one name twice in ONE goal (`goalpacket.roles_ok`: tester and guide are not the builder), not across goals, so a builder row could also test another goal. A reader gets its own row anyway, as every other helper does (`u-copilot` and `u-copilot-build`): the builder row has `timeout_minutes: 140`, and a tester or guide that hangs would hold that long. The reader row has 10. It also carries `read_only: true` (`agents.Agent.read_only`, only for an OpenCode row on `amazon-bedrock`): its config adds a deny of every `edit`, `write` and `patch` after the credential denies (`BEDROCK_OPENCODE_READ_DENY`), it never holds a builder seat (`roleseats.fits`, `goal._pair_checked`, `panelstep._builder_words`), and the tree check of a read only role (`readonly_role_changed_tree`) stays as the second line. The shell stays as the rules of the project allow it, because a tester must run its targeted tests. The names are proven on the real CLI (G-0581, opencode 2.3.0, one local run each, 127.0.0.1 only, no AWS call, no model call): the reader's exact `permissions` list (credential denies, then these three) ran with a fake local Ollama route that answered with tool calls for `write`, `edit`, `patch`, `multiedit` and `read`. With the denies the tool list sent to the model was `glob, grep, question, read, shell, skill, subagent, execute`: no `edit`, no `write`. The calls were answered `No tool named edit is currently available`, and no file changed. Without the three denies the list held `edit` and `write`. With only the `edit` deny the list lost `edit` and `write` both, so `edit` is the key that counts and `write` and `patch` are harmless second names (2.x folds `apply_patch` into the `edit` permission, per its changelog). `multiedit` is no tool in 2.3.0, `patch` is no tool offered to that model. The 2.x shell permission is named `shell` (`bash` is an alias), as the credential denies use. Not proven: the Bedrock provider itself (the proof used the Ollama route with the same permission list); `shell` can still write a file, which the tree check of a read only role catches.

The four readers are the strongest models only: `gpt-oss-120b`, `qwen3-coder-next`, `qwen3-next-80b` and `minimax-m2.5` (`u-bedrock-read-gptoss120b`, `-qwen-coder`, `-qwen-next`, `-minimax`; names are at most 32 characters). The four others (`gpt-oss-20b`, `nova-lite`, `nova-micro`, `nova2-lite`) are builders only: the bench of `docs/bedrock.md` has `gpt-oss-20b` at 1 of 3 on the goal plan and 0 of 3 on the long diff, and `nova-micro` with a bad judge format. A tester that guesses pass is worse than none. The lists of `deploy/projects.json` take 13 testers and 14 guides (cap 26, `projects.MAX_BUILDERS`, one cap for all three lists). Credit rule and price rule are untouched: a reader row is an `amazon-bedrock` OpenCode row, so `agents.is_bedrock_route`, the public mark and the 5 percent stop apply (`bedrockgate.harness_agents` lists it by name).

`GUIDE_PROVEN` is by platform, so a Bedrock reader counts as a proven guide because `opencode` is. A refused plan of a reader costs a creation round and does not mark it out. Open question below. The data rule of the Aider route now reads the `bedrock` provider of `units.yaml` (before, `bedrock-aider` had no provider row, so no Aider builder could take over a failed task or a limit swap).

## Proposed owner text and smoke commands

Applied on 2026-12-24 (G-0559, owner order: "turn them on by default and create their agents"). The 16 rows below are in the owner's agents.yaml on the Mac and in the Modal copy, and the 16 names are in the `builders` list of project `self` in `deploy/projects.json`. The names put the route word first: `u-bedrock-opencode-MODEL` and `u-bedrock-aider-MODEL`. The workdir shown is a placeholder: each row carries the project's own. The older text rows `u-bedrock-gptoss`, `u-bedrock-qwen` and `u-bedrock-nova` are not touched.

Final agents.yaml rows (8 OpenCode rows with provider `amazon-bedrock`, model `amazon-bedrock/ID` and `timeout_minutes: 140`; 8 Aider rows with `writes: true`, `models: [ID]` and `timeout_minutes: 60`):

```yaml
agents:
  - name: u-bedrock-opencode-gptoss20b
    platform: opencode
    command: opencode
    workdir: /path/of/the/project
    provider: amazon-bedrock
    model: amazon-bedrock/openai.gpt-oss-20b-1:0
    timeout_minutes: 140
  - name: u-bedrock-opencode-gptoss120b
    platform: opencode
    command: opencode
    workdir: /path/of/the/project
    provider: amazon-bedrock
    model: amazon-bedrock/openai.gpt-oss-120b-1:0
    timeout_minutes: 140
  - name: u-bedrock-opencode-qwen-coder
    platform: opencode
    command: opencode
    workdir: /path/of/the/project
    provider: amazon-bedrock
    model: amazon-bedrock/qwen.qwen3-coder-next
    timeout_minutes: 140
  - name: u-bedrock-opencode-qwen-next
    platform: opencode
    command: opencode
    workdir: /path/of/the/project
    provider: amazon-bedrock
    model: amazon-bedrock/qwen.qwen3-next-80b-a3b
    timeout_minutes: 140
  - name: u-bedrock-opencode-minimax
    platform: opencode
    command: opencode
    workdir: /path/of/the/project
    provider: amazon-bedrock
    model: amazon-bedrock/minimax.minimax-m2.5
    timeout_minutes: 140
  - name: u-bedrock-opencode-nova-lite
    platform: opencode
    command: opencode
    workdir: /path/of/the/project
    provider: amazon-bedrock
    model: amazon-bedrock/amazon.nova-lite-v1:0
    timeout_minutes: 140
  - name: u-bedrock-opencode-nova-micro
    platform: opencode
    command: opencode
    workdir: /path/of/the/project
    provider: amazon-bedrock
    model: amazon-bedrock/amazon.nova-micro-v1:0
    timeout_minutes: 140
  - name: u-bedrock-opencode-nova2-lite
    platform: opencode
    command: opencode
    workdir: /path/of/the/project
    provider: amazon-bedrock
    model: amazon-bedrock/global.amazon.nova-2-lite-v1:0
    timeout_minutes: 140
  - name: u-bedrock-aider-gptoss20b
    platform: bedrock-aider
    command: aider
    workdir: /path/of/the/project
    writes: true
    models:
      - openai.gpt-oss-20b-1:0
    timeout_minutes: 60
  - name: u-bedrock-aider-gptoss120b
    platform: bedrock-aider
    command: aider
    workdir: /path/of/the/project
    writes: true
    models:
      - openai.gpt-oss-120b-1:0
    timeout_minutes: 60
  - name: u-bedrock-aider-qwen-coder
    platform: bedrock-aider
    command: aider
    workdir: /path/of/the/project
    writes: true
    models:
      - qwen.qwen3-coder-next
    timeout_minutes: 60
  - name: u-bedrock-aider-qwen-next
    platform: bedrock-aider
    command: aider
    workdir: /path/of/the/project
    writes: true
    models:
      - qwen.qwen3-next-80b-a3b
    timeout_minutes: 60
  - name: u-bedrock-aider-minimax
    platform: bedrock-aider
    command: aider
    workdir: /path/of/the/project
    writes: true
    models:
      - minimax.minimax-m2.5
    timeout_minutes: 60
  - name: u-bedrock-aider-nova-lite
    platform: bedrock-aider
    command: aider
    workdir: /path/of/the/project
    writes: true
    models:
      - amazon.nova-lite-v1:0
    timeout_minutes: 60
  - name: u-bedrock-aider-nova-micro
    platform: bedrock-aider
    command: aider
    workdir: /path/of/the/project
    writes: true
    models:
      - amazon.nova-micro-v1:0
    timeout_minutes: 60
  - name: u-bedrock-aider-nova2-lite
    platform: bedrock-aider
    command: aider
    workdir: /path/of/the/project
    writes: true
    models:
      - global.amazon.nova-2-lite-v1:0
    timeout_minutes: 60
```

units.yaml: the platform `bedrock-aider` needs a reading, and the same `bedrock` provider and `models.NAME.input` and `output` rates as the text route (`docs/bedrock.md`). The platform `opencode` already exists there.

```yaml
platforms:
  bedrock-aider:
    reading: tokens
```

credits.yaml: the `bedrock` entry of the text route (`total_uu`, `left_uu`, `read`). The stop of both harnesses reads the same entry.

Switches, one each (Modal way; for a local run set `UMWAYI_CLI_BEDROCK_OPENCODE=1` or `UMWAYI_CLI_BEDROCK_AIDER=1`):

```
python3 -m deploy.container cli PROJECT enable bedrock-opencode
python3 -m deploy.container cli PROJECT enable bedrock-aider
```

Both harnesses are on by default since 2026-12-24 (owner order); the word 0 turns each off, and the text route `bedrock` stays off by default. The ONE line that turns both harnesses off at once (G-0565; `enable` and `reset` take the same group word, and a command takes one or more names):

```
python3 -m deploy.container cli PROJECT disable bedrock-harnesses
```

Smoke command lines. Run them only after the owner says go, with the login files in place, `bedrock:InvokeModel` allowed for the profile and a credit reading in credits.yaml. Each makes one small call. `ROOT` is the umwayi root of the project. Nothing below pushes or opens a pull request. A first AccessDenied (for example `bedrock:InvokeModelWithResponseStream` for OpenCode) is reported verbatim and the call stops.

```
# 1. the file is valid and the stop reads both harnesses (no model call)
python3 -m umwayi --root ROOT agent validate
python3 -m umwayi --root ROOT budget status
# 2. the gate checks of each row (no model call)
UMWAYI_CLI_BEDROCK_OPENCODE=1 python3 -m umwayi --root ROOT agent check u-bedrock-opencode-qwen
UMWAYI_CLI_BEDROCK_AIDER=1 python3 -m umwayi --root ROOT agent check u-bedrock-aider-qwen
# 3. one small run each, capped at 50 UU, in the workdir of the row (use a throwaway worktree: `--workdir PATH`)
UMWAYI_CLI_BEDROCK_OPENCODE=1 python3 -m umwayi --root ROOT agent run u-bedrock-opencode-qwen --cap-uu 50 --prompt "Reply with the single word ok. Change no file."
UMWAYI_CLI_BEDROCK_AIDER=1 python3 -m umwayi --root ROOT agent run u-bedrock-aider-qwen --cap-uu 50 --prompt "Create a file smoke.txt that holds the word ok."
# 4. the credits left after both, and the log scan result
python3 -m umwayi --root ROOT budget status
```

Check after step 3: exit 0 for each (or exit 2 with the fixed credential line, which is then the finding), no value of a key in any log, `smoke.txt` only inside the worktree, and the credits line lower than before. Repeat with the second model id of each pair.

## Decisions log

| Date | Decision | Why |
| --- | --- | --- |
| 2026-12-24 | OpenCode on Bedrock is an `opencode` row with `provider: amazon-bedrock`, not a new platform word | The least new code: the route table, the inline config and the ACP session already exist. |
| 2026-12-24 | Switch name `bedrock-opencode`, env `UMWAYI_CLI_BEDROCK_OPENCODE` | A dash is no shell name, so the env and flag names use `_`. |
| 2026-12-24 | Profile and region are settings of the inline config, no `AWS_*` name in the child environment | Owner rule: nothing secret in env or argv. |
| 2026-12-24 | Two models only, Anthropic refused twice (agents check and config) | G-0378, owner rule 2026-12-23. |
| 2026-12-24 | Aider: Aider 0.86.2 in its own venv with boto3 and a full hashed set (112 packages, wheels only), the requirements file checked by sha256 before pip reads it. | the owner order wants a pinned install as for the AWS CLI, and the tree can be resolved without installing. |
| 2026-12-24 | Aider: no auto commits, whole edit format, the Converse name, no streaming. | the harness owns the commit; whole is the guide's first format; non streaming avoids a permission the policy lacks. |
| 2026-12-24 | Aider: a private HOME with no `.aws` and no link (G-0560; before: a link to `.aws`). | The harness has no credential file. |
| 2026-12-24 | Aider: the route was first left unwired. | A generic route start would put the prompt in the argument list. Wired in G-0557 through a FILE_PROMPT route and `aiderbedrock.prepare`. |
| 2026-12-24 | Switch names are `bedrock-opencode` and `bedrock-aider` (renamed on 2026-12-24, the tool word was first) | Owner order 2026-12-24: the route word first, then the tool. The env words, flag files, row names and test names follow. |
| 2026-12-24 | The 5 percent stop counts OpenCode by agent name from agents.yaml, Aider by its platform | The ledger row has no provider. No new unit row. |
| 2026-12-24 | The public root check and the provider check apply to all three Bedrock row kinds | One rule, one function (`agents.is_bedrock_route`). |
| 2026-12-24 | A credential shaped string in a harness run log fails the run (exit 2, one fixed line) | The scan cannot stop a read but it stops a leak into the log and tells the owner. |
| 2026-12-24 | OpenCode shell deny by glob over the command line | The read deny does not cover a shell call. It is a pattern, not a guarantee. |
| 2026-12-24 | The OpenCode builder list is 8 ids: the 11 that passed the file task minus three that cost more than US$2.50 per 1M output tokens | Owner order 2026-12-24: the expensive models must not eat the free credits. The price rule is a constant and a test. |
| 2026-12-24 | An OpenCode run on Bedrock settles by tokens at the `bedrock` model rates | Owner order: never a declared run of the platform `opencode`. |
| 2026-12-25 | G-0623 report: Aider cannot be gated by rules, and nothing commits its files | See `Which Bedrock builders can write and commit`. No rule or agent row changed. |
| 2026-12-24 | No `agents.yaml` edit | Owner file. The rows are proposed in `Proposed owner text and smoke commands`. |

## Open questions

- G-0623: an Aider builder writes files and nothing commits them (`--no-auto-commits`, no shell, and `cannot_commit_itself` knows `codex` only), so every Aider task ends `no_commit`. Should umwayi commit its work as it does for Codex (`goalrun.cannot_commit_itself` true for `bedrock-aider` with `writes: true`; the scope and shadow checks still read the commit)? Owner decision: it changes who may commit.
- G-0576: `roleseats.GUIDE_PROVEN` is by platform, so the Bedrock readers are treated as proven guides. Should a guide row on `amazon-bedrock` be unproven (one try a day, marked out 4 hours after a refused plan) until it has a good plan on Modal?

- Not proven (no real run): whether a `read` deny of `~/.aws/**` matches the paths the way the pattern is written; whether `external_directory` `*` still allows the worktree itself; whether `git push*` matches the command string the tool passes; whether the integration resource of the allow is `amazon-bedrock`.
- Not proven: the hosts OpenCode contacts at start (models.dev and opencode.ai are likely), and whether the Seatbelt or network rules allow them.
- Not proven: streaming. OpenCode probably needs `bedrock:InvokeModelWithResponseStream`, which the owner policy may not hold.
- Does the owner want all 8 OpenCode models and both Aider models on the builder pools at once?
- Credential reads (closed in G-0560 by the credential proxy, see `The credential proxy`): what remains is a harness shell calling the proxy within its caps and the container uid question. Are the caps of 600 calls a slice and 150 calls a run (G-0566) right for the owner? The container writes the stop line into the proxy's stop file every 5 s (`container.watch_stop`, `STOP_EVERY_S`).
- OpenCode usage: an OpenCode run on Bedrock books tokens only when the `session/prompt` answer carries a `usage` object. Not proven for OpenCode 2.3.0. Without it every run settles at the unknown worst case (100 UU by default), which makes the 5 percent stop cautious. Should the owner read the real answer of one run (or OpenCode's own database) before the trial?
- Names: the stop counts an OpenCode run by the agent name in agents.yaml. Renaming a row after it spent drops its old spend from the count. Is that acceptable, or should the ledger carry the provider (a format change)?
- Not proven in G-0557: every test uses a fake program. No real run of either harness, no AWS call, no real glob match inside OpenCode, no Modal.

### Aider questions

1. (closed in G-0557) Wiring: the Aider route is a platform of `agents.py`; see `How an agent row starts it`.
2. Writes outside the worktree. Aider cannot be stopped from writing anywhere the user can. Is detection with a revert (the run fails and the change is put back where it can be) enough for a trial, or must the run use a user or container that can write only the worktree?
3. The environment words beyond AWS_REGION (`AIDER_ANALYTICS`, `LITELLM_LOCAL_MODEL_COST_MAP`, `PATH`, `HOME`, `TMPDIR`, four plain ones and the five proxy words). Are they allowed? They hold no secret and are set by us.
4. Answered (G-0561, read 2026-12-24): the window and largest output of each of the eight models come from its Bedrock model card, table `aiderbedrock.LIMITS`; the reply cap stays 8192 at most.
5. Network: can Modal block `raw.githubusercontent.com`, `pypi.org` and `us.i.posthog.com` for the slice, and allow `bedrock-runtime` and git only?
6. `bedrock:InvokeModel` for Converse with these two ids is assumed allowed; `InvokeModelWithResponseStream` is not asked for.
7. Not checked: whether `qwen.qwen3-coder-next` answers well in the `whole` format, and whether LiteLLM 1.81.10 accepts the id (`bedrock/converse/` with an id it does not know is passed through; a real call is the only proof).
8. Money bound in the 5 s between stop line writes (G-0570): at a full window and largest output one call costs up to 46 UU, so the call caps do not bound the spend. The check runs every 5 s (G-0573, was 30 s). G-0582 added the body cap and the output cap per call (item 5 above), so one call is bounded by a stated number. Still open: the input side still dominates (see item 5), so the owner may want a body cap below the window.

## The all Bedrock roster (G-0632, owner decision in chat 2026-12-25)

Every agent of agents.yaml is a Bedrock harness agent. 23 rows: 8 OpenCode builders, 8 Aider builders, 7 OpenCode readers (`read_only: true`: guide, tester, judge, reserve). Planner and fix tries use the builders. No row needs a CLI sign in: the credential proxy holds the AWS login. The panel helper of a row is its model family (`agents.helper_of`).

| agent names | harness | model | families | out US$ per 1M | gate |
| --- | --- | --- | --- | --- | --- |
| `u-bedrock-opencode-*`, `u-bedrock-read-*` | OpenCode 2.3.0 | gpt-oss-20b / 120b, qwen3-coder-next, qwen3-next-80b, minimax-m2.5, nova-lite, nova-micro (builders only), nova-2-lite | gptoss, qwen, minimax, nova | 0.14 to 2.50 | hook (umwayi plugin + inline deny list); readers also deny edit and write |
| `u-bedrock-aider-*` | Aider | the same 8 | the same | the same | cooperative (no hook; Aider has no shell tool; umwayi checks the diff at the commit) |

Roles. Builder, planner, fix: OpenCode builders first, Aider builders as the second helper. Guide, tester, judge, reserve: the 7 readers (a gate and read only). Aider has `--chat-mode ask` (no edits) but no gate and no way to run tests, so it is not a reader until it has a route row (queue Q-1309). Researched and not added (no install here, no hook): Goose (`GOOSE_MODE=chat` has no tools, Q-1308), Cline CLI and OpenHands (Bedrock through LiteLLM only, Q-1310), Crush, Strands, Kiro and Amazon Q CLI (not on the proxy). Owner rules kept: only gpt-oss, Qwen, Kimi, GLM, Gemma, MiniMax, Nova, Ergo; none Legacy; builder output at most US$2.50 per 1M (kimi-k3.1, ergo, nova-pro stay out); US$120 credits; 5 percent stop. `amazon.nova-lite-v1:0` has no list price row yet and is booked at the 2.50 worst case.
