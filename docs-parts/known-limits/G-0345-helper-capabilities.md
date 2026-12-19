section: Helpers
title: The new CLI routes and the design record are data and fakes only; no real probe has run and no agents.yaml row exists (G-0345)
number: 550

These are facts of the code of this change. No real CLI ran with it, and nothing ran on Modal.

- The routes `cursor`, `grok`, `auggie` and `qwen` use flags read from each CLI's own help on 2026-12-19. All are `verified=False`. Grok's `--output-format json` may not print the plain `ready` line the probe needs.
- A route takes a run only with an agent of that platform in `agents.yaml`, an owner file. None was added, so the new routes can enter the pool but no role can be redirected to them yet.
- The lock group `agent-host` keeps `cursor` and `grok` from running at once inside one root. Two roots on one machine do not share the lock file.
- The design record comes from `NAME mcp list` parsed in memory. Only Claude Code, Codex and OpenCode have a recognised format. Every other helper reads as no design tool. A Codex row with an env var name counts as signed in without a call to the tool.
- `umwayi agent caps` shows the last record. A tool signed out later still reads as signed in until the next `--probe-design`.
