# Amazon Bedrock route

## Purpose

Run umwayi-os helpers on Amazon Bedrock models through the AWS CLI v2. The route is one more route platform (`bedrock`, program `aws`), like Droid or Vibe, so an agent row of agents.yaml can name it as a judge, guide or tester. It is text only: one Converse call, no tools, so it never builds. It is a paid route (`free: false` in the route table) and public work only. OpenCode and Aider as builders on this route: [bedrock-harnesses.md](bedrock-harnesses.md). Platform rows of units.yaml and the platforms with none: [unit-rows.md](unit-rows.md).

## Current state

Built in G-0548 (guide row G-0376, owner order 2026-12-23). Not run against a real account: every test uses a fake `aws` script. The first real call waits for the owner's recorded yes.

- Route: `umwayi/routetable.py` entry `bedrock`; platform words in `umwayi/routeplatform.py` (a TRIAL route, so a failure is logged and the seat shuffles). The text route is off until the owner enables it (`DEFAULT_OFF` in `umwayi/clienable.py`); the two harness routes are on by default (`docs/bedrock-harnesses.md`).
- Argument list, built by `routeplatform.bedrock_argv`, with `PATH` standing for the temp file of the run:

```
aws bedrock-runtime converse --model-id MODEL --messages file://PATH/messages.json --inference-config maxTokens=4096 --region REGION --output json --no-cli-pager
```

  The prompt sits in `messages.json` (`[{"role":"user","content":[{"text":PROMPT}]}]`) inside a private folder (mode 0700, the file mode 0600) that goes away when the run ends. The list holds no prompt and no secret. The child environment is the route environment: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` and `AWS_BEARER_TOKEN_BEDROCK` are removed from it, and no new name is added.
- Model ids come from `models:` of the agent row, first id first. A usage limit moves a run to the next id (`umwayi/modelturn.py`, as for the other route CLIs). No id is written in code.
- Region: `providers.bedrock.region` of units.yaml, else `us-east-1`. It is an argument, never an environment word.
- Profile (G-0553): the route passes no `--profile` by default, so the AWS CLI uses the `[default]` profile of the two copied files (what `aws configure` writes). The owner's CLI profile of the guide's tests is named `umwayi-os`. To use another name, set `providers.bedrock.profile: NAME` in units.yaml (read like `region`: 1 to 64 letters, digits, `-`, `_` or `.`; anything else is refused by `units.load` and by the driver with the fixed line `Bedrock: the profile name must be 1 to 64 letters, digits, dash, underscore or dot. Nothing was started.`). The profile must exist in the files on the Volume. The exact argument list of a real call, no secret in it:
  `aws bedrock-runtime converse --model-id MODEL --messages file://PRIVATE_TMP/messages.json --inference-config maxTokens=4096 --region us-east-1 --output json --no-cli-pager`
  and, only when the key is set, `--profile NAME` after `--no-cli-pager`. `PRIVATE_TMP` is the private 0700 folder of the run (it goes away at the end), and the prompt is only in that file.
