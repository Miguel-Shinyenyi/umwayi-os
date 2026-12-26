# Research G-0687a: build with the CI tests in mind

## Purpose

Decision record. Owner stop: yes, because this changes the builder prompt, the tester prompt, the research store and the supervisor. Rows: Q-1377 and the research part of Q-1374. The owner's question: does umwayi-os build with the CI tests in mind?

Risk first.

- The builder prompt grows by at most ten lines (about 1,200 characters). Helpers that take the whole prompt as one argv word (copilot, vibe, codex, kimi, hermes, droid) have a size limit. The section is capped at ten entries of 110 characters.
- The tester sees up to five named test modules. The owner's test scope rule stays true: the tester runs named modules only, never a suite. A weak tester could run all five on every check. The words say "only when a check names them".
- Up to three pinning tests per task are stored as research items. The store holds 200 items and the block holds six. A pin item could crowd a web item out of the block. Mitigation: three per task, no repeat of the same source and excerpt, and a pin item does not count as a web collection (`needs_collect` ignores it).
- A builder report with no research id is flagged, not failed. A hard failure would kill tasks whose builder cites only in its `Research:` line, in a hands-off run with no person to restart them.

## Current state

- The builder and tester prompts carry a fixed line that says to read the tests that pin what the task changes (`umwayi/diligence.py:22`). Nothing hands over the list.
- `umwayi/orient.py:183-191` shows a count of tests per file. `umwayi/codemap.py` stores a tests list per file, found by import or by name. Guard tests that scan the source tree for words (host words, git write words, the `UMWAYI_SHADOW` substring) do not import the file they guard, so no import map finds them.
- The tester runs only what a check names (`umwayi/goalrun.py` `TESTER_TEST_SCOPE`).
- `tools/affected_tests.py` exists. No umwayi code calls it, and `umwayi/` may not start a process.
- Research stores web excerpts only (`umwayi/research.py` `_source_ok`: an https address or a relative doc path with no colon).
- The builder is not refused for sources (G-0657). Nothing printed a line when a builder prompt carried no research.

## Decisions log

- D1 One read-only helper, `umwayi/pinning.py` `pinning_tests(root, files)`: plain file reads of `tests/**/test_*.py`, no process, no network, no `deploy` import. It returns the test file, the kind (`imports`, `names`, `guard`), the first matching line number and text, and the count of matching lines. `guard` means a test that scans files (`rglob`, `glob`, `iterdir`, `walk`, `read_text`) and names the file's folder. Caps: 600 test files, 400 KB each, ten entries, at least a third of the entries are guards or names when any exist so imports do not crowd them out. Proven system: Bazel selects the tests of a change with a reverse dependency query, not a path filter: https://circleci.com/docs/guides/optimize/incremental-bazel-builds/ . Copied: tests found from what depends on the changed file. Not copied: a build graph, because this repo has none.
- D2 Guard tests are found by reading, not by import. Proven source: an import graph misses tests that reach the file by text or by a tree scan: https://zylos.ai/research/2026-11-24-impact-based-test-selection-what-it-misses/ . This is why the scan reads test sources for names and folders.
- D3 The builder prompt gets the section `Tests that pin these files` (test, line, kind, count, matching text) and the report line `Pins read: TESTFILE, ...`. The supervisor prints one fixed note when the list was not empty and the line is missing (`pinning.LINE_NO_READ`). It is a note, not a failure.
- D4 The tester prompt names at most five modules the tester may run, one at a time, only when a check names them. `PLAN_TEST_SCOPE`, `BUILDER_TEST_SCOPE` and `TESTER_TEST_SCOPE` are unchanged and still in the prompt. Test: `tests/test_g0687a_pinning.py` `test_tester_prompt_names_at_most_five_modules_and_keeps_the_scope_rule`.
- D5 Research includes the repo. A research item may have a source `path:LINE` (`tests/test_x.py:12`). `_source_ok` accepts a repo path with a line number and still refuses `/`, `..`, spaces and other colons. `research.keep_pins` stores the first three pins of a task with who `pinning tests`. A judge cites them as `Sources: R-0007` like a web item. Proven system: a code search result is a file and a line a reader can open (https://docs.github.com/en/search-github/github-code-search/about-github-code-search).
- D6 Q-1374: a builder run whose prompt has no stored research prints one fixed line (`pinning.LINE_NO_RESEARCH_PINS`). A builder report that names no `R-0000` id while research was stored for the topic is refused as a flag: one fixed line (`pinning.LINE_NO_SOURCE`) is printed and kept in the task's why file for the panel. The task is not failed. Proven pattern: a required review that warns before it blocks, so a gate is added without stopping the queue (https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches). Not fetched here: the sources of D5 and D6 were cited from what the search result named, not read in full.
- D7 Pins found are cached per task (`_Run.task_pins`), read once, and one fixed line says how many test files pin the task and the first one. A read fault gives no pins and never stops a task.
- D8 Not done: the fix builder prompt (`fix_builder_prompt`) and the merge builder prompt carry no pin section. They call the same `builder_prompt` without `pins`. The fix try already reads the tester's failing check.

## Open questions

- Should a report with no research id when research existed fail the task after one fix try, as the plan answer does (`research.ask_checked`)? Today it is a flag only. Owner decision.
- Should the fix builder prompt carry the pin section too? It costs the same tokens as the first builder prompt.
- `tools/affected_tests.py` is still not called by umwayi code. A process start is not allowed in `umwayi/`; a deploy step could run it and write a `.umwayi/` file that `pinning` reads.
- Existing tests that compare the exact prompt or log lines of a builder start may need the new pin line. CI will show them; they were not run here by the owner's test scope rule.
