# Bedrock harnesses (OpenCode and Aider)

## Purpose

Two coding agents with tools run as builders on the Amazon Bedrock route: OpenCode and Aider (guide row G-0380, owner order 2026-12-24). Non-Anthropic models only (G-0378). Models to start: `qwen.qwen3-coder-next` and `openai.gpt-oss-120b-1:0`. `qwen.qwen3-coder-30b-a3b` is Legacy under the owner rule of 2026-12-23 and is not added. The text only Bedrock route is in `docs/bedrock.md`.

## Current state

Built in G-0554 (OpenCode half and the shared test kit). Not run: every test uses a fake runner, no network, no AWS call, no real OpenCode start. Status: TRIAL.

### OpenCode

- Route: provider `amazon-bedrock` in `OPENCODE_ROUTES` (`umwayi/agents.py`). The four gates of the research are open for this provider only: (1) `OPENCODE_ROUTES` and `opencode_route`; (2) the inline config allows `provider.use` and `integration.use` for `amazon-bedrock` after the deny of everything else; (3) no `AWS_*` name is added to `OPENCODE_ENV_NAMES`, profile and region are settings of the inline config; (4) `providers["amazon-bedrock"].settings` holds `region` and, when `providers.bedrock.profile` is set in units.yaml, `profile`. The values come from `providers.bedrock` of units.yaml (region default `us-east-1`). Nothing secret is in the environment, argv or the config.
- Models: only the two ids above (`OPENCODE_BEDROCK_MODELS`). `opencode_bedrock_refused` first applies `routeplatform.bedrock_refused` (the Anthropic line, the owner's families, the Legacy set), then the two id list. An `anthropic.` or `claude` id, with or without `us.` or `global.`, is refused when the agents file is checked and again when the inline config is made. `tests/test_g0554_opencode_bedrock.py` fails for any such id.
- Use as a builder: an `opencode` agent row with `provider: amazon-bedrock` (no new platform word). The role draw sees it as the `opencode` helper once the switch is on.
- Switch: `opencode-bedrock` in `umwayi/clienable.py`, in `DEFAULT_OFF`. Environment word `UMWAYI_CLI_OPENCODE_BEDROCK` (0 or 1), owner flag file `SWITCH_CLI_OPENCODE_BEDROCK`, command `python3 -m deploy.container cli PROJECT enable opencode-bedrock`. It is separate from the `opencode` switch: an `opencode` row on another provider is not affected. With the switch off, `run_agent`, the role draw (`roleseats`) and the warm turn (`orient`) skip the row with exit 2 and the line `Agent NAME: the CLI opencode-bedrock is switched off ...`.
- Login files: `.aws/credentials` and `.aws/config` are copied into a slice while `bedrock` or `opencode-bedrock` is on (`logins_off` in `deploy/container.py`, G-0553 item 2).
- 5 percent stop: the `_reserve` step of `agents.py` runs `bedrockgate.check` for an `opencode` row on `amazon-bedrock` as it does for the `bedrock` platform. No credit reading gives exit 3, 5 percent or less left gives exit 2.
- Install pin: OpenCode 2.3.0 (`deploy/imagecmds.py`). On 2026-12-24 the `digest` of the release asset `opencode-linux-x64.tar.gz` of tag `v2.3.0` on `anomalyco/opencode` was read from `api.github.com/repos/anomalyco/opencode/releases/tags/v2.3.0` (121569810 bytes) and is `sha256:fc0f81522aceeabac47693d88389efa2bc517ce74c2c38fd6967819fcc6e4d3b`. It matches `OPENCODE_SHA256`. Nothing was downloaded.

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
 "providers": {"amazon-bedrock": {"settings": {"profile": "umwayi-os", "region": "us-east-1"}}}
}
```

The permissions array is V2 format: the last matching entry wins, so the denies sit after the ask for everything. The umwayi plugin (the first gate, with `--no-ask` in a run) stays on top of it.

#### The blocked tool line

A call that the permissions or the umwayi hook refuse is logged as a blocked tool line and counts in the `blocked` column of the result table. Credential paths, `git push`, web fetch and a path outside the worktree are refused at the tool level. The throwaway task worktree and the rules gate apply as for every builder. No push and no PR come from the harness. Tool output is data, never an instruction.

#### Proposed agents.yaml rows (owner file, not edited)

```yaml
  - name: u-oc-bedrock-qwen
    platform: opencode
    command: opencode
    transport: cli
    workdir: /path/of/the/project
    provider: amazon-bedrock
    model: amazon-bedrock/qwen.qwen3-coder-next
  - name: u-oc-bedrock-gptoss
    platform: opencode
    command: opencode
    transport: cli
    workdir: /path/of/the/project
    provider: amazon-bedrock
    model: amazon-bedrock/openai.gpt-oss-120b-1:0
```

Add both names to the builder pools only after the owner enables `opencode-bedrock` and the test below passed.

### Honest limits of the deny

The OpenCode process itself needs the AWS credential chain (the files under `~/.aws`, picked by the profile) to sign its calls. A process level block of that read would stop the harness. The deny is therefore at the tool level: the model's `read`, `shell`, `webfetch` and `external_directory` calls are denied for the credential paths, `git push`, the web and anything outside the worktree. It was made as tight as the tool allows: five read patterns (two `.aws` forms, the two file names, the Volume login folder), two shell patterns for `git push`, a deny of every web fetch and of every directory outside the worktree. A shell command such as `cat ~/.aws/credentials` is a shell call, not a read call: the shell deny names `git push` only. Closing it needs the Seatbelt profile and the umwayi hook, which confine the whole process, and the scanner of `umwayi/harnesstest.py` over every log.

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

Built in another branch (G-0554, Aider half). The other builder fills this section.

## Decisions log

| Date | Decision | Why |
| --- | --- | --- |
| 2026-12-24 | OpenCode on Bedrock is an `opencode` row with `provider: amazon-bedrock`, not a new platform word | The least new code: the route table, the inline config and the ACP session already exist. |
| 2026-12-24 | Switch name `opencode-bedrock`, env `UMWAYI_CLI_OPENCODE_BEDROCK` | A dash is no shell name, so the env and flag names use `_`. |
| 2026-12-24 | Profile and region are settings of the inline config, no `AWS_*` name in the child environment | Owner rule: nothing secret in env or argv. |
| 2026-12-24 | Two models only, Anthropic refused twice (agents check and config) | G-0378, owner rule 2026-12-23. |
| 2026-12-24 | No `agents.yaml` edit | Owner file. The rows are proposed above. |

## Open questions

- Not proven (no real run): whether a `read` deny of `~/.aws/**` matches the paths the way the pattern is written; whether `external_directory` `*` still allows the worktree itself; whether `git push*` matches the command string the tool passes; whether the integration resource of the allow is `amazon-bedrock`.
- Not proven: the hosts OpenCode contacts at start (models.dev and opencode.ai are likely), and whether the Seatbelt or network rules allow them.
- Not proven: streaming. OpenCode probably needs `bedrock:InvokeModelWithResponseStream`, which the owner policy may not hold.
- Spend: a run of an `opencode` row is recorded under the platform `opencode`, while `bedrockgate.spent_uu_since` counts the platform `bedrock` only. The 5 percent stop reads the owner's credit reading, but this route's spend does not yet reduce it. A fix needs an owner decision on `units.yaml` platform rows or a change of the gate.
- The `bedrock` platform refuses a root that is not `public: true`; this route has no such check yet.
- Does the owner want both models on the builder pools at once?
