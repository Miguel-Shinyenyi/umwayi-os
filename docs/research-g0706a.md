# Research g0706a: the Bedrock proxy cap and the route pause

## Purpose

Four rows of the e2e37 run. E37-17: the Bedrock proxy answered 429 "own cap" for 11 of 33 calls. NEW-C-01: a route pause held a lane for a fixed 30 minutes. NEW-C-02: the loop end ask did not end a paused build, so the loop was killed 7.6 minutes late. NEW-A-01: the draw kept choosing Bedrock builders during the pause. Owner order: open budget mode limits nothing; the Bedrock 5 percent stop and the price rule stay.

Place in the flow: goals -> tasks built in parallel. The fix makes one step automatic: when a Bedrock route is throttled, the task goes on at once with another platform, and the Bedrock agents come back by themselves.

## Current state

- `deploy/bedrockproxy.py`: the call caps (`RUN_CALLS` 150 a run word, `SLICE_CALLS` 600 a slice, `MAX_RUNS` 256 words) were hard refusals with status 429 and the summary tag `own cap`. They came from G-0566 as a runaway stop before the 5 percent stop existed. The stop file (403) and the upstream 429 remain the only limits. The default of the proxy, of `proxylaunch.running` and of the command line is now `OPEN_CALLS` = 0 (no cap). A caller can still pass a number. `RUN_CALLS` and `SLICE_CALLS` stay as the G-0566 numbers (pinned by tests and by docs/bedrock-harnesses.md).
- `umwayi/goalrun.py`: `route_pause` is split in `route_open` (shared deadline, one line, one logbook entry), `route_wait` and `route_clear`. The wait is a back-off, 60 s, 120 s, 240 s ... capped at 600 s, and ends when a Bedrock run ends with code 0. Before it waits, a builder or tester is swapped to a non-Bedrock agent (`limit_swap` with the word `bedrock_route`, no agent is marked, no try is counted).
- `umwayi/roleseats.py`: `.umwayi/bedrock-route-pause.json` holds `until` and `level` for every loop process of the root. `eligible` and `pool` leave the Bedrock agents out while it runs. `bedrock_clear` is False then.
- End ask: `goalloop._drain_signal` sets `goalrun.END_ASK` with the drain flag. `route_wait` and `usage_pause` return `signal` at once, so the task ends queued (signal_received) and its work is kept.

## Decisions log

1. Remove the own cap rather than raise it. A raised number is still a limit that stops work. Money is bounded by the 5 percent stop file, the per run UU ceiling of the loop and the real Bedrock 429. Emulated: Kubernetes keeps back-off in the controller and retries; it has no call quota in the proxy path. Not emulated: a per run call quota (the memory bound `MAX_RUNS` stays, but a word past it is not counted instead of refused).
2. The pause is an exponential back-off with a cap, not a fixed 30 minutes. Source (fetched): https://kubernetes.io/docs/concepts/workloads/controllers/job/ : "Failed Pods associated with the Job are recreated by the Job controller with an exponential back-off delay (10s, 20s, 40s ...) capped at ten minutes."
3. The restarted run is the probe, and a success closes the breaker for everyone. Source (fetched): https://resilience4j.readme.io/docs/circuitbreaker : the half open state "permits a configurable number of calls to see if the backend is still unavailable or has become available again", and "If the failure rate and slow call rate is below the threshold, the state changes back to CLOSED." Here the first run after the back-off is the permitted call; its code 0 resets the level and releases every waiter. umwayi/ opens no network connection, so there is no separate probe call.
4. A paused route does not hold a lane: the task moves to another platform in the same worktree. Same idea as a scheduler that places a job on another node while one node is drained (not fetched, no claim made beyond the design).
5. The end ask releases a pause. Pauses are waits in slices of one second, so the check is one event read per slice. A kept task is found by the next start, as before.

## Open questions

- Live line the next Modal run must show: `Bedrock proxy running ... no call cap of its own`, then no `answered 429 (own cap)` in any summary line; on a throttle `Bedrock route paused: ... starts again in 60 s` once, then `Route swap: the Bedrock route is paused, so ... takes the builder work`; after a success `Bedrock route open again`; at a loop end ask no paused build outlives it.
- When no non-Bedrock agent can be drawn, the run still waits (60 s up to 600 s), as before but shorter.
- docs/bedrock-harnesses.md still describes the G-0566 caps as the default in its text. The caps are now opt in; a later docs pass should say so.
