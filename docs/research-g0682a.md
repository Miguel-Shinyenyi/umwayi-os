# Research G-0682a: the current module moves up when a module is done

## Purpose

Modules are built from the core up. Nothing moved `## Current module` of `main-goal.md`, so when a module's tree was done the grow pass grew the same module again. In shadow mode no person edits the file, so only module 1 was ever built.

## Current state

- `advance_module` in `deploy/maingoal.py` moves the marker to the next module when the tree of the current module has goals, every leaf is done (merged) and no open task row is of the module.
- Order: `module_order` takes a `Depends on: A, B` line in a module's text, then the import order of the Python files named in backticks in the text (reusing `umwayi/goalfiles.py` `_imports`), then the listing order. A cycle keeps the listing order.
- The file is copied to `.umwayi/backup/<stamp>-main-goal.md` first (newest 10 stay). The old tree and grow state are backed up and cleared, and the tree record is removed so the next pass makes the tree of the new module.
- Fixed lines: advanced, still open (silent inside `grow_due`), last module, refused. The last module keeps the old behaviour: the guide still asks whether the end is met.
- `grow_due` calls it before the grow pass. No panel check, because the order is mechanical.

## Decisions log

- 2026-12-25: copy Nx `dependsOn` ([defining task pipeline](https://nx.dev/docs/kb/defining-task-pipeline)): a task starts when what it depends on has finished. A module is the unit here.
- 2026-12-25: copy Bazel's build order by dependency graph with cycles refused ([dependencies](https://bazel.build/basics/dependencies)). Here a cycle only falls back to listing order, so a bad declaration never blocks work.
- 2026-12-25: milestone gating: the next milestone opens only when the one before is complete. Done means leaves done and no open row of the module.
- 2026-12-25: callers: the driver calls `grow_due`; `grow --auto --save-asks` and `keep` call `_grow_due_recorded`. Both take the same first step, `_advance_hook`.
- 2026-12-25: a module whose tree was never grown is the next one to grow, so the marker stays on it. A module with no tree advances only when at least one closed task row is of the module and none is open, so a removed tree after merged goals still advances.
- 2026-12-25: the writer sits in `maingoal.py` beside the stand-in talk writer, with a backup first. Tests use temp roots only.

## Open questions

- Import order reads only files named in backticks in a module's text. A module with no named files uses declared and listing order.
