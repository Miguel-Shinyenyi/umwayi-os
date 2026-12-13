# Muse: the untrusted workspace, and the hook that did not run

## Purpose

The one real Muse run of 2026-11-25 showed that umwayi's gate did not see Muse's tool call. This note says exactly what was seen, what the installed Muse offers (read from
`muse exec --help`, which starts no model), and three ways to go on, with a recommendation. Docs only: nothing is built, no second Muse run was made, and no agents.yaml entry lets
Muse run. Until a run is shown to gate its tool calls, Muse stays on the label cooperative, plus Muse's own sandbox, and umwayi's gate does NOT see Muse's tool calls.

## Current state

**What the run showed** (Muse Code 1.4.25, scratch root, recorded as `umwayi-muse-real-check-mac`):

- Muse printed `Agent delegation: auto unavailable: workspace is untrusted` and `project MCP servers ... are not loaded because the workspace is untrusted; restart with --trust-workspace to load them`.
- Muse then ran one shell command (`ls -1`, then a count) and answered correctly. The logbook of the scratch root holds `umwayi check` entries only for `agent_run` and `budget_check`, none for the
  command: the project `.muse/hooks.json` was not loaded, so umwayi's gate never asked. The line `ok: hook file: .muse/hooks.json calls the gate` of `agent check` was true of the file only.
- The stored browser sign-in alone worked. The model was `muse-spark-1.3-contributor` although `--contributor-mode off` was passed.

**What `muse exec --help` says** (1.4.25, read 2026-11-26):

- `--trust-workspace`: "Load this workspace's skills and rules (this run)"; the main help adds "does not save trust". The help does NOT say that project hooks are loaded by it. The route note says hooks load "after the folder is trusted": that is an
  assumption until a run shows it.
- `--disable-shell` ("Disable workspace shell execution") and `--disable-write` ("Disable non-shell workspace filesystem writes"); `--disable-web-tools`; `--approval-mode untrusted|on-request|never` (default on-request); `--permission-profile <ID>`
  (the ids are not listed by the help; the docs name Ask me, Auto-review, Unrestricted and Read-only); `--sandbox-network` (default proxy-only); `--yolo`, `--disable-approval` and `--disable-sandbox`, which umwayi never passes.

**What is NOT known:** whether `--trust-workspace` makes Muse load `.muse/hooks.json`; the format of that file; what Muse's hook receives and answers; the ids of the permission profiles; whether `--disable-shell` and `--disable-write` hold.

### The options

1. **Trust the folder in a scripted way (`--trust-workspace`).** umwayi would pass it for a Muse run in a folder the owner controls, and a canary (a hook that writes a marker) would show whether the gate ran.
   For: it is the way to make the hook load, if the assumption holds. Against: trusting a workspace also loads the workspace's skills, rules and MCP servers, so what is in the folder can steer the helper; and it needs the hook format, which is unknown.
2. **A read only way: no tool that needs a gate.** Run Muse with `--disable-shell --disable-write` (and `--disable-web-tools`), or a read only permission profile, so that Muse cannot write or execute, and the question "did the gate see it" does not arise for those tools.
   For: it uses only flags the help names; no hook is needed. Against: Muse can still read the folder and send it to the provider (public work only, as the data rule says); and whether the flags hold is not verified.
3. **Refuse Muse when the hook is not shown to have run.** Add a canary: after the run, if the marker is missing, the run is refused as `hook_not_confirmed`; and check before the run for an untrusted folder (`folder_untrusted`, which the route note already names).
   For: it turns "assumed" into "shown" for any role. Against: it needs option 1 (a hook cannot load while the folder is untrusted), so it inherits its risks.

### Recommendation

Option 2 now, for the roles that write nothing (tester, guide): they need no gate when Muse cannot write or run a command. Option 1 plus option 3 together before any role that writes (builder), and only after a recorded run with the owner's yes shows the
canary seen on a trusted scratch folder. Until then: no Muse goal run, no agents.yaml entry for Muse, and the label stays cooperative.

## Decisions log

- 2026-11-26 (the guide, G-0091 and G-0092): no Muse goal run and no agents.yaml entry for Muse until a run is shown to gate tool calls; the label stays cooperative; this note first; no second Muse run without the owner's yes.
- 2026-11-26 (this note): three options and a recommendation; nothing built.
- 2026-12-12 (the owner: "on the gated run issue, this is the time to tackle it"): option 2 is built for every Muse run. `muse.READ_ONLY_FLAGS` (`--disable-shell --disable-write --disable-web-tools`) are always in the argument list, a caller cannot pass `--trust-workspace` or `--enable-shell-tool`, and `agent check` no longer asks for `.muse/hooks.json`. Shown on Muse Code 1.4.28 in a scratch folder: a write and a shell command were skipped, a read worked. A Muse agent can judge, test and guide; it cannot build. Options 1 and 3 stay unbuilt, so a writing Muse role stays refused.

