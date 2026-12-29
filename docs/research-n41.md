# Research n41: plan votes sat at one live judge for an hour (e2e56, e2e57)

## Purpose

e2e56 and e2e57 built nothing for an hour. Every plan vote ended with `Panel: the vote on plan G-M0219 has no free judge seat (fewer than 2 agents are free for the judge seats: 1 agent free in 1 helper, of 11 agents in 9 helpers)`. In e2e57 (log lines 78 to 123): `u-codex-tester5` and `u-codex-tester3` were seated first and the rules refused both in 2 s (exit 3, `Ask me first`, `Rule: (none)`). `u-vibe` gave no output in 90 s (slow_start, out for one hour). Only `u-opencode` answered. Nothing in the log said who could judge or why the others could not.

## Current state

Reproduced with the scratch rehearsal (`jp_run.py`: scratch root, real draw code, only the CLI process faked, the four cell table of rules and limit marks). With the limit marks present, only opencode and a slow vibe are free outside Claude Code. Built in this change:

1. `roleseats.rule_state` and `roleseats.rule_open(root, name)`: one read only check of `agent_run` under `rules.check`. It starts no process and costs nothing. A rules read error keeps the agent (fail open). `pool.rule_yes` now reads the same state (still closed on a fault, for the learner test). `shadow.rule_closed` is used in `judges_for` (added to `gone`), `_closed_for_judges` (so the reserve and the reseat see it), `_limit_names` callers through that set, and the `judge_roster` extras filter. A refused agent is never seated and never sits in as a reserve. The two judge quorum is not touched.
2. `shadow.rank_judges(root, members, agent_used, skip_plat=None)`: an agent with a recorded slow start (`agentresults.slow_starts`) or an earlier rule refusal (`rule_refused_before`) is dropped when two or more other judge agents remain outside the author's helper. With fewer it stays, last in its helper, as before. `judges_for` passes the author's helper.
3. `deploy/judgesupply.py`: `Judge supply: N agents of M helpers can judge now (names: ...); out: NAME reason, ...`. Printed at the first draw of a slice and again when N changes (`.umwayi/judge-supply.json`). Reasons come from the existing records: `usage_limit` and `slow_start` with return time (`roleseats.return_time`), `rule_refused` (`rule_closed`), `author_helper` (the author's own agent, `panel.pick`), `not_signed_in` (readiness marks `sign_in`, `payment_required`), `switched_off`, `not_probed` (`roleseats.probe_gone`), `learner` (`pool.learner_names`), and the readiness words `exit_2`, `not_installed`, or the slice cause word as `seat_words` gives them. With fewer than two helpers a second line says `Judge supply: only N helper(s) can judge; plan votes cannot reach two answers until one comes back (earliest return TIME)`.
4. `Panel seat: NAME not drawn: usage_limit (back at 2026-12-29 21:48 UTC).` The time is `roleseats.return_time`: the latest live mark among the agent's own mark, its helper's mark and its login mark.
5. Does a helper level mark last to the end of the UTC day? No. Code path, read in the clone of this branch:
   - Writers: `modelturn.note_usage_limit` (umwayi/modelturn.py:134-140) calls `roleseats.mark_out_shared(... until=parse_reset(text), window=window_s(platform))`; `modelturn.note_helper_limit` (:146-154) calls `roleseats.mark_helper(... until=parse_reset(text), window=window_s(platform))`; `mark_helper_limit` (:92-103) and `mark_helper_after_judge_limit` (:106-126) pass an epoch `until`. `mark_out_shared` writes the login mark (`PLATFORM_LIMIT_FILE`) with the agent's own return time (roleseats.py `mark_out_shared`).
   - `set_mark` (roleseats.py:83-100) turns `day` into `end_of_day` only when a caller passes `day`. `git grep` finds no caller of `mark_out`, `mark_helper` or `mark_out_shared` that passes `day` (deploy/judgelimit.py:37-38 forwards a `day` it is given, and nobody gives one). `read_until` (roleseats.py:50-65) reads the old file form (`day` plus a list) as end of day; no writer produces it now. `_clock(day, now)` (roleseats.py:43) only matters when `out_today(root, day)` is called with a day; no caller does. The only other `end_of_day` writer is the guide tried file (roleseats.py:778), which is no limit.
   - So a mark holds a return time (G-0456). The e2e57 line `u-codex not drawn: usage_limit` at 14:42 fits a return time: e2e56 shows `u-codex-build 13 s` at 09:49:02 in the run table, a Codex limit on the 5 hour window (`limitwindows.WINDOWS["codex"]`), back about 14:49, after the 14:42 draw. `u-copilot` has the monthly window (`MONTH`, to the end of the month): by design, the premium request counter resets on the 1st.
   - What a live mark cannot do: `set_mark` keeps the later of an old live mark and a new one (roleseats.py:99). That is right for one quota; it is not a day.
   - Not checked live: the stored `helpers-at-limit.json` of e2e57 sits on the Modal volume, which this lane must not read. The 14:49 return is inferred from the log and the window table. Test: `MarkIsATime` pins the path (limit at 09:49:49, back 14:49:49, never midnight); it passes on old code except for the new `return_time` call, so it is a pin, not a fix. No change was needed to the mark code.

## Decisions log

- The rule check is one function in `roleseats`, read only, and the pool reads it too. Reason: two copies of the Yes test would drift (one rule: one place).
- Fail open on a rules read error: the run itself asks the rules again, so a wrong open costs one 2 s refusal, a wrong closed would cost a seat.
- The author's helper does not count toward the drop: in the short case other agents of the author's helper can sit (`panel._by_agent`), but they share its blind spots, so two of them are not a reason to drop a diverse judge.
- The supply line uses the closed set the draw computed (`gone`), so it never calls `judgeprime.hold_due` a second time (that call only reads; `note_refusal` writes a hold).
- Said once per slice and when N changes: the file keeps the stamp and the count, like `_said_in_slice`.
- Tests that pinned the old seat line text were checked by running every module that names the changed helpers (see the report).

## Open questions

- A recorded slow start is never cleared, so a slow agent stays dropped while two others remain. Recommendation: keep it (the mark of one hour returns the agent when it is needed as the last resort), and let a later change age slow starts by slice count once a run shows how often an agent recovers.
- The rules answer `Ask me first` to the Codex pool agents. Adding a Yes rule is the owner's (the `bedrock-agents-run` style rule of docs/bedrock.md); this change only stops the draw from seating them meanwhile.
- Live check on the next Modal run: the `Judge supply:` line and `not drawn: usage_limit (back at ...)` lines appear once per slice; no `refused by agent run` line for an agent that is out of the roster.

## Research

Kubernetes, kube-scheduler, fetched 2026-12-29, https://kubernetes.io/docs/concepts/scheduling-eviction/kube-scheduler/ : "The filtering step finds the set of Nodes where it's feasible to schedule the Pod. ... If the list is empty, that Pod isn't (yet) schedulable." Emulated: unschedulable nodes are filtered out before any binding. Here a refused agent is filtered out of the judge draw before any seat, and the supply line shows the feasible set and the filtered ones with the reason. The pod stays pending, like a vote kept for the next slice. Not emulated: scoring plugins and preemption; the rotation and the tick order stay as they were.

## Flow

Shadow mode: the panel plan vote stands in for the owner's approval; step goals form pull requests. This sits in the plan vote seat draw (`shadow.judges_for`), before a judge is primed. It makes the filtering automatic: no refused or slow agent takes a seat and the log says who is left.
