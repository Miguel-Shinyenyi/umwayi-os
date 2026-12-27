# Research G-0710c: the work goes on at the agent level when the helpers are not enough

## Purpose

Owner order, 2026-12-26: keep the work going when the helpers are not enough because of used up usage limits or other errors. umwayi-os continues at the agent level: the rotations then consider different agents, and several agents of one helper may sit on the panel. Correction of the same day: the agent level applies only when the number of free helpers recedes below what the seats need. With enough free helpers the rule stays: other helpers first, one agent per helper, no helper twice in a row in one seat.

Place in the flow: panel chat, main goal, modules, goals, tasks. This fix sits in the draws of the seats that every step uses: the panel judges and the reserve (votes on plans, answers, queue rows and pull requests), the guide (goal creation), the builder and tester of a goal and its tasks, and the swap target of a limit swap. It makes automatic the step the owner did by hand: noticing that one helper was down and the work idle.

## Current state

Normal case (kept): `panel.pick` draws one agent per other helper, least recently used helper first, never the author's helper, the last holder's helper not again in the same seat. `roleseats.lru` orders builder, tester and guide by helper.

What already worked at the agent level before this change: `shadow.judges_fallback` seated two agents of one platform when fewer than two platforms were free (shadow mode only, `panelstep.seat_or_defer` and `queue_decisions`); `shadow.reseat_fallback` seated another model of a drawn platform for a silent judge (shadow mode only); `goalloop._guide_turn` kept the old turn by agent when all guides were of one helper. Everything else was by helper: `panel.pick` raised `PanelWait` with one other helper left and no agent of the author's helper, the builder walk (`needsyou.builder_walk`) and the limit swap (`goalrun.pick_after_limit`) skipped every agent of the failed platform, and the rotation counters (`rolerotation.used`, `last_helpers`) knew helpers only.

What this change adds (short case, one place each):

| Draw | Short case |
| --- | --- |
| judges and reserve (`panel.pick`, `_by_agent`) | fewer than two other helpers free: agents drawn over all free agents, not yet seated helper first, never the author, never the agent that held the seat last, never twice in a vote; `Roles.by_agent` |
| first seating (`shadow.judges_for`) | passes the agent ticks, says `Panel: helpers short: N helper(s) free for 2 seats, drawing by agent.` |
| fallback (`shadow.judges_fallback`) | agent order by last judge seat; in or out of shadow |
| silent judge (`shadow.reseat_fallback`, `panelstep._revote`) | any free agent of the roster, in or out of shadow mode |
| builder, tester (`roleseats.lru`, `panelstep._say_short`) | every free agent of one helper: drawn by agent, the agent that sat last goes last |
| guide (`goalloop`) | same `lru`, same line |
| swap target (`roleseats.swap_order`, `goalrun.pick_after_limit`) | another helper first, then another agent of the helper that stopped; sign in and payment still skip the whole helper (one login) |
| builder walk and tester retry (`needsyou`) | siblings of the failed helper are taken only when no other helper has a fit agent |
| counters (`rolerotation.used_agents`, `last_agents`) | agent ticks beside the helper ticks |
| lines | `Draw: helpers short: ...` for builder, tester, guide; `no_seat_text` counts agents and helpers |

Benches (`roleseats`, one decider `draw_gone`): a usage limit whose text names a model (`names_model`) benches the agents of that login and model only; a text that names no model, or a second model that hits the same limit while the first is live, benches the whole login until the latest return time (`platform_limited`). Each sibling model gets one try per limit mark. Other errors bench the failing agent only; three agents of one login that failed alike within 10 minutes bench the helper until the longest mark (`failing_helpers`).

Local evidence (this Mac, 2026-12-26). The CLIs are installed (opencode, codex, vibe, droid, amp, agy, claude, kimi, hermes, grok, copilot) but no credential was typed, so no real quota could be hit. The real limit texts kept in `tests/fixtures/limit_texts.json` and `failcause_texts.json` were read: Claude `You've hit your limit . resets 3pm`, Antigravity `Individual quota reached ... Resets in 123h23m44s`, Droid `402 ... out of free usage`, Amp `Out of Credits`, Cursor `Weekly usage limit reached`, Grok `402 ... run out of credits`, OpenCode `Free usage limit reached`. None names a model, so by the rule every real text is account wide and the bench is as before (E37-13 holds). Whether a sibling model of the same helper still works at a limit is therefore UNVERIFIED for every CLI; the rule proves it with one run per sibling.

