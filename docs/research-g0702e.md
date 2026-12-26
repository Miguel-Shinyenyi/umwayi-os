# Research g0702e: Bedrock proxy body and shared throttle

## Purpose
Fix E36-35 (Aider gpt-oss-20b ended exit 0 with the last line "body is missing or too big") and E36-40 (four Bedrock models ended usage_limit within two minutes). Flow position: the builder step on the Bedrock route. The fix makes two things automatic: a body refusal names its limit and size, and one account throttle becomes one shared wait.

## Current state
- `deploy/bedrockproxy.py` refused with 413 when Content-Length was absent, bad or over 4 MiB, with one line for all three.
- Local reproduction with Aider 0.86.2 (python 3.12 venv, boto3 added, dummy keys, scratch git folder, local fake endpoint): Aider sends `Content-Length: 2939` and no chunked encoding. So the "missing" half is not Aider. A 5.2 MB file in the chat gave the old line, now `over the outer limit of 4 MiB (5202302 bytes, limit 4194304)`, and Aider retried and ended without a commit. The e2e36 fault is therefore an oversize body, not a missing length.
- Non-200 answers were not counted in the summary line. A 429 from Bedrock went straight to the harness, which printed ThrottlingException and was read as usage_limit for each model.

## Decisions log
- Chunked bodies are read up to the model cap, with the limit named. Emulates the HTTP/1.1 rule that a server must accept chunked requests (RFC 9112 section 7.1, unfetched).
- A refusal line keeps its fixed text and adds `(N bytes, limit M)`. The cause of the old line stays visible.
- 411 for no length and not chunked; 413 `over_max` over 4 MiB; 413 `too_big` over the model cap.
- Shared throttle: one deadline in the proxy for every model and run. Waits 10 s, 20 s, 40 s, capped at 600 s, then sends the call again up to 3 times. Emulates the Kubernetes Job back-off ("exponential back-off delay (10s, 20s, 40s ...) capped at ten minutes", https://kubernetes.io/docs/concepts/workloads/controllers/job/, fetched by the spec writer, not refetched here) and one breaker for one shared dependency (https://resilience4j.readme.io/docs/circuitbreaker, same status). Not emulated: per model quotas.
- Summary line adds `; M answered 429 (upstream)` and `(own cap)`.

## Open questions
- goalrun.py (lane a): a body refusal should end the run with the cause word `proxy_body` (not network, not no_commit) and no 4 h bench, matching the proxy line `Bedrock proxy: the body is over`.
- goalrun.py: if the proxy still returns 429 after its retries, the run should pause the Bedrock route once (usagepause style) instead of benching each model.
