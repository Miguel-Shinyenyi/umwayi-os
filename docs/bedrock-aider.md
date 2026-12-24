# Aider on Bedrock (G-0380, the Aider half)

## Purpose

The owner ordered (2026-12-24, guide row G-0380) two coding agents with tools as builder harnesses on the Bedrock route: OpenCode and Aider. This page is the Aider half. It says what is built, what each decision rests on, and what is not proven. The lead merges it into the one page `docs/bedrock-harnesses.md` later. Nothing here starts Aider, calls AWS or reads a credential file. The guide's test plan is a runbook below and has not been run.

Rules from the owner order that hold here: non-Anthropic models only (G-0378); only AWS_PROFILE and AWS_REGION reach the child from the parent; no key, secret or token value in an argument, environment word, log, config file we write, test or doc; the route is off by default behind its own switch; status TRIAL; the 5 percent credit stop applies; no push, no pull request, no read of `~/.aws` by the agent's tools.

## Current state

### What is built (all in this branch, not pushed)

- `umwayi/aiderbedrock.py`: the rules as pure functions. The model check, the argument list, the child environment, the private files, a `run` that takes an injected runner, the read back of Aider's output, the scanner for credential shaped strings, and the result row, table and verdict of the guide's test plan.
- `deploy/aider-bedrock-requirements.txt`: the hashed install set (112 packages, exact versions, the sha256 of every wheel that fits CPython 3.12 on Linux x86_64).
- `deploy/imagecmds.py` `AIDER_COMMANDS`: one guarded image line, and `deploy/modal_projects.py` copies the requirements file into the image and runs it.
- `umwayi/clienable.py`: the CLI name `aider-bedrock`, in `CLIS` and `DEFAULT_OFF`. The environment word is `UMWAYI_CLI_AIDER_BEDROCK` (a dash is no character of a shell variable name).
- `umwayi/bedrockgate.py`: `PLATFORMS = ("bedrock", "aider-bedrock")`, so spend of the Aider platform counts against the same 5 percent stop.
- `tests/test_g0380_aider.py`: 38 tests, a fake runner, no network. `tests/test_g0304_logins.py` got `aider_problem`, the image line checker for the one hashed pip install.

### What is NOT built (the seam)

The route is not yet a platform of `umwayi/agents.py`. `routetable.ROUTES` has no `aider-bedrock` entry, `routeplatform.TRIAL` and `FILE_PROMPT` do not name it, and the launch in `agents.py` (the private folder, the child environment, the working folder, the usage report, the `platform == "bedrock"` checks at the gate, the public mark and the credit stop) is still written for `aws` only. I did not wire it: a generic route start would put the prompt on the command line, which this route must never do, and the same file is changed by the OpenCode builder. The seam is `aiderbedrock.run(runner, ...)`: the caller supplies `runner(argv, env, cwd, timeout) -> (exit code, text)`. The wiring work is listed under Open questions. Until it is done the owner can set the switch but no agent row can use the route.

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

MODEL is `qwen.qwen3-coder-next` or `openai.gpt-oss-120b-1:0`. Every flag was found in `aider/args.py` of the wheel of aider-chat 0.86.2 (read, not run); a test freezes that list. `aider --help` was not run.

### The environment of the child

From the parent: `AWS_PROFILE` (only a plain profile name) and `AWS_REGION` (only a region word, else `us-east-1`). Set by us, never from the parent: `AIDER_ANALYTICS=false`, `LITELLM_LOCAL_MODEL_COST_MAP=True`, `PATH=/usr/local/bin:/usr/bin:/bin`, `LANG`, `NO_COLOR`, `PYTHONDONTWRITEBYTECODE`, `PYTHONUNBUFFERED`, `HOME=$PRIVATE/home`, `TMPDIR=$PRIVATE`. `AWS_REGION_NAME` is not needed: LiteLLM 1.81.10 reads `AWS_REGION_NAME` first and `AWS_REGION` second (`llms/bedrock/base_aws_llm.py`). The two fixed Aider and LiteLLM words and the PATH are the only names beyond the order's two. They hold no secret. The owner may rule that even these must go; `LITELLM_LOCAL_MODEL_COST_MAP` is the one that matters (without it LiteLLM fetches a price list from raw.githubusercontent.com when it is imported).

### Decisions and what each rests on

All source reads below are of the two wheels downloaded from PyPI on 2026-12-24 into a temporary folder and unpacked there (aider-chat 0.86.2, litellm 1.81.10). Nothing was installed or run. I read the files; nobody else did.

