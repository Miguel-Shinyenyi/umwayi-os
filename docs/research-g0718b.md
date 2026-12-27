# Research: G-0411 review notes and e2e44 gaps (G-0718b)

## Purpose

Close the guide's review notes of G-0411 (Q-1743, Q-1768 to Q-1771) and two e2e44 gaps (E44-34, E44-36). Flow: the notes sit at the build step of a goal. The fixes make three things automatic: a short secret never reaches a re-ask prompt, a recheck that cannot differ ends at once, and a halted `empty` task names its cause without an owner look.

## Current state

### Fetched (2026-12-27, WebFetch)
- detect-secrets README. https://raw.githubusercontent.com/Yelp/detect-secrets/master/README.md . Finding (paraphrase, the tool would not give the sentence in under 125 characters): the KeywordDetector finds secrets by key name and assignment, it ignores the value and searches for variable names often used when assigning hard coded secrets. Emulated: a line that is an assignment (`KEY=value`, `KEY: value`, `KEY = value`, `export` allowed) is judged by its shape, not by a secret looking value. Not emulated: a key name list (we drop on any key, since the grant goes into a prompt and a missed secret costs more than a lost line).
- GitHub secret scanning intro. https://docs.github.com/en/code-security/secret-scanning/introduction/about-secret-scanning . Quote: "Define your own regular expressions to detect organization-specific secrets that aren't covered by default patterns." The page did not describe the generic pattern match, so nothing more is claimed from it.
- Gitleaks README (fetched earlier, see `docs/research-g0716u.md`): a rule list with path rules and content rules.

### What changed
- Q-1743 `giveup.assignment_unsafe`, used by `giveup.read_grant`: an assignment line whose value is not a number and not a path is dropped whole. A path or number value, an empty value and plain text stay.
- Q-1768 `tests/test_g0716u_g0410.py`: the loop that set inherited tests to `None` is gone. `N4DriverLine` now extends `test_g0702f_driver_budget.Case` (no inherited test; it had hidden 7 of `SliceEndTests`), `N7RefusedJudgeStartIsCounted` uses a plain mixin (`_RuleGapSetup`) for the set up of `RuleGap` (it had hidden 3). The other five classes hid nothing. Count of tests the loader finds in the module: before 18 (the loop variable `_cls` was a module name for `N6`, so its 3 tests ran twice; 15 distinct), after 15, same 15 ids.
- Q-1769 `siblings.line(..., seconds)` and `goalrun` print `batches B in S s`.
- Q-1770 the `Free blocks` line says `all time, not this slice only`. A block_free event holds no slice id yet.
- Q-1771 `ledger_unreadable` joins the stop words of `test_no_further_slice_at_the_limit...`. `run_many` stops on it because it is not in `ENDED`. `keep` does not end on it (`GIVES_UP` holds `not_enabled` and `deadline_passed`): it waits `pause_s` and starts a new round. That is right only because the next round reads the ledger again and differs once the owner runs the recover command; a new day differs for `daily_cap`. A new test round in `test_keep_starts_the_next_round_by_itself...` pins it.
- E44-34 `panelstep._split_rechecks`: a recheck whose every ask was silent (the earlier verdict was kept, `judgecache.note_kept`) or replayed, with the same verdict words, stops with `Panel: the recheck of ... cannot differ: same prompt, same judges, no new facts ...`. In e2e44 G-M0134 two rechecks ran for one silent judge.
- E44-36 `goalloop.empty_cause`: a halt line of a task with reason `empty` adds what was empty, from the cause the failed try kept (`nothing_built`: no file; `already_done`: no change; no cause kept: no output, no change or no file).

## Decisions log

2026-12-27: drop every non path, non number assignment value (the guide's rule), not only key words. A config line such as `Note: text` in a granted file is lost; the re-ask can still name the file.
2026-12-27: the recheck stop needs a silent or replayed answer with equal verdict words. A judge really asked and answering anew still gets its recheck.

## Open questions

Should `keep` end after N rounds of `ledger_unreadable` in a row? Recommended: no, until a torn ledger shows up twice (source: e2e43 had one; the owner row is filed once).
