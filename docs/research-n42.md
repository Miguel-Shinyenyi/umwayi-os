# Research n42: a guessed hold must not outlast one day (e2e57)

## Purpose

e2e57 left two helpers out with no real limit. `u-codex` was out until 12-29 20:42Z although it had never been asked again (E57-10). Copilot and its pool testers were out until 12-31 23:59Z although the boot probe showed exit 0, signed in, no limit signal (E57-11). Both holds were guesses.

## Current state

1. E57-10. `judgeprime.precheck` wrote a 6 hour mark for any agent that had a live refusal note (`judges-refused.json`, a refusal with no return time, kept 24 hours) once its first mark ended. No new refusal was needed. The documented rule is that a SECOND refusal inside 24 hours holds the agent for 6 hours. Now `precheck` only reads the mark. `judgeprime.note_refusal(root, name, now, out)` is where the hold is written: a live note plus a new refusal with no return time writes the 6 hour mark, uses the note up and says `Panel judge NAME: held out for 6 hours after a refusal without a return time`. A first mark that ends returns the agent to the rotation (`umwayi/limitwindows.py`: "After that time the agent is back in the rotation and its next ask is the probe"). Its next vote says `Panel judge NAME: asked again after its mark ended (refusal note kept, a second refusal holds it 6 hours)`.
2. E57-11. `roleseats.set_mark` now cuts a GUESSED return time (no time parsed from the message, so `until` is None) to `limitwindows.MAX_WAIT_S` (86400 s). All writers pass through it: `modelturn.note_usage_limit`, `note_helper_limit`, `mark_out_shared`, `judgelog._mark_limit`. A stated time stays as stated (the 35 day trust bound and the one day cut of a parsed wait are unchanged). `window_s` and the table are unchanged, so `headroom` spans, the 5 hour codex window and every other entry stay as they were. Same rule as `cursor` already had in its table entry (`probed once a day`).
3. Cost: at most one request a day per helper whose guessed window is over a day (Copilot, the month window, and its pool testers, which share the platform mark). If the probe finds the limit still on, the mark is written again for one more day. The owner's rule (limitwindows.py): "free usage limits are restored after a specific time period for each agent"; a time that nobody stated is not that period, so the helper is asked once a day instead of being held on a guess.
4. The `Judge supply:` reason for a held agent still reads `usage_limit` with its return time: the hold is a mark in `judges-at-limit.json`, the same record as a limit, so `shadow.seat_words` cannot tell them apart. A `held` word needs a new record of why a mark was written. Not a one line change; not done.

Where it sits: shadow mode, panel plan vote, judge draw, before the goals form PRs. Fix makes automatic: a working helper comes back to the draw after its first mark and a long guess is re-probed daily, with no owner step.

## Decisions log

- The hold moved to the place where the refusal is noted, so there is one writer of the hold and it needs a real second refusal.
- The cap sits in `set_mark`, the one place every guessed window passes, not in `window_s` (which `headroom` reads for spans).
- `LINE_HOLD` text kept; one new line `LINE_AGAIN`, said in `before_vote`, not in the draw (the draw calls `hold_due` many times).
- Tests that pinned the old hold (`test_g0507_droid_primer`, `test_g0618_panel_flow`) now pin the second refusal.

## Open questions

- Should the daily probe of a guessed window carry a count, so a helper that fails seven days running is reported to the owner? Recommendation: yes, later, from the existing limit text log; no new record is needed now.
- `tests.test_g0449_limits_session_muse` fails on HEAD as well (a stale mark from the shared temp folder, as the known stale marker failure); not caused by this change.
- Live check on the next Modal run: no `held out for 6 hours` line without an earlier refusal line of the same agent; Copilot marks end within 24 hours of a `usage_limit` line without a time.

## Research

MDN, Retry-After, fetched 2026-12-29, https://developer.mozilla.org/en-US/docs/Web/HTTP/Headers/Retry-After : "In a `429 Too Many Requests` response, this indicates how long to wait before making a new request." RFC 6585 section 4, fetched the same day, https://www.rfc-editor.org/rfc/rfc6585 : the server "MAY include a Retry-After header". Neither page says what a client does when the header is absent. That is left to retry practice: AWS Builders' Library, fetched the same day, https://builder.aws.com/content/3EumjoZascWd1oZiEgL8ORlv3qE/timeouts-retries-and-backoff-with-jitter : "implementations typically cap their backoff to a maximum value". Emulated: with no stated time, a bounded wait (one day at most) and then a probe, not a fixed long wait. Not emulated: exponential growth and jitter; the one hour probe after a failed probe (`PROBE_S`) stays.