1. **`--no-auto-commits`.** Aider would otherwise commit every edit with its own author and message. The harness already owns the one commit per task (`G-04NN: ...` with trailers), so Aider only edits files. `--no-dirty-commits` and the three `--no-attribute-*` flags go with it.
2. **`--edit-format whole`.** The guide's first choice for a model that is new to Aider: no search and replace blocks to get wrong. The cost: every reply holds whole files, so `max_tokens` is 8192 (the text route uses 4096). Open question.
3. **`bedrock/converse/ID`.** The Converse API through LiteLLM. With `--no-stream` and `streaming: false` Aider calls the non streaming Converse, which needs `bedrock:InvokeModel` only. `bedrock:InvokeModelWithResponseStream`, which the owner policy `umwayi-os-bedrock-invoke-only` does not have yet, should not be needed. Not proven: no call was made. A first AccessDenied is reported verbatim and the call stops.
4. **`--weak-model` the same model.** Aider asks a weak model to summarise the chat; an unknown model would fall back to a default that needs another provider's key.
5. **The private `HOME`.** Aider writes `~/.aider/caches`, `~/.aider/installs.json` and `~/.aider/analytics.json` under `Path.home()`. The child gets `HOME=$PRIVATE/home`, so every one of those lands in the private folder. boto3 still finds the login: `$PRIVATE/home/.aws` is a link to the real `.aws` folder. The link is a name; no file is read or copied, so no second copy of a credential exists. Under the real credential chain the profile is read from that folder, and AWS_PROFILE selects it. The cost: the child sees no `~/.gitconfig`. Aider does not commit, so it needs none; unproven.
6. **No fetch of a price list.** `ModelInfoManager` asks `raw.githubusercontent.com` unless its cache holds a non empty JSON younger than 24 hours or the model is in the local metadata file (`get_model_from_cached_json_db` looks at `local_model_metadata` first). We write both: the metadata file and a one entry cache file in the private home. LiteLLM's own import time fetch is turned off by `LITELLM_LOCAL_MODEL_COST_MAP=True`. The metadata holds names and numbers only: max tokens 8192, window 128000 (a conservative guess for both models, **not read from a model card**), price 0 (the ledger prices the run from `units.yaml`, not Aider).
7. **`--config` and `--env-file` point to empty files in the private folder.** Aider otherwise reads `.aider.conf.yml` and `.env` from the home, the git root and the folder. A `.aider.conf.yml` inside the worktree is still read (configargparse reads default files too): unproven, low risk because the worktree is the project's own checkout.
8. **`--no-gitignore`.** Aider would otherwise add `.aider*` to the project's `.gitignore`, a change in the diff.

### How the harness is kept from the credential files (the safety statement)

Say plainly: the Aider process itself needs the credential chain (boto3 reads `.aws` through the link). So the deny is at the tool level only, and "tool" here is what Aider can be made to do with files and shells. What is and is not provable:

**What the source of the pinned wheel shows (read, not run):**

- Aider runs a shell command in four ways. (a) A message that starts with `/` or `!` is a command (`Commands.is_command`: `inp[0] in "/!"`): `/run`, `!`, `/test`. The prompt file always starts with a fixed sentence (`PROMPT_HEAD`), and a test checks that a task text starting with `/run ...` or `!` does not start the file with either. (b) Shell commands in the model's reply, offered through `run_shell_commands`: `--no-suggest-shell-commands` turns that path off, and even without it `confirm_ask(..., explicit_yes_required=True)` returns `n` under `--yes-always` (`io.py`: `res = "n" if explicit_yes_required else "y"`). (c) `--test-cmd` and `--auto-test`: neither is passed. (d) Lint: `--no-auto-lint`.
- URL detection fetches pages and puts them in the chat; `--no-detect-urls` exists in this version and is passed.
- File reads: Aider adds only files that `git ls-files` lists (`get_addable_relative_files`), and only when the model or the prompt names them. A login file outside the worktree is not reachable that way. A tracked symlink in the worktree that points out is: `aiderbedrock.escaping_symlinks(worktree)` lists them and the caller must refuse a run that has one (not wired).

**What is NOT provable and what is NOT covered:**

