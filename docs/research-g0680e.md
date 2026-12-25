# Research for G-0680e (close the last rows of ledger 5)

## Purpose

Four rows: a test for the panel answer wait in shadow mode (RC7, RC8), a plan the panel cannot vote on is not an owner item in shadow mode (N-1), the Bedrock proxy call line gets the proxy tag and a date (N-3), and a panel with too few helpers is a wait and not a fault in `deploy/shadow.py` (RB24). `deploy.websearch` returned nothing here (`last_cause` no_library: `ddgs` is not installed on this Mac), so the standard web search was used.

## Current state

| Question | Choice | Sources (https) | Verdict |
| --- | --- | --- | --- |
| Wait or fault? | Too few ready helpers is `PanelWait` (a wait, one fixed line). An unknown agent, a repeated name or a helper that may not sit stays `PanelError` | https://pkg.go.dev/sigs.k8s.io/controller-runtime/pkg/reconcile and https://www.golinuxcloud.com/requeue-requeueafter-error-handling-controller-runtime/ | A Kubernetes controller returns RequeueAfter with no error to wait for a condition. An error is for a real failure and a terminal error for input that retrying cannot fix |
| Log line format | The call line starts with the tag `Bedrock proxy: ` and a date | https://notes.kodekloud.com/docs/Kubernetes-Operators/Status-Conditions-Events/Requeue-Requeueafter-Error-Returns/page | Every other proxy line already starts with that tag; the call line was the one without |

## Decisions log

- 2026-12-25 (G-0680e): a plan in shadow mode is never on `waiting_for_owner`; `handled_lines` says it waits for the panel (the rule of RC9 for failed tasks). Check: `tests/test_g0680e_close.py` `PlanOwnerListTests`.
- 2026-12-25 (G-0680e): `shadow._raise_if_no_panel` makes PanelWait of the three paths where only the ready names were too few (judges_for, judges_for_outside, one helper left). PanelWait is a PanelError, so every old catch holds. Check: `PanelWaitTests`.
- 2026-12-25 (G-0680e): the call line is `Bedrock proxy: YYYY-MM-DD HH:MM:SS call N ...`; two older tests that pinned the bare time were changed.

## Open questions

- None.

Links: [panel.md](panel.md), [goals.md](goals.md), [research-g0679b.md](research-g0679b.md).
