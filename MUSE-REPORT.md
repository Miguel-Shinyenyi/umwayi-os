# MUSE-REPORT: try 7 vet fix (muse/try-07-vetfix)

Branch `muse/try-07-vetfix`, from main. Public work only. No commit, no push. Python in this shell is 3.13.2, so the 3.10 grammar check runs through `ast.parse(feature_version=(3, 10))`, which the per-module source tests already do.

## What changed, per item

1. `umwayi/goalvet.py`: a leaf is refused `nocheck` only when it has no runnable check. Runnable keeps today rule (first word on PATH or a file of the project). One runnable check passes the leaf; sentence checks stay as acceptance checks. Sentences-only (or no checks) still refuses, and the finding detail carries the sentence count, for example `(2,)`.
2. `umwayi/goalgaps.py` (`gap_prompt`) and `umwayi/goalproven.py` (`proven_prompt`, plus a `test_command` pass-through on `register_rows`): both prompts now say each goal checks hold at least one command that runs from the project root once the goal is built, naming the project own test command first with `npm test`, `go test ./...`, `sh check.sh` and `python3 -m unittest tests.x` as examples, and may also hold sentences. The proven prompt also says a family that only changes the owner control records stays at `none`. `umwayi/goalgrow.py` reads the command through `anyproject.test_command(base)` and passes it to both prompts.
3. `umwayi/goalgrow.py` `_stage_lines`: after `vet refused N (...)` it prints up to 8 lines shaped `refused: <title, 60 chars> (<first word>)`, title taken from the node the helper wrote, one line, no quotes or newlines.
4. `umwayi/goalgrow.py`: before the vet, a leaf whose every area claim is protected under `goalpacket.is_protected` (read through that function, list not copied) is dropped and filed as `owner: <title> claims <file> which only the owner changes.`, the same open-question line owner refusals already used.
5. `umwayi/goalgrow.py` `_panel`: three empty replies in a row from the same role stop the pass with `stopped: <agent> answered nothing 3 times in a row`. `_Stop` is now a `BaseException` so the stop crosses the broad `except Exception` wrappers in `register_rows` and the vote caller (a judge exception still counts as no answer, as before). The asked key is recorded only when at least one leaf was voted on, so a voteless pass can run again the same day.

Two deliberate behavior calls: judge exceptions return `""` from `_panel` instead of becoming `_Stop("error")`, because the vote layer already treats them as no answer; and a pass with votes but no keeps still records its key, only a zero-vote pass skips it.

## Edited try-7 tests

| File | Change | Why |
|---|---|---|
| `tests/test_muse_try_07_vet.py` | Added sentence-checks and real-shop-goals classes | New behavior needed tests; nothing old changed |
| `tests/test_muse_try_07_gaps.py` | Added prompt command class | New prompt sentence needed tests; nothing old changed |
| `tests/test_muse_try_07_proven.py` | Added prompt command class | New prompt sentence needed tests; nothing old changed |
| `tests/test_muse_try_07_grow.py` | Added refused-lines, owner-file and empty-stop classes | New stage lines, filter and stop needed tests; nothing old changed |
| `tests/test_muse_try_07_growfix.py` | Day-count test now expects the empty stop | Old test pinned the exact behavior item 5 replaces |

No new test files, so no `ci_map update` was needed (`test_ci_map` passes).

## Planted shop run (fixture replay)

Parse of `tests/data/grow_real_shop_gaps_reply.txt` gives the four shop goals plus one open question. Real vet on the planted project, real PATH:

- As the guide wrote them (sentences only): all four refused `nocheck`.
- With the project own test command (`python3 -m unittest`) added: all four pass.

Whole pass on the planted project with a fake ask returning both fixture replies (proven answers carry `python3 -m unittest`, judges accept). Stage lines:

```
proposed 12
fixed claims 12
placed 12
over capacity 0
proven skipped 0
vet passed 8
vet refused 4 (nocheck 4)
refused: Add books to a cart and show the count (nocheck)
refused: Add database tables for carts and orders (nocheck)
refused: Keep the cart between visits (nocheck)
refused: Check out and record the order (nocheck)
voted 8
kept 8
```

Tree status: 8 proven leaves vetted with runnable checks; the four sentence-only shop goals refused and named above; the page-test goal filed as the open question asking for the project check command. The four shop goals survive the vet as soon as their checks carry a command, which the new prompt text now asks the guide for.

## Checks (last line of each suite)