- 2026-12-12 (the owner: "change the muse rule so it builds too"): the first part of options 1 and 3. Three recorded runs on Muse Code 1.4.28 in a scratch folder with made up content answer Q-t1: with `--trust-workspace` Muse loads `.muse/hooks.json`. The PreToolUse command ran before `read_file`, `write_file` and `bash`. Its input is one JSON object with `tool_name`, `tool_input` (`path` and `content` for a write, relative to the folder; `command` and `workdir` for a shell command) and `cwd`. A hook that exits 2 stopped the write (the file was not made) and stopped the shell command. In the third run the canary script had a fault of its own and let the second try of the shell command through; the first try was stopped. `muse.command(..., write=True)` now gives `--trust-workspace --disable-web-tools` in place of the read only flags. Nothing in umwayi asks for it yet, so every Muse run is still read only.

- 2026-12-12 (the owner: "complete the muse code work as a builder"): the rest is built.

### A Muse agent that builds (built 2026-12-12)

- **The switch is the owner's.** `writes: true` on a `platform: muse` agent in `agents.yaml`. Without it every Muse run is read only, as before. An agent that writes never judges.
- **The start.** `--trust-workspace --disable-web-tools`. Before the start umwayi writes `.muse/hooks.json` into the run folder. Its one PreToolUse command is `adapters/stdio/hook.py --root ROOT --platform muse --no-ask --mark FILE`. A hook file that is already there is never replaced: the run is refused (`hook_file_present`). In a git folder `/.muse/` is first added to `info/exclude`, so the file cannot be part of a commit.
- **The action.** The hook input of Muse has `tool_name`, `tool_input` and `cwd`. The action carries `cwd` (the `workdir` of a shell command when it has one), `path` (made absolute against `cwd`, links followed) and `command`, under the names the Claude Code builder rules use, plus the generic `input_<key>` fields. Types seen: `tool_read_file`, `tool_write_file`, `tool_edit_file`, `tool_bash`, `tool_submit_reminder_decision`.
- **No ask.** A run has nobody to ask, so Ask me first is a No, with one queue row of kind decision.
- **The hook folder is closed.** A call that names `.muse` in a path, a command or any other text field is refused before any rule is asked.
- **After the run.** The hook file is taken away. The run counts only when the mark file shows the gate was asked at least once (`hook_not_confirmed` otherwise) and the hook file is still the one umwayi wrote (`hook_file_changed` otherwise). Either is exit 2 with one logbook entry. Nothing is undone.
- **Shown** on Muse Code 1.4.28 through `umwayi agent run` in a scratch root with made up content (2026-12-12): a small task was built in 41 s (two edits, the tests, `git add`, `git commit`), each call a logbook check; a write outside the folder, a write with `..`, a chained command and a write of `.muse/hooks.json` were all refused.
- **Not built, not proven.** The owner's rules for platform muse in a real root. A Muse builder in a goal of the goal loop has not been run. Trusting the folder also loads that folder's own skills and rules into Muse (Q-t3). The check after the run finds a run that never asked; it cannot undo what such a run wrote.

## Open questions

- **Q-t1.** Answered 2026-12-12: yes, see the decisions log.
- **Q-t2.** May a Muse role be read only (option 2) for tester and guide? Recommendation: yes, and say in every PR that the flags were not shown to hold until a run shows it.
- **Q-t3.** Is a workspace's skills and rules loading (option 1) acceptable for a folder the owner controls? Recommendation: only for a scratch folder with made-up content, never for the repository.

## A Muse builder in a goal

Built in pull request 371, tests in `tests/goal/test_muse_roles.py` and `tests/goal/test_goalrun.py`.

- **Approval.** `umwayi goal approve G --builder NAME ...` takes a Muse agent as the builder when it has `writes: true`. The same holds for `--tester NAME`: a read only Muse agent cannot run a test, so it is refused as tester. No `--model` and no `--effort` are given: Muse Code picks its own model, and the word `muse` is recorded. A Muse agent that is started read only is refused as a builder, and the line says why.
- **The answer.** `muse exec --json` prints an event stream and no line of its own starts with a tag. The goal run now reads the tagged line (`UMWAYI-PLAN`, `UMWAYI-RESULT`, `UMWAYI-CHECK`) out of the last `run.terminal.completed` event, with a bound of 1 MiB for that line. Before this a Muse guide or tester ended as missing (queue row Q-0217).
- **The timeout.** The builder's `timeout_minutes` in `agents.yaml` must be at least 1.5 times the size of the largest task, as for every builder.

### Real goals in a scratch root (2026-12-12)

Two goals were run with real helpers in a scratch root with made up content (a toy module and its test), with this change's code. Muse Code 1.4.28 and OpenCode 2.3.0 on its free model.

| Goal | Guide | Builder | Tester | Result |
|---|---|---|---|---|
| Add `whisper` and a test | OpenCode | Muse Code | OpenCode | Built in 2 minutes: 3 files, one commit. The tester passed all 4 checks and the guide accepted. The task is in review. |
| Add `count_words` and a test | Muse Code | OpenCode | OpenCode | The Muse guide's plan was read. The builder's first try used a shell redirect and the rule said No. Its second try built 3 files and one commit, and the tester passed all 3 checks. The task then ended as failed for its budget, before the guide's check. |

What the runs showed:

- A run of Muse Code or OpenCode is recorded as 100 UU, because umwayi cannot read its spend yet (queue row Q-0223). A task with three such runs and one retry passes a task budget of 400 UU. Give such a task a larger budget until the spend is read.
- A second mistake was mine and not the product's: a scratch rule named the wrong folder, so one builder run was asked and stopped.
