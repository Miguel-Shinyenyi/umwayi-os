# Research G-0689e: Bedrock rates against list price, and --fresh with unsaved work

## Purpose

Q-1341: the owner accepted a check that the Bedrock UU rates match the AWS list price. Q-1382: `grow --fresh` must not reset the tree while a task worktree holds unsaved work.

## Current state

- The 8x claim (qwen 6.05 vs 0.41, gpt-oss-20b 3.25 vs 0.26) is not true of the rates. `units.yaml` models hold micros of a dollar per 1M tokens. The qwen3-32b rates are 150000 input and 600000 output, the gpt-oss-20b rates are 70000 and 300000 (`/Users/miguelshinyenyi/workspace/umwayi-self/units.yaml` lines 156 to 173). The code table `LIST_MICROS_PER_MTOK` holds the same numbers (`umwayi/bedrockgate.py:30`). One UU is 10000 micros (`umwayi/units.py:94`), so qwen input is 15 UU per 1M tokens, exactly US$0.15. A script read all 12 model blocks of the owner file: 11 equal the code table, and Nova Lite (60000 and 240000) has no code entry, so it is not checked.
- The figures 6.05 and 0.41 appear nowhere in the repo, the queue notes or the e2e34 log. A likely source of any real gap is the proxy count: `proxy_uu` counts bytes // 4 as tokens, so JSON framing makes the count high on purpose (`umwayi/bedrockgate.py:79`, `BYTES_PER_TOKEN`). That is a token estimate, not a rate. Not changed.
- `umwayi/bedrockrates.py` (new, pure) compares `units.models` with `LIST_MICROS_PER_MTOK`. `umwayi budget status` prints one line for each rate more than 10 percent from list (`umwayi/budget.py`, after the Bedrock stop line).
- `grow --fresh` ran `fresh_backup_and_reset` with no worktree check (`deploy/maingoal.py` `_do_fresh`). `advance_module` already refused on `_unsaved_trees` (`deploy/maingoal.py:434`). `--fresh` is a flag of `grow`; there is no `goal fix --fresh`.

## Decisions log

- D1 The rates are data in the owner file units.yaml and already equal list. No units.yaml edit is made or needed. The checker keeps them equal later: a drift prints `Bedrock rate: MODEL TYPE is N micros per 1M tokens, list price is C, set value: C`.
- D2 The code table is the reference, not docs/bedrock.md (prose cannot be parsed safely). A test already holds the code table equal to the bench table (`umwayi/bedrockgate.py:28`).
- D3 `_do_fresh` reuses `_unsaved_trees` and prints one fixed line, `FRESH_UNSAVED_LINE`, exit 2, with no backup and no reset. A git error counts as unsaved (fail closed).
- Sources: git status, https://git-scm.com/docs/git-status (a worktree with a changed or untracked file is not clean); AWS list price, https://aws.amazon.com/bedrock/pricing/ . No WebSearch was run; both are known pages.
- Tests: `tests/test_g0689e_rates_fresh.py`. The fresh test uses a real git worktree with an untracked file and fails on the old code, which returned 0.

## Open questions

- Q1 Where do 6.05 and 0.41 come from? If they are real UU per run from a billing page, the cause is the byte count, not the rates. The owner can name the run.
- Q2 Corrected units.yaml text: none to paste now. units.yaml was not touched. If a rate drifts, `bedrockrates.corrected_yaml(u.models)` returns the exact block.
