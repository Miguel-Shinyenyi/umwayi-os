# Research n32: vibe reader shell allow, builder regenerate line, code map purpose and flow (Q-1920, Q-1917, Q-1913)

## Purpose

Three gaps from e2e55. A u-vibe tester could not run `python3 -m unittest` (G-M0207 T-01). A builder ran 27 minutes and failed `tests.test_docs` because it did not rebuild the generated docs (G-M0211 T-01). The owner wants the code map to say what files and functions do and how files depend on each other, and two queue rows still call the map a file index only.

## Current state

Q-1920. `routeplatform._VIBE_READ = ("--approval-policy", "ask")`. A headless run cannot answer an ask, so every bash call is denied. `vibe --help` (read on this Mac, no session started, `~/.vibe` not read) has these permission words only: `--approval-policy ask|accept-edits|smart-approve|auto-approve`, `--auto-approve`, `--smart-approve`, `--enabled-tools`, `--disabled-tools`, `--agent NAME` (reads `~/.vibe/agents/NAME.toml`). None takes a command prefix. `vibe config schema` (prints a schema, starts no session) shows the bash tool in `config.toml` has `permission` (always, never, ask), `allowlist` ("Command prefixes that are automatically allowed"), `allowlist_extra` and `denylist`. The only place a prefix allow lives is `config.toml` or an agent file, both under the vibe home on the Volume. There is no flag or per run file. `--smart-approve` runs "the safe ones" by a classifier, which is a wider allow than one prefix, so it is not used. Result: nothing was built in code. `exec_argv` ignores `shell_allow` for vibe and a test pins that a vibe reader with a `shell_allow` gets the same argv as one without. No rule is loosened.

Owner step (Q-1916), on the Volume, by the owner: in the vibe home `config.toml` add

    [tools.bash]
    allowlist_extra = ["python3 -m unittest"]

Keep `permission = "ask"` (the default). With `--approval-policy ask` a call whose command starts with an allowlisted prefix runs without a question and every other bash call is still denied. Check after the next run: a u-vibe tester log shows a unittest call that ran. The prefix is wider than one module name: it allows any `python3 -m unittest ...`, which is the tester's own command (`UMWAYI_TESTER_SHELL`).

Q-1917. `goalrun.builder_prompt` ends with the test scope, the one command and no chain lines. It now adds `BUILDER_REGEN`: when the builder changed a test file or a doc, it runs `python3 -m umwayi goal docs build`, `python3 -m tools.ci_map update`, `python3 -m tools.ci_map table --write` and `python3 -m tools.ci_shards assign-missing` as separate commands before it stops. The line is 289 characters, far under the 100 KiB prompt cap (`agents.MAX_PROMPT_BYTES`). No test pinned the old line order.

Q-1913. `umwayi/codemap.py` is version 2 and the map is built each slice (`orient.ensure_map`). Each Python entry already holds `purpose` (first docstring sentence), `defs` (one line each, with a summary), `imports`, `imported_by`, `tested_by`, and the record holds `flow` (core files, leaves, folder `edges`), `callgraph`, `phases` and `data_files`. `umwayi map show FILE` and `umwayi map deps FILE` print them, and a task slice shows them for the named files. So the Q-1804 and Q-1839 rows ("file index only") are stale for the task slice. The gap was the orientation text a helper gets at start (`orient._map_text`): it listed areas and the biggest files with line and test counts only. It now adds, per listed file, `| purpose, imported by N files` (purpose cut at 80 characters) and a `Folder flow (who imports whom, import links)` block from `flow["edges"]` (12 folders at most). A version 1 map, or a map without the fields, gives the old lines. The caps (`MAP_CAP`, `REPLAN_MAP_CAP`) still cut the text. The purpose of six files was weak or a ticket tag, so their module docstring got a plain first sentence: `umwayi/goalrun.py`, `umwayi/goalloop.py`, `umwayi/gapfeed.py`, `umwayi/goalfiles.py`, `deploy/driver.py`, `deploy/shadow.py`. The old first lines stay as the next paragraph. No rule wording changed.

## Decisions log

- Vibe: no per run allow exists, so build nothing risky. An owner step with exact text is the way.
- `shell_allow` stays accepted and ignored for vibe, so the caller needs no branch.
- The regenerate line goes in `builder_prompt` only. The fix builder and merge builder prompts carry no test scope line and are left alone.
- The map text gets purpose and flow in the orientation, where it was missing. The map builder already had the data.

## Research

Aider, repository map, fetched 2026-12-29, https://aider.chat/docs/repomap.html : "The repo map contains a list of the files in the repo, along with the key symbols which are defined in each file." Aider also sends only "the most relevant portions of the repo map" within a token budget (`--map-tokens`). Emulated: a map of files with their key symbols and a hard size cap, so the helper sees the shape of the code before it reads files. Not emulated: Aider's graph ranking of files by relevance (ours lists the biggest files and the core files by importer count) and tree-sitter parsing (ours uses `ast`, Python only).

## Flow

The code map is the context a loop gets before it plans or builds: panel chat and main goal creation read the orientation text, tasks get the slice of the files they name, and research sits next to it (`RESEARCH_CAP`). Q-1917 sits at the builder step of a task. It makes the regenerate step automatic in the builder's own run, so the goal's pull request is not red on generated files. Q-1920 sits at the tester step: unchanged until the owner step above.

## Open questions

- Q-1916: should the owner add the allowlist text above? Recommendation: yes. It is one prefix, read from the vibe schema, and the tester already may run that command in other CLIs.
