section: Helpers
title: The platform probe and the probe fixes of G-0328 are tested against fakes only
number: 535

`probe_routes` now also runs one turn of Claude Code, Muse and OpenCode as the throw away probe user, and four route faults of the first probe are changed. None of it ran on Modal. The owner's next `probe_routes` is the only proof.

- Codex gets `--skip-git-repo-check` (listed by `codex exec --help`: "Allow running Codex outside a Git repository"). That the missing check was the cause of the exit 1 is a reading of the help, not a fact: the first probe showed only its first line ("Reading additional input from stdin").
- Copilot sends no `--reasoning-effort` when no model is named. `copilot --help` says the levels depend on the model, and the default `auto` refused `medium`. Whether a named model accepts `medium` is unverified; the route table names none, so the sweep never sends one.
- Kimi is NOT changed. `kimi --help` lists `-p, --prompt <prompt>` as "Run one prompt non-interactively", which is what the route sends. Its cause is read from the three output lines of the next probe.
- A route run counts as answered when it exits 0 and the last non empty line, after a line that starts with `Reading API keys`, is at most 80 characters and holds `ready`. A route that answers with another word or with an error text that has the word `ready` in it and exit 0 is a false pass; the exit code is the only guard.
- A failed route or platform shows up to three masked lines (the allowlist of `scrub_head`). A line that was mostly secret is skipped, so a failing CLI can still print nothing.
- The platform probe is not the gate. umwayi starts OpenCode only as `opencode acp` and Claude Code with `--permission-mode default --settings ...`; the probe runs `opencode run --standalone -m opencode/big-pickle` and `claude -p ... --no-session-persistence`, so it proves the sign in and one answer, not the run path. OpenCode's model is the free one of `agents.example.yaml`, so it may answer without the owner's login being used.
- The probe function now has the Secret `umwayi-cli-signin`. The same Secret holds `UMWAYI_ADMIN_OWNER`. The code passes the one token variable to Claude Code alone and builds every other environment from nothing, and a test pins that, but a Secret in the container is a wider reach than the probe had before.
- This part may need a new number when the open pull requests merge: the numbers must have no gap.