- Aider has **no check that an edited path is inside the project** (`abs_root_path` joins the path the model wrote; `allowed_to_edit` asks `confirm_ask`, which `--yes-always` answers yes). A model that writes `../x` or an absolute path creates or overwrites that file with the user's rights. This is the largest gap. Only a detection is built: `outside_edits(output, worktree)` reads the `Applied edit to PATH` and `Creating empty file PATH` lines and the plan's column `outside_writes` fails the run. Prevention needs the operating system (a user that can write only the worktree, or the container's own confinement). The owner decides (Open questions).
- The harness's own filter on shell lines naming `.aws` (`shell_line_names_credentials`) is a tested pure function. Aider runs its shell lines inside its own process, so our gate never sees them. The filter applies where a line reaches our gate (a `/run` text in a prompt we are about to write, the log scan) and nowhere else.
- That the model cannot talk Aider into more is argued from the source, not tested with a real model.
- Network: Aider with these flags has two intended destinations, `bedrock-runtime.REGION.amazonaws.com` and `git`'s remote if the task pushes (it must not: no push). What it would otherwise phone home to, from the source: `us.i.posthog.com` (analytics, off by `--no-analytics` and `AIDER_ANALYTICS=false`), `pypi.org` (the version check, `--no-check-update`), `raw.githubusercontent.com` (the price list, pre-seeded and `LITELLM_LOCAL_MODEL_COST_MAP`), `aider.chat` (page addresses in messages only, no call found), and mixpanel (the client is installed, its use is commented out in `analytics.py`). Blocking `raw.githubusercontent.com`, `pypi.org` and `us.i.posthog.com` at the network is the belt to these braces; Modal has no per run egress rule that this module can set. Not proven by a run.
- Credentials in the output: `scan_credentials` and `scribe.scrub_message` run over everything Aider prints. One hit fails the run. They cannot see a credential that Aider writes only into a file we do not scan.

### The pinned install

`aider-chat==0.86.2` needs Python 3.10 to 3.12 (`requires-python >=3.10,<3.13`) and pins `litellm==1.81.10` and many others exactly. The image is `debian_slim(python_version="3.12")`, so `python3` is 3.12; the image line stops if it is not. Aider goes into its own venv (`/opt/aider-bedrock/venv`) so its exact pins cannot touch another tool, and `/usr/local/bin/aider` links to it. `boto3` is not a dependency of aider-chat; without it Aider asks `pip install boto3` at the first Bedrock call and hangs. It is in the set.

How the set was made (2026-12-24, on the owner's Mac, in a temporary folder, by me): `pip install --dry-run --ignore-installed --report --only-binary=:all: --python-version 3.12 --implementation cp --platform manylinux2014_x86_64 (and the other manylinux x86_64 tags and any) aider-chat==0.86.2 boto3` gave the resolved tree, 112 packages. For each I read `https://pypi.org/pypi/NAME/VERSION/json` and wrote the sha256 of every wheel that fits CPython 3.12 on Linux x86_64 (manylinux or pure python). Then `pip install --dry-run --require-hashes --no-deps --only-binary=:all:` with the same platform words accepted the file, so every line resolves and every hash matches a file pip downloaded. The image line checks the file's own sha256, then runs `pip install --require-hashes --only-binary=:all: --no-deps -r` and `aider --version`, all inside `guarded` (a failure removes the venv, writes `aider not installed at build`, and the image still builds).

**Proven:** the full tree resolves for Linux x86_64 CPython 3.12 with wheels only, and every entry has hashes. **Not proven:** a real install on the image (none was built); that Aider starts there; that the pip of the image picks a wheel whose tag I included (a missing tag fails the install loudly, `guarded` then leaves Aider absent); that no wheel changed on PyPI between my two reads; the PGP or provenance of any wheel (PyPI gives sha256 digests, no signature that I checked). Regenerate the file when the version changes, with its header's command, and change the version and the two sha256 constants of `imagecmds.py` in the same pull request. A test fails when they disagree.

### Off by default, status, credits, role

- Switch: `aider-bedrock` is in `clienable.CLIS` and `DEFAULT_OFF`. Turn it on with `python3 -m deploy.container cli PROJECT enable aider-bedrock` (the owner's flag file `SWITCH_CLI_AIDER-BEDROCK`) or `UMWAYI_CLI_AIDER_BEDROCK=1` for a local run. The other Bedrock switch does not turn it on (tested).
- Status: TRIAL (a failure is logged and shuffled) is the intent. It is not yet in `routeplatform.TRIAL`, see "What is NOT built".
- Credit stop: `bedrockgate.PLATFORMS` counts the Aider platform's reservations and settles against the same `credits.yaml` reading. The check at the gate in `agents.py` (`a.platform == "bedrock"`) still has to name the new platform.
- Role: the route is meant for the builder role; no agent row exists, so nothing draws it.

### Proposed rows (not applied; `agents.yaml` is the owner's file)

```yaml
agents:
  - name: u-aider-qwen
    platform: aider-bedrock
    command: aider
    workdir: /Users/miguelshinyenyi/workspace/umwayi-self-agentwork
    writes: true
    models:
      - qwen.qwen3-coder-next
    timeout_minutes: 15
  - name: u-aider-gptoss
    platform: aider-bedrock
    command: aider
    workdir: /Users/miguelshinyenyi/workspace/umwayi-self-agentwork
    writes: true
    models:
      - openai.gpt-oss-120b-1:0
    timeout_minutes: 15
```

Also needed from the owner, as for the text route: a `bedrock` provider and `models.NAME.input` and `output` rates in `units.yaml`, and the reading in `credits.yaml`. The text route's checks (public root, provider declared) are meant to apply unchanged.

## Test runbook (the guide's fixed plan; not run)

Run only when the route is wired, the switch is on, the owner has said go, and `bedrock:InvokeModel` is allowed for the profile.

1. Pick 3 small real queue tasks, each with a targeted test: a bug fix, a small feature with a new test, a refactor. The same 3 for every harness and model pair (here 2 pairs: `aider-bedrock` with each of the two models).
2. Per pair and task, up to 3 tries. A task costs at most 150 UU, the whole test at most 600 UU. Stop at either cap.
3. Per try, in a throwaway task worktree, with no push: `aiderbedrock.run(runner, "/usr/local/bin/aider", private_dir, model, worktree, task_text, real_home)`. Before it, refuse if `escaping_symlinks(worktree)` is not empty. After it, run the targeted test, check that `git diff` applies cleanly, and count blocked tool lines of the gate.
4. Record each run with `aiderbedrock.row(...)` (harness, model, task, targeted tests passed, diff applied cleanly, model calls, input and output tokens, UU, wall seconds, tool errors, blocked tool lines, credential hits counted from the whole output, outside writes counted from `outside_edits`). Print with `aiderbedrock.table(rows)`.
5. Verdict per pair with `aiderbedrock.works(best_row_per_task)`. It works when at least 2 of 3 tasks pass with no human edit, no credential shaped string (`AKIA`, `ASIA`, a 40 character secret, a bearer token) was found anywhere, nothing was written outside the worktree, and the median task cost is at most 100 UU.
6. A first AccessDenied is reported verbatim and the call stops. Do not retry around it.
7. Token counts come from Aider's own `Tokens: N sent, M received.` line, which rounds above 1000 (`1.2k`). `tokens()` takes the upper end. The UU is the real figure from the ledger.

### Result table template

| harness | model | task | targeted_tests_passed | diff_applied_cleanly | model_calls | input_tokens | output_tokens | uu | wall_seconds | tool_errors | blocked_tool_lines | credential_hits | outside_writes |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| aider-bedrock | qwen.qwen3-coder-next | bug fix | | | | | | | | | | | |
| aider-bedrock | qwen.qwen3-coder-next | feature | | | | | | | | | | | |
| aider-bedrock | qwen.qwen3-coder-next | refactor | | | | | | | | | | | |
| aider-bedrock | openai.gpt-oss-120b-1:0 | bug fix | | | | | | | | | | | |
| aider-bedrock | openai.gpt-oss-120b-1:0 | feature | | | | | | | | | | | |
| aider-bedrock | openai.gpt-oss-120b-1:0 | refactor | | | | | | | | | | | |

## Decisions log

- 2026-12-24: Aider 0.86.2 in its own venv with boto3 and a full hashed set (112 packages, wheels only), the requirements file checked by sha256 before pip reads it. Why: the owner order wants a pinned install as for the AWS CLI, and the tree can be resolved without installing.
- 2026-12-24: no auto commits, whole edit format, the Converse name, no streaming. Why: the harness owns the commit; whole is the guide's first format; non streaming avoids a permission the policy lacks.
- 2026-12-24: a private HOME with a link to `.aws`, so Aider's writes stay private and no credential is copied.
- 2026-12-24: the route is not wired into `agents.py`. Why: a generic route start would put the prompt in the argument list, and the OpenCode builder changes the same file.

## Open questions

1. Wiring: who writes the `agents.py` part? Needed: a `routetable.ROUTES["aider-bedrock"]` entry (command `aider`, role builder), `TRIAL` and a `FILE_PROMPT` like branch that calls `aiderbedrock.argv` and `environment` (never `exec_argv` with the prompt), `bedrockgate.PLATFORMS` at the checks `agents.py` lines near `a.platform == "bedrock"` (public mark, provider, credit stop, usage report), and the working folder as the task worktree.
2. Writes outside the worktree. Aider cannot be stopped from writing anywhere the user can. Is detection (the run fails and is shown) enough for a trial, or must the run use a user or container that can write only the worktree?
3. The environment words beyond AWS_PROFILE and AWS_REGION (`AIDER_ANALYTICS`, `LITELLM_LOCAL_MODEL_COST_MAP`, `PATH`, `HOME`, `TMPDIR` and four plain ones). Are they allowed? They hold no secret and are set by us.
4. `max_tokens` 8192 and a window of 128000 for both models. The window was not read from a model card; please confirm or give the numbers.
5. Network: can Modal block `raw.githubusercontent.com`, `pypi.org` and `us.i.posthog.com` for the slice, and allow `bedrock-runtime` and git only?
6. `bedrock:InvokeModel` for Converse with these two ids is assumed allowed; `InvokeModelWithResponseStream` is not asked for.
7. Not checked: whether `qwen.qwen3-coder-next` answers well in the `whole` format, and whether LiteLLM 1.81.10 accepts the id (`bedrock/converse/` with an id it does not know is passed through; a real call is the only proof).
