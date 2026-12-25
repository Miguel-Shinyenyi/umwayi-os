# Research for G-0676w (the guide's asks 3 to 6 of G-0393)

## Purpose

Four checks the guide asked for after PR 566: the stand-in main goal talk, the umwayi commit for codex and Aider builders, the login folder caps of agy and grok, and the tester's named test command. Each is checked against outside sources found with `python3 -m deploy.websearch` and stored with `umwayi/research.py` `append` in a temp store (items R-0001, R-0002). The proof is in `tests/test_g0676w_asks.py`.

## Current state

| Ask | Finding | Source (https) | Verdict |
| --- | --- | --- | --- |
| 3 | The stand-in never writes over a `main-goal.md` or a link in its place, writes only to `ROOT/main-goal.md`, and now prints the path in the one "is written" line. The slice start line says whether `UMWAYI_STANDIN_FLOW` is on (default on). | none needed (own code) | Done. The path in the line and the start line were missing and were built. |
| 4 | `commit_now` runs inside `scope_check`, so the umwayi commit is read by the same file list, packet check and protected path check as a builder's own commit. A protected path ends the task `protected_file_changed`. | https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/creating-rulesets-for-a-repository | Confirms the idea: a path rule judges the commit whoever made it. No code fix needed. |
| 5 | A link that points outside a `.gemini` or `.grok` folder is refused `symlink`; the file cap is 1024 for both and 256 for others. | https://github.com/google/security-research/security/advisories/GHSA-xrg4-qp5w-2c3w | Confirms: a link out of the folder must be refused, not followed. Pinned by tests. |
| 6 | `UMWAYI_TESTER_SHELL` is set in `spawn_child` for the tester only, from `anyproject.test_command(root)` (the project file `umwayi.json`), overwriting any parent value. A bad value falls back to the default, and the Copilot route ignores a command with shell words. | https://docs.github.com/en/actions/concepts/security/script-injections | Confirms: a command must not be built from untrusted text. No code fix needed. |

## Decisions log

- 2026-12-25 (G-0676w): the "is written" line of the stand-in talk names the path. The slice start prints `the stand-in main goal flow is on|off` for a project with a panel of three and a guide (`Driver.standin_line`). The env name is unchanged.
- 2026-12-25 (G-0676w): asks 4, 5 and 6 needed no code change, only tests.

## Open questions

- The tester's command is read from the root's `umwayi.json`. A task that changes `umwayi.json` is a protected path, so it cannot change the command of its own run.
- Not run live: a real codex or Aider commit on Modal.

## Links

- https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-rulesets/creating-rulesets-for-a-repository
- https://github.com/google/security-research/security/advisories/GHSA-xrg4-qp5w-2c3w
- https://docs.github.com/en/actions/concepts/security/script-injections
- research-g0675.md
