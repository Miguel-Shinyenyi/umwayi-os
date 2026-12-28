# G-0724c: seats for a helper that did nothing useful (Q-1813, Q-1805)

## Purpose

Run e2e49 drew the Mistral Vibe seat `u-vibe` as judge and tester. As a PR judge on #594 it was silent three times. As the tester of G-M0175 T-01 it called all 4 checks unclear with `Not run: the folder is not a Git repository`. Find the cause, fix it, and stop a seat going to a helper whose probe did not pass in this slice. Also look at a Bedrock proxy 413 on nova-lite (Q-1805).

Flow position: the draw of the read only seats (judge, tester, guide) in the goal loop. The fix makes the skip automatic: no owner step.

## Current state

- A vibe turn is `vibe --trust ... -p PROMPT` with an optional `--resume ID` (`umwayi/routeplatform.py`, `exec_argv`). It has no folder word, so it works in the cwd of the process. The same cwd is given to every CLI.
- The kept session of a helper is resumed by id. Only `FOLDER_PLATFORMS` (claude-code, muse, copilot) were made again when the run folder differs from the folder the session was made in (`helpersession.made_elsewhere`, used in `agents.start`). Vibe was not in it, although `JUDGE_RESUME_PLATFORMS` resumes it.
- `vibe --help` (read on this Mac, no login read): `-c, --continue  Continue this terminal's last session in this folder, else the folder's most recent`, and `--workdir <CWD>  Change to this directory before running`. Vibe keeps sessions per folder.
- The judge probe (`deploy/judgeprobe.py`) printed its outcome per helper but kept nothing. The draw (`roleseats.draw_gone`) never read it.
- The 413: `deploy/bedrockproxy.py` `body_cap(model)` is `min(context tokens * 4, 1 MiB)`. For `amazon.nova-lite-v1:0` the table gives 300000 tokens, so the cap is 1048576 bytes. No value in the code gives 1029712.

## Decisions log

1. Cause of the tester fault (evidence, not run live): a resumed vibe session was made in another folder (the probe or agent folder, not a repository). The tester said that folder is not a Git repository. Same shape as copilot (G-0670j). Fix: add `vibe` to `FOLDER_PLATFORMS`, so a run in a task worktree makes a session of its own there. Not the sign in: the sign in lines were separate (`Sign in needed for vibe`) and the same run answered some queue votes. Not the seat draw: a seat is only the carrier. Reply format: the silent judge case stays open (see open questions); the seat skip covers it.
2. Seat skip: reuse the judge probe. `judgeprobe.step` gets an optional `record` callback. The container writes each outcome to `.umwayi/judge-probe.json` (`roleseats.probe_note`, slice stamp, fixed words only). `draw_gone` (the one decider) leaves out an agent of a tester, guide or judge seat when its helper's probe did not pass in this slice (`probe_gone`). A builder is not affected.
3. With no probe record in the slice nothing is skipped, as `probecount.not_working` does. Reason: the probe runs in a probe slice only; a hard "never drawn without a pass" would bench every judge in every other slice.
4. One fixed line per slice per seat, through the existing `_said_in_slice`: `Seat u-vibe is skipped as tester: probe not passed (WORD)`. WORD is the probe's own word (`no_tag_line`, `fault`, ...). Said in the tester and guide redraw (`goalrun`), the guide draw (`goalloop`) and the judge draw (`shadow`).
5. Q-1805: no cause found in these files. See open questions.

Emulated: the readiness probe of Kubernetes. Fetched https://kubernetes.io/docs/concepts/configuration/liveness-readiness-startup-probes/ : "If the readiness probe returns a failed state, the EndpointSlice controller removes the Pod's IP address from the EndpointSlices of all Services that match the Pod." Same rule here: a seat whose probe failed gets no work until a probe passes. Not emulated: periodic re-probing; the probe still runs where it ran.

## Open questions

1. The silent judge on #594 may also come from a reply with no verdict line. Recommendation: read the next e2e run's `Judge probe: vibe ...` line. If it says `silent (why no_tag_line)` with the folder fix in place, give vibe the verdict line at the top of the prompt (`ARGV_PROMPT_PLATFORMS` already does) and read the reply through `clisession.answer_text`.
2. Q-1805: the log says the cap was 1029712 bytes, the code gives 1048576 for nova-lite. Recommendation: read the `Bedrock proxy refused body: status 413, N bytes, limit M bytes, model X` line of e2e49. If M is 1029712 the cap came from a different model row; if the 413 came from Bedrock itself, set a per model cap under its real limit in `body_cap`.
3. The first tester draw of a goal is printed by `deploy/panelstep.py` (outside this lane). Recommendation: add `roleseats.probe_skip_lines` there in the next panelstep change.
