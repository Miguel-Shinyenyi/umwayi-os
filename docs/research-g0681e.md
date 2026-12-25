# Research G-0681e: start order, sign-in noise and the slice summary

## Purpose

Fix the e2e33 faults of the container start: a Copilot check that failed because of its working folder, checks that ran twice because they ran before the project user and the seed, a Muse usage refresh that made the helper "not known", a helper count that ignored the last out-of-usage state, an old plan stopped without a vote, and an end of slice summary that hid why agents did not run.

## Current state

- Recreated on the Mac (copilot 1.0.128): started in a folder the process cannot enter, copilot fails at once with a working-folder error (`process.cwd failed ... permission denied`); started in an enterable folder it reaches the sign-in message. In the container the folder is `/root`, which the project user cannot enter (log line: `Directory cannot be entered: /root`). The check and the sign-in probe now start in the project home.
- Muse: the failed refresh is asked again twice (3 s apart, real runs only). The owner switch, not this state, put muse in "sitting out (off)" in e2e33 (`sit_out_words` tests the switch first). No owner step is named for it.
- Bedrock routes: no probe, accepted by the coordinator. The credentials sit with the credential proxy, not with the project user, so a probe as the project user would say "no credentials" falsely, and a probe through the proxy is a paid model call. The line names no owner step.
- Copilot: the check runs once per slice (`copilot_run`); the check line and the sign in verdict read that one result. A check that does not exit 0 makes the verdict not known (`UMWAYI_COPILOT_CHECK=fail`, read by the container's and the driver's probe) and one fixed line says so.
- Old plans younger than one day are kept for the panel vote (voted after the newer plans) instead of being stopped.
- The summary names a cause word for each agent that did not run. Builder, tester and guide rows were missing because the task finished before the record line was written; builder F fixed that in `goalrun._note_unrecorded`.

## Decisions log

- Init containers run in order, each to completion, before app containers start; probes do not gate them. Emulated: sign-in checks that need the user and seed wait for them, and say so once. Source: https://kubernetes.io/docs/concepts/workloads/pods/init-containers/
- Readiness decides whether a service gets traffic, liveness whether a container is restarted, a startup probe covers slow starts. Emulated: a failed Muse usage refresh is a "not ready" fact that is retried and never a restart (switch off). Source: https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/
- Docker `--workdir` and systemd `WorkingDirectory=` name the folder a process starts in; systemd's default for a system service is the root directory. Emulated: every check names its own folder, the project home. Sources: https://docs.docker.com/reference/cli/docker/container/run/ and https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html
- The old plan is kept for a day rather than stopped: a lower priority, as a scheduler ages a job instead of dropping it.
- Ledger cycle 8 (RB-22, LV-X1, RA-4, RA-13, RB-23): a builder line `Panel: builder A has context .., code map .., main goal .., research N.` beside the judge line (`Driver.builder_lines`); the last 3 lines of a failed Muse usage check, redacted by the allowlist (`status_tail`); `signinwatch.gap_watch` keeps the time a bad helper state was first seen and queues one gap row after 24 h, like a controller's observed-since condition, with no probe call (gemini: agents listed and no program; bedrock-aider: every agent marked, or runs this slice and none ok); one `Owner flow steps` line per slice (`Driver.flow_counts`).

## Open questions

- None on the results table: the missing rows are explained above. A seat drawn without a run record is still named in the summary.
- Whether a free Bedrock list call can run through the proxy (owned by another builder).
