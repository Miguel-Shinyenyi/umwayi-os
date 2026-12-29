# Research n18: codex runs say approval_policy never; why the codex tester seats exit 3

## Purpose

Q-1875 (guide G-0421 note 8): in e2e54 the codex judges were silent. `u-codex` ended exit 2 in about 8 s with "its run is set to ask a person for approval and nobody can answer (cause approval_policy)". `u-codex-tester1` and `u-copilot-tester2` ended exit 3, `exit class refused`, "Ask me first | Rule: (none)". Find the cause of each and build the route flag that code can own.

Flow placement: the panel chat and shadow mode (the vote of the judges). The fix makes the step "a codex judge answers a vote" automatic: the run no longer waits for a person who is not there.

## Current state

Two different faults, not one.

Fault 1, exit 2, u-codex (and the codex builder). Log `once-self-e2e50-0442.txt`, line 189: `Panel judge u-codex: no verdict line (reply 0 chars, took 8.1 s, exit 2 ...). Helper's last lines: ... WARNING: This thread is configured to ask a human for approval. codex exec runs non-interactively and immediately rejects approval requests it receives. ... pass --config 'approval_policy="never"' to codex exec resume.` Line 190 is the umwayi classification `cause approval_policy`. Line 195 shows the same text ending a builder run (`u-codex-build`, `agent_exit_2`). The same text with a limit word is at line 83 of `once-self-e2e50-2015.txt` (classed `(limit)` before Q-1875). Cause: the argv built in `routeplatform.exec_argv` (reader resume) and `clisession.turn_argv` (warm up, orientation) had no approval word, so the saved thread asks a person. A resume reuses the saved policy.

Fault 2, exit 3, u-codex-tester1 and u-copilot-tester2. Log line 141 of the 0442 log: `Panel judge u-codex-tester1: ... exit 3 ... Helper's last lines: Ask me first | Rule: (none) | Reason: No rule matches this action. | Agent u-codex-tester1 was not started.` Line 83/84: the warm up of both failed first with `class needs_rule, exit 3, 2.0 s`, and lines 86 to 90 show they are pool agents spun up in that run. Not a codex setting: `agent run` asks the rules, no rule has a Yes for these names, and the helper program never started (1.9 s, no model call). This is the case already named in docs/research-g0717z.md (E44-13: rule `bedrock-agents-run` lists agent names; a name not listed gets Ask me first). `judgelog` classes it `rule_refused` (line 143: `cause rule_refused`) and benches the seat for the slice (line 144). `exit 3` is `EXIT_WORDS[("", 3)]` of `refusalnote.py`: "umwayi refused the start".

The `approval_policy` cause of `judgelog.py` (`LINE_APPROVAL`, Q-1875) is only fault 1. Fault 2 needs a Yes in `rules.yaml` for the spun up names (or a matcher by a name pattern), which is the owner's file.

Local probe on this Mac, codex-cli 0.178.0, help only, no model call:
- `codex -a never exec --help`: exit 0. `-a, --ask-for-approval <APPROVAL_POLICY>` is a top level word of `codex`; values `on-request` and `never`.
- `codex exec -a never --help`: `error: unexpected argument '-a' found`, exit 2. So `-a` cannot follow `exec`.
- `codex exec -c 'approval_policy="never"' --skip-git-repo-check --json --color never -s read-only --help`: exit 0.
- `codex exec resume -c 'approval_policy="never"' --skip-git-repo-check --json --help`: exit 0. `exec resume --help` lists `-c`, no `-s` and no `-a`.
- `exec --help` calls `-c` "Deprecated. Override a legacy configuration key", but the helper's own error text tells the user to pass `--config 'approval_policy="never"'` to `codex exec resume`, so this is the form that works for both runs.

Docs (fetched): https://learn.chatgpt.com/docs/config-file/config-reference (the page of https://developers.openai.com/codex/config-reference after a 308 redirect). The `approval_policy` row lists `on-request` and `never`; it says "`untrusted` is unsupported, and `on-failure` is deprecated; use `on-request` for interactive runs". https://github.com/openai/codex/blob/main/docs/config.md was fetched and only links to those pages.

Built: `clisession.CODEX_APPROVAL = ("-c", 'approval_policy="never"')`, put right after `exec` (fresh run) or after `exec resume` in `routeplatform.exec_argv` (reader, builder) and `clisession.turn_argv` (warm up, orientation, probe turns of the container). The sandbox word (`-s read-only`, `-s workspace-write`) is unchanged. No bypass word. The route table `routetable.command_argv` (the probe of `umwayi agent probe`) is not changed: it is a one shot read only tiny prompt in a scratch folder, not a saved thread.

## Decisions log

- `-c approval_policy="never"` and not `-a never`: `-a` is refused after `exec` (probe above). `-a` before `exec` would need the program word first and breaks the `[found, "exec", ...]` shape that tests and the container read.
- Never ask is not a bypass: a command the sandbox denies fails and the model sees the failure. `-s read-only` still stops a write.
- The turn words of `clisession.turn_argv` carry it too, because the thread that a later judge resumes is made there (the saved policy is the root of fault 1).
- Narrowest fix for fault 2 (not built: it is an owner file): add to `rules.yaml` a Yes for the type `agent_run` with the agent names `u-codex-tester1`, `u-copilot-tester2` (or every `u-*-testerN` the pool spins up), the same form as `bedrock-agents-run` in docs/bedrock.md (e). A code only option, small: have `pool.py` seat a spun up agent only when `rules` already has a Yes for its name, so no seat is wasted. Not built because `rules._decide` is read at the start and the pool is the owner's elastic design (owner order 2026-12-27).
- Emulated: the helper's own printed remedy (`--config 'approval_policy="never"'`), and the Linux `sudo -n` idea: a non interactive run fails fast instead of waiting for a person. Not emulated: a global codex config.toml, which would change the owner's helper for every use.

## Open questions

1. Does `exec resume -c approval_policy="never"` override a saved "ask" thread? The help parses and the helper prints this very remedy, but no model call was made here. Recommendation: judge it from the next Modal run line (below); if exit 2 stays, start a fresh thread each judge turn as the builder does.
2. Fault 2: who adds the Yes? Recommendation: the owner adds the names (or a name pattern matcher) to `rules.yaml`; until then `shadow.rank_judges` seats them last (research-g0717z E44-13).
