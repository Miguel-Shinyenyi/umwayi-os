# Research G-0704b: real Aider through the real Bedrock proxy (E36-35)

## Purpose
Prove on this Mac that an Aider run on the Bedrock route ends in a commit or in a named refusal with byte sizes, and that goalrun reads the refusal as `proxy_body`.

## Current state
- Fixture: `tests/test_g0704b_aider_proxy_e2e.py`. Real Aider 0.86.2 (with boto3), the route's own `aiderbedrock.argv` and `environment`, the real `deploy/bedrockproxy.py` on a local port, a fake Converse endpoint in the test. Dummy keys. It skips with a printed reason where no Aider with boto3 exists (CI) or the sandbox forbids a local port.
- Found by running real Aider: Aider has no terminal here, so its console wraps at 80 columns. The proxy line was cut in two (`... "Bedrock proxy: the` / `body is over ...`). This is why E36-35 showed only `body is missing or too big`. The wrapped line also defeated `goalrun.proxy_body_line` (it looked for one line). Fixed twice: `COLUMNS=4000` in `aiderbedrock.ENV_FIXED`, and `proxy_body_line` reads a line together with the one before it.
- Aider's output is kept in the run log (`agents.py` writes `aiderbedrock.shown`); goalrun keeps the last 8 lines (`tail`) and 40 (`out`), and writes the 40 to the why file on an exit 0 with no commit. Nothing to fix there; the line was kept but cut.
- Aider retries a refused request (2, 4, 8, 16, 32 s backoff) before it gives up, so a size refusal costs about 1 minute and exit stays 0. Not changeable by a flag.
- Before Q-1449 the proxy printed no line of its own for a refused body. Now `Proxy.refused_body` writes one at every refusal site (missing length 411, over the outer limit, over the model cap, chunked over the cap, bad chunk): `Bedrock proxy refused body: status 413, N bytes, limit M bytes, model X` (`size unknown` where no length exists). Numbers and the model id only. The summary line is unchanged (pinned by tests.test_g0681f_budget).

## Decisions log
- Aider commits in the fixture (`--auto-commits`); the route uses `--no-auto-commits` and goalrun commits. The proxy path is the same.
- Sources fetched: https://docs.litellm.ai/docs/providers/bedrock: "To explicitly set the route, do `bedrock/converse/<model>` or `bedrock/invoke/<model>`." (the route the argv uses). https://aider.chat/docs/llms/bedrock.html: "To configure Aider to use the Amazon Bedrock API, you need to set up your AWS credentials." (the page names no endpoint override; the fixture sets the LiteLLM endpoint variable, as `aiderbedrock.environment` does).

- Q-1449 flow place: Bedrock route diagnosis, the step where a refused run is told apart from a model fault. Emulated: a server that records the 413 with its size (nginx). Fetched https://nginx.org/en/docs/http/ngx_http_core_module.html: "If the size in a request exceeds the configured value, the 413 (Request Entity Too Large) error is returned to the client." The nginx log text "client intended to send too large body" is unfetched (the page has no logging quote). Not emulated: a log per call (Q-1449 asks for refused bodies only).
- Route flags proven (test_4): Aider run with `ab.argv` unchanged (`--no-auto-commits`) edits the file and commits nothing; the supervisor argument lists of `goalcommit.argvs` (what `commit_for_builder` runs) then make one commit.
- Q-1400 (model pool change) is NOT built: the auditor says it needs the owner's age and `agents.yaml` is an owner file. No spec file exists.
- boto3 installed into ~/umwayi-aider-venv (owner approved, local reproduction only).

## Open questions
- Q-1400 waits for the owner.
- Live: a real gpt-oss-20b run has to show a commit, or `cause proxy_body` with `bytes, limit`.
