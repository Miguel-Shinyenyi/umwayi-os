# Research G-0714a: a build and a fix try run the tests nearest the change

## Purpose

Owner order, 2026-12-27: a build and a fix try must be test aware. In PR 578 four builders changed log lines and six tests that asserted the old text failed in CI, because each builder ran only the modules it thought it touched. The pin lookup (`umwayi/pinning.py`) matches tests by imports and file names, not by the text a test asserts.

Flow: goals form tasks, a task is built, then checked. The fix sits between the builder step and the tester: umwayi runs the nearest tests itself, so the tester and CI do not find the fault first.

## Current state

- `pinning.pinning_tests` finds tests that import or name a changed file. It does not see a test that asserts a string.
- `tools/ci_plan.py` (`build_plan`) is the plan CI uses. Almost every change under `umwayi/` gives FULL SUITE.
- `goalpush.quick_modules` already asks that tool before a push. Nothing asked it after the builder step.
- A test already failing on main would fail a naive check for a reason that is not the builder's.

## Decisions log

- Text pins. `pinning.removed_texts` reads the diff since the base (`GIT.fix_diff`, no new subprocess in `umwayi/`), takes the fixed pieces of string and f-string literals of 12 characters or more that the diff removes or changes (a piece still in an added line stays), and `pinning.text_pins` greps `tests/` for them. The builder prompt names them next to the `N test files pin the files of this task` block. The missing `Pins read:` line stays a note.
- Nearby run. `GoalRun.nearby_tests` runs after the scope check, in a build and in each fix try: text pin tests, tests the builder changed, tests that pin the changed files, then the CI plan's own files (`goalpush.nearby_plan` reads the repo's `tools/ci_plan.py`). At most 12 modules, never the suite. FULL SUITE runs only the first three lists. One `python -m unittest` process with a time cap (`UMWAYI_NEARBY_SECONDS`, default 900).
- Base. A failing test counts only when it passes on the base. The base is a `git archive` of the task base, run once per task and kept in memory. If the base cannot be made, every failing test counts (the fix cap bounds it).
- Cause `nearby_tests` (failed, tests, counted). The Failure line is the `Publish tests failed:` shape, so the next try reads the test ids (`goalfix` `names`).
- Free restarts. A run that ends on a logbook fault or a timeout prints one line and fails no try.
- Slice end line: `Nearby tests: N runs, M failed tries from them.` only when N is above 0, from `nearby_run` events.
- Emulated: Bazel `rdeps` over changed inputs (test targets that depend on a changed file), and the CI plan umwayi already owns. Not emulated: a coverage map per test (testmon, TIA), because it needs one instrumented run of the whole suite.

Sources:
- Bazel query language, fetched 2026-12-27, https://bazel.build/query/language: "The rdeps(u, x) operator evaluates to the reverse dependencies of the argument set x".
- Martin Fowler, The Rise of Test Impact Analysis, fetched 2026-12-27, https://martinfowler.com/articles/rise-test-impact-analysis.html: it describes "analyzing the call-graph of the source code to work out which tests should be run after a change", and a coverage built map needs "one test at a time".
- pytest-testmon, https://pypi.org/project/pytest-testmon: unfetched (the page did not load); the search result says it maps changed files and methods to tests and reruns only those.
- Google TAP, Memon et al., ICSE-SEIP 2017, https://research.google.com/pubs/pub45861.html: unfetched; the search result says presubmit runs the tests known to be affected.

## Open questions

- Closed (second commit): a test file that holds the old text of what the diff removes, a test the branch already updated for it, and (in a fix try whose packet carries the failing ids of a nearby or publish run) the failing test files count as inside the task: `GoalRun.scope_files` feeds the scope check, the write scope, the patch reuse, the WIP commit and the fix scope word. Nothing else widens, and CI failure lists do not. The fix prompt says `These test files assert the old text; you may change them`. The plan prompt asks the guide to grep tests/ for the old text of a changed log line, message or prompt and list each test file. The status and known-limits parts are the task's own files and did not need a change.
- The base run in a git archive has no `.git`, so a test that needs git fails there too and is then not counted.
- The base answer is kept per process, not on disk.
