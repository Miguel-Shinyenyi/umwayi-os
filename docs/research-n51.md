# Research n51: the code map says what every file does and how files lead into each other

## Purpose

Owner order (2026-12-30): a builder or judge with only the code map must find the right file. The map must hold, for every file, its purpose, its functions with a first docstring line, who imports it, what it imports, which functions cross file edges, and the dependency flow from the core upward.

Flow: this is the context step before planning and building (main goal, modules from the core up, goals, tasks). The fix makes the "which file" lookup automatic: the orientation text now lists the layers, and each file entry says its layer and its call edges.

## Current state

Measured on main 523298ab (`codemap.build(".")`, files directly in umwayi/ and deploy/, 272 files), before and after:

| Gap | Before | After |
| --- | --- | --- |
| Files with no purpose | 6 | 1 (`umwayi/__main__.py`: no docstring, no defs) |
| Guard files read as empty (purpose null, importers lost) | 5 | 0 unread by design; marked with a fixed purpose, importers found from paths |
| Defs listed with an empty summary | 534 | 0 |
| Public defs with no docstring (name words and called names used) | 954 of 4550 | 955 of 4553 (not a map fault; no docstrings were written) |
| Files with no importers | 15 | 10 (entry points and leaves: deploy/__init__, bedrockreport, modal_app, modal_projects, modal_web, proof, umwayi/__main__, designrun, goalmerge, uigoal) |
| File level call edges | none | 233 files hold `calls_into`; reverse `called_from` |
| Dependency flow | folder edges and core/leaf only | 20 layers from the core upward, 6 import cycles listed, `layer` on each file |
| Map size | 2,474,963 bytes | 2,631,053 bytes |

Modules with no docstring (the allowlist of the new test): `umwayi/__main__.py`, `umwayi/errors.py`.

## Decisions log

- Layers are the longest import path above the core, with import rings merged (Tarjan, no recursion). Layer 0 imports no file of the project.
- `calls_into` and `called_from` match by bare name, one definer among the imported files; an ambiguous name is skipped. This can miss a call and, rarely, name a wrong file. Said in the codegraph docstring.
- Guard and secret named files stay unread (the scan never list). Their importers come from paths only.
- Memo: a non test Python file with the same path, mtime and size is not read or parsed again in one process. The remaining build time is the test matching loop, left alone.
- Emulated: Aider's repo map ranks files over a dependency graph and lists the key symbols of each file (https://aider.chat/2023/10/22/repomap.html: "a graph ranking algorithm" over files as nodes and dependency links as edges; fetched). Not emulated: ranking by personalised PageRank to fit a token budget; the map keeps fixed caps instead.
- Q-1804 and Q-1839 are done in code (v2 fields; `orient.ensure_map` builds per head). Q-1913 asked to close them.

## Open questions

- Should the five guard files get a docstring first line read for purpose? Recommendation: no; the scan never list is the owner's rule, and a fixed marker tells a reader why.
