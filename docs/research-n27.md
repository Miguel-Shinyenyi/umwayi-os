# Research n27: the three blockers of the auditor on N24 to N26 (test leak, refusal quiet window, slot line and gap wait cap)

## Purpose

The auditor found three blockers. (1) `tests/test_n26_slot_wait_and_refusal.py` used a relative root `r`, so every run wrote `r/.umwayi/run-history.jsonl` and lock files into the current folder. (2) `goalrun.repeated_refusal` (Q-1911) tested "no progress within 60 s", but the history starts with a `start` point only, so three refusals in the first 15 to 60 s ended a run that could still finish. (3) The slot wait line said "the one pull request slot" although `goalpr.open_limit` allows up to 4 open pull requests, and the gap row wait of N25 (Q-1905) had no cap, the G-0666d deadlock shape.

## Current state

Fix 1. The slot tests use a root from `tempfile.mkdtemp`, removed with `addCleanup`. Proof: on a `git archive` copy of HEAD the old module leaves `r/.umwayi/run-history.jsonl`, `r/.umwayi/run-history.jsonl.lock` and `r/.umwayi/fixclaim-G-0001-T-01.lock`; the new module leaves nothing and `git status --short` shows only the intended files. The n24 and n25 tests already use temporary roots; n26 and n27 use `root="r"` only where the logbook read is replaced and nothing is written.

Fix 2. The watch keeps, for each refused call, the count and the watch second of the poll that saw it change (`refusal_seen`). The run ends only when `refusal_quiet_over` is true: `REFUSAL_QUIET_S` (60 s) passed since the last refusal of that call and the history holds no `progress` (a fingerprint change) and no `output` (new lines) after it. The key is the fixed words of the entry (answer, type, command word, rule), because a `umwayi check` entry holds no call text. The newest refusal is seen at most `REFUSAL_POLL_S` (15 s) late, so the window is at most 15 s longer than 60 s, never shorter. `after_stop` says: the builder run was ended early, the call, the count, and that 60 s passed after the last refusal with no changed file and no new output. `after_block` reads the block with `block_since` (the last `umwayi check` entry after the mark); the killed child exits with a signal code or 1 or 2, and `cause_of_exit` gives `agent_exit_nonzero`, so the task ends as `tool_blocked_by_rule`. An exit 0 with no commit ends the same way; an exit 0 with a supervisor commit keeps the work (the tests pin all three).

Fix 3a. `_slot_wait_holder` now returns (holder, reason word of `goalpr.slot`, open pull requests counted, `goalpr.open_limit`). `slot_wait_why` writes "pull request #N holds the one pull request slot" only for a limit of 1; with a higher limit it writes "K pull requests are open and the limit is L (first #N)", or "of the same goal" when the reason is `goal`.

Fix 3b. `gapfeed.wait_over` keeps the start of the wait in `.umwayi/gap-wait.json` (the key is the in-review tasks). After `WAIT_CAP_S` (the lease `LEASE_S`, 3600 s) the wait counts for no row any more: `park_stale_rows` says one line (`LINE_WAIT_CAP`) and the passes count again, so the rows park after the usual passes. No pull request in review clears the record (`wait_clear`); another pull request in review is a new wait. gapfeed has no goal for a stale row that waits in review: a row is stale only when no goal of it works (`_stale_state` gives None otherwise), so the pull request in review belongs to another goal. The rule therefore cannot be limited to the row's own goal; the cap is the safety.

## Decisions log

- The quiet window follows the owner's wording: from the LAST refusal. Cost: a builder that keeps being refused every few seconds, or keeps printing, is not ended before its cap, because a new refusal or new output is a new window. The cap of the run stays the bound for that case.
- Cap 3600 s: the lease of a row (`LEASE_S`) already means "no work shown for this long is parked"; no new number.
- The cap record is a file, not memory: a slice may be shorter than the cap and a restart must not restart the wait.

## Research

Kubernetes Leases, fetched 2026-12-29, https://kubernetes.io/docs/concepts/architecture/leases/ : the page shows a lease with `leaseDurationSeconds: 3600` and says the controller manager releases its lock on exit "rather than waiting for the lock's TTL to expire". Emulated: a hold with a fixed duration, so a stuck holder cannot hold the lock for ever (the gap wait cap, and the quiet window of the refusal check). Not emulated: renewal by a holder with `renewTime`; here the time since the wait began is the only clock. The page did not state the rule in one sentence (the first 100000 characters were read), so the claim is this reading of the example, not a quote of a rule.

## Flow

Fix 2 sits in the builder run of a task (tasks built in parallel, merged in order): the watch ends a stuck run, then `after_block` hands the task to the fix try or the owner path. Fix 3a sits in the fix try of a failed task in the goal loop. Fix 3b sits in goal creation of gap rows (main goal, shadow mode). Fix 1 is test hygiene. The cap makes automatic the end of a gap row wait that a person would have broken by hand.

## Open questions

- Should a builder that is refused the same call again and again and prints text all the time be ended? Recommendation: yes, after a hard bound such as 10 refusals of one call, because output is not work (the e2e55 builder ran 1795 s). It changes the owner's wording, so it waits for a yes.
