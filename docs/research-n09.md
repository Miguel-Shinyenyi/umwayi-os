# Research n09: four quiet faults of e2e51 and e2e52

## Purpose

Four rows of the logs of e2e51 and e2e52 cost a slice something for no good reason: Q-1875 (a codex judge benched for a setting), Q-1884 (a 50 MB session unit saved alone each slice), Q-1883 (a Copilot request spent each slice) and Q-1899 (a notice that said Done for an open pull request). Flow place: the judge vote is the panel step of shadow mode, the session store and the Copilot check are slice start and slice end steps of the container, the notice is the owner channel of the loop. Each fix removes a step that a person or a later gap row would otherwise have to handle.

## Current state

- Q-1875: `failcause.classify` has a new cause `approval_policy`, checked before the sign in and usage words. `verdictwhy.refusal` names the words `approval_policy`, `verdictwhy.exit_class` answers `refused`, `shadow.limit_in` and `routeplatform.limit_hit` ignore limit words beside the approval text. The judge sits out one vote, no mark is written, no bad run is counted. The raw text of the codex fault in e2e51 was not available (the log is not in this worktree), so the fixture uses the sentence the queue row quotes plus a limit word beside it. The words match on `ask a human for approval` and `approval_policy`.
- Q-1884: `sessionstore.save_changed(idle=...)` skips a unit under the login folder of a helper that was benched or out of usage at slice start, while the store already holds it. `container.idle_store_paths` reads the marks (`signinwatch.signed_out`, `out_of_usage`). The hash skip and the 40 MB pass cap are unchanged. Not done: pass `approval_policy never` to `codex exec`; the route flags were not changed (see open questions).
- Q-1883: `container.copilot_run` counts non empty files under the Copilot login paths (existence and size only, never content). With files, no request is made, the check line says so, and the sign in probe of copilot returns signed in without a request (env word `files`). With no file, the one real check runs as before.
- Q-1899: an open pull request is a `note` (For your information) that says it is not merged; a pull request in the veto window (`merge-wait.json` of the home) is a `note`; a merged one is `Done`.

## Decisions log

- Emulated: Kubernetes separates a cheap local liveness check from a costly end to end one. Here the file check is the cheap check and the model request is the costly one, kept as the fallback. Not emulated: a periodic re-check by schedule; umwayi checks once a slice.
- The file check is optimistic (a stale token still has files). The next real helper run still fails with the real cause, and `failcause` names it. This is accepted because the check cost a request every slice.
- The idle set is frozen at slice start. A helper that comes back in the slice keeps its unit unsaved until the next slice. Accepted: its unit is in the store already.
- `approval_policy` is not a hard stop for the slice. The setting will not change in a slice, but one wasted ask per vote is cheaper than a lost judge on a false label.

## Open questions

- Should the codex route pass the approval policy `never` itself? The queue row suggests it. `codex exec --help` on this Mac lists `--dangerously-bypass-approvals-and-sandbox` and `--approve-for-me`, and no plain approval flag, so the right flag is not verified. Recommendation: read the `-c approval_policy=never` form in the codex docs first and add it as one route test on the next Modal run.
- The real raw text of the e2e51 codex fault should be kept as a fixture. Recommendation: the next run's judge line already prints the helper's last lines; copy them into the test.

## Sources

- Kubernetes, Configure Liveness, Readiness and Startup Probes, fetched 2026-12-29, https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/ : "Kubernetes provides liveness probes to detect and remedy such situations", and the exec probe example runs `cat /tmp/healthy` inside the container: a probe is a cheap local check of a file or port, not a full request through the service.
