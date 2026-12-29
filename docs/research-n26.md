# Research n26: no builder re-run while the pull request slot is busy (Q-1909), a refused call seen early (Q-1911), vibe tester cannot run python3 (Q-1908)

## Purpose

Three faults of the e2e55 log (~/Documents/once-self-e2e50-0616.txt). Q-1909: G-M0207 T-01 ran four already_done builder runs (about 100 UU, 44 to 57 s each, lines 620 to 680) while its branch held the work and the own PR 606 held the one pull request slot. Q-1911: G-M0211 T-01 ran 1795 s (272 UU) and the refusal of a git call was seen only at the end (lines 686 to 693). Q-1908: the u-vibe tester could not run python3 (line 379, gap row Q-M0630).

## Current state

Q-1909. Fix tries are asked for by `goalloop._retry_failed_claimed`. The builder said "satisfied" and the try was free (`goalrun._FixRun.move`, `bound_free_restart`, up to 3 free restarts, `ALREADY_DONE_FREE`). Nothing looked at the pull request slot, so each free restart ran a builder. New: `goalloop._slot_wait_holder` (read only, never raises). It names the open pull request that holds the slot when the task is `failed`, a free restart of the cause already_done is logged, its branch exists with a tip past the base, and `goalpr.slot` (the same call as `goal._publish_checked`) says no slot is free for it. Then `_retry_failed_claimed` starts no try, adds the task to `st.nostart`, says `LINE_SLOT_WAIT` once per loop (`note_once`) and goes on (a single goal loop idles as at a busy lock). A slot that cannot be read, a task with no already_done answer, or a branch with no work past its base starts the try as before. When the slot frees, the try starts; one builder run then follows. I did not find out why `publish_kept_satisfied` returned False in e2e55 (the line "its branch holds the work" was never said). The log does not show it: one of `claim_untrusted`, `count_ahead < 1`, a missing own file. So after the wait one run can still end as a free already_done. This fix removes the runs during the wait only.

Q-1911. A refused tool call is written by the gate as an entry with source `umwayi check` in the logbook while the run goes. `goalrun.block_since` read it only in `collect_child`, after the child ended. `_Run.watch` already reads the logbook every second but not these entries. New: `watch(..., mark=)` reads the refusals of this run every `REFUSAL_POLL_S` (15 s) through `repeated_refusal` (same `own_entries` filter as `block_since`). When one call (answer, type, command word, rule) was refused `REFUSAL_STOP_N` (3) times and no fingerprint progress was seen for `REFUSAL_QUIET_S` (60 s), `why = "refused_again"`; `after_stop` says one line and the existing `after_block` ends the task as for any refused call. "The task cannot go on without it" is not known to umwayi; the proxy for it is three refusals and no progress for a minute. A run that makes progress is not cut. Not covered: an opencode plugin that writes no entry for a refusal (no entry, no count); a call refused once and then retried by hand.

Q-1908. Not a rules.yaml rule. rules.yaml has no rule that names vibe, and a route run has no hook (umwayi/routeplatform.py header: "A route run is cooperative: no hook runs inside the CLI"). The cause is the flag set for a reader: `_VIBE_READ = ("--approval-policy", "ask")` (routeplatform.py line 178). `vibe --help` (3.2.4): `--approval-policy` is "ask, accept-edits, smart-approve or auto-approve". In a headless `-p` run nobody answers an ask, so every bash call is denied: the message "denied by the approval callback" is Vibe's own. The tester of another platform gets its named test command (`UMWAYI_TESTER_SHELL`, set in goalrun, used by `copilot_reader_words`); the vibe branch ignores `shell_allow`. `vibe config schema` shows the fix point: `[tools.bash] allowlist` ("Command prefixes that are automatically allowed"). A prefix on the allowlist runs without the ask. That list lives in Vibe's own config file (~/.vibe/config.toml, on the Modal volume), not in the repo, and I may not touch the volume or login files. Not verified by a real vibe run (it needs the owner's login).

## Decisions log

- Q-1909 uses `goalpr.slot` and `open_split`, the calls of `_publish_checked`, so there is one reader of the slot. The check costs one gh list read per pass for a task that matches the narrow condition.
- The wait is a skip of the start, like the lock wait. No state moves, no try counted, nothing is deleted. It needs no new env name.
- Q-1911 changes `watch` in goalrun.py only (not a guard file). It needs no subprocess in umwayi/: tests drive the real watch with a fake child and fake logbook entries.
- Q-1908: no code change. The needed change is a Vibe config setting plus a code line that adds the tester's command to it. Proposal below.

Proposed text for Q-1908 (owner decision; nothing is written to rules.yaml, the owner file stays as it is):

```
# ~/.vibe/config.toml on the volume that holds the u-vibe home, section for the bash tool
[tools.bash]
allowlist = ["python3 -m unittest"]
```

and in `umwayi/routeplatform.py` (a separate task): a vibe reader with a plain `shell_allow` gets the same prefix written to a per-run config instead of the shared file. If the owner wants a rules.yaml row for the record, the text is: `Yes, platform vibe, role tester, action tool_shell, command word python3 (unittest only)`. It would not change a vibe run, because the gate does not see a vibe call. So the answer to "needs an owner rule": no for rules.yaml; yes for an owner step on the Vibe config file (volume), which is why it is listed here and not done.

## Research

Source (fetched): Kubernetes Jobs, https://kubernetes.io/docs/concepts/workloads/controllers/job/. Quote: "When a specified number of successful completions is reached, the task (ie, Job) is complete." A finished Job is not started again, whatever else is busy. The page's backoff section was cut off by the fetch twice ("unfetched": backoffLimit and its delay text). Emulated: a task whose builder already finished with "satisfied" is not run again; it is a finished job that only waits to hand over its output (the pull request). Not emulated: the exponential back-off between runs (umwayi keeps `FREE_RESTARTS`, `ALREADY_DONE_FREE`), and a merge queue's per entry wait state. Q-1911 emulates a supervisor that kills a job after N repeated identical failures with no progress, not a kubelet liveness probe (unfetched).

## Flow

Q-1909 sits in tasks built in parallel and merged in sequence: the fix try of a task whose own work waits for the one pull request slot. It makes automatic: the wait for the slot without builder runs. Q-1911 sits in the builder run of a task (goal loop, build lane), before the fix try: it makes automatic the early end that was a 30 minute wait. Q-1908 sits in the tester role of a task (the check step before review).

## Open questions

- Why did `publish_kept_satisfied` return False for G-M0207 T-01? Recommendation: a log line naming the failing condition (task for the next slice). Next Modal run: look for "waits: its builder already said the task is satisfied" and for "the builder run was ended early: the call".
- Q-1908 owner step: add the bash allowlist prefix to the Vibe config on the volume. Recommendation: yes, one prefix, read from `vibe config schema`.
