section: Muse agent options (try 7, Opt-2 to Opt-4), found while building them
title: what the new agent keys do not do yet
number: 502

These are facts of the code of this change. No real Muse or Claude Code ran with it; the flag names and value words were read from `muse exec --help` and `claude --help` only.

- `compaction: off` carries no flag. The installed `muse` binary lists no flag that switches compaction off, so `off` is accepted and builds the same list as `auto`. Only a strategy word adds `--context-compaction-strategy`.
- The Muse `--session-id` is `umwayi-` plus 32 hex digits of the task id, not a UUID as the help text says. Whether a real `muse exec` accepts it is not checked (M3 owns the real check).
- `fallback_models` is Muse only. Claude Code runs are never scanned for a gone model: no equivalent of the `model_gone` text was found in the tests or the adapter, and umwayi never reads a Claude Code run's stderr. The key is refused for every other platform.
- `session: false` on Muse carries `--no-session-log`. The task named the false mapping only for Claude Code (`--no-session-persistence`); the Muse mapping is the parallel flag from its own help.
- `session: true` carries an id only when the caller passes a task id to the argv builder. No command line flag carries one yet, so `agent run` with `session: true` still builds no `--session-id`; the goal supervisor wiring is later work.
- The plan's effort column for a Muse task is unchanged. `agent run --effort` and the agent file `effort` now reach a Muse run, but goalrun.py and goal.py are untouched, so a goal task still cannot name an effort for Muse.
