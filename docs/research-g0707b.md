# Research g0707b: execute advice and the drain held fix try

## Purpose

Two faults from the cycle 3 audit (section 7, items 3 and 6). E37-09: an OpenCode `execute` call whose code holds `;`, `|` or `&&` met the chain No rule and was told shell advice (no `cd`, one command per call) that does not fit code mode. NEW-C-02 with Q-1442: the loop's end ask (`goalrun.END_ASK`) stays set, so a fix try that the drain hold starts could not wait out a pause.

## Current state

- Gate: `adapters/common/umwayi_gate.py` `decide(result, action=None)`. For an OpenCode `execute` call that a `no-chain` rule refuses, the Allowed next text names the `execute` tool and the allowed forms (read and search tools, or one shell command per call). The stdio hook (the OpenCode path) passes the action. Other calls keep the old text.
- Packet: `goalfix.block_form` adds `EXECUTE_FORM` for a chain block whose rule id starts with `oc-`. The stored block record has no tool field for a shell type, so the OpenCode rule prefix is the signal.
- Free restarts: `goalrun.bound_free_restart` already prints `free restarts N of 3 (tool_blocked_by_rule), this try is not counted.` for each of the three, and the 4th prints `this try is counted.` and records a failed try. Pinned by a test here (it passed before the change).
- Drain hold: `goalrun.drain_fix(left)` marks the fix try that `goalloop._drain_hold` starts. `goalrun.end_ask_stops()` is used by `route_wait` and `usage_pause`. With the mark, the end ask releases the wait only when `_build_left()` is 0 or less. Without the mark (a build that starts new work) the end ask releases at once, as before. No new cap: the bound is the slice time that already exists.

## Decisions log

- Advice by action, not by a new rule: the rules.yaml chain rule text is the owner's and stays. Only the fixed Allowed next sentence changes.
- Free restart wording was not changed; it already satisfies the bound and count order.
- Drain held fix try waits up to the slice time left, then returns `signal`. A time that cannot be read ends the wait (the old behaviour).
- Emulated: Kubernetes Job back-off and deadline (back-off per retry, a deadline that takes precedence over retries). Source https://kubernetes.io/docs/concepts/workloads/controllers/job/ was fetched, but the fetch tool returned a summary and the relevant section was cut off, so no verbatim quote was read: the claim "activeDeadlineSeconds takes precedence over backoffLimit" is labelled unfetched as a quote. https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/ fetched, termination section not in the read part: unfetched.

## Open questions

- The OpenCode plugin drops the hook's stderr and reads only the decision, so whether the model sees the reason text at all should be checked on the next Modal run.
- Live lines to look for: the OpenCode block reason with `you called the `execute` tool (Code Mode)`, and, after the end ask, a fix try that waits a route pause while the slice has time (no `signal_received` within seconds of its start).
