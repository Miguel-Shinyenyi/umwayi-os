# Research G-0707c: every reader of a helper failure goes through one classifier

## Purpose

Owner order 2026-12-26: an error is never told as a sign in; each helper error relays its exact issue. Builder L7 (G-0706g) wrote `umwayi/failcause.py` and used it in `deploy/signin_assist.py` and `deploy/container.py` only. The auditor's must-fix (Q-1513, NEW-A-07) is that five other readers kept their own word lists, so the same text could get a different cause and a limit or 403 could print as a sign in problem.

Place in the flow: shadow mode and the slice start. The failed line of the session probe, the probe count, the warm up class, the judge exit class and the sign in check feed the role draw and the notices. The fix makes the cause the same in every one of them.

## Current state

Research (fetched 2026-12-26): MDN, https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Status/403 says "This status is similar to 401, except that for 403 Forbidden responses, authenticating or re-authenticating makes no difference." So a 403 is a refusal, never a missing sign in. Earlier fetched sources on exit codes are in docs/research-g0706g.md. Emulated: one classifier with a fixed cause set that every consumer reads (as HTTP clients map status to one error class). Not emulated: structured error codes from the CLIs, which most of them do not print.

| Reader | Old behaviour | New behaviour |
| --- | --- | --- |
| clisession.fail_word | any of sign in, login, api key, 401, 403 gave not_signed_in; quota and credits texts gave no_answer; real "not logged in" gave no_answer | failcause.classify decides. not_signed_in only for that cause (or the amp and vibe asks of SIGNIN_EXTRA when no other cause). New words out_of_usage, rate_limited, model_unavailable (they stop a failed resume). 403 gives no_answer |
| orient.warm_class | sign in only for "not signed in", "sign in to", "not logged in"; usage limit texts gave exit_code | usage_limit for out_of_usage and rate_limited; not_signed_in for that cause; the old phrases count only when the cause is unknown |
| verdictwhy.exit_class | no_login needles included sign in, login, authentication, credential, 401, 403 | no_login only for the classifier cause not_signed_in plus the specific Bedrock and auth_required needles; 403 and forbidden go to refused (a bare number needs word borders); a quota or 429 goes to usage_limit |
| routeprobe record and probecount.why_not | signin_enough "no" on any SIGNIN word (also 403, api key, login in a quota text); why_not printed not_signed_in | the record holds fail_cause; signin_enough "no" only for not_signed_in; why_not says limit, model_unavailable, network, crashed or not_installed by cause; records of older runs without fail_cause read as before |
| signincheck.judge | the _NEGATIVE words said not signed in even in a limit text; droid plain text error gave not known | a fault cause makes the state not known (fault_of names it); droid plain text "Authentication failed. Please log in" is not signed in |

failcause.SIGNIN_WORDS gained three real sign in phrases that the old readers knew: "please authenticate", "authenticate first", "not connected to any ai provider" (hermes).

Pins changed: tests/test_g0374_probe_fixes.py now expects "did not work (not_signed_in)" for muse "not logged in": the old regex `log.?in` missed "logged in" and printed no_answer, a misnamed cause.

Tests: tests/test_g0707c_failcause_readers.py (42 cases; 25 fail on the old code, the rest pin unchanged behaviour). Real texts from tests/fixtures/failcause_texts.json: agy quota, amp out of credits, kimi failed, droid not logged in; made texts: a quota text with login words, a 403, a timeout.

## Decisions log

- Route through `failcause.classify` with code forced to 1 where only text is known, so exit 0 status texts still count.
- Keep every public name and reason word. New words appear only as extra values (fail_word, why_not), never replacing one.
- No new cap, no owner file, no panel.md edit.
- Old sign in phrases in orient and SIGNIN_EXTRA in clisession stay as a fallback only when the classifier says unknown.

## Open questions

- Probe records written before this change carry no fail_cause; their signin_enough "no" may still come from a broad word for up to 7 days (record freshness). A re-probe fixes it. Is a forced re-probe wanted? Proposed queue row: none, it ages out.
- container.py `turn_reason` still builds its own reason text for a not known sign in line; it could print signincheck.fault_of. Queue row: "Sign-in check not known line names fault_of cause".
