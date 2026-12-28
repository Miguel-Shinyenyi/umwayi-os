# Research n10: the code map says what the code does, who calls it and how a run flows

## Purpose

The owner wants the code map to say what files and functions do, how they interact and the dependency flow, so that loops get context. An audit of main (32f911ce) found seven gaps: (a) weak "calls X" summaries, (b) no function level call graph, (c) no ordered phase flow, (d) no data flow of the state files, (e) `_called` kept 3 names, (f) `_MAP_BUILT` keyed by root only, so a map built at run start went stale as pull requests merged in the same process, (g) `.umwayi/run-history.jsonl` never trimmed.

Flow: this sits at the front of the owner's flow, the context every helper gets before it plans or builds (panel chat, main goal, modules, goals, tasks). The fix makes context automatic at task build: the prompt of each task already carried a slice of the map; now the slice names the callers of the functions of the named files and the run phase they sit in, and the orientation lists the phases. The head stamp makes the rebuild automatic in a long process.

## Current state

Measured on this tree (`codemap.build(".")`, a scratch script), before and after:

| Item | Before (main 32f911ce) | After |
| --- | --- | --- |
| Summaries that are only `calls X` | 555 | 0 |
| Summaries that start with `calls` | 2084 | 0 (name as words, then up to 5 calls) |
| Names `_called` records | 3 | 5 in the summary, 40 kept per def for the graph |
| Call graph | none | 5690 defs called from elsewhere, 22912 name edges, 4000 most called kept, 8 callers each |
| Phases in `flow` | none | 12 in order, deploy/driver.py named once in a constant |
| Data files | none | 101; `.umwayi/run-history.jsonl` written by `note_history`, read by `read_history`; `merge-wait.json`; `.umwayi/loop-measure.json` written by `write_measure`, read by `read_measure` |
| Map size | 1,803,782 bytes | 2,413,984 bytes |
| Slice for three big files | files and imports only | 2954 of 3000 characters, with `callers of ...` and `phase ...` lines |

- `umwayi/codegraph.py`: `callgraph`, `callees_of`, `callers_lines`, `data_files`, `phases`, `phase_lines`. The parse also returns `calls`, `where` and `data` for each file. A callee is followed by bare name; a name that more than 3 defs share, and dunder names, are not followed. This matches by name, so a method and a function of the same name in different files can give a false caller (the slice shows `callers of Driver._said_once` with callers of a module function `_said_once`). Said in the docstring.
- Data files: a string constant ending in .json, .jsonl or .md that holds `.umwayi/`, a module level `NAME = "x.json"`, or a bare name next to a `".umwayi"` constant. The mode (write, read) comes from the names a def calls (write, save, dump, atomic, touch, O_WRONLY, O_APPEND write; read, load, exists, stat, O_RDONLY read). A def that only holds the name gets one hop: the defs of the same file that call it. This is a heuristic.
- `umwayi/orient.py`: `PHASES` (the data table of this project's flow, tested that each def exists), `head_signature`, `ensure_map` rebuilds when the stamp moves, `task_slice` adds caller and phase lines after the file lines and only as many as the cap holds, `_map_text` lists the phases first.
- `head_signature` reads `.git/HEAD`, the ref file (or packed-refs) and its mtime with pathlib; a linked worktree reads its gitdir and commondir. A folder that is not a git folder uses the entry count and mtime of the root. No subprocess.
- `umwayi/goalfix.py` `note_history`: appends under an flock on a sibling `.lock` file; past 800 lines the same lock holder rewrites the file to the last 400 through a temp file and `os.replace`. Appenders that do not take the lock (none in the repo) could lose a line during a trim.
- `codemap.callers_lines(root, name)` reads the written map; there is no new command in the parser, so the UI command map is unchanged.

## Decisions log

- Table of phases lives in `orient.py`, not in `codegraph.py`: the existing test `test_source_names_no_project_path` forbids project paths in codegraph and codemap. `codemap.build(phases=...)` takes another table, so another project gets its own.
- The call graph stores callers per def, and the callees are read back by inversion (`callees_of`). It halves the size and keeps both directions.
- The ranking cap keeps the 4000 most called defs, the idea of ranking by how often a symbol is referenced.
- The trim uses a lock, because the task asked for safety under concurrent appends and a plain rewrite loses lines that arrive between the read and the rename.
- Defs past MAX_DEFS keep an empty summary (the existing test pins it, and the map stays smaller).

Sources:

- https://aider.chat/docs/repomap.html: the page itself could not be fetched here (fetch refused the host); read through its source file https://raw.githubusercontent.com/Aider-AI/aider/main/aider/website/docs/repomap.md. Finding: aider ranks "the ones which are most often referenced by other portions of the code", with a graph "where each source file is a node and edges connect files which have dependencies", and fits "the most important parts of the codebase which will fit into the active token budget" (default 1k tokens). Emulated: rank by reference count and cap to a budget (4000 targets, 3000 characters). Not emulated: personalised graph ranking over a chat; we have no chat files, the task names the files.
- https://arxiv.org/html/2410.14684v2 (RepoGraph, fetched): "We retrieve the k-hop ego-graphs" around a search term, and the ego-graph "focuses on the immediate relationships"; def nodes and ref nodes with invoke edges. Emulated: the slice is a 1 hop ego-graph of the named files (callers of their defs). Not emulated: the k-hop expansion beyond one hop and line level nodes.
- Search result lists (not opened, unfetched): LARGER (arxiv 2605.16352) and CodexGraph (arxiv 2408.03910) also build function level graphs for agents.

## Open questions

- Should the slice follow two hops of callers? Recommendation: no. One hop fills the 3000 characters already (2954 on three large files); RepoGraph's ego-graph argument is for the immediate relationships.
- Should the map follow `self.method` calls by class? Recommendation: not now. Name based edges cost no type work and the ambiguity cap drops the worst names; add class resolution if a Modal run shows wrong callers in a slice.
- Map size grew 33 percent. Recommendation: acceptable while only the slice and the orientation read it; if reads slow down, lower GRAPH_TARGETS.
