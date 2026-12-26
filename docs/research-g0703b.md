# Research g0703b: worktree cap park, proxy body cause, Bedrock route pause

## Purpose
Close Q-1434, Q-1443 and Q-1444 in shadow mode (owner 2026-12-26: nothing may limit umwayi-os from working). Flow position: the start and finish of a task run, then the builder step on the Bedrock route. The fixes make three hand offs automatic: a full worktree root no longer asks anyone, a refused request body names its own cause, and a throttled account waits once.

## Current state
- Worktree cap: `goalrun.py` check_start ended `worktree_cap` (needs owner, leftover) after the sweep gave back nothing. The loop retry (`goalloop._requeue_capped`) then queued it again.
- A builder whose last proxy line was `Bedrock proxy: the body is over ...` or `... is missing or too big` ended `no_commit` (exit 0) or `agent_exit_2`, and the exit 0 case benched the builder for 4 h.
- A 429 the proxy still answers after its retries made each Bedrock model end `usage_limit` and get its own mark.

## Decisions log
- Cap, shadow only: `_Run.park_for_cap` keeps the task `queued` (`worktree_cap_wait`, row queued/resumed in goalpacket) and says one line. A task that was running goes back to queued. Outside shadow mode the old hand off stays. Emulates the scheduler rule that a pod "remains unscheduled until the scheduler is able to place it" (https://kubernetes.io/docs/concepts/scheduling-eviction/kube-scheduler/, fetched). The cap stays (disk).
- Proxy body: `proxy_body_line` reads the last line that names the proxy; only a refusal counts. Cause `proxy_body` (failed/outcome, a counted try, not free). No bench, no readiness mark, not no_commit. The line stays in the log and why file.
- Route pause: `bedrock_throttled` (shadow, Bedrock agent, usage_limit class, no finding of its own) leads to `route_pause`: one logbook entry (usagepause.entry, role `bedrock route`), one line, shared deadline `_ROUTE_PAUSE`, no swap, no bench, restart counts no try, at most MAX_PAUSES. Emulates one breaker for a shared dependency: "The CircuitBreaker rejects calls with a `CallNotPermittedException` when it is OPEN." (https://resilience4j.readme.io/docs/circuitbreaker, fetched). Not emulated: half open probes; the wait is the usagepause 30 min default.
- Backoff of the proxy itself: see docs/research-g0702e.md (Kubernetes Job back-off, unfetched here).

## Open questions
- The harness cannot read the proxy summary line `answered 429 (upstream)`; the signal is the harness's own throttle text plus the Bedrock agent. A file the proxy writes and goalrun reads would be exact.
- goalloop.py (builder BC): add `worktree_cap_wait` to `st.idle` words (goalloop.py:3912) so the loop waits for the next slice and does not pick the parked task again at once.
- goal.py:2994 raises AskFirst for a fix try with word `worktree_cap`; a shadow branch is needed there (not my file).
