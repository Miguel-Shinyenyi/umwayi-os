# Research G-0686d: judges, limits and agent bookkeeping (e2e34 fixes)

## Purpose

Fix the faults the three readers found in the Modal run e2e34 that touch judges, usage limits and the seat bookkeeping: R1-08, R1-09, R1-22, R1-23, R1-24, R2-14, R2-15, R2-16, R2-17, R2-31, R3-09, R3-11, R3-12, R3-17. Each fix recovers by itself and prints one fixed line. The check is `tests/test_g0686d_judges_limits.py`.

## Current state

- A reset text `Resets in 135h42m22s` parses (`umwayi/limitwindows.py` `parse_reset`, cut to `MAX_WAIT_S`), but the judge path never gave it the text: a refusal for a limit had `until` None, so the mark fell to the one hour default (`umwayi/verdictwhy.py` `refusal`, `deploy/judgelog.py` `_mark_limit`).
- A usage limit was marked on one agent name only (`umwayi/roleseats.py` `mark_out`), so `u-agy-build` at its limit left `u-agy` in the judge draw.
- The end record of an `agent run` that met the logbook lock returned exit 2, and the word `limit` matched the Budget lines of the run, so a good judge was benched (`umwayi/agents.py` `_end`).
- Only a plan vote asked for stored research. Other votes carried a read only block and accepted a verdict given 0 items (`deploy/panelstep.py` `_vote_text`).
- Seats were counted per helper and per day (`umwayi/rolerotation.py` `used_today`), so every agent of a platform wore the label of the one drawn.
- `gapfeed.cannot_move` guarded the first pass of the answer votes only. The recheck loop (`later`) took the vote (`deploy/driver.py`).

## Decisions log

1. R1-22. `verdictwhy.refusal` reads the return time of a `limit` refusal with `limitwindows.parse_reset` and carries `cut_h` when the text names more than the 24 h cap. `judgelog` marks the judge out until that time and says one line. Source: RFC 9110 section 10.2.3 allows a delay in seconds or a date and sets no client cap, so a client picks its own: [MDN Retry-After](https://developer.mozilla.org/docs/Web/HTTP/Headers/Retry-After).
2. R1-23. `roleseats.mark_out_shared` marks every agent of the same platform, provider and model with the same return time, for a usage limit only (not a slow start, not a hard fault). One file is read by the builder, tester, guide and judge draws, so the reverse holds. Source: a rate limit belongs to the account and model, not to a client name: [RateLimit fields draft](https://datatracker.ietf.org/doc/html/draft-ietf-httpapi-ratelimit-headers-07).
3. R2-14. `_Run.log_end` writes the end record again after 1 s and 2 s while the logbook lock is busy. A remaining lock is the refusal word `logbook_busy`: the judge sits out that vote only, no readiness mark, no hard stop. A builder run with the same text gets no readiness mark. Source for retry with a growing wait: [MDN Retry-After](https://developer.mozilla.org/docs/Web/HTTP/Headers/Retry-After).
4. R3-11 and R1-24. Every vote with a topic collects research once through the research step when none is stored, requires a `Sources:` line on an accept, and refuses a verdict whose judge got 0 items unless collection said none was possible. Rule answer lines say `rule answer, not a panel vote`.
5. R3-12. The second ask of a reject with the other judge's codes stays (the recheck design, pinned by `tests/test_g0640_panel_waste.py`). A third ask on one plan input with the same recheck note is not asked (`MAX_SAME_INPUT_ASKS`). A reject line says whether a reason was given; the text stays in the private note.
6. R3-09. `rolerotation.mark_used` stores the agent name per day; `idle_whys` reads it and says `seat drawn as ROLE, no run record` or `not drawn`. The `Did not run` line gives counts per cause, then each cause once with its names.
7. R1-08 and R1-09. The off line names the switch (`UMWAYI_CLI_MUSE=0`, off by default, or the owner's switch). OpenCode without a status command reads `assumed signed in` until its probe.
8. R2-15. Not a bug: the G-0524 guard keeps an unproven platform to one guide seat a day, muse was switched off and one claude-code guide was left. The repeat line now adds the counted reasons (`Draw: guide seat: N of M agents can be drawn (...)`).
9. R2-16. The data rule (`reads_user_text`, owner decision RA-9) stays. The reason prints once per slice.
10. R2-17. `cannot_move` did guard the first pass. G-M0116 was a recheck from the `later` list, which skipped the check. `Driver.skip_full_wait` guards both.
11. R2-31. A builder swap from an agent that is not on Bedrock tries non Bedrock agents first; a fresh draw keeps the Bedrock weight of G-0583. A hand over with 0 uncommitted bytes says it is no lost work.
12. R3-17. `headroom.kept_lines` reads the live window count (the number of `Helper window use`). The judge reserve seat is counted as its own kind.

### Not changed

- The `main-goal` rule text is untouched. No rules.yaml change is needed.

## Open questions

- R2-31: is a Bedrock last order right for a swap, or should the owner's credit use (G-0583) win? Owner decision.
- R3-12: should a reject also keep one scrubbed reason word in the public log? Today only the fact is logged.
- R3-11: the research step costs one helper run per new vote topic. A per day cap may be needed.
