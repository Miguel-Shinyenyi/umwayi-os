# Research n06: the code map says what files and functions do and how they link

## Purpose

The owner wants the code map to say what each file does, what each function does, how files interact and the dependency flow. A loop gets the context and the code map plus research, then does what is required. A thin map gives the loop thin context.

## Current state

Audit of map version 2 on this repo (2828 files, 6652 defs counted at audit, 7087 in the first rebuild on the old code):

- 2278 defs had no summary (no docstring). 164 summaries began with a ticket tag. 1165 were cut at 120 characters.
- 4 files held more than 200 defs, so defs past 200 were dropped.
- 1418 non Python files had no purpose.
- Folder to folder flow was missing. Only file level imports existed.

After this change, same repo: 680 defs without a summary, 2 tag starts, 408 cut, 4 big files listed by name past 200, 436 non Python files with a purpose, and `flow["edges"]` holds the folder links. Size grew from 1.70 MB to 1.80 MB. The task slice stays under its 3000 character cap (UMWAYI_TASK_SLICE_CAP).

## Decisions log

- Summary: first docstring sentence after any ticket tag (G-, Q-, E2E, W), cut at a word. No docstring: `calls a, b, c` from the first three called names. Emulated: Aider ranks files by a dependency graph and keeps only what fits the budget. Not emulated: PageRank ranking, tree-sitter. The map keeps ast only.
- Defs past 200 keep name and line, no summary, up to 800. defs_total keeps the real count.
- Non Python files: first heading or first comment line, files over 200 KB skipped.
- Folder edges are counted from file imports, top level folders only.
- Format version stays 2: every change adds data or fills an empty field, and readers accept both.

## Open questions

- Edges at top level folder join almost everything into `umwayi`. A second level (umwayi/x) would show more. Recommendation: add it if a loop asks for it.
- 18 Python files the scan never reads (guard and owner files) keep no purpose by design.

## Sources

- Aider repo map, fetched 2026-12-28, https://aider.chat/docs/repomap.html : the map is "computed on a graph where each source file is a node and edges connect files which have dependencies", and only the highest ranked parts fit the token budget.