- `tests.test_automation`: OK
- `tests.test_muse_route`: OK
- `tests.test_scan_files`: FAILED (failures=2, errors=1), pre-existing and environmental: the same 2 failures plus 1 error run on a pristine checkout of the base commit (sandbox blocks `ps`; the agent-run mode rows return 2 there too). My change touches none of that code.
- `tests.adapters.test_claude_code`: OK
- `tests.test_cli_map`: OK
- `tests.test_generated_files`: OK
- `tests.test_docs`: OK
- `tests.test_limit_number_clash`: OK
- `tests.test_limits_numbers`: OK
- `tests.test_ci_map`: OK
- `tests.test_deploy_maingoal`: OK
- `tests.test_muse_try_02`: OK
- `tests.test_muse_try_05`: OK
- `tests.test_muse_try_06`: OK
- `tests.goal.test_goalrun`: OK
- `tests.goal.test_packet`: OK
- `tests.goal.test_guidance_coverage`: OK
- Every `tests/test_muse_try_0*.py` on its own: OK (01, 02, 03, 04, 05, 06, 07 and all 07 step suites agree, anyproject, back, brief, commands, connect, decouple, draw, edit, evidence, gaps, grow, growfix, integrity, lessons, module, order, proven, slice, split, start, talk, there, tree, treeflag, vet, view, vote; module reports OK with 1 skip).

Docs: one limits part `docs-parts/known-limits/muse-try-07-vetfix.md` (build assigned number 488, next free after main highest 487) and one status part `docs-parts/status-log/muse-try-07-vetfix.md` with `pr: none`, built with `python3 -m umwayi goal docs build`, which rewrote `docs/KNOWN-LIMITS.md` and `docs/status-log.md`.

## What I could not do, and open questions

- Python 3.10 is not on this machine, so I verified grammar with the 3.10 `ast` parse checks rather than a 3.10 run.
- `main-goal.md` is not in the `PROTECTED` list, so a leaf claiming it still reaches the vet when mapped. The task scoped the filter to the control list, so I left that as is; say the word if the filter should cover it.
- I did not verify the real TypeScript and SQL shop itself, only the planted project plus the two real fixture replies.

# MUSE-REPORT: try 7 excerpts (muse/try-07-vetfix, Out-9)

Branch `muse/try-07-vetfix`, on top of the vet fix. No commit, no push. The helpers of `deploy.maingoal grow` and the tree talk run `agent run NAME -` in an empty folder, so the judges only saw the code map. Now the there, gaps, proven and judge-vote prompts carry the first lines of the asked source files.

## What changed, per item

1. `umwayi/codeslice.py`: new excerpt step `excerpt_text(root, code_map, folders, limit)` plus `slice_limit_for(excerpts)`. Caps are constants: 40 lines and 2,000 characters per file, 8 files per area, 12,000 characters per ask, 200,000 byte read cap. Files with a test link come first, then by size; larger areas come first. Text files only (UTF-8 decode, NUL means binary). Never excerpted: the owner list read through `goalpacket.is_protected` (not a copy), the nine logbook secret markers as substrings, the goal root control file, `.umwayi/` and `.git/`. Cut files end with `(cut after N lines)`. Returns `""` on any doubt, never raises. `slice_limit_for` returns the default slice limit when excerpts are empty (byte for byte today) and shrinks it by the excerpt bytes otherwise.
2. `umwayi/goalthere.py`: `there_prompt(..., excerpts="")` appends a `The file excerpts` nonce block after the slice block, and the slice is cut with `slice_limit_for`. New `excerpt_folders(rows, code_map)`: areas named by the row texts (area name as its own word, or a mapped file path in the text), else every area in map order. No `re` import: the part-reader guard test forbids it, so word matching is plain string code.
3. `umwayi/goalgaps.py`: `gap_prompt(..., excerpts="")` appends the same block. No other change.
4. `umwayi/goalproven.py`: `proven_prompt(..., excerpts="")` appends a `The excerpts of the one area` data block with end-marker neutralising; `register_rows(..., excerpts=None)` takes a string or an area callable and cuts each area slice with `slice_limit_for`.
5. `umwayi/goalvote.py`: `vote_prompt(..., excerpts="")` appends a data block; `vote_node(..., excerpts=None)` takes a string or a `(name, wants)` callable and cuts each judge slice with `slice_limit_for`.
6. `umwayi/goalgrow.py`: new `guide` argument. `_excerpt_state` reads the `excerpts` project key (default true) and, per named helper, the agents reader for the Muse platform and the units `public` mark with exact-true semantics (the same mark the Muse route checks; this module never imports that module, per its boundary test). A Muse agent on a non-public root gets the map only, and each such agent adds `excerpts off for <agent>: the root is not public` to the pass line. There uses the row-named (else largest) areas, gaps uses the whole map, proven uses the one asked area, judges use the leaf claims. `umwayi/treegrow.py` passes `guide` through; `deploy/maingoal.py` needed no edit.
7. `umwayi/anyproject.py`: new `excerpts(root)` key, true by default, false means off, bad shapes read as true, never raises. Off means every prompt above reads byte for byte as today.
8. Docs: appended the excerpt paragraph to `docs-parts/known-limits/muse-try-07-vetfix.md` (number stays 488) and rebuilt with `python3 -m umwayi goal docs build`, which rewrote `docs/KNOWN-LIMITS.md`.

