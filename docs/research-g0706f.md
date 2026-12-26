# Research g0706f: a usage limit is not a missing sign in (E37-25)

## Purpose

The probe of agy in `deploy/signin_assist.py` read a usage limit as not signed in. agy exits 3 with `Individual quota reached ... Resets in 123h33m30s.` and `RESOURCE_EXHAUSTED (code 429)`. The words were not in `USAGE_402`, so the state was NOT_SIGNED. The sign in notice repeated for 8 hours, and `--only agy` deleted a valid login.

## Current state

- `USAGE_402` now knows `quota reached`, `individual quota`, `RESOURCE_EXHAUSTED` and `429`. `SIGNIN_WORDS` still wins when a sign in word is present.
- `state_of(..., notes=)` records the reset hours. `main()` prints `agy: out of usage, resets in about 124 h.`
- `main()` skips every CLI whose state is OUT_OF_USAGE before the stale file step, so its login paths are never deleted.
- `deploy/container.py` already passes OUT_OF_USAGE through its probe (no change). `umwayi/clisession.py` LIMIT_WORDS already holds `quota` (no change). `tests/fixtures/limit_texts.json` already holds the agy quota text (no change).
- Flow: the sign in check of a slice, before goals run. The fix makes the notice stop by itself.
- Live line for the next Modal run: `Sign-in check: agy out of free usage` and `agy: out of usage, resets in about N h`, and no `Sign in needed for agy`.

## Decisions log

- Source (fetched) https://google.aip.dev/193: the error model pairs `"code": 429` with `"status": "RESOURCE_EXHAUSTED"`. The page does not tie it to quota, so the quota words come from the real agy text. Emulated: Google's status pairing as a limit signal. Not emulated: parsing the JSON, because the text shape differs per CLI.
- Bare `429` is matched as a word. A sign in word in the same text still gives NOT_SIGNED.
- No fixture added: the agy text is already in limit_texts.json and other tests pin its fields.

## Open questions

- Other CLIs may print other limit words. Add them to `USAGE_402` when a log shows one.
