# Research n20: ask timer question, guard only PR test, scrubbed deny text

## Purpose

Three tasks the owner accepted on 2026-12-29: Q-1625 and Q-1437 (an ask that ends on `deadline_passed` files one open question and never approves), Q-1454 (a test that a guard only PR gets a backup in shadow mode and an owner file PR needs the Yes row), Q-1492 and Q-1623 (the OpenCode plugin passes the hook's own deny text, scrubbed).
Flow placement: shadow mode, the ask timer and the panel merge step (A and B); the builder's refusal text in the OpenCode run (C). The fix makes the step "the owner hears of an ended ask, once" and "a model never reads a secret or a path in a refusal" automatic.

## Current state

A and the behaviour of B and of the plugin text were built in G-0714b and are on main: `goalstate._deny_task` calls `openq.file_ask_ended` (one question, recommendation keep the denial, `file_question` keys it so a second pass finds the same row); `panel.never_delegated(shadow=True, approved=)` blocks only owner files without a Yes row; `adapters/opencode/plugin/index.js` throws the hook's reason when exit code and decision agree.
Built here: `tests/test_n20_ask_timer.py` (the real goal state path: one question, no approval row, rules.yaml unchanged, a second pass files none) and `tests/test_n20_guard_only_pr.py` (guard files only: not blocked, one backup; each owner file, also mixed with guard files, needs its Yes row; a No or open question is no approval; outside shadow mode the old list holds).
Gap found and closed: the plugin threw the hook's text, but nothing scrubbed it. `umwayi check --json` (`umwayi/cli.py`) now passes the reason through `scribe.scrub_message` (limit 2000). The adapters never import umwayi (documented in `adapters/common/umwayi_gate.py`), and the plugin is plain JavaScript, so the one place that can use the Python function is the check output the hook reads. The plugin file is unchanged (it is not an owner file).
Seen: `umwayi/logbook.py` and `umwayi/amend.py` are not on `panel.never_delegated`'s old list; `umwayi/panel.py`, `deploy/safety.py` and `tools/*` are. The brief called all three guard files; the test records what the code does.
Seen: `docs/open-questions.md` marks no question as answered (Open questions: none), so nothing was removed; the decisions text stays.

## Decisions log

- Scrub in `cli.py`, not in the hook or the plugin: the hook is standard library only by rule, and a JavaScript copy of the patterns would drift from `scribe`. Cost: every `--json` reader gets the scrubbed reason; the starter rule texts of `adapters/opencode/rules.example.yaml` are unchanged by it (checked).
- Emulated: a fixed generic message to the user with detail in the log. OWASP Error Handling Cheat Sheet (fetched, https://cheatsheetseries.owasp.org/cheatsheets/Error_Handling_Cheat_Sheet.html): "Error messages help attackers when they expose stack traces, file paths, software versions, or database queries." Not emulated: a reference id with the detail only in the log; the allowed form text must reach the model, so the rule's own text stays.
- Fail first: on a `git archive HEAD` copy `test_c1` fails (the path and the key stay in the reason); the A and B tests pass there because that behaviour was already built; they pin it.

## Open questions

1. Should the scrub also run for the other `--json` readers' `allowed_next`? It is a fixed sentence, so no. Recommendation: no.
2. A rule text that names a secret-like word (for example "password files") is cut by the scrub after that word. The starter rules are unchanged. Recommendation: keep, and watch the next run line below.

Live line for the next Modal run: an OpenCode block in the run log that shows `Allowed next:` and no `/Users/` path or token.
