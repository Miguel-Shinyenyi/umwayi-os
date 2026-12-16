# MUSE-REPORT: try 7, step 9 (splitting)

## What changed

- New module `umwayi/goalsplit.py`: `too_large`, `split_prompt`, `parse_split`, `split`, `split_all`. Pure code, standard library plus `codeslice` and `goaltree` only. No helper starts, nothing written to disk, no CLI command (the brief forbids the command here).
- New tests `tests/test_muse_try_07_split.py`: 21 tests covering the three-area split, depth 4 deep, the dropped outside claim, prompt slice isolation, bad answers with one call, the width cap, the planted project, the real repo map, and the host-name import guards.
- New docs parts `docs-parts/known-limits/muse-try-07-split.md` (number 456) and `docs-parts/status-log/muse-try-07-split.md` (`pr: none`). Generated files rebuilt only through `python3 -m umwayi goal docs build`.

## Verification by using the code on the real files

- Planted project: a root claiming `src/`, `db/`, `public/` reports `too_large` as `areas` and splits into 3 children of one area each, dropped 0.
- This repo real map: a root claiming `umwayi/`, `tests/`, `docs/` covers 368 mapped files, reports `too_large` as `files`, and splits into 3 children of one area each, dropped 0. Answer to the brief: the real map splits a claim of 3 real areas into 3 nodes.

## Last line of each check

- `tests.adapters.test_claude_code`: Ran 26 tests, OK.
- `tests.test_cli_map`: Ran 16 tests, OK.
- `tests.test_generated_files`: Ran 19 tests, OK (re-ran with docs after the build: Ran 45 tests, OK).
- `tests.test_docs`: Ran 26 tests, OK.
- `tests.test_limit_number_clash` plus `tests.test_limits_numbers`: Ran 14 tests, OK.
- `tests.test_muse_try_07` plus slice plus tree: Ran 99 tests, OK.
- vet plus integrity plus order: Ran 83 tests, OK.
- Own file `tests.test_muse_try_07_split`: Ran 21 tests, OK.

## What I could not do

- No live panel run exists: `ask` is a fake in every test and in the verification above, so a real panel answering wildly is unverified. The parser drops and counts what it cannot use, and `split` never retries, so the worst case is `bad` and the caller decides.
- No `umwayi tree split` command was built, as the brief orders.

## Where the code disagreed with the brief or the brief was silent

- The plan size rule names no area count. `goalpacket.py` caps files per task at 20 but has no areas number, so `DEFAULT_MAX_AREAS = 2` is this module own narrow reading, chosen so a claim of three areas always splits. Both caps ride in as arguments with these values as the defaults, as the brief asked. I did not choose silently: the limits part (456) says this plainly.
- `split` returns `(tree, result)` where the result is a record with an `outcome` word, not a bare word, because `deep` must name the node for the open questions file. `split_all` returns `(tree, deep_ids)` because returning only the list would lose the tree. The words and the list the brief names are the `outcome` field and the second element.
- `parse_split` accepts `code_map` but the geography check needs the parent claim only; the docstring says so. No answer text is kept beyond the parsed fields.
- `goalsplit.py` imports no `goalpacket`: the defaults mirror its values with comments instead, so the module keeps only the two sibling imports it uses. The source holds no name or path of the host project, and the word `branch` appears nowhere in it.
- The nonce tags the prompt data, and `parse_split` reads only lines after the last line holding it, so an echoed prompt never parses as an answer. With no nonce line every line is a candidate.
