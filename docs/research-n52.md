# Research n52: the sign in probe and the gate must agree

## Purpose

In e2e58 the sign in probe said `claude signed in` while the gate of the planning run and of the judge u-guide said `login: not signed in` (exit 2, 2.4 s), pass after pass. Nothing was planned. This lane makes the probe say what the gate says, marks the agent at once, and tells the owner once.

## Current state

- Cause found in code: the probe (`deploy/container.py` `status_env`) gives Claude the token variable. The gate (`umwayi/agents.py`) gives it only to an agent with `token_env` in agents.yaml on a cooperative container. A row without it runs `claude auth status` with no token, so the probe passes and the gate fails. The line `Gate: claude child env names ... in them: no` is by design (`claude_env` drops credentials) and shows nothing.
- `agents.gate_env` now builds the gate environment in one place. `agents.gate_login_refused` runs the gate's own `auth status --json` for each row shape. `signin_marks` calls it (through `deploy.container.gate_refused_names`) whenever the Claude state is True, from the early states (`claude=1`) or the probe, on every direct slice (n54 fix: the probe is never asked for Claude once the early states hold it, so the first wiring never ran); the mark stays while the gate refuses and clears only when it passes. `signin_marks` turns a CLI whose rows are all refused into `not signed in`, and marks a single refused row `sign_in`.
- A gate that refuses at `login: not signed in` (`goalrun.step_gate`) marks the agent `sign_in` at once and says one line (`needsyou.LOGIN_LINE`; n54: `needsyou.login_line(True)` names first that a claude row has no `token_env` while the token is in the environment). The owner list carries one row while the mark lives (`needsyou.login_lines`, `goalloop.waiting_for_owner`). The guide draw line names `NAME not_signed_in` (`roleseats.pool_line`).
- Judge side was done by n47 (`judgelog` marks a gate refusal `sign_in`).
- `Session is already open` (vibe) is the refusal word `session_busy` (`verdictwhy`), no limit, no bad run; the judge's record moves to a new generation (`helpersession.repair_corrupt(busy=True)`).
- The Judge supply short line names Bedrock rows that could join, with their `roster_left_out` word.
- The owner command in the brief (`deploy.container cli ...`) is the CLI switch, not a sign in. The sign in command in the repo is `deploy/container.py` SIGNIN_FIX_LINE: `modal shell deploy/modal_projects.py::login_shell`, then `python3 -m deploy.signin_assist`. That text is used.

## Decisions log

- Probe follows the gate, not the reverse: giving every Claude row the token would change a credential rule that the owner approved row by row (G-0402).
- Emulated: a Kubernetes readiness probe takes a pod that fails out of service endpoints at once and puts it back when the probe passes (https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/, unfetched quote: the endpoints controller removes the pod IP from matching Services). Not emulated: a restart on failure.
- A hedge for the judge ask was not added: two judge helpers leave no third judge.

## Open questions

- Is `token_env` missing from the rows in the e2e58 agents.yaml (the seed replaced it)? Recommendation: the owner reads `grep token_env agents.yaml` on the Volume; if rows lack it, add it (owner file), else sign Claude in again. The next run prints the line `Claude: the planning seat cannot run` once if it still fails.
