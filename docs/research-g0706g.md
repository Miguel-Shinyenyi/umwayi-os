# Research G-0706g: one cause for every helper failure

## Purpose

The owner ordered on 2026-12-26: other errors must not be told as sign in; each error relays its exact issue for every helper. The sign in probe (`deploy/signin_assist.py`) called every non-zero exit "not signed in", so agy's usage limit (exit 3) looked like a login fault, and it could delete working login files. `umwayi/failcause.py` now gives one pure answer `classify(cli, code, text, timed_out) -> (cause, detail)` with the causes signed_in_ok, not_signed_in, out_of_usage, rate_limited, timeout, model_unavailable, network, crashed, not_installed, unknown.

Place in the flow: shadow mode and the slice start. The sign in check feeds the role draw (`roleseats` marks) and the owner notice. The fix makes the mark and the notice automatic and correct: only not_signed_in marks `sign_in`, asks for a sign in, or may delete login files.

## Current state

Documented exit conventions, fetched 2026-12-26:

- Factory droid CLI reference (https://docs.factory.com/reference/cli-reference): the exit codes table lists `1` as "General runtime error" and `2` as "Invalid CLI arguments/options". A bare exit 1 or 2 is therefore not a login signal. The page has no text on 402 or login failures.
- OpenAI Codex CLI reference (https://learn.chatgpt.com/docs/developer-commands?surface=cli): "`codex login status` exits with `0` when credentials are present". Only the status command is tied to sign in; a normal run's exit code is not.
- GitHub Copilot CLI reference (https://docs.github.com/en/copilot/reference/copilot-cli-reference/cli-command-reference): "An unset key exits with status `1`." and "Error and status diagnostics may still appear on standard error." Exit 1 means many things, and the text is on stderr.

What was emulated: the shell and CI convention that exit status says "failed" and the message says why (the same split of status and text that Kubernetes uses between a pod's exit code and its termination message). What was not emulated: per CLI exit code tables, because the documented ones are generic.

Real reply shapes read on this Mac on 2026-12-26 (each probe once, redacted) are in `tests/fixtures/failcause_texts.json`:

| CLI | probe result | cause | exact line printed by `python3 -m deploy.signin_assist` |
| --- | --- | --- | --- |
| codex | exit 0, ok | signed_in_ok | none (Sign-in check: codex signed in) |
| opencode | exit 0, ok | signed_in_ok | none |
| copilot | exit 0, ok | signed_in_ok | none |
| cursor (agent) | exit 0, ok | signed_in_ok | none |
| grok | exit 0, ok | signed_in_ok | none |
| claude | no probe here | not known | none |
| hermes | no probe here | not known | none |
| bedrock | not installed, no probe | not known | none |
| droid | exit 1, "Authentication failed. Please log in" | not_signed_in | Sign-in check: droid not signed in (sign in offered) |
| vibe | exit 1, "Your Mistral sign-in has expired. Run `vibe --setup` to sign in again" | not_signed_in | Sign-in check: vibe not signed in (sign in offered) |
| muse | `muse usage` exit 1, "not logged in: run `muse login` first" | not_signed_in | Sign-in check: muse not signed in |
| agy | exit 3, "Individual quota reached ... Resets in 123h23m44s" | out_of_usage | agy: out of usage, resets in about 123 h. Signed in: no sign in and no login file change is needed. |
| amp | exit 1, "Out of Credits ... Add credits" | out_of_usage | amp: out of usage. Signed in: no sign in and no login file change is needed. (slice line adds "no reset time given") |
| kimi | exit 1, "failed to run prompt: Prompt turn ended with reason: failed" | unknown | kimi: failed, exit 1: kimi version 2.10.1 error: failed to run prompt: ... |

Before the fix the old code answered "not signed in" for droid, vibe, agy (until E37-25), kimi and amp, whatever the text said. Two of these (kimi, amp) were never a sign in problem. The slice line (`deploy/container.py` `signin_lines`) now prints the same exact issue per CLI, for example `project self: Sign-in check: droid: timed out after 150 s. Nothing is needed from the owner if it is transient.`

## Decisions log

- A real sign in word is needed for not_signed_in: not logged in, 401, unauthorized, login required, not authenticated, authentication failed, sign-in has expired, sign in again, invalid key. It wins over a usage word only when present.
- Usage words (usage limit, quota, resource_exhausted, 402, payment required, out of credits, hit your limit, free usage) give out_of_usage; the reset time is read from `Resets in ...` or `resets 3pm`.
- A timeout, no program, a signal exit, or a bare non-zero exit is never not_signed_in. A bare exit prints `failed, exit N: <first 120 characters, redacted>`.
- "Model unavailable on Free" keeps the G-0661 behaviour (a usage mark, no sign in mark) but prints its own cause line.
- `muse usage` no longer says not signed in for every non-zero exit; its text decides.
- Redaction reuses `scribe.scrub_message` and also masks device codes and long digit or hex runs.
- Old test pins that said a bare non-zero exit is not signed in were changed with a comment (tests/test_g0596_signin_assist.py, test_g0601_signin_check_all.py, test_g0647_signin_flow.py).
- No new cap and no owner file touched.

## Open questions

- `umwayi/verdictwhy.py` still has a broad `no_login` needle list for judge runs ("sign in", "login", "authentication", "credential", "403"). It runs after usage words, but a 403 that is not a login would read as no_login. Queue row text: "G-0706h: narrow the verdictwhy no_login needles to real sign in words and route 403 to refused".
- Claude Code and Hermes have no probe in `deploy/signin_assist.py`; the owner may want one tiny call each.
- Live line the next Modal run must show: a `Sign-in check: NAME: <cause line>` line for each helper whose probe failed for a reason other than login, and no `Sign in needed for` notice for it.
