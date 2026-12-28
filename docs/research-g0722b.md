# First code map v2 of umwayi-os

## Purpose
Owner order 2026-12-28: the code map must say what the files do, what the functions do, how files interact and how the dependencies flow. Version 1 was a file index. Version 2 adds, by `ast` with fixed code only, per Python file: purpose, defs, imports, imported_by, tested_by, entry; and the top level log_index and flow. Lane G-0722b.

## Current state
Real build of this worktree (Python 3.15, `python3 -m umwayi map build`):
- 2791 files in the map, 31 skipped. 1385 Python files carry the new fields.
- 7439 defs (functions, classes, methods). 7014 import edges. 5511 test to source edges (`tested_by`). 619 log_index entries.
- JSON size 1.67 MB (one line per file entry). Build time 16.6 s wall. Version 1 built in about 18 s before the same lane sped up the test name search (precomputed test names and languages); the test `test_the_whole_build_takes_under_twenty_seconds` still passes.
- Test files are read for imports by pattern only (no parse), so the build stays fast. Source files are parsed with `ast`.
- Files the scan never reads (its NEVER lists and secret names) and files the rules reader marks `no` get empty new fields and no edges. This hides `umwayi/watched.py`, `blocklist.py`, `seatbelt.py`, `enforce.py` and `kill.py` as graph nodes.
- Commands: `umwayi map show [AREA|FILE]`, `umwayi map deps FILE [--depth 1..3]`, `umwayi map where TEXT`. All read `.umwayi/code-map.json`, build nothing, change nothing. Exit 0, 2 for an unknown file or area, 64 for a bad depth or empty text.
- The orientation slice (`orient._map_text`) is unchanged. It knows no goal files at session start, so it cannot pick the files a goal touches. It would need the goal text and a file claim, a bigger change than its cap allows.
- Spot checks against grep:
  1. `map deps umwayi/errors.py`: 94 importers; grep of `from umwayi.errors import`, `from umwayi import ... errors` over umwayi, deploy, tools finds 94 files.
  2. `map where "Plan refused in"` gives `umwayi/needsyou.py:488`; grep gives the same single line (`LINE_GIVEN_UP`).
  3. `map where "Panel: judge"` lists `deploy/judgeprime.py:36`, `:37`, `:38` among its hits; grep shows those three LINE_ constants. The prefix stops at the first `%`, so `session primed` (after the placeholder) is not searchable.
  4. `map deps deploy/absorb.py`: imports `deploy/maingoal.py`, `umwayi/codemap.py`, `umwayi/fsutil.py`; grep shows the two lazy `from deploy import maingoal` lines and the lazy `codemap, fsutil` import.
  5. `map deps umwayi/orient.py` lists `umwayi/codemap.py` among its imports; grep shows `from umwayi import clienable, codemap, ...` at line 32.

## Decisions log
- Emulated: Bazel query. Fetched https://bazel.build/query/language: "The deps(x) operator evaluates to the graph formed by the transitive closure of dependencies of its argument set x", and rdeps gives "the reverse dependencies of the argument set x within the transitive closure of the universe set u." `map deps` is deps and rdeps at depth 1 to 3. Not emulated: query expressions and a universe argument.
- Emulated: Sourcegraph precise navigation. Fetched https://sourcegraph.com/docs/code-search/code-navigation/precise-code-navigation: "Precise indexes connect definitions and references by symbol identity rather than a matching name." The map links files by resolved module path, not by name match; it does not link symbols.
- Edges come from `import`, `from x import y` (a name that is a module counts as that module) and relative imports, anywhere in the file (also lazy imports). No call edges (`calls_out` skipped as ordered).
- Tests are nodes but listed in `tested_by`, never in `imported_by`.
- The source holds no project path: `flow` is per top level folder, not a fixed list.
- Not done: the orient slice change (see above).

## Open questions
- Should the guard files hidden by the scan never lists show as nodes (edges only), so `imported_by` counts are whole? Today they are hidden.