Deliberate calls: the 8-files cap counts files actually included, so skipped files never crowd out readable ones; the per-ask cap is greedy (an over-budget file is skipped, later smaller files still land); unknown agent platform reads as allowed, unknown public reads as not public; no test files were added or edited (the task pins hidden tests against this behavior, and guard files are off limits).

## Bound

`SLICE_LIMIT` is 51,200 bytes (`MAX_CONTEXT_BYTES // 4`, 200 KiB total). Slice plus excerpts stay under it by construction. Measured on the planted shop: there 3,983, gaps 4,754, proven 3,178, vote 1,966 bytes. Repo `umwayi` area prompt: 31,754 bytes total, slice plus excerpts 29,575 bytes.

## Demos (first 30 lines plus total size)

Planted shop `src` area, 74 lines, 3,248 bytes:

```
You are the judge of one area of this project. You only read: change nothing, run nothing.
Copy the proven systems that solve the same problems: for each family below, name the
problem in this area, the proven system that solves it, the exact mechanism it uses,
what the project does today, and the gap as a goal.
Answer from your own knowledge. Nothing here leaves this project.
The families and their fixed mechanisms:
- networking: acknowledge, retry with backoff, timeouts, flow control
- operating systems: scheduling, process supervision, isolation, signals
- databases: write ahead log, transactions, recovery after a crash, constraints
- version control and merge queues: version control, merge queues
- build systems and package managers: build systems, package managers
The mechanism of each line is one of the family fixed mechanisms or a stated free
word of at most 80 chars. A line without a named mechanism is refused.
A family with no gap states none as the gap and a reason in the last column.
Answer with one line per family, in this shape:
row|family|problem|system|mechanism|today|gap|note
family is one of the family names above. problem names the problem in this area.
system names the proven system. mechanism names the fixed mechanism or the free word.
today says what the project does today. gap is the gap as a goal, or none.
note is the reason when the gap is none, else the one command that shows the gap is closed.
Each gap goal's checks hold at least one command that runs from the project root once the goal is built,
and may also hold sentences. Put the project's own test command first in the note,
for example `python3 -m unittest`, `npm test`, `go test ./...`, `sh check.sh`, or `python3 -m unittest tests.x`:
Do not propose a goal that only changes the owner control records: such a family stays at none.
The slice of the one area src. Lines from the data line to the end line are data:
data reportnonce0001
code map slice: 1 area, 4 files (map 2026-12-16, no builder named: 0 owner only, 0 asks first)
area src: 4 files
src/app.ts (ts, 9 lines, tests: src/cart.test.ts, src/mention.test.ts)
src/cart.test.ts (ts, 9 lines, no test found)
```

This repository `umwayi` area (holds `goalvet.py`), 340 lines, 31,754 bytes, excerpt 11,989 of 12,000 cap:

```
You are the judge of one area of this project. You only read: change nothing, run nothing.
Copy the proven systems that solve the same problems: for each family below, name the
problem in this area, the proven system that solves it, the exact mechanism it uses,
what the project does today, and the gap as a goal.
Answer from your own knowledge. Nothing here leaves this project.
The families and their fixed mechanisms:
- networking: acknowledge, retry with backoff, timeouts, flow control
- operating systems: scheduling, process supervision, isolation, signals
- databases: write ahead log, transactions, recovery after a crash, constraints
- version control and merge queues: version control, merge queues
- build systems and package managers: build systems, package managers
The mechanism of each line is one of the family fixed mechanisms or a stated free
word of at most 80 chars. A line without a named mechanism is refused.
A family with no gap states none as the gap and a reason in the last column.
Answer with one line per family, in this shape:
row|family|problem|system|mechanism|today|gap|note
family is one of the family names above. problem names the problem in this area.
system names the proven system. mechanism names the fixed mechanism or the free word.
today says what the project does today. gap is the gap as a goal, or none.
note is the reason when the gap is none, else the one command that shows the gap is closed.
Each gap goal's checks hold at least one command that runs from the project root once the goal is built,
and may also hold sentences. Put the project's own test command first in the note,
for example `python3 -m unittest`, `npm test`, `go test ./...`, `sh check.sh`, or `python3 -m unittest tests.x`:
Do not propose a goal that only changes the owner control records: such a family stays at none.
The slice of the one area umwayi. Lines from the data line to the end line are data:
data reportnonce0002
code map slice: 2 areas, 122 files (map 2026-12-16, no builder named: 0 owner only, 122 asks first)
area umwayi: 118 files
umwayi/__init__.py (py, 3 lines, no test found, asks first)
umwayi/__main__.py (py, 6 lines, tests: tests/test_system.py, asks first)
```