Research (fetched 2026-12-26): Kubernetes pod topology spread constraints, https://kubernetes.io/docs/concepts/scheduling-eviction/topology-spread-constraints/. Quote: "if you select `whenUnsatisfiable: ScheduleAnyway`, the scheduler gives higher precedence to topologies that would help reduce the skew." Emulated: helper spread is a preference that wins when it can be met (the normal case, like `DoNotSchedule` while a zone is free) and the seat is still filled when it cannot (the short case, like `ScheduleAnyway`), the unit of placement being the agent. Not emulated: `maxSkew` as a number and `minDomains`; the rule here is "another helper while one is free". Erlang and consistent hashing were not fetched (unfetched, not used).

Conflicts found with open pull request 575 and branch `hub/g0709p2` (fb6c4fad): P2 adds `Roles.same_platform` and the argument `out` of `judges_fallback`, the early return in `panelstep._tiebreak` and `LINE_SAME_PLATFORM`; this change adds the same field, argument and return with the same text, so those hunks merge, but `judges_fallback` and `LINE_SAME_PLATFORM` differ (this branch: same helper AND same model, `by_agent`, wording `helpers short`). On a merge keep this branch's body of `judges_fallback`. P2's `same = other[1] == first[1]` is replaced by `_same_voice`. Pull request 575 was merged at the base of this branch (0ebad20f); no conflict.

## Decisions log

1. Normal case unchanged, short case by agent (owner correction 2026-12-26). Evidence: `panel.pick` normal branch, `roleseats.lru` helper rank. Short is `fewer than two other helpers free` for judges and `every free agent is of one helper` for single seats.
2. Counters: helper counters stay (normal case), agent ticks added (`rolerotation.mark_used` writes `aseen`; `used_agents`, `last_agents`). Inside one helper the agent seated longest ago goes first, so a helper with five agents is neither starved nor favoured.
3. Usage limit: `names_model` decides account wide or model scoped. No real text names a model, so the old bench stays for all of them. Evidence: `tests/test_g0710s1_agent_rotation.py` BenchTests. Only `platform_limited` and `draw_gone` bench; `mark_out_shared` writes the records.
4. Other errors bench one agent; `failing_helpers` benches the helper at 3 alike within 10 minutes (`at` stamp in the readiness row). The four causes slow start, timeout, silent and exit code all use the readiness word `exit_2` today, so "alike" is that word.
5. Same helper pair: `_same_voice` marks `same_platform` only for one helper, provider, model and models list. Two models of one helper count as independent voices because a quota, a model bug or a prompt blind spot is per model, not per login.
6. Lines name agents; the no seat line counts agents and helpers (`shadow.no_seat_text`).
7. `needsyou.next_tester` (a retry on another route after `unclear`) takes a sibling agent only when no other helper is fit; its purpose is an independent route, so another helper still goes first.
8. The reserve stays optional: two other helpers give two judges and no reserve as before; a third agent in the short case seats a reserve.
9. Helper diversity wins in the short case (owner decision 2026-12-26). `panel._by_agent` applied "not the agent that held the seat last" BEFORE "a helper not yet seated", so a one agent helper that held `judge2` last was skipped and two agents of one helper sat while another helper had a free agent. Now the helper tier comes first (an agent of a helper not yet seated, another helper before the author's; then another agent of a seated helper), the last holder only breaks a tie inside a tier. Same order in `shadow.reseat_fallback` (an agent of a helper not seated in the vote first) and `shadow.prefer_informed` (a main goal swap never makes a pair of two helpers one helper). Checked and unchanged: `roleseats.lru` short case (only one helper is free there, nothing to diversify), `roleseats.swap_order` (another helper first already), `needsyou.builder_walk` and `next_tester` (siblings only when no other helper fits), `shadow.judges_fallback` and the amendment fallback (least recently used agent, then the least recent agent of another helper). Evidence: `tests/test_g0712a_helper_diversity.py`, four cases fail on `d911b7f1` and pass now.

## Open questions

- Is a sibling model of the same helper really free at a limit? Run on Modal and look for the log line `Limit swap:` followed by `Draw: helpers short:` and a sibling agent name, then a second `usage limit` for it (the helper is then benched).
- `failing_helpers` counts the word `exit_2` only. A cause word per failure (slow start, timeout, silent) would make "alike" exact; the callers of `mark_not_ready` do not pass one yet.
- One cheap probe per sibling before its first real run was not built; the first run is the probe.