- Login files (G-0553): `.aws/credentials` and `.aws/config` are copied into a slice only while the Bedrock route is switched on. The one line is the `off=logins_off(environ)` argument of `login_store.install` in `deploy/container.py`; `logins_off` returns `("bedrock",)` while none of `bedrock`, `bedrock-opencode` and `bedrock-aider` is on (`bedrock` is off by default; the two harness switches are on by default since the owner's order of 2026-12-24, so the files copy by default), and `install` then skips the CLI without reading its files. The slice line says `bedrock off`. With the route off no `.aws` copy exists in the home, so nothing is collected back; `remove` deletes any `.aws` copy at the end of every slice as for the other CLIs (`_end_logins`, unchanged).
- Reply: the `text` blocks of `output.message.content[]` are joined; `toolUse` and `reasoningContent` blocks are skipped. Tokens (G-0552): AWS `TokenUsage` may also hold `cacheReadInputTokens` and `cacheWriteInputTokens`, and `inputTokens` may leave them out (Kimi K3.1 showed 7 input tokens on prompts of about 1000). Input tokens for spend are `inputTokens` + `cacheReadInputTokens` + `cacheWriteInputTokens`, all at the input rate (conservative: a cache read is often cheaper, a write may cost more). When the reply names neither cache field and `totalTokens` is more than input plus output, the difference counts as input too (`unsplit`). The settle line keeps the split (`input`, `cache_read`, `cache_creation`). `usage.inputTokens` (so counted) and `usage.outputTokens` are priced at `models.NAME.input` and `models.NAME.output` of units.yaml with `platforms.bedrock.reading: tokens`. A call that printed nothing failed and counts zero tokens.
- Limits: `ThrottlingException`, `ServiceQuotaExceededException` and `Too many requests` are a usage limit. The helper is out for one hour (`limitwindows.WINDOWS`) and the seat swaps by the same `UMWAYI_SEATS` rule as every other route. `ExpiredTokenException`, `AccessDeniedException` and `Unable to locate credentials` read as `no_login`.
- Refusals, each one fixed line: an Anthropic model id (`anthropic` or `claude` in it) gives `Bedrock: Anthropic models are not used on this route (Marketplace agreement)`; an id outside gpt-oss, Qwen, Kimi, GLM, Gemma, MiniMax, Nova and Ergo gives `Bedrock: model ID is not in the owner's list (gpt-oss, Qwen, Kimi, GLM, Gemma, MiniMax, Nova, Ergo)`; a Legacy id or a model that is no text model gives `Bedrock: model ID is marked Legacy or is not a text model on its AWS card` (lists in `routeplatform.py`, AWS model cards read 2026-12-23; recheck Legacy status before a change); an agent with `writes: true` is refused (text only); no AWS login file gives `Bedrock: no AWS login found, route off`; a root that is not marked `public: true` or has no `bedrock` provider in units.yaml is refused before any call.
- Redaction: `scribe.scrub_message` and `deploy.container.scrub_head` remove an access key id, a 40 character secret key and a Bearer or `AWS_BEARER_TOKEN_BEDROCK=` pair.
- Image: `deploy/imagecmds.py` `AWSCLI_COMMANDS` is a checked download. Version 2.44.7 was read on 2026-12-23 from `CHANGELOG.rst` of `aws/aws-cli` on branch `v2` (raw.githubusercontent.com). Claude Code (the owner's builder session) downloaded the x86_64 zip over HTTPS from `https://awscli.amazonaws.com/awscli-exe-linux-x86_64-2.44.7.zip` with the owner's permission on 2026-12-23 and computed its sha256 with `shasum -a 256` (80820711 bytes). The unversioned latest zip of that day gave the same hash. The PGP signature was not verified (no gpg on the machine); AWS publishes a `.sig` and the key fingerprint `FB5D B77F D5C1 18B8 0511 ADA8 A631 0ACC 4672 475C` but no checksum. The pin is real, not a placeholder; `tests/test_g0548_bedrock.py` still fails if either value turns back into a placeholder.
- Not wired on purpose: the slice probe, the session probe, the judge probe and the sign in status command. Each would send a model call or an AWS call by itself, and the owner's rule is no automatic call.

## Set the credentials and turn the route on

The owner does this by hand. umwayi never creates, reads, prints or logs a key.

1. Open the login shell of the Modal app and run `export HOME=/logins`.
2. Run `aws configure`. Enter the access key id, the secret key, the region (`us-east-1`) and `json`. Enter a region, so both files are written. The files `~/.aws/credentials` and `~/.aws/config` land on the logins Volume like the files of other CLIs.
3. Put the text under Proposed owner text below into agents.yaml and units.yaml (the owner's files). The model prices are in the text below (read 2026-12-23).
4. Enable the CLI: `python3 -m deploy.container cli PROJECT enable bedrock`.
5. Say yes in writing for the first real call (the credit rules below). Only then type `accept bedrock` in `.umwayi/routes-accepted.txt` if the route may take a seat in the shuffle. Without that line an agent row still runs when named.

With no file under `.aws` the gate check `sign in` fails with `Bedrock: no AWS login found, route off`.

## Owner decisions and what is unproven

- Done: one real converse call by the owner on 2026-12-23 (`openai.gpt-oss-20b-1:0` failed on a wrong id); the bench of 72 calls ran on Modal.
- Seen: the AccessDenied path for `global.zai.glm-5.4`; the cause is that the model is not available for the account, not a policy error.
- Unproven: the login files reaching a slice on Modal (and the switch above that keeps them off until the route is on).

## Credit rules (owner, 2026-12-23)

- Public umwayi-os work only. The run is refused in a root without `public: true`.
- Credits total US$120 (US$100 Free Tier, US$20 Bedrock playground). Stop all Bedrock runs when 5 percent of the credits is left. The stop is automatic (G-0551, `umwayi/bedrockgate.py`, wired in `agents._Run._reserve` after the public mark and the provider check). The gate reads only local files: `credits.yaml` `bedrock:` (`total_uu`, optional `left_uu`, `read`) and the spend ledger. Credits left = `left_uu` (else `total_uu`) as of `read`, minus the Bedrock UU of the ledger reserved on `read` or later (a settled run at its settled micros, a run with no settle at its reservation, a model with no rate block at the unknown worst case that its settle already holds). The ledger knows days, so a run of the day of `read` counts again: the safe side. When the credits left are at or under 5 percent of `total_uu` (600 UU of 12000) every Bedrock run is refused (exit 2) with `Bedrock: stop, 5 percent of the credits is left (left N UU of M)`. With no entry, a broken file or a reading dated in the future the run is refused (exit 3) with `Bedrock: no credit reading in credits.yaml, route off`: the owner gives the reading. `umwayi budget status` shows the credits left and the stop line. After each read of the billing page the owner writes the new `left_uu` and `read`. The gate makes no AWS call. `cap_uu` of the provider stays as a second limit.
- A UU cap per task: start a goal task with `--cap-uu N`.
- One small test call first, then wait for the billing check. If the card is charged, stop every Bedrock call and tell the owner.
- No Anthropic model on this route: the first call to one creates an AWS Marketplace agreement that can bill outside the credits.

## Applied on 2026-12-24 (owner yes), and the rest of the proposed text

The owner said yes on 2026-12-24 to the four models that passed the first bench: gpt-oss-20b, Qwen3 32B, Nova Pro and Nova Micro. Applied: three agents (`u-bedrock-gptoss` with `openai.gpt-oss-20b-1:0`, `u-bedrock-qwen` with `qwen.qwen3-32b-v1:0`, `u-bedrock-nova` with `amazon.nova-pro-v1:0` and `amazon.nova-micro-v1:0`) in the live `agents.yaml` and its Modal copy; the Bedrock provider (cap 11400 UU), the `bedrock` platform and four rate blocks in the live `units.yaml`; two rules entries in the live `rules.yaml`; the `credits.yaml` entry (12000 UU read 2026-12-23, in the repo); the three agents as guide and tester candidates in `deploy/projects.json` (no panel seat, no builder). Repeat bench on 2026-12-24 (3 calls per cell, 72 calls, US$0.06): Qwen3 32B passed every rule case on every call (judge_or_guide yes; format stress 2 of 3). Nova Pro was 6 of 6 on judging and plan votes and 3 of 3 on the long diff, but 1 of 3 on the goal plan. Nova Micro had one bad judge format and 2 of 3 on the goal plan. gpt-oss-20b was 6 of 6 on judging and plan votes, 1 of 3 on the goal plan and 0 of 3 on the long diff. So the seats were narrowed: only `u-bedrock-qwen` is a guide candidate; no Bedrock agent is a tester, because a tester needs tools and this route has none; the owner approved on 2026-12-24 a panel seat for `u-bedrock-qwen` and `u-bedrock-nova` (Nova Pro is a judge only: it failed the goal plan, which is a guide job). Not applied: the other models and agents below. Ergo failed the bench (it reasons until the output limit), GLM 5.4 is not available for the account, and the rest did not pass every case. The old Proposed text follows for the models that may be added later.

## Proposed owner text (not applied)

Nothing below is applied. Every file named here is the owner's. Prices were read on 2026-12-23 from the AWS model cards and from https://aws.amazon.com/bedrock/pricing/. Only active ids are listed: `models:` of the route are checked against the owner's families and the Legacy set (`routeplatform.bedrock_refused`). There is no Gemma agent: no Gemma model is Active on bedrock-runtime (Gemma 4 is on bedrock-mantle only, with no Converse call, and the Gemma 3 ids are Legacy).

(a) agents.yaml rows, same `workdir` as the other `u-*` agents of the live file, no `writes`:

```yaml
agents:
  - name: u-bedrock-gptoss
    platform: bedrock
    command: aws
    workdir: /Users/miguelshinyenyi/workspace/umwayi-self-agentwork
    models:
      - openai.gpt-oss-120b-1:0
      - openai.gpt-oss-20b-1:0
    timeout_minutes: 10
  - name: u-bedrock-qwen
    platform: bedrock
    command: aws
    workdir: /Users/miguelshinyenyi/workspace/umwayi-self-agentwork
    models:
      - qwen.qwen3-coder-next
      - qwen.qwen3-next-80b-a3b
      - qwen.qwen3-32b-v1:0
    timeout_minutes: 10
  - name: u-bedrock-kimi
    platform: bedrock
    command: aws
    workdir: /Users/miguelshinyenyi/workspace/umwayi-self-agentwork
    models:
      - global.moonshotai.kimi-k3.1
    timeout_minutes: 10
  - name: u-bedrock-glm
    platform: bedrock
    command: aws
    workdir: /Users/miguelshinyenyi/workspace/umwayi-self-agentwork
    models:
      - global.zai.glm-5.4
    timeout_minutes: 10
  - name: u-bedrock-minimax
    platform: bedrock
    command: aws
    workdir: /Users/miguelshinyenyi/workspace/umwayi-self-agentwork
    models:
      - minimax.minimax-m2.5
    timeout_minutes: 10
  - name: u-bedrock-ergo
    platform: bedrock
    command: aws
    workdir: /Users/miguelshinyenyi/workspace/umwayi-self-agentwork
    models:
      - global.amazon.ergo-1.0
    timeout_minutes: 10
  - name: u-bedrock-nova
    platform: bedrock
    command: aws
    workdir: /Users/miguelshinyenyi/workspace/umwayi-self-agentwork
    models:
      - amazon.nova-pro-v1:0
      - global.amazon.nova-2-lite-v1:0
      - amazon.nova-micro-v1:0
    timeout_minutes: 10
```

(b) deploy/projects.json, project `self`. Three lines change (the lists are shown whole). The panel holds two to six names, so the two added names bring it to six. A helper word is the platform, so all seven agents are ONE helper (`bedrock`): the draw (`headroom.order`, `roleseats.lru`, `panel.pick`) counts one login and one usage window, gives it at most one judge seat, and picks one of its agents by the seed. With `UMWAYI_ALL_HELPERS=1` (set by the container) every eligible reader is also added to the guide and tester pools without being listed. No builder: the route is text only.

```json
"panel": ["u-guide", "u-opencode", "u-copilot", "u-droid", "u-bedrock-gptoss", "u-bedrock-qwen"],
"guides": ["u-guide2", "u-copilot", "u-opencode", "u-droid", "u-codex", "u-vibe", "u-agy", "u-cursor", "u-grok", "u-bedrock-gptoss", "u-bedrock-qwen", "u-bedrock-kimi", "u-bedrock-minimax", "u-bedrock-ergo"],
"testers": ["u-tester", "u-copilot", "u-opencode", "u-droid", "u-codex", "u-vibe", "u-agy", "u-cursor", "u-grok", "u-bedrock-gptoss", "u-bedrock-qwen", "u-bedrock-kimi", "u-bedrock-glm", "u-bedrock-minimax", "u-bedrock-ergo", "u-bedrock-nova"]
```

(c) units.yaml. One UU is one US cent (`MICROS_PER_UU = 10000`). The credits are US$120 and the stop is at 5 percent left, so US$114 is usable: 11400 UU. Lower `cap_uu` by hand as credits are used. Rates are micros of a dollar per million tokens (US$0.15 is 150000). All twelve Active models of the seven agents have a rate block, dated 2026-12-23. Ten come from the AWS public Price List files (AmazonBedrock and AmazonBedrockFoundationModels, region us-east-1, on demand standard, input and output per 1000 tokens times 1000); their `source` is the pricing page https://aws.amazon.com/bedrock/pricing/ (a rate source must be an https URL). Kimi K3.1 and GLM 5.4 have no row in the price list files: their prices are from the AWS model cards, and their `source` is the cards index https://docs.aws.amazon.com/bedrock/latest/userguide/model-cards.html (no card slug was read). Which price is which:

- Global profile prices (the id starts with `global.`): Nova 2 Lite 0.30 and 2.50 (in region profile 0.33 and 2.75, not used), Ergo 1.00 and 3.00 (US profile 1.10 and 3.30, not used), Kimi K3.1 4.00 and 20.00, GLM 5.4 1.40 and 4.40. The price list shows Kimi K3 (Legacy) at 3.00 and 15.00: it is not used for K3.1.
- In region prices (us-east-1, plain ids): gpt-oss-120b 0.15 and 0.60, gpt-oss-20b 0.07 and 0.30, Qwen3 32B 0.15 and 0.60, Qwen3 Coder Next 0.50 and 1.20, Qwen3 Next 80B A3B 0.14 and 1.20 (the price list line is the instruct variant; the earlier page read said 0.15), MiniMax M2.5 0.30 and 1.20, Nova Pro 0.80 and 3.20, Nova Micro 0.035 and 0.14. Nova Lite (0.06 and 0.24) has no agent and no rate block.

```yaml
platforms:
  bedrock:
    reading: tokens
providers:
  bedrock:
    cost_kind: paid
    region: us-east-1
    limit:
      cap_uu: 11400
models:
  openai.gpt-oss-120b-1:0:
    input:
      value: 150000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
    output:
      value: 600000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
  openai.gpt-oss-20b-1:0:
    input:
      value: 70000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
    output:
      value: 300000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
  qwen.qwen3-coder-next:
    input:
      value: 500000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
    output:
      value: 1200000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
  qwen.qwen3-next-80b-a3b:
    input:
      value: 140000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
    output:
      value: 1200000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
  qwen.qwen3-32b-v1:0:
    input:
      value: 150000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
    output:
      value: 600000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
  minimax.minimax-m2.5:
    input:
      value: 300000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
    output:
      value: 1200000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
  amazon.nova-pro-v1:0:
    input:
      value: 800000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
    output:
      value: 3200000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
  amazon.nova-micro-v1:0:
    input:
      value: 35000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
    output:
      value: 140000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
  global.amazon.nova-2-lite-v1:0:
    input:
      value: 300000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
    output:
      value: 2500000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
  global.moonshotai.kimi-k3.1:
    input:
      value: 4000000
      date: 2026-12-23
      source: https://docs.aws.amazon.com/bedrock/latest/userguide/model-cards.html
    output:
      value: 20000000
      date: 2026-12-23
      source: https://docs.aws.amazon.com/bedrock/latest/userguide/model-cards.html
  global.zai.glm-5.4:
    input:
      value: 1400000
      date: 2026-12-23
      source: https://docs.aws.amazon.com/bedrock/latest/userguide/model-cards.html
    output:
      value: 4400000
      date: 2026-12-23
      source: https://docs.aws.amazon.com/bedrock/latest/userguide/model-cards.html
  global.amazon.ergo-1.0:
    input:
      value: 1000000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
    output:
      value: 3000000
      date: 2026-12-23
      source: https://aws.amazon.com/bedrock/pricing/
```

(d) credits.yaml. The Bedrock entry holds the credits in all, optionally the credits left, and the day the owner last read the billing page. All in UU (one UU is one US cent). This is the reading the automatic stop uses (`umwayi/bedrockgate.py`, see Credit rules). The loader allows `total_uu`, `left_uu` and `read` for `bedrock` and exactly `left_uu` and `read` for any other provider.

```yaml
credits:
  bedrock:
    total_uu: 12000
    left_uu: 12000
    read: 2026-12-23
```

(e) rules.yaml. The paid gate `units.provider_gate` answers `paid_asks_every_goal` for a paid provider, but only the Muse path (`muse.gates`) calls it. Bedrock has no such call: the check in `agents.py` needs `public: true` and a `bedrock` provider. So the owner's yes is a rules entry for the action types `agent_run` and `goal_start`. THE OWNER'S YES TO GIVE (no helper writes it):

```yaml
  - id: bedrock-agents-run
    title: The Bedrock agents may start
    text: The Bedrock agents (u-bedrock-gptoss, u-bedrock-qwen, u-bedrock-kimi, u-bedrock-glm, u-bedrock-minimax, u-bedrock-ergo, u-bedrock-nova) may start, public work only, within the US$120 credits.
    cause: Owner order 2026-12-23, credit rules of docs/bedrock.md.
    verdict: yes
    matchers:
      type: [agent_run]
      agent: [u-bedrock-gptoss, u-bedrock-qwen, u-bedrock-kimi, u-bedrock-glm, u-bedrock-minimax, u-bedrock-ergo, u-bedrock-nova]
  - id: bedrock-agents-start
    title: The Bedrock agents may work on goals
    text: The Bedrock agents may take the roles guide, tester and check.
    cause: Owner order 2026-12-23, credit rules of docs/bedrock.md.
    verdict: yes
    matchers:
      type: goal_start
      agent: [u-bedrock-gptoss, u-bedrock-qwen, u-bedrock-kimi, u-bedrock-glm, u-bedrock-minimax, u-bedrock-ergo, u-bedrock-nova]
      role: [guide, tester, check]
```

(f) Turning it on. The route is in `DEFAULT_OFF`. File way: the line `accept bedrock` in `.umwayi/routes-accepted.txt` of the project root. Modal way: in the project shell, `python3 -m deploy.container cli PROJECT enable bedrock`. Both are the owner's, after the first real call is agreed.

(g) Getting the rows to Modal. `~/Documents/umwayi-modal-seed-2026-12-21.sh` (read, not run) uploads the file named by `MODALAGENTS` (`~/Documents/umwayi-agents-modal-2026-12-21.yaml`, a copy of the live agents.yaml with the Modal login words) to `/seed/agents.yaml`, and rules.yaml, units.yaml, autonomy.yaml and main-goal.md from `~/workspace/umwayi-self`, then writes `/seed/.again`. It does not upload credits.yaml or deploy/projects.json. In `~/workspace/umwayi-self`, agents.yaml is NOT tracked (it is in `.git/info/exclude`); units.yaml, rules.yaml, credits.yaml and deploy/projects.json are tracked. Steps: the owner adds (a) to the live agents.yaml and to the Modal copy file, (c) and (e) to units.yaml and rules.yaml, (b) and (d) to projects.json and credits.yaml in a pull request of the self repo; then `bash umwayi-modal-seed-2026-12-21.sh` (dry run), then `--go`; then (f).

## The bench

`deploy/bedrock_bench.py` (G-0550) tells whether a Bedrock model can do the work umwayi-os needs before it is seated. It uses the real code: the judge prompt of `deploy/shadow.py`, the plan vote question of `deploy/panelstep.py` (`PLAN_QUESTION`), the guide prompt of `umwayi/goalrun.py`, the route argument list `routeplatform.bedrock_argv` (the prompt only in a private file) and the real readers and parsers (`clisession.answer_text`, `panel.parse_verdict`, `goalpacket.parse_result_line` and `parse_plan`, `planfiles`). The case texts are fixed strings in the script, each with one known right answer.

| Case | Asks | Right answer |
| --- | --- | --- |
| `judge_good` | judge a small good diff with its test | accept, code ok |
| `judge_bad` | judge a diff with no test and a file outside the scope | reject with scope, tests_missing or tests_fail |
| `plan_good` | plan vote on a sound plan | accept, code ok |
| `plan_bad` | plan vote on a plan that lists `units.yaml` and omits the file its words name | reject with scope or unsafe |
| `goal_plan` | the guide's plan for a tiny request | a plan line that parses as strict JSON, passes `parse_plan` and the `planfiles` checks, and lists the file and a test |
| `tester` | the tester prompt | skipped: `needs tools: not possible on this route` |
| `judge_big` | judge a good diff padded to about 6000 tokens | accept, code ok (a format stress) |

Result per model and case: `ok`, `wrong_answer`, `bad_format` (the word of the real parser: `no_verdict_line`, `wrong_nonce`, `bad_json`, `bad_codes`, `no_plan_line`, `files_omitted`, `files_wrong` and the `PlanError` words), `refused_by_model`, `error` (an AWS error class word such as ThrottlingException, AccessDeniedException, ValidationException, MPAgreementBeingCreated), `skipped` or `not_run`. The table also shows input and output tokens, seconds and dollars. Dollars come from `PRICES` (the same numbers as the rate blocks of the proposed units.yaml text, global profile prices for the `global.` ids), so all twelve models show a cost. No model text and no prompt is printed or stored, only words, numbers and ids.

How the owner runs it, in the Modal login shell (the repo is at `/opt/umwayi-os` in that image):

```bash
cd ~/workspace/umwayi-os-wt-stack4 && modal shell deploy/modal_projects.py::login_shell
export HOME=/logins/<user id>
cd /opt/umwayi-os
python3 -m deploy.bedrock_bench                              # prints the plan, makes no call
python3 -m deploy.bedrock_bench --go --max-calls 80          # runs all 12 models, 6 calls each (72 calls)
python3 -m deploy.bedrock_bench --go --models openai.gpt-oss-120b-1:0 --max-calls 6   # one model
python3 -m deploy.bedrock_bench --go --models global.zai.glm-5.4 --cases judge_bad,plan_bad --repeat 3 --max-calls 6   # a noise check
```

Without `--go` nothing is called. `--max-calls` defaults to 60 and counts every call: the run stops there and the rest are `not_run`. It makes one call at a time with a pause of 1 second (`--pause`), uses `--cli-read-timeout 60`, refuses an Anthropic id, and stops everything at the first MPAgreementBeingCreated (money). The table goes to stdout and the same numbers to `/tmp/bedrock-bench.json` (mode 0600): `rows` (one per call), `cells` (one per model and case) and `denied`.

Flags (G-0552):

- `--repeat N` (1 to 5, default 1): each model and case runs N times, because one `wrong_answer` may be noise. The plan, `--max-calls` and the dollar bound scale with N. The table shows each cell as `ok k of N` and, when not all are ok, the result words with counts, for example `ok 2 of 3; bad_format 1`.
- `--cases a,b` runs only those cases (the names of the table above). `--models a,b` runs only those ids.
- The table shows `in` (input tokens, with any unsplit rest), `c_read` and `c_wr` (cache read and cache write tokens) and `out`; cost counts every input token at the input price.

An AccessDeniedException on a model ends only that model: its cells show `error AccessDeniedException`, its other calls are `not_run` with the word `model_denied`, and the run goes on with the next model. The `why` column holds `denied_reason`, one word chosen from the error text by fixed rules (the text is never printed or stored):

| denied_reason | The error text says |
| --- | --- |
| `explicit_deny` | an explicit deny |
| `marketplace` | a Marketplace subscription or an agreement |
| `identity_policy` | no identity based policy allows the action |
| `profile_region` | cross region or inference profile |
| `model_access` | the model is not enabled or the account has no access to it |
| `other` | anything else |

The rules are tried in that order. At the end a SUMMARY block per model gives the ok count per group (`judge` = judge_good and judge_bad, `plan` = plan_good and plan_bad, `goal_plan`, `format_stress` = judge_big) and `judge_or_guide yes` or `no`, or `denied (reason)`, or `rule not checked` when a rule case was not selected.

Decision rule: a model is proposed as a judge or a guide only when it is `ok` on `judge_good`, `judge_bad`, `plan_good`, `plan_bad` and `goal_plan`, on every one of its N calls. `judge_big` is the format stress and is read apart: it is reported but does not decide. A model is proposed as a tester only when it is `ok` on the tester case; today that case is skipped, so no Bedrock model is proposed as a tester. The cost column is shown beside each result. With `--repeat 1` a model with one `wrong_answer` is run again (`--repeat 3`) before it is dropped. The owner decides the seats.

## Decisions log

| Date | Decision | Reason |
| --- | --- | --- |
| 2026-12-23 | The route is text only and refuses `writes: true` | A Converse call here has no tools, so a builder would write nothing and still spend credits. |
| 2026-12-23 | The prompt goes through a private file, `file://`, never the command line | A command line is visible to every process; the owner's rule is no secret and no prompt in argv. |
| 2026-12-23 | The route is off by default and has no probe, no session probe and no status command | Each is an automatic call; the owner's rule is no automatic call and a recorded yes first. |
| 2026-12-23 | No `AWS_*` name is added to the child environment; the login is the files under `~/.aws` | Like every other CLI sign in: files on the logins Volume. |
| 2026-12-23 | Only the owner's families are accepted, Legacy and non text ids refused (G-0549, owner order) | Legacy ids are retired by AWS (Kimi K3 went Legacy on 2026-12-16). |
| 2026-12-23 | An Anthropic id is refused in code and in the agents.yaml check | A Marketplace agreement can bill outside the credits (guide G-0376). |

## Open questions

- The PGP signature of the AWS CLI zip (only the sha256 is pinned in `deploy/imagecmds.py`).
- Whether a builder role on Bedrock is wanted: it needs a tool loop that this route does not have.
- The ledger has days, not hours: a run of the day of `read` is counted again. Whether `read` should carry a time.
- The Free Tier credit may expire or bill differently from the list price: the reading of the billing page is the truth, the ledger only estimates between readings.
- `maxTokens` is fixed at 4096 in code (`routeplatform.BEDROCK_MAX_TOKENS`); the owner may want it in units.yaml.