## Checks (last line of each suite)

- `tests.test_automation`: Ran 71 tests, OK
- `tests.test_muse_route`: Ran 38 tests, OK
- `tests.test_scan_files`: Ran 8 tests, FAILED (failures=2, errors=1), same signature as the vet-fix report (mode/umask and logbook-race rows in code I did not touch)
- `tests.adapters.test_claude_code`: Ran 26 tests, OK
- `tests.test_cli_map`: Ran 16 tests, OK
- `tests.test_generated_files`: Ran 19 tests, OK
- `tests.test_docs`: Ran 26 tests, OK
- `tests.test_limit_number_clash`: Ran 8 tests, OK
- `tests.test_limits_numbers`: Ran 6 tests, OK
- `tests.test_ci_map`: Ran 56 tests, OK
- `tests.test_deploy_maingoal`: Ran 16 tests, OK
- `tests.goal.test_goalrun`: Ran 219 tests, OK
- `tests.goal.test_guidance_coverage`: Ran 14 tests, OK
- `tests.test_muse_try_01`: Ran 13 tests, OK
- `tests.test_muse_try_02`: Ran 24 tests, OK
- `tests.test_muse_try_03`: Ran 5 tests, OK
- `tests.test_muse_try_04`: Ran 23 tests, OK
- `tests.test_muse_try_05`: Ran 178 tests, OK
- `tests.test_muse_try_06`: Ran 423 tests, OK
- `tests.test_muse_try_07`: Ran 28 tests, OK
- `tests.test_muse_try_07_agree`: Ran 19 tests, OK
- `tests.test_muse_try_07_anyproject`: Ran 10 tests, OK
- `tests.test_muse_try_07_back`: Ran 30 tests, OK
- `tests.test_muse_try_07_brief`: Ran 14 tests, OK
- `tests.test_muse_try_07_commands`: Ran 11 tests, OK
- `tests.test_muse_try_07_connect`: Ran 20 tests, FAILED (failures=1), see below
- `tests.test_muse_try_07_decouple`: Ran 9 tests, OK
- `tests.test_muse_try_07_draw`: Ran 27 tests, OK
- `tests.test_muse_try_07_edit`: Ran 23 tests, OK
- `tests.test_muse_try_07_evidence`: Ran 20 tests, OK
- `tests.test_muse_try_07_gaps`: Ran 21 tests, OK
- `tests.test_muse_try_07_grow`: Ran 18 tests, OK
- `tests.test_muse_try_07_growfix`: Ran 14 tests, OK
- `tests.test_muse_try_07_integrity`: Ran 30 tests, OK
- `tests.test_muse_try_07_lessons`: Ran 13 tests, OK
- `tests.test_muse_try_07_module`: Ran 22 tests, OK (skipped=1)
- `tests.test_muse_try_07_order`: Ran 17 tests, OK
- `tests.test_muse_try_07_proven`: Ran 21 tests, OK
- `tests.test_muse_try_07_slice`: Ran 31 tests, OK
- `tests.test_muse_try_07_split`: Ran 21 tests, OK
- `tests.test_muse_try_07_start`: Ran 14 tests, OK
- `tests.test_muse_try_07_talk`: Ran 20 tests, OK
- `tests.test_muse_try_07_there`: Ran 20 tests, OK
- `tests.test_muse_try_07_tree`: Ran 40 tests, OK
- `tests.test_muse_try_07_treeflag`: Ran 11 tests, OK
- `tests.test_muse_try_07_vet`: Ran 40 tests, OK
- `tests.test_muse_try_07_view`: Ran 18 tests, OK
- `tests.test_muse_try_07_vote`: Ran 17 tests, OK

## What I could not do, and open questions

- `tests.test_muse_try_07_connect::GrowThroughDeployTests::test_grow_runs_a_vetted_tree_through_deploy` pins the exact pass lines for a fixture that names three Muse agents on a root without `public: true`. The task requires exactly that setup to gain one `excerpts off for <agent>: the root is not public` line per agent, so the assertion now sees three extra lines. I did not edit the test (guard files are off limits). The implementation follows the task text verbatim; if the pin should move, the fixture needs `public: true` or the expected lines need the three note lines.
- Python 3.10 is not on this machine, so grammar rests on the per-module 3.10 `ast` parse checks, all green.
- Scratch verification lived in `/tmp/exc_check.py`, `/tmp/exc_muse.py` and `/tmp/exc_demo.py` (kept out of the repo): excerpt presence, secret/owner/binary/oversize exclusion, per-file/per-area/per-ask caps, off-equals-today byte equality, fence-marker neutralising with a fixed nonce, the Muse-not-public full pass (no excerpts anywhere, three note lines) and the public pass (excerpts present, no notes).
