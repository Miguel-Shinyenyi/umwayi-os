# Known limits

These are real limits of umwayi-os today. They are written down on purpose and are not fixed yet. Each one says what happens, why it matters and what would fix it later. Items 1 to 11 were checked on the hardening branch (Nov 8 2026) by running the commands, not only by reading the code. Items 12 to 20 come from building the layer 9 Claude Code adapter (item 16 is fixed in PR 12). Items 21 to 28 come from building the Kiro and generic adapters. Items 29 to 34 come from building layer 10 parts 1 and 2 (agents.yaml and the gate checks). Items 35 to 40 come from building part 3 (`umwayi agent run` for Claude Code). Items 41 to 45 come from building part 4 (`umwayi agent run` for Kiro). Items 46 to 51 come from building part 5 (`umwayi agent chat` on the terminal). Items 52 to 58 come from building part 6 (ACP chat for Kiro). Items 59 to 64 come from building part 7a (Claude Code over ACP: agents.yaml, `adapters/claude_acp/` and the gate checks). Items 65 to 68 come from building part 7b (the Claude Code ACP chat: the inline settings, the canary and the stop). Items 69 to 72 come from building part 7c-1 (subscription first: the login check, the credential names, `forceLoginMethod`). Items 73 to 80 come from building the Layer 5 crash safety addendum (the intent, recovery, flock and held-off signals); item 39 changed with it. Items 81 to 88 come from building part 7c-2 (`umwayi agent login` and Kiro subscription first). Items 89 to 92 come from building part 7c-3 (the watch during an ACP chat, the chat end to end, and the docs of 10.31); item 71 changed with it. Items 93 to 103 come from building layer 11 (scheduled runs through systemd user timers). Items 104 to 109 come from building the logbook hash chain (addendum, tasks C.1 to C.4); item 3 changed with it. Items 110 to 128 come from building the budget governor (tasks B.1 to B.10). Item 129 comes from the whole-system test (S.1); item 98 is true since then (a gap rule refusal now writes its entry). Items 130 to 137 come from the security scan (S.2, [SECURITY-SCAN.md](SECURITY-SCAN.md)); item 122 changed with it. Items 196 to 212 are the expected limits of the local backend (W6), written from the spec on Nov 12 before any code; nothing is built. Items 213 to 232 are the expected limits of goal orchestration (W9), written from the spec on Nov 12 before any code; nothing is built.

## Approval and the owner

### 1. `--approved-by` is self-declared

`umwayi publish-draft DRAFT --approved-by NAME` copies a draft to `outbox/` when the rules say Ask me first. Any name is accepted: `--approved-by "Not The Owner"` works. Nothing proves that the person typing it is the owner.

- What protects you today: the AI helpers, jobs and workflows have no code path that passes `--approved-by` (the system test checks the code and runs them with a spy on `publish`), and `publish-draft` only copies a file for you to post by hand. It never posts.
- What it does not protect against: any program that runs as you and calls `umwayi publish-draft --approved-by ...` itself.
- A later fix: an approval that something outside the repo signs, for example a key the AI helpers cannot read.

### 2. The kill switch is a file anyone with write access can remove

`umwayi kill on` creates `.umwayi/KILL`. Anyone, or any program, that can write the repo folder can delete it, and runs start again. `umwayi kill off` writes a logbook entry, but deleting the file by hand writes nothing.

- It stops runaway AI helpers, jobs and workflows. It is not a guard against a person or a program that has your file permissions.
- A later fix: a switch outside the repo folder, owned by another user, or checked against the logbook.

## The logbook

### 3. Editing both LOGBOOK.md and its hash record is not detected

The tamper check compares `LOGBOOK.md` with the SHA-256 in `.umwayi/logbook.sha256`. If someone edits the logbook and then writes the new SHA-256 into the record, `umwayi logbook verify` says ok. The record sits right next to the file it protects.

- Changed with the hash chain (PR 32): every entry after the chain starts carries a `- Chain:` line, so an edit, a deleted entry or a reordered pair in a chained entry is now found even when the record was rewritten too. A writer who rewrites the whole chain and the record together is still not found, unless the owner compares with an anchor kept elsewhere (`umwayi logbook verify --anchor`, item 104). Entries before the start of the chain are covered only as a whole (item 107).
- A later fix: sign the record or the chain.

### 4. Large logbooks are re-read on every append

Every append (every `umwayi check`, every queue change, every helper step) reads, parses and hashes the whole `LOGBOOK.md`. That is fine for thousands of entries. With many AI helper runs a day it will get slower over time, and it was not measured.

- A later fix: check only the end of the file against a stored length and hash, or start a new logbook file per month.

## Commands

### 5. `umwayi report` run directly does not check the kill switch

The kill switch stops AI helpers, jobs and workflows. `umwayi report` is an owner command, so when you run it yourself it writes a draft even while the switch is on. The `report` step inside `umwayi run` or `umwayi workflow run` is stopped, because those runners check the switch first.

- The same is true of the other owner commands (`queue`, `archive`, `check`, `publish-draft`). That is on purpose for the owner. It matters if a program, not you, runs `umwayi report`.

### 6. YAML syntax errors show only the first problem

`umwayi workflow validate NAME` reports every problem in a file that parses. A YAML syntax error (a tab, a flow mapping, an unclosed quote) stops the parser, so only that one problem is shown, with its line. Fix it and run validate again to see the rest. The same is true of `rules.yaml` and the jobs file.

### 7. Social drafts use the same text for every channel

`umwayi social draft` and the `social-draft` workflow step write one draft per channel in `social_channels`, but the text is the same in all of them: one fixed template, at most 280 characters. Nothing is tuned per channel (length, tone, links).

Inside a workflow there is a second difference: the social step is one rules check for all channels, so a rule that says No for one channel (matching `channel`) only works with `umwayi social draft`, not with the workflow step.

## Found while hardening, not fixed

### 8. A failed publish can leave an empty `outbox/` folder

If `publish-draft` copies a draft and then the logbook entry fails, the copy is removed, but the `outbox/` folder it created stays (empty). No file is left behind. Found by the system test.

### 9. The run lock needs `fcntl`, and owner commands do not take it

- The run lock (`.umwayi/run.lock`) uses `fcntl.flock`. Where `fcntl` does not exist (Windows), every AI helper, job and workflow answers Ask me first and nothing runs. That is the fail closed choice, but it means umwayi-os does not run its helpers on Windows today.
- `flock` may not work on some network file systems. Not tested.
- Owner commands (for example `umwayi queue add`) do not take the run lock, so you can change `queue.md` while Steward reads it. Each queue write is atomic and logged, but a proposal can be out of date by one change.

### 10. There is no `umwayi memory add` command

Memory is plain files that the owner writes in `memory/` (`master.md`, `projects/`, `journal/`). `umwayi memory bundle` reads them. The system test adds a memory file by hand.

### 11. What the tests do not cover

- The system test runs `python -m umwayi`, the same `main()` as the `umwayi` script, not the installed `umwayi` script itself.
- Unexpected crashes are made in the tests by patching one function in the child process. The corrupt state sweep found one real crash (a `memory` folder that is a link loop), which is fixed; there may be others.
- Tests run on Linux only, with Python 3.10 to 3.13. Windows and macOS are not tested.
- The two-process tests make the first run sleep while it holds the lock, so the two runs are sure to overlap. Races without that pause are not forced.

## Layer 9: the Claude Code adapter (found while building part 1, not fixed)

Facts about Claude Code below come from its hooks reference; the links are in `adapters/NOTES.md`.

### 12. Rules match plain text, not shell syntax

The adapter sends the whole Bash command as one string, and a rule like `command__contains: ["rm -rf"]` looks for that text, ignoring case. A command can be written to get past it: `rm -r -f`, a variable, a script that is written first and run later, another tool. The example rules in `adapters/claude_code/rules.example.yaml` are a first layer, not a sandbox. The Claude Code docs also call hook filtering best effort and point to Claude Code's own permission deny rules for hard limits; keep those too.

### 13. The adapter cannot block when it never gets to run

The adapter turns every error it can see into exit 2 (a block). Some failures happen before any of its code runs: Claude Code cannot start `python3`, the script path is wrong, the hook times out, or Python cannot compile `hook.py` (a bad edit, or a Python older than 3.10), which makes the interpreter exit 1. Claude Code treats all of these as a non blocking error and runs the tool, unless the handler sets `"onFailure": "block"`, which needs Claude Code v2.1.295 or later. The settings snippet in the README sets it. On older Claude Code versions these failures let the tool call run.

### 14. Yes skips Claude Code's permission prompt

umwayi's Yes becomes `allow`, and Claude Code then does not show its own permission prompt for that call. Claude Code still applies its own deny and ask permission rules. If you want Claude Code's prompt as well, do not give Yes rules for those tools.

### 15. An AI helper can try to turn off its own guard

The files that guard the adapter (`rules.yaml`, `LOGBOOK.md`, `.umwayi/`, the `.claude/settings` files) are ordinary files. The example rules deny Write and Edit calls to them and shell commands that name them, but that is text matching (item 12), so a script can still change them. Protecting them with Unix permissions (the AI helper runs as a user that cannot write them) is layer 11.

### 16. Fixed in PR 12: the kill switch now stops the adapters

Was: the adapter did not check the kill switch. Now every adapter runs `umwayi check --kill-switch`, which answers No while the switch is on or unknown, and the adapter also denies unless the answer says `"kill_switch": "off"` (owner decision 9.12). Tests in `tests/adapters/` for all three adapters.

### 17. Only some tool input is checked

The adapter sends the command, path, pattern, URL, query or subagent type, depending on the tool (`adapters/NOTES.md`). It does not send what a Write puts in a file, the text of an Edit, or a subagent's prompt, so rules cannot look at them.

### 18. Two processes per tool call, and a stricter answer when the logbook fails

- Every tool call starts the adapter and then `umwayi check`, two Python processes. On the build machine that took about 150 ms per call (median of 20). Not measured elsewhere.
- When the logbook cannot be written, `umwayi check` keeps a No as No and turns a Yes into Ask me first, but its answer then has `rules_ok` false, so the adapter denies all three. Stricter than `umwayi check` alone, and a broken logbook blocks every tool call until the owner seals it.

### 19. Claude Code cases the adapter does not see or decide

- Files you mention with `@` in a prompt are added without a tool call, so no PreToolUse hook sees them.
- In a non interactive `-p` run with nobody to answer, Claude Code turns an `ask` into a denial.
- The adapter only handles `PreToolUse`; configured on another event, it blocks.

### 20. Kiro: the docs were read only as Markdown copies, and they disagree

The Kiro hook pages render with JavaScript, so the notes come from the Markdown copies that `kiro.dev/llms.txt` lists. In those copies the Pre Tool Use JSON examples are empty. The pages disagree about other exit codes (one says any non zero code blocks a Pre Tool Use call, the others say only exit 2 does) and about the default timeout (60 seconds, or 30 seconds set with `timeout_ms`). The Kiro adapter therefore only exits 0 or 2. It was never run inside a real Kiro session.

## Layer 9 part 2: the Kiro and generic adapters (found while building, not fixed)

### 21. Kiro: the `tool_input` field names are not confirmed

The adapter sends every top level string field of `tool_input` as `input_<name>`. The example rules that look at `input_command` or `input_path` (`kiro-no-destroy`, `kiro-no-guard-shell`, `kiro-no-guard-edits`) match nothing if Kiro uses other names, and then only the type rules apply (shell and writes are Ask me first, so still denied). Check what your Kiro version sends before you rely on a field rule.

### 22. Kiro: a hook that cannot start or times out may let the call run

The Kiro docs say nothing about what happens when the hook command cannot start (no `python3`, a wrong path, a syntax error that makes Python exit 1) or hits its timeout, and they document no setting like Claude Code's `onFailure`. If Kiro lets the call run in those cases, umwayi cannot stop it. The adapter answers within about 15 seconds (10 for `umwayi check`, 5 for a queue item), under both documented timeouts.

### 23. Kiro: Ask me first is always a deny

Kiro has no ask, so an Ask me first denies the call and adds one queue item (`Kiro asks first: may it do TYPE?`). Answering that item does not allow the call, now or later: to allow calls like it, the owner adds a Yes rule. With the example rules, every shell command and every file write is denied until then. Kiro also only sees the reason on stderr; the agent may retry.

### 24. Kiro: the input must say `PreToolUse`, and the command runs in a shell

- The adapter blocks input whose `hook_event_name` is not exactly `PreToolUse` (the name in the one example shown). If a Kiro version sends another spelling, every tool call is blocked. Fail closed, but not confirmed.
- A Kiro command action is one command string run by a shell, so the paths in the snippet must not contain spaces or shell characters. Claude Code's exec form does not have this problem.

### 25. Queue items are matched by exact title

`queue add --if-not-open` skips a new item only while an open item of the same kind has exactly the same title. Once the owner answers or closes it, the next Ask me first for that type adds a new one. A title edited by hand in `queue.md` is not matched. The title has only the action type, so two different shell commands share one item.

### 26. The generic adapter trusts its caller to read the answer

The generic adapter only answers; it cannot stop anything itself. A caller that ignores the exit code, or treats exit 3 or a missing answer as allow, gets no protection. Callers must treat anything but exit 0 with `"decision": "allow"` as a deny. The platform name (`--platform`) is set by whoever writes the command line, so rules with `platform: NAME` are only as good as that setup.

### 27. Kiro and the generic adapter send more of the tool input

Because the field names are not known, `generic_action` sends every top level string field, which can include file contents. They reach `umwayi check` (not the logbook, which gets only the type). A tool input bigger than 64 KB as an action is denied. Rules cannot see nested fields, numbers or lists.

### 28. The owner's own `umwayi check` ignores the kill switch

By design, `umwayi check` without `--kill-switch` answers by the rules even while the switch is on, so the owner can still test rules. Only the adapters pass the flag. A platform set up to call `umwayi check` directly, not through an adapter, is not stopped by the kill switch.

## Layer 10 parts 1 and 2: agents.yaml and the gate checks (found while building, not fixed)

Doc facts and links for these items are in `adapters/NOTES-layer10.md`. No real `claude` or `kiro-cli` was run; every test uses fake programs.

### 29. The version check reads output whose format is not documented

`umwayi agent check` (and later every start) takes the first `N.N.N` in the output of `claude -v` or `kiro-cli --version` and refuses if there is none or it is too old (Claude Code 2.1.295 for `onFailure`, Kiro CLI 2.27.1 for hooks in V3 headless runs). Neither doc gives the output format. If a real version prints something else, every start is refused (fail closed) until `agents.parse_version` is fixed. If it prints another program's version number first (for example a runtime version), the check could pass on the wrong number.

### 30. A managed Claude Code policy can turn our hook off, and umwayi cannot see it

Managed settings (`allowManagedHooksOnly`, `strictPluginOnlyCustomization`) sit above `--settings` and can block every hook that is not managed. umwayi cannot read managed settings, so `check` can say "Gated" on a machine where Claude Code will not run the hook. The owner accepted this as a known limit for Dec 3 (design.md, layer 10, question 4). On a machine with managed Claude Code settings, check with `/hooks` in a Claude Code session that the umwayi hook is listed.

### 31. PATH decides which program is started

`command` is a word (`claude`, `kiro-cli`) found on `PATH` when umwayi runs. Whoever controls `PATH`, or a folder early on it, controls which program runs. `check` prints the full path it found (and every start will log it), but it does not check who owns that file or whether it is the real program. File permissions are layer 11.

### 32. The Kiro hook file check is a text match, not proof that Kiro loads the hook

umwayi only reads the hook files. It accepts a file in `WORKDIR/.kiro/hooks/` or `~/.kiro/hooks/` with a `PreToolUse` hook for every tool whose command is exactly the layer 9 command. It cannot tell whether a given Kiro version or mode really loads that file. That includes ACP sessions (not confirmed by the docs), a Kiro setting or agent configuration that turns hooks off (none is documented), and a field it does not know about, such as one that disables a hook. The match is exact on purpose: a command with anything before or after it is refused.

### 33. The hook self-test proves the hook starts, not that it decides correctly

The self-test runs the layer 9 hook with an event other than `PreToolUse` and expects exit 2. That shows Python and the hook script start and block. It does not check rules.yaml, the logbook, or that the hook allows and denies the right calls (the layer 9 tests do that), and it does not show that the platform will run the hook.

### 34. A passing check can be out of date by the time an agent starts

The files `check` looks at (the hook script, the Kiro hook file, the program on PATH) can change after it ran. `umwayi agent run` and `chat` (parts 3 to 5) will run every check again just before the start, but there is still a short window between that check and the platform reading its own hook files. An agent that can write those files can also change them while it runs (item 15).

## Layer 10 part 3: `umwayi agent run` for Claude Code (found while building, not fixed)

No real Claude Code was run. The tests use a fake `claude` that reads `--settings` and runs the real layer 9 hook the way the Claude Code hooks reference describes. Items 30 (a managed policy can turn the hook off unseen) and 31 (PATH decides the program) now apply to every run, not only to `check`.

### 35. The Claude Code prompt is visible in the process list

The Claude Code docs give no way to pass the `-p` prompt only on stdin (`adapters/NOTES-layer10.md`), so umwayi passes it as the last argument. While the agent runs, any user on the machine who can list processes (`ps`, `/proc/PID/cmdline`) can read it. Do not put a secret in a prompt. The logbook and umwayi's output never hold it.

### 36. An agent that leaves its process group, or a SIGKILL to umwayi, is not stopped

umwayi stops the agent by signalling its whole process group. A program the agent starts in a new session or process group (for example with `setsid`, or a daemon) is outside it and keeps running after the agent is stopped. If umwayi itself is killed with SIGKILL (which no program can catch), nothing stops the agent, and the run lock is released while the agent may still run. Such programs are not tool calls, so the hook does not see what they do. Running agents under a separate user or a sandbox is layer 11.

### 37. The kill switch takes up to a second, plus the stop

The kill switch is checked once a second while an agent runs, and stopping sends SIGTERM and waits up to 10 seconds before SIGKILL. A tool call already running when the switch goes on can finish in that time. Every new tool call is denied by the hook at once (decision 9.12), and the tests check that the next call after the switch is denied.

### 38. Stopping an agent stops everything it left running

After the agent exits, or on any stop, umwayi signals its whole process group, so a server or watcher the agent started in the same group is stopped too, even after a normal exit. That is on purpose (nothing the agent started runs on after umwayi), but it may surprise.

### 39. A logbook that cannot be written stops the agent

Every second the run checks that the logbook could still take an entry (`logbook.check_writable`, under the logbook lock). A hand edit, a missing hash record, a broken format, or a logbook lock held by another writer for more than 3 seconds stops the agent with exit 2. Nothing can be logged about that stop; umwayi prints why. Since the crash safety addendum a writer that was killed can no longer leave the lock behind (it is a kernel lock), and an interrupted write in one of the two states its intent names is recovered by the check itself, with one entry, instead of stopping the agent. The check reads and hashes the whole logbook once a second, which grows with every tool call; it was not measured on a large logbook.

### 40. Exit 0 means the agent exited 0, not that the task was done

`umwayi agent run` exits 0 when the rules said Yes, the agent was gated, and Claude Code exited 0. The Claude Code docs say a failure inside the run (for example missing sign-in) is printed as the result on stdout; whether it also exits non-zero is not confirmed for every case. umwayi does not read the agent's output, so it cannot tell a finished task from a polite refusal.

## Layer 10 part 4: `umwayi agent run` for Kiro (found while building, not fixed)

No real kiro-cli was run. The tests use a fake `kiro-cli` that reads the instruction from stdin, runs the hook command from the hook file it finds, and denies tools not in `--trust-tools`, the way the Kiro docs describe (`adapters/NOTES.md`, `adapters/NOTES-layer10.md`). Items 21 to 24 (the Kiro hook) and 29 to 39 apply to Kiro runs too.

### 41. What Kiro does on SIGTERM is not documented

umwayi stops Kiro the same way as Claude Code: SIGTERM to its process group, SIGKILL after 10 seconds. The Kiro docs do not say whether `kiro-cli` stops cleanly on SIGTERM, what it does with a session or a tool call in progress, or which exit code it gives. If it ignores SIGTERM, it is stopped by SIGKILL, with no chance to clean up.

### 42. What Kiro does when the hook is missing or cannot start is not documented

Before every start umwayi checks, read only, that the hook file is there and matches exactly; if not, the run is refused (exit 2). After the start it does not watch the file. The Kiro docs do not say what Kiro does if the hook file is removed or changed while it runs, if the hook command cannot start, or if it times out (item 22): it may run the tool unchecked. An agent that can write `.kiro/hooks` can therefore change its own gate during a run (item 15); the example rules deny writes to `.kiro/hooks`, but they match text (item 12).

### 43. Kiro's own tool approval is a second lock, and its order is not documented

In a headless run, a tool not in `--trust-tools` is denied by Kiro (no one can approve it). A tool runs only if the rules say Yes through the hook and it is in `trust_tools`. The docs do not say whether Kiro runs the Pre Tool Use hook before or after its trust check, so for an untrusted tool the hook may or may not have run (and logged a check). The fake runs the hook first.

### 44. `--prompt TEXT` puts the prompt in umwayi's own process arguments

For Kiro the prompt goes on stdin, so it is never in Kiro's arguments, and a test checks both Kiro's and umwayi's arguments while it runs. But a prompt given with `--prompt TEXT` is in umwayi's own command line, which other users on the machine can read while it runs. Give a sensitive prompt with `--prompt-file PATH` or `-` (stdin). For Claude Code the prompt is an argument anyway (item 35).

### 45. Kiro exit codes other than 0 are all exit 2

umwayi reads only Kiro's exit code: 0 is exit 0, and 1, 3 (an MCP server did not start), 4 (the agent was not found) and anything else are exit 2, with the code in the end entry. The Kiro docs warn that with exit 4 the default agent may already have made tool calls; those went through the hook and are in the logbook, but `agent run` reports only the failure.

## Layer 10 part 5: `umwayi agent chat` on the terminal (found while building, not fixed)

Written Nov 8 2026.

### 46. No real Claude Code or Kiro chat was run

The tests use fake `claude` and `kiro-cli` programs that read lines and echo them, on a real pseudo terminal with a small job control "shell" in front, as a terminal and a shell would run umwayi. A real interactive Claude Code or Kiro screen was never started under umwayi. Not confirmed: that either one runs well with the terminal handed over this way, what each does on SIGTERM while its screen is up, and whether Claude Code holds back hooks given with `--settings` until the folder is trusted, and if any tool can run before that (`adapters/NOTES-layer10.md`).

### 47. In a chat on the terminal, the hook is the only gate

umwayi never reads the terminal: it does not see what the owner types, what the agent prints, or the tool calls. Every tool call is checked only by the layer 9 hook inside the platform. When the platform asks the owner itself (Claude Code's permission prompt after an Ask me first, Kiro's prompt for an untrusted tool), the owner's answer there is not checked or logged by umwayi. Anything that does not go through a tool call (for example a file mentioned with `@` in Claude Code) is not checked at all. The ACP chat (part 6) adds a second gate for Kiro.

### 48. Finding what the agent started relies on /proc, once a second

A chat agent shares umwayi's process group, so umwayi cannot stop it by group. Instead it reads `/proc` once a second and remembers every descendant of the agent. A process that is started and orphaned (its parent exits) between two passes, less than a second apart, is never seen and is not stopped. Neither is one that changes to another user. Without `/proc` (not Linux) only the agent itself is stopped. Run under a separate user or a sandbox to be sure (layer 11).

### 49. The agent can signal umwayi

Because the agent is in umwayi's process group, it can send a signal to the whole group, umwayi included (for example `kill 0`). A SIGTERM or SIGHUP that reaches umwayi stops the chat with exit 2 (fail closed). A SIGKILL to umwayi leaves the agent running, as in item 36.

### 50. Only the terminal mode is put back

After a chat, umwayi puts back the terminal mode (`termios`) it saw before the start. Other screen state a full screen program may leave behind, such as the alternate screen, colours or a hidden cursor, is not reset. Run `reset` if the terminal looks wrong.

### 51. The queue summary is for information only

Before a chat, umwayi prints how many items are open in the queue and the first five titles. If the queue cannot be read, it says so and the chat still starts: the summary is not a check. The titles are text from `queue.md`, printed as they are after replacing characters that are not printable.

## Layer 10 part 6: ACP chat for Kiro (found while building, not fixed)

Written Nov 8 2026. Doc facts and links: `adapters/NOTES-layer10.md`.

### 52. No real `kiro-cli acp` was run

Every test talks to a scripted fake ACP agent behind `kiro-cli acp`. Not confirmed against a real Kiro CLI V3 server: the shape of its `initialize` and `session/new` answers, the error it gives when the owner is signed out (umwayi takes code -32000, or "auth" in the message, as a sign in error), the permission requests it sends, whether it exits by itself when its stdin closes (if it does not, every ACP chat ends with exit 2 after `:quit`, because umwayi stops it), and what it does on SIGTERM.

### 53. The hook may not run in an ACP session: the permission answer may be the only gate

The gate check requires the layer 9 Kiro hook file before an ACP chat starts, but the Kiro docs do not confirm that a Pre Tool Use command hook runs inside a `kiro-cli acp` session (the ACP overview only says hooks apply "when available"). If it does not, the first gate is not active there, and the only check umwayi makes is its answer to `session/request_permission`. And ACP permission requests are advisory: the agent decides which tool calls it asks about, so a tool call it runs without asking is then not checked at all. Until a real run shows the hook entries in the logbook during an ACP chat, treat ACP chat as less gated than `agent run` and cli chat.

### 54. `content` or `prompt` in session/prompt

The ACP spec puts the owner's message in `prompt`; the Kiro ACP page's example (for the legacy CLI v2 server) puts it in `content`. umwayi sends `prompt`. If a real Kiro server expects `content`, the first prompt fails: the agent answers with an error and the chat ends with exit 2 (fail closed), or it ignores the message.

### 55. Claude Code over ACP: built, but not run for real

Claude Code has no ACP mode in its own command line; it needs the third party adapter `@agentclientprotocol/claude-agent-acp`, a Node package. The owner approved part 7 on Nov 8 (tasks.md 10.22). Part 7a (PR 20) accepts a Claude Code agent with `transport: acp` and runs its gate checks in `umwayi agent check`; part 7b (PR 21) runs the chat itself (the session, the inline settings and the canary). Only fakes were run; items 59 to 68.

### 56. Ctrl-C gives the owner back after 10 seconds, even if the agent goes on

If the agent does not answer `session/cancel` within 10 seconds, umwayi gives the owner the prompt back and ignores the late answer, but the agent may still be working on the cancelled turn. A new prompt then overlaps with it. Each tool call is still checked (by the hook, if it runs, item 53) and each permission request by the rules.

### 57. What safe_text does not catch

Agent text has control characters, bidirectional controls, zero-width characters and tag characters made visible. Look-alike letters from other scripts, very long lines and Markdown are shown as they are. A tool call's title is written by the agent: it describes the call, it is not proof of what the call does, and the rules never see it.

### 58. One chat, one turn at a time

umwayi sends one prompt at a time and holds the owner's next lines until the turn ends. It does not use `session/load`, `session/list`, modes, models or Kiro's extension methods, and it advertises no capabilities, so Kiro features that need them are not available in an ACP chat. Kiro's own interactive approvals (for tools it does not trust) arrive as permission requests and are answered by the rules and the owner as above.

## Layer 10 part 7a: Claude Code over ACP, the package and the gate checks (found while building, not fixed)

Written Nov 8 2026. Doc and source facts: `adapters/NOTES-layer10.md` ("Claude Code over ACP"); the package: `adapters/claude_acp/README.md`.

### 59. No real Node, adapter or Claude Code was run

Every test uses a fake `node` (a Python script first on PATH) and a fake installed `package.json` and `dist/index.js`. Not confirmed by a run: that `npm ci --ignore-scripts` installs everything and the bundled Claude CLI works without install scripts; that the real `--version` prints exactly `0.101.0`; that `--cli --version` prints `2.1.318 (Claude Code)` or something with that number first; that `--cli auth status` exits 0 when signed in and not 0 when signed out, within 15 seconds; and that all of them work with only the allow-listed environment. The owner's first real run (tasks.md 10.31) records these. A different format refuses the chat (exit 2): it fails closed, not open.

### 60. The supply chain is 115 packages

The lockfile pins 115 npm packages with `sha512` integrity hashes, all from registry.npmjs.org, none with an install script, among them a native Claude Code binary (one of 8 optional platform packages of the Claude Agent SDK). The review in PR 20 checked this metadata, not the code: umwayi trusts what the adapter and the SDK do inside the session, the way it trusts Claude Code itself. `npm ci` checks the hashes when the owner installs; umwayi checks only the adapter's own `package.json` name and version and its `--version`, not the files of the other 114 packages. A package changed in `node_modules` after the install is not noticed. The security scan (Nov 14 to 16) must cover the npm dependencies.

### 61. The sign-in check proves a login exists, not that it works

`auth status` exiting 0 says the bundled Claude CLI finds a login. It does not prove that the token is still valid, that the account may use the model, or that the network works; those fail later, inside the chat. umwayi never reads the output, so it cannot say which account is signed in.

### 62. Which `node` runs is the first on PATH

`node` is looked up on umwayi's PATH, like `claude` and `kiro-cli` are. Any `node` first on PATH that prints `v22` or later is used; umwayi does not check where it came from. The adapter path is fixed inside the umwayi-os checkout and may not be a link, but whoever can write to `adapters/claude_acp/node_modules/` can change what runs.

### 63. The allow list passes the owner's proxy and certificate settings

`HTTPS_PROXY`, `HTTP_PROXY`, `NO_PROXY` (and their lowercase forms), `NODE_EXTRA_CA_CERTS`, `SSL_CERT_FILE` and `SSL_CERT_DIR` are passed when set, so a chat works behind the owner's proxy. A proxy or certificate set in the owner's environment can therefore see or redirect the adapter's traffic, as it can for any other program the owner runs. Everything not on the list is dropped, among them `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `CLAUDE_CODE_EXECUTABLE`, `NODE_OPTIONS` and `NODE_PATH`.

### 64. `max_turns` is not used by an ACP chat, and `agent check` shows only the chat's checks

A Claude Code agent with `transport: acp` keeps `max_turns` for `umwayi agent run`, which stays `claude -p` and runs the checks of transport cli; an ACP chat has no turn limit of its own (only `timeout_minutes`). `umwayi agent check NAME` for such an agent shows the checks of the ACP chat only.

## Layer 10 part 7b: the Claude Code ACP chat (found while building, not fixed)

Written Nov 9 2026. Doc and source facts: `adapters/NOTES-layer10.md` ("Claude Code over ACP").

### 65. Not confirmed: that SessionStart runs at session/new in a real adapter session

The chat goes on only after the SessionStart canary has run in the session, and umwayi waits for it after `session/new`, before any prompt. The fake runs SessionStart hooks at `session/new`, as the tests assume; neither the adapter nor the Claude Agent SDK docs say when SessionStart runs in an SDK session. If a real session runs it only with the first prompt, every Claude Code ACP chat is refused with exit 2 after 30 seconds (fail closed, approved answers 1 and 9). The real Node, the real adapter and the real Claude Code were never run; the owner's first real run (tasks.md 10.31) settles this.

### 66. The canary proves that hooks from the inline settings run, not that every tool call is checked

The canary file shows that a command hook from the same inline settings as the PreToolUse hook ran in this session. It does not prove that the PreToolUse hook runs before every tool call, or that the adapter asks permission for every call it makes; in `acceptEdits` or other modes many calls are never asked about, which is why umwayi sets mode `default` right after the canary. The owner's own settings (user, project and local, approved answer 7) still apply, and a hook or mode there can make the session more permissive between turns: umwayi sets the mode once and does not watch it.

### 67. The token folder is in TMPDIR, and its file is only looked at

The folder is made with `tempfile.mkdtemp` (mode 0700, refused if it is inside the root or the workdir) in umwayi's TMPDIR, and removed on every way out umwayi controls. If umwayi is killed with SIGKILL, the empty folder (and the empty token file) stays in TMPDIR. The token is not a secret: any program that runs as the owner during the chat could create the file, and the chat would then go on without the hook having run. Only `os.path.exists` is used; the file is never read.

### 68. Tracking descendants once a second

Background commands are found in `/proc` once a second while the chat runs, and once more just before the chat ends. A command started and orphaned between two looks (its parent exits within the same second) can be missed, and is then not stopped (the same limit as item 48 for the terminal chat). Linux only.

## Layer 10 part 7c-1: subscription first for Claude Code (found while building, not fixed)

Written Nov 9 2026. Doc and source facts: `adapters/NOTES-layer10.md` ("Login and billing for Claude Code").

### 69. Most of the fields the login check reads are not documented

Claude Code documents `authMethod` and the exit code of `claude auth status`; `loggedIn`, `apiKeySource`, `apiProvider` and `subscriptionType` come from the pinned adapter's source. A Claude Code release that renames or drops one makes every Claude Code start refuse with "could not be confirmed" (exit 2): it fails closed, but `agent run` uses the owner's own `claude`, which is not pinned. The real field names (never the values) are to be recorded at the owner's first real run (10.31). The tests use fakes only.

### 70. The check may not see everything the session would use

The login check runs in the agent's folder with the agent's own environment, so it should see the same user and project settings. Not documented: whether `auth status` applies a settings file's `env` key, and whether it runs an `apiKeyHelper` (a shell command from a settings file, possibly the project's) to report it. If it does run it, a repository's command runs at the check, before the hook gate; the agent would have run it at its start anyway. If it does not see a credential, the check passes and the session pays by that credential; `forceLoginMethod: "claudeai"` is only a second line and is not confirmed to block it.

### 71. A window between the check and the start, and no watch during a run

The login is checked a moment before the agent starts. A login or logout in another terminal in that moment, or during a run or a terminal chat, is not seen. Since part 7c-3 the ACP chat has a watch (10.R12.8), with its own limits (items 91 and 92); `agent run` and the terminal chat have none.

### 72. Usage beyond the plan is not visible

The check proves which credential pays, not how much. A plan's extra usage, if the owner turned it on in the Claude account, is billed without umwayi knowing. Spend limits stay with the budget governor (H-078).

## Layer 5 addendum: logbook crash safety (found while building, not fixed)

Written Nov 10 2026. Spec: requirements.md and design.md, Layer 5, "Logbook crash safety"; tasks L5.1 to L5.5.

### 73. The intent sits next to the record

`.umwayi/logbook.pending` is in the same folder as `.umwayi/logbook.sha256`. Whoever can write both can forge an "interrupted write" and have the next umwayi write finish it. That is no new weakness: the same person can already rewrite the record (item 3). The hash chain and its outside anchor are the answer.

### 74. Durability depends on the disk

Every step is fsynced before the next one starts (the intent, the append, the record, and the folder after each change). Whether a power cut keeps them depends on the file system and the disk honouring fsync. The tests check that the calls happen and in which order; they cannot prove what a disk keeps.

### 75. A torn tail needs the owner

A power cut during the append can leave the start of an entry at the end of LOGBOOK.md. It is refused and never repaired automatically; the owner runs `umwayi logbook recover --torn-tail --by NAME`. If that command is itself stopped after the cut and before its entry, the next write finds the state before the interrupted write and logs an ordinary recovery entry, which does not say that bytes were cut.

### 76. The lock is a kernel lock on a local file

`flock` excludes processes on one machine. On a network share it may not. Where `fcntl` is missing (Windows) the logbook cannot be written at all, as the run lock cannot be taken there. Deleting `.umwayi/logbook.lock` by hand while a write runs lets a second writer lock a new file and write at the same time; no message asks for that any more. An older umwayi (which used a lock file that existed only while it wrote) and this one running at the same time on one root do not exclude each other.

### 77. Signals wait for the write

SIGTERM, SIGHUP, SIGINT and SIGQUIT that arrive during a write are delivered once it is done: milliseconds (two fsyncs, two atomic writes and one hash of the file), longer on a stalled disk. Two of the same signal during one write are delivered once. A logbook write from any thread but the main one is refused, because only the main thread can hold the handlers off; no such write exists today.

### 78. A SIGKILL between a change and its entry

The queue, the archive and the AI helpers change their files and then write their logbook entry. A SIGKILL between the two leaves the change without an entry. That is as before the addendum and not fixed here; the addendum makes the logbook write itself safe, not the work around it.

### 79. Leftover temporary files

`fsutil.atomic_write` removes its temporary file on every error, but not when the process is SIGKILLed: a `.umwayi-*.tmp` file can stay in `.umwayi/`. It is harmless and not cleaned up.

### 80. An interrupted seal that never wrote leaves no entry

If `umwayi logbook seal` is stopped before it appends, the next write drops its intent without an entry, because the logbook was not sealed and still cannot take one: the owner seals again. An interrupted seal that did write its entry is finished and logged like any write.

## Layer 10 part 7c-2: `umwayi agent login` and Kiro subscription first (found while building, not fixed)

Written Nov 10 2026. Doc facts: `adapters/NOTES-layer10.md` ("Signing in from umwayi", "Kiro: login and billing"). The tests use fakes only; the owner's real check is folded into 10.31.

### 81. `--claudeai` is not in the Claude Code CLI reference

The sign-in runs the pinned adapter's `--cli auth login --claudeai`. The flag is in the adapter's bundled Claude Code, not in the public CLI reference. If a release drops it, the sign-in fails and the login check afterwards refuses with exit 2: fail closed, but the owner then signs in by hand (`claude`, then `/login`).

### 82. The sign-in's own exit code is not documented

umwayi only logs it ("the login exited with code N"); the login check afterwards decides. A sign-in that exits 0 without signing in is refused by that check; one that signs in and exits non-zero passes it.

### 83. How the browser is opened is not documented

The sign-in gets the terminal, `BROWSER`, `DISPLAY`, the XDG desktop names, the D-Bus address and the SSH markers, which is what `xdg-open` and the remote fallback read. The older `KDE_FULL_SESSION`, `KDE_SESSION_VERSION`, `GNOME_DESKTOP_SESSION_ID` and `MATE_DESKTOP_SESSION_ID` are left out. On a desktop that needs one of them the browser may not open; the sign-in then shows the URL and code to copy by hand.

### 84. What the sign-in prints stays on the screen

umwayi never reads the sign-in's output, but the owner's terminal shows it, and its scrollback keeps the URL and code until the terminal is closed or cleared. The code is short-lived and is not a credential afterwards.

### 85. Kiro: the exit code of `whoami` when signed out is not documented

umwayi refuses a Kiro start when `kiro-cli whoami` does not exit 0. If a Kiro release exits 0 while signed out, the check proves nothing and the start fails later at Kiro's own sign-in error (exit 2, still fail closed). The owner checks it on the real machine (10.31).

### 86. Kiro: headless runs without `KIRO_API_KEY` are not confirmed

The Kiro docs conflict on whether `kiro-cli chat --no-interactive` needs `KIRO_API_KEY`. umwayi never passes it. If headless runs need it, every Kiro `agent run` fails with exit 2 (fail closed) and only the chats work. The owner checks one real run (10.31).

### 87. Kiro: the plan and the credits cannot be read

Every Kiro login pays from the subscription's credits, so there is no separate pay-as-you-go path to block. But how many credits are left, and which plan, is only visible inside a Kiro session. umwayi does not read it and sets no limit; spend stays with the budget governor.

### 88. Kiro gets the rest of umwayi's environment

`kiro_env` removes only `KIRO_API_KEY` and passes the rest of the environment (for example AWS variables) to Kiro.

## Layer 10 part 7c-3: the watch during an ACP chat and the chat end to end (found while building, not fixed)

Written Nov 10 2026. Items 59, 60 and 65 (nothing real was run, the supply chain, when SessionStart runs) still hold until the owner's first real run, whose steps are in `adapters/NOTES-layer10.md` ("The owner's first real run (10.31)").

### 89. A permission answer never sees the command

In a Claude Code ACP chat the rules answer a permission request from its `kind` (`read`, `execute`, `switch_mode`, `think` and others) and the tool name. The command, the path or the plan (`rawInput`) and the title are never in the action, so a rule can tell `Bash` from `Read` but not `ls` from `rm -rf`. The layer 9 hook, which runs first for every tool call, does see the command.

### 90. The adapter changes fast

The adapter publishes several preview builds a day. umwayi pins 0.101.0 and refuses anything else, so a new release cannot change the gate unnoticed; but staying on the pin means fixes arrive only when the owner updates it in a pull request that also updates NOTES, `package.json`, the lockfile and the constant. A release may change the session options, the permission shape or the `_auth/status_update` push; each update needs that review.

### 91. The billing watch limits the damage, it does not prevent it

The adapter pushes `_auth/status_update` only when what it reports changed: after `initialize`, at `session/new`, and at the start of each prompt, as an asynchronous probe. Nothing waits for it, so the push can arrive in the middle of a turn that the new payer is already paying for. umwayi then stops the chat (exit 2), but what was used until then is paid as the push says.

### 92. The watch trusts the adapter's push

umwayi reads only `params.authStatus.kind`. A push with no readable kind is ignored, because the adapter sends "cannot tell" as silence. If a release stops sending the push, renames the kind, or cannot see a payer change, nothing stops the chat; the login check before the start is then the only check. Not yet confirmed with a real adapter (10.31).

## Layer 11: scheduled runs (found while building, not fixed)

Written Nov 10 2026. Facts: `adapters/NOTES-layer11.md`. No systemd ran in the tests; the owner's real check (11.6) is not done yet.

### 93. Timers run only while the owner is logged in

The systemd user manager starts at the first login and stops after the last session ends, unless lingering is on. umwayi never runs `loginctl enable-linger`; `schedule install` says so. A run missed while logged out happens at the next login (`Persistent=true`), where the layer 6 gap rule still applies.

### 94. Anyone who can write the unit folder can change what runs

`~/.config/systemd/user` belongs to the owner. Any program running as the owner can edit a unit umwayi wrote, add a drop-in (`UNIT.service.d/`) or add a unit of its own. `umwayi schedule check` finds a changed file, a drop-in next to it and left over `umwayi-` units in that folder only. It does not see a unit of the same name earlier in the user load path, a drop-in in another folder of the load path, or units that are not named `umwayi-`. `systemd-analyze --user cat-config UNIT` shows what systemd really loads.

### 95. A scheduled run that finds the run lock held is skipped

A long chat, an agent run, a helper or another job holds the run lock. A timer that fires then gets Ask me first (exit 3) and one logbook entry, and is not retried until its next time.

### 96. A run stopped at the start limit writes no entry

After `TimeoutStartSec=30min` systemd stops the run's control group (SIGTERM, SIGKILL after 15 s). The logbook stays whole (crash safety), but the run writes no entry about that stop; only the user journal has it.

### 97. umwayi's output goes to the user journal

A scheduled run prints what it would print on a terminal (queue titles, draft names, the reason of a stop). systemd keeps it in the user journal, which the owner and administrators can read (`journalctl --user -u UNIT`).

### 98. A refusal of `umwayi run` shows as a failed unit

`umwayi run` keeps layer 6's exit code 1 for a refusal (the gap rule, for example), as L11-Q9 decided. systemd marks the unit failed for 1, 2 and 3 alike; the logbook says which.

### 99. Local time, and daylight saving changes

The calendar is the owner's local time, with no time zone in the timer. What a systemd calendar timer does with a time that is skipped or repeated by a daylight saving change is not documented on the pages read. cron (printed only) skips a missing time and runs a repeated time twice.

### 100. An install stopped by SIGKILL can leave one file

Install writes the service, then the timer. A SIGKILL between the two (or a power cut) leaves the service alone. `schedule check` reports it as partly installed, and running `schedule install` again keeps the identical file and writes the missing one.

### 101. The unit folder must be a real folder

A dotfiles setup that makes `~/.config/systemd/user` a link is refused (exit 2), so that umwayi never writes through a link it did not choose.

### 102. check and remove compare with what this Python would write

The unit file holds the absolute path of the Python that ran `schedule install`. `schedule check` and `schedule remove` render again with the Python running them. Run with another interpreter (or after the root or the umwayi checkout moved), they report the files as changed and remove refuses; the owner removes them by hand or installs again from the new place.

### 103. `--approved-by` is self-declared

As for `publish-draft` (item 1): any name is accepted when the rules say Ask me first. Nothing proves the person typing it is the owner. An AI helper that can run shell commands as the owner can pass it; the layer 9 hook sees that command first (`tool_bash`).

## Layer 5 addendum: logbook hash chain (found while building, not fixed)

Written Nov 7 2026 (PR 32), built early; the plan said Nov 16. No real Claude Code or Kiro ran in the tests; the agent tests used fakes.

### 104. Without an outside anchor the whole chain can be rewritten

The chain is kept in `LOGBOOK.md` itself. Someone who can write the file can compute a new chain for every entry and write the new whole-file hash into the record; `umwayi logbook verify` then says ok. Only a copy of the anchor kept somewhere else finds it.

- What the owner does: run `umwayi logbook anchor` weekly and before each submission, and paste the `COUNT:HEX` line into the hub repository's sync log and on the Kiro Notion page. umwayi never writes there. Then `umwayi logbook verify --anchor COUNT:HEX` compares.
- A later fix: sign the anchor, or publish it automatically to a place the writer cannot change.

### 105. A broken chain cannot be sealed by umwayi

`umwayi logbook seal` refuses a logbook whose chain is broken, and `seal --chain` refuses once a chain exists. This is on purpose: sealing over a broken chain or starting a new one would hide the edit. The only way back is to restore `LOGBOOK.md` from a copy you trust (for example git). Until then every umwayi write, every job, workflow and helper start is refused (fail closed).

- A later fix: a recorded, owner-approved restart of the chain that keeps the old values in the logbook.

### 106. The chain alone does not find a truncated tail

Cutting the newest entries off the end leaves a chain that is still valid up to the new end. The whole-file hash record finds it, and `verify --anchor` finds it ("shorter" than the anchor). If the record was rewritten too and no anchor is compared, it is not found.

- A later fix: as for item 104, an anchor kept elsewhere and compared on a schedule.

### 107. An edit before the start shows only at the genesis

The first chained entry (the seal entry) takes as its previous value the SHA-256 of everything before it. An edit in any older entry breaks that first link, and `verify` names the seal entry, not the old entry that was edited.

- A later fix: none planned; compare with git to find the line.

### 108. Nothing starts the chain on its own, and the start must be a seal

A logbook that was never sealed after this change has no chain until the owner runs `umwayi logbook seal` (an unchained logbook, sealed, always starts the chain) or `umwayi logbook seal --chain --by NAME` (a logbook that is already sealed and intact). The first entry with a `- Chain:` line must be a seal entry (source `umwayi logbook seal`); any other start is reported as "an entry before the start of the chain has a Chain line".

- A later fix: none planned (C-Q1: the owner starts it once).

### 109. Every append walks the whole chain

As asked (C-Q2), every append, recovery and torn-tail cut recomputes the chain from its start, under the lock. This adds to item 4: the cost grows with the logbook and was not measured.

- A later fix: keep the newest value with the hash record and check only the new end.

## Budget governor (found while building, not fixed)

Written Nov 2026 (PR 33). No real Claude Code, Kiro or paid account ran in the tests: the fake `claude` is the fake telemetry sender. The owner's capture of one real export (B.10) is not done.

### 110. A forged report is accepted (B-Q5)

The run secret is in the agent's environment, so any program the agent starts can send its own report to the receiver. A report only adds to the total, but a small forged report can turn a run that would be unknown (100 UU) into a cheap measured one. A large forged report stops the run (it passes the cap).

- A later fix: accept only reports whose resource says `service.name` is Claude Code, or compare the reported model and requests with what the adapter saw.

### 111. UU is an estimate, not a bill

The measured reading is Claude Code's own `cost_usd_micros`, which its docs call an estimate. On a subscription nothing is billed per token at all. UU says what the same use would cost at list price; it is not what the owner pays, and extra usage beyond a plan is not seen (item 72).

### 112. The parser follows the docs, not a real export

The OTLP JSON nesting (`resourceLogs`, `logRecords`, attribute value shapes such as `intValue`) comes from the OpenTelemetry and Claude Code docs. If a real Claude Code export differs, for example a count sent as a string or a token count as a double, every report is invalid and every Claude Code run is stopped with exit 2. Run the owner's capture (tasks.md B.10) before relying on the governor.

- A later fix: adjust the parser to the captured shape, with a test of that shape.

### 113. Managed settings can send telemetry elsewhere

A managed settings file can pin the OTLP destination and remove the variables umwayi sets. Then no report reaches umwayi and every run is unknown at the worst case. `budget status` shows the unknown share.

### 114. Budget entries are chained only once the chain is started

The ledger entries are chained like every other entry, but only after the owner started the hash chain (`umwayi logbook seal --chain`, item 108). Before that, only the whole-file hash protects them. umwayi does not refuse an agent start on an unchained logbook.

- A later fix: refuse agent starts until the chain is started.

### 115. `logbook verify` does not check the budget shapes

A `umwayi budget` entry that is not one of the fixed shapes is found by the governor (every start and `budget status` exit 2), not by `umwayi logbook verify`, which still says ok when the chain and the hash match. A consistent edit of a settle (micros, UU and released changed together) is found only by the chain and an outside anchor (items 3 and 104).

### 116. The cap is checked on reports, once a second

Claude Code exports every 5 seconds, and umwayi checks the total once a second. A run can pass the cap by what it spends in those seconds before it is stopped. The overrun is settled as measured.

### 117. Kiro has no mid-run cap

Kiro sends umwayi nothing. A Kiro run reserves and settles what `units.yaml` declares, but nothing stops it in the middle for its cost; only its timeout does.

### 118. The last report has to arrive before the agent is gone

After the agent is stopped, the receiver waits up to 6 seconds, but only while a report is still being received. An export Claude Code did not send before it exited cannot arrive later. A report sent by an orphaned process after the stop is lost. A short run whose only export came too late is unknown, never zero.

### 119. A day is the logbook date of the reservation

A run that passes midnight counts on the day it was reserved. There is no week or month limit.

### 120. `status` cannot tell a lost reservation from a running one

Both have no settle yet, so `status` names them the same way. `settle-lost` refuses while any umwayi run holds the run lock, so it never settles a run that is still going.

### 121. `settle-lost` settles at the worst case

A reservation lost to a SIGKILL is settled as unknown at `unknown_worst_case`, never at what the run really spent: the reports of that run were in the killed process.

### 122. The receiver does not limit how often it is asked

A local program can send many requests without the run header. Each is answered 401 and counted, and never read, but nothing slows it down.

### 123. Limits carry no date or source

Rates in `units.yaml` have a value, a date and a source; limits are plain numbers in UU (design.md). A change to a limit is dated by its change entry in the logbook.

### 124. Every start reads the whole logbook for the ledger

The ledger is read from the logbook on every start (B-Q1), and three more entries are written per run. This adds to items 4 and 109; it was not measured.

### 125. One module has network code

`umwayi/telemetry.py` imports `http.server`, only inside the function that starts a receiver, and binds 127.0.0.1 only. The network guards in `tests/test_system.py` and `tests/test_automation.py` allow exactly that import; every other module still has none.

### 126. The telemetry names are added at the start, not in the ACP allow list

The names of B.R2.2 are added to the environment of the agent itself (run, cli chat, ACP chat), not to `CHILD_ENV_SET`, so the gate check programs (`node --version`, the login check) run with no telemetry at all.

### 127. The placeholders are a guess

Until calibrated, the limits are the placeholders of B.R1.7. Without `units.yaml`, every run is unknown at 100 UU, so one agent can start three times a day (`per_agent_per_day` 300) and all agents five times (`per_day` 500).

### 128. Kiro credits are the owner's own count

The `credits` reading multiplies `credits_per_run`, a number the owner declares, by the credit rate. umwayi reads no credit count from Kiro.

## Whole-system test (found while building S.1, not fixed)

Written Nov 10 2026 (PR 36). The test uses fakes only; the owner's real runs (10.21, 10.31, 11.6, B.10) are not part of it.

### 129. A job checks the kill switch at its start only

`umwayi run` (and so a scheduled run of a job) checks the kill switch before it reads the jobs file, and not again. A job that has started finishes even if the kill switch is turned on meanwhile; agents are checked every second (layer 10), jobs are not. A job takes a moment (`queue-list`, `check`, `report`), so the whole-system test checks the switch at a scheduled job's start, not in its middle.

- A later fix: none planned while jobs stay this short.

## Security scan (found while building S.2, not fixed)

Written Nov 10 2026 (PR 37). The results, the tools and what the scan cannot prove: [SECURITY-SCAN.md](SECURITY-SCAN.md). Item 122 changed with it: the receiver now handles at most 16 requests at once and cuts each at 10 s, though it still does not slow down a client that keeps trying.

### 130. The advisory scan is true on its date only

OSV-Scanner and `npm audit` found no known vulnerability in the adapter's 112 packages on 2026-11-10. A new advisory can appear for any of them on any day, and nothing in umwayi checks again on its own.

- A later fix: run the commands in SECURITY-SCAN.md before each submission, or add a scan job to CI after Dec 3 (S-Q13).

### 131. `npm audit` tells the registry the package list, and may skip peer packages

`npm audit --package-lock-only` sends the list of the adapter's packages to the npm registry (accepted in S-Q4). It counts 102 of the 115 as peer dependencies, and its documentation says it does not check peer dependencies. OSV-Scanner, offline, read all 112, so the result rests on it.

### 132. The Claude Agent SDK is not open source and not scanned inside

Its 9 packages are under Anthropic's terms ("all rights reserved"), which the owner reads (S-Q11). Their prebuilt platform programs are not scanned by anything here; only their published files' signatures are checked.

### 133. Python 3.10 is end of life

Python 3.10 gets no security fixes since 2026-10-01, but `pyproject.toml` still says `requires-python = ">=3.10"` and CI tests it. Nothing was changed by the scan: keeping or dropping 3.10 is the owner's decision (open in SECURITY-SCAN.md).

### 134. A local flood of the receiver can make the agent's reports wait or be lost

At most 16 requests are handled at once; one more is answered 503 at once, and every request is cut at 10 s (S-Q6, S-Q7). A process of the same user that keeps 16 slow connections open can make the agent's own reports wait, and a report refused that way is not counted. The OTLP exporters retry a 503, but if the agent's last report is lost the run reads lower, or unknown at the worst case. It is the same-user boundary (item 135).

### 135. Nothing here protects against a process of the same user

umwayi, its agents and the owner's other programs run as one user. Such a process can read the agent's environment (the run secret), write the logbook and its record, change unit files, plant links in the root, or flood the receiver. The hash chain, the anchor, the kill switch and the checks in this list make some of it visible or harder; none of it is prevented (S-Q10). A sandbox could change that and is deferred (L11-Q13).

### 136. Hard links are refused only where umwayi writes in place

umwayi writes in place only to `LOGBOOK.md` (an append) and the logbook lock (its holder's pid); both now refuse a second name. Every other file it writes is replaced through a new file (`queue.md`, the hash record, the intent, the archive) or created new with `O_EXCL` (drafts, the outbox, `KILL`, unit files, the capture file), so a hard link there is replaced, never written through.

### 137. Some reads follow a link, and a check before a read can race

`rules.yaml` (and `--rules PATH`) and `umwayi.json` may be links to a regular file elsewhere, for a dotfiles setup; they must be regular files of at most 1 MB and 64 KB. Other files umwayi reads are refused when they are links, but the check comes before the open, so a link swapped in between can make umwayi read another file's text. Nothing is written that way; the writes are atomic or `O_NOFOLLOW` (item 136).


## Layer 12: the snapshot (found while building UI.2, not fixed)

### 138. The snapshot is only as fresh and as true as the last run

`umwayi view snapshot` writes counts at the moment it runs; the page shows the snapshot's date and does not poll. The logbook counts in it leave out the command's own entry, so the file says one entry fewer than the logbook has after the run. Anyone who can write the file can forge it: the page checks its shape, not its truth (the logbook chain and `umwayi logbook verify` are the check). It also does not say whether the logbook was intact later than the run.

### 139. A reader that fails shows as null, and a check before the write can race

A layer reader that raises (even for a bug) gives null for its part and the command still exits 0, as 12.R4.3 says; only an error in the command itself exits 2. A missing `queue.md` is null, not 0, because only `schedule.yaml` is allowed to be absent. The `--out` target is checked (regular, one name, an earlier snapshot) and then replaced through a new file: another process of the same user that swaps the file in between would have its file replaced, never written through (see 135). `used_uu` counts a reservation without a settle in full, so a lost run raises it until `umwayi budget settle-lost`.

## Layer 12: the public site (found while building UI.6, not fixed)

### 140. The public site's policy lets inline scripts run

Next.js writes three small inline scripts into every page (its start-up and the page data), and a policy of `script-src 'self'` stops the page from starting, so `site/next.config.mjs` sends `script-src 'self' 'unsafe-inline'`. A script from another host is still refused, and so are a remote style, font, image or connection, but a script injected into the page itself would not be refused by the policy. The site takes no input, keeps nothing and has no cookie, so there is nothing today to inject; a nonce would close this and would make every page render on each visit instead of being sent as a static file. The choice is left open in the pull request for the owner.

### 141. The site's host sees which files a browser asks for, and the browser pass is one browser

The device hints are read in the browser and never sent, but the host that serves `site/` logs which files are requested, so its logs can tell whether the scene script was fetched (Standard) or not (List). That is a property of serving files, not tracking, and nothing else about the device is in a request. The pass that showed this ran in one browser (Chrome for Testing 158 with software drawing); Firefox, Safari, a real GPU and a screen reader are not checked, and a browser that offers no Network Information API gets Standard by the rule of 12.R16.6.

## Layer 12: reading the snapshot (found while building UI.3)

### 142. A snapshot is true only as far as the last command and the owner's hands

The page checks the shape of the file, not that it is true. A file edited by hand with a correct shape (a queue of 3 where there are 30) loads and is drawn. The date shows how old it is; nothing makes the page refresh it. The reader is also stricter than JSON: it accepts only the command's own text, so a file re-saved by a program that writes `2.0` for 2 or reorders nothing but changes a number's form is refused with the one message, and the message does not say why.

### 143. Unknown has one look for four stations, and two are fixed by the spec

A queue, logbook, schedule or budget that is null shows an unlit lantern on a post beside the feature, no count and "unknown" in the panel. Rules draws unknown as 12 lanterns of Ask me first and the kill switch as on (12.R3.9), so a rules file that really has 12 Ask me first rules looks the same as one that could not be read; the panel and the strip say which. The look was seen in software drawing at one size only.

### 144. The public site now reads a file a visitor opens

12.R17.6 and rule 10 said the site never reads a snapshot; the owner's task for UI.3 changed that. The file is read with `FileReader` in the browser and the page makes no request with it, but the site's host cannot prove that to a visitor: only the source and the request log of the browser pass do. A visitor who opens someone else's real snapshot sees counts of that root, and nothing in the file is text from a file of theirs (12.R4.2).

### 145. A quiet station stays at its default place

The design proposed that a quiet station drifts out past its default place. The acceptance test says a quiet snapshot gives the defaults, so a quiet need is 0.4 and a station only comes nearer. One constant (`QUIET`) changes it. Open question in the pull request.

## Layer 12: the owner checks panel (found while building UI.4)

### 146. The panel's steps are a copy of the NOTES files, and the B.10 steps are new

Every step, code block, command and "what to record" cell in `ui/src/data/checks.js` is found word for word in its NOTES file by `tests/test_checks.py`, so a change in one place and not the other fails the suite. The test cannot tell whether a step is right. The NOTES had no steps for the B.10 capture, so UI.4 added five to `adapters/NOTES-layer10.md` from tasks.md B.10 and `umwayi/telemetry.py`; they were not run. A tick means the owner says they did the step. The page runs nothing and never shows a check as passed.

### 147. The value warning is a hint with misses and false alarms

It fires on an email address, `://`, a run of 24 or more letters and digits, a hex string of 16 or more digits (or a UUID), and, for a step marked as an exit code, anything but a number up to 255. It misses a secret that is short, split by dashes or underscores into pieces under 24, or written in words, and it flags a plain 16 digit number. It never blocks a tick or the export. A typed result is on screen and in the export text until the owner closes the page.

### 148. The notes exist only in the page, and Download is a data address

Nothing is stored (12.R2.2): a reload, a crash or closing the tab loses every tick and result, and the panel says so. Download saves the text through a link whose address holds the text, so it needs no Blob and makes no request. It saved the file in the one browser tried (headless Chromium, under the live view's policy `default-src 'none'` and under the site's); other browsers may refuse a very large data address, and then Copy is the way.

## Layer 12: access and polish (found while building UI.5, first slice)

### 149. The contrast check reads the CSS colours, not the pixels

`ui/test/contrast.test.mjs` works out the ratio of the ink and muted text on the page, the solid panel, the glass over the page and the dark wells of the code blocks and fields, in normal and in Calm mode (the lowest is 6.0 to 1 in Calm mode, against a floor of 4.5), and of the focus ring and the field border (3 to 1). It does not check the glass panel and the name pills over the sky, which the owner cut on Nov 11, so text over a bright part of the picture is not measured, and the picture's own colours are not in it. A colour written in the CSS that is not one of the variables fails the test, but a new ground that is not in the list is not found.

### 150. The keyboard and screen reader pass is read from the code, and the phone layout from one browser

The names, landmarks, heading order, Tab order, live regions and target sizes are tested on the built HTML and on a fake document (`ui/test/access.test.mjs`), and the owner checks panel was measured at 390 by 844 in headless Chromium (no sideways scroll, no control under 24 pixels). No screen reader was run: how NVDA, VoiceOver or TalkBack read the hidden file input, the live regions, the picture's text alternative and a panel that opens by script is not known (step 1.12 of the interface check asks the owner). The station panel on a phone is a sheet at the bottom of the first screen (the picture area), not of the whole window. The frame rate check and the by-hand pass of the finished scene wait for UI.7.

## Layer 12: the High tier of the public site (found while building UI.7)

### 151. High is checked only in software drawing, and its frame rate is unknown

Every browser run of High was in headless Chromium with SwiftShader, which draws on the processor: High drew there, and the fallback, the switch and the wildlife worked, but a drag in High timed out and a frame took seconds. That says nothing about a real GPU. The automatic rule offers High only on a fast network, 8 or more cores, 8 GB or more where the browser says, a large screen, no reduced motion and a hardware renderer, so a visitor with a weak GPU and strong numbers can still be given High. Their way back is the switch, which keeps Standard in the address. Slow frames step the detail down inside High as in Standard (a lower pixel ratio, then no bloom, and less grass), but nothing steps down from High to Standard by itself (UI.8 in tasks.md, not built, KNOWN-LIMITS 156).

### 152. High is about 4.7 MB of photographs, and the 15 s limit is one number for every network

The five photographs are 4.72 MB (JPEG does not compress further) and the High code 10 KB compressed, on top of Standard. The rule offers High only on a reported 4g network of 10 Mbit/s or more, but that is the browser's estimate. A visitor who chose High on a slow network waits up to 15 s for it and then gets Standard with the words saying why; the files that arrived late are not used, and the next visit downloads them again unless the browser cached them. The limit is not tuned to the network.

### 153. The antelope is drawn three times life size, and is clear of trees only for the default view

The antelope stands on a crest about 130 m from the default camera, where a real impala would be a speck of about 7 pixels (a back about 7 pixels high at 1440 by 750). The owner asked for it to show, so the model (a real impala) is drawn `ANTELOPE_SCALE` = 3 times larger: a back about 21 pixels high and a body about 34 pixels long in the default view, a shoulder height of about 2.5 m against 0.85 m for the animal. Nothing near it gives a size to compare with, so it reads as an antelope, but it is not the size of one. Its keep out reach, its sight line and its speed (1 m a second, 8 pixels a second at that distance) are all in the drawn size. The High forest leaves out every young tree that would stand between the default overview camera and the antelope's path (`blocksAntelope`), and every tree in the line of each station's view (`inStationView`). A camera that the visitor drags elsewhere can see the antelope behind a tree, or close up, where it is plainly too large, or not at all. The birds fly under the top bar of the default view at 1440 by 750 only; at other sizes they may be behind it.

### 154. The photographs are of other places, and High still looks made in parts

The grass, soil and rock photographs are CC0 from Poly Haven and are not of Laikipia; the shaders tint them towards the Standard palette. Up close the ground and the rocks read as real surfaces, but the shepherd, the animals and the trees are still shapes made from code: the shuka is a lathe with folds, the coats are smooth shells, the tree crowns are lumps, and the far forest is the Standard forest. The screenshots in the pull request show where.

### 155. A High that fails after it is on is not caught

The fallback covers a High that cannot load its code, cannot load a photograph, throws while it is built, or is too slow. A failure after High is on (a shader that does not compile on a given GPU, a lost context) shows as whatever the browser does with it: three.js logs the shader error and the object is not drawn. A lost context goes through the Standard path (List, with the words). No test or browser run here had a shader fail to compile.

### 156. High steps down to Standard by itself only on frame times, once, and it was tried on fake frames

When High is drawn and a window of 20 frames averages more than 34 ms, the page removes High, shows one notice and stays Standard (UI.8). The detail ladder (the pixel ratio, then the bloom and the multisampling) still works inside a tier. What this does not do is described in the limits part of UI.8; the points that matter here:

- It measures frame times while the picture moves, so a device that is slow only at rest, or only at the first frame, is not caught, and one hitch in a fast run is not a weak machine.
- It was tested with fake frame times and a fake page only, not in a real browser, and nothing here says where a real integrated GPU lands against the 34 ms line.
- It is once per session. After it, the visitor's own click on the switch is the only way back to High, and a new step down needs a new slow window.
- A forced detail mode (`#detail=high` or `#detail=low`) is kept, so a visitor who forces one never steps down.

## Layer 13: elections (found while building L13.1)

### 160. `review_by` depends on the owner renewing honestly, and a rule with none never lapses

A Yes rule runs out only if it has a `review_by` date. A rule with no date, or a date the owner moves forward without looking, stays in force. `umwayi rules due` lists what needs a look, but nothing makes the owner run it, and a date more than 366 days ahead is only flagged as `far`, not refused (L13-Q10). The owner may put `review_by` in `rules.yaml` only after the version with elections is installed: older code calls it an unknown field and every check gives Ask me first.

### 161. A clock set far ahead lapses every dated rule, and the election clock never goes back

The date of a check is the latest of the system date, `--date` and the newest logbook date. A system clock set far ahead, or one entry with a far date, makes every dated Yes rule give Ask me first until the owner edits the dates; that is a safe error, not a Yes. A clock set back changes nothing, because the newest logbook date still counts. If the logbook cannot be read, only the system date and `--date` are used, and the entry of that check cannot be written either, so no Yes comes out.

## Layer 13: reversal (found while building L13.2, written in L13.4)

### 162. A reopen links a hash, so it needs the hash chain, and an older entry cannot be linked

`umwayi decision reopen` names the old entry by its `Chain` value. A logbook whose chain has not started cannot be reopened (the owner starts it once with `umwayi logbook seal --chain`), and a decision closed before the chain started has no hash to link, so it is refused. A decision that was answered or closed by hand in `queue.md`, with no closing entry in the logbook, is refused too, and so is a `queue.md` row that was deleted by hand after a reopen: the row is not made again. Only the newest closing entry of a decision can be linked. The link proves which entry the owner meant; it does not prove the entry was wise, and a process of the same user that can write a well formed chained entry can write a reopen that nobody asked for (item 135 again).

### 163. The revisit condition is the owner's words, and nothing watches for it

`--revisit-if` keeps one line of text in the logbook entry of the answer, up to 200 characters, or `none`. umwayi shows it again when the decision is reopened and does nothing else with it: it does not check that the condition came true, and it does not remind the owner. An answer from before layer 13 shows `not recorded before layer 13`. A condition in another shape than the fixed one, for example text a person added to an entry, is not read. The text is the owner's, so a vague condition stays vague.

## Layer 10 part 8: OpenCode over ACP, and Muse Spark Open (the OpenCode chat is built and tested with a fake; Muse Spark Open is not built)

Items 180 to 187 were written from the spec (10.R13, PR 44) and were made true to what is built in task 10.51 (Nov 13): each was read against `umwayi/agents.py`, `umwayi/acp.py` and `adapters/opencode/plugin/index.js`. Items 188 and 189 are still the spec's, because Muse Spark Open is not built (10.55 makes them true). Items 190 and 191 come from the real install of 10.42. The tests use a fake `opencode` (10.47), so none of this was seen in a real chat: the owner's check is in `adapters/NOTES-layer10.md`, "The owner's real check of the OpenCode chat (10.51)". Later items for the same chat: 242, 243, 248, 250 and 251. Facts with links: `adapters/NOTES-layer10.md`, "OpenCode V2: the facts checked for the adapter spec".

### 180. umwayi's inline config is the weakest place for a policy, and V2 does not document it

umwayi passes its strict config in `OPENCODE_CONFIG_CONTENT` (`opencode_inline_config()`, the one `OPENCODE_` name the child gets). The V2 source reads that variable and 2.2.7 applied it in 10.42, but no V2 docs page names it, so a release could drop it. In the source, policies from earlier-loaded documents win, and the inline content loads late. So a `provider.use` or `integration.use` statement with `allow` in the global file, a project file, a connected Console workspace or a managed file outranks umwayi's `deny`.

- What protects you: the plugin is named only in the inline config, so if OpenCode ignores it, no canary is written and the chat is refused (exit 2, after at most 30 seconds, nothing of yours sent). Gate check 4 (`managed config`) refuses when a managed config exists, and gate check 5 (`other config`) when a project, home or suspect global config exists. The plugin also raises every `allow` of a permission to `ask`, so the second gate does not rest on the inline `ask` rule alone.
- What it does not protect against: a Console workspace (182), and a config written after the start (181). Whether the inline policies hold in a real chat is the owner's check; the tests see only the bytes of the config and a fake that applies it as the tests say.

### 181. Other config is found by name and by text, and only at the start

Gate check 5 looks for `opencode.json`, `opencode.jsonc` and `.opencode` by name from the workdir up to `/` (the path as given and the real path), for `.opencode` in the home folder, and for `plugins`, `plugin`, `agents` and `agent` entries in the global OpenCode folder (`$XDG_CONFIG_HOME/opencode`, else `~/.config/opencode`). It searches the global `opencode.json(c)` as quoted text for ten fixed keys (`permissions`, `permission`, `policies`, `plugins`, `plugin`, `agents`, `agent`, `experimental`, `enabled_providers`, `disabled_providers`) and refuses a file over 1 MiB unread. It does not run OpenCode's merge, and it reads names, sizes and those words only: a refusal shows a path and a key, never file text. It runs at `agent check` and before every chat, not during one.

- `{file:PATH}` substitution in the global file can pull in keys from a file umwayi never reads.
- A remote `.well-known` config from a connected integration is not seen.
- OpenCode reloads a changed config during a chat. An AI helper that writes `.opencode/opencode.json` in the workdir could add a plugin or a policy after the check. The starter rules (`oc-no-guard-edits`, `oc-no-guard-shell`) say No to edits and shell commands that name `opencode.json`, `.opencode`, `rules.yaml`, `LOGBOOK.md` and `.umwayi`, but they match plain text, and a shell command can be written to get past a text match. They are only in force if the owner's `rules.yaml` has them (the repo `rules.yaml` does).

### 182. A connected Console workspace or a saved account is invisible

Saved accounts live in OpenCode's database, which umwayi does not read. A connected Console workspace delivers policies that rank right below managed ones, so it can allow what umwayi denies. A ChatGPT sign-in and a saved OpenAI API-key account are both `openai`. umwayi allows only the connected-account form `openai#*`, but whether an API-key account also takes that form was not confirmed.

### 183. The permission request does not say what OpenCode's rules matched

An OpenCode `toolCall` carries the tool's `name`, `kind`, `title` and `rawInput`, not the permission's action and resources. umwayi answers by `kind` and `tool` only, as for Kiro and Claude Code. A tool name is sent to the rules only if it is a letter followed by up to 39 letters, digits, `_` or `-`; any other name (one with `:` or `.`, or over 40 characters) is left out, so its rules see only `kind`. An MCP name such as `mcp__github__create_issue` passes that test and is sent. When OpenCode has no tool for a request, `name` is absent and the answer is Ask me first at most (248).

### 184. The first gate is JavaScript inside OpenCode

The plugin is umwayi's only JavaScript in a gate. It runs in the `opencode` binary's own runtime, Bun 1.4.4 on 2.2.7, where `node:child_process` `spawnSync` and `node:fs` worked (10.42 and the smoke test of 10.45); the tests run it under `node`, not Bun, so a difference between the two is not caught by them. It starts one Python process per tool call, so every call waits for `umwayi check` (it gives up and stops the call after 10 s). It works only while OpenCode keeps calling `execute.before` for every tool and lets a throw stop the call. The spec's reading of the source (not seen on a real install) is that built-in plugins cannot be turned off and that the order of the `evaluate` hooks is not documented, so a later hook could lower umwayi's `ask` back to `allow`; the first gate still runs, and no test can show the order.

### 185. One tool call can write two logbook entries and ask twice

The plugin's check writes one `umwayi check` entry. The permission request that follows writes another (10.49 counts one entry per check). With rules that say Yes in the first gate but have no `acp_permission` rule for OpenCode, the owner is still asked at the permission request: no matching rule is Ask me first. The starter rules cover the common cases. The logbook keeps no action JSON, so an entry does not say which of the two gates wrote it.

### 186. The canary token and the inline config are in OpenCode's environment

`OPENCODE_CONFIG_CONTENT` holds the hook command, the canary path and the token, and it is in the environment of the `opencode` process. Whether a shell command OpenCode runs inherits it was not tested on a real install; assume it does. An AI helper that can read it could write the canary file itself (the plugin creates it with `O_EXCL`, and umwayi accepts a regular file holding exactly the token). The canary is checked before the first prompt, before the model has run any tool, so this matters only if OpenCode ran a tool before then. The same was accepted for the Claude Code canary (7b). The folder is removed when the chat ends, and a new folder and token are made for every start.

### 187. OpenCode changes fast, and the version is read as text

There were 46 stable 2.x releases between Sep 11 and Nov 10 2026, and several facts the design uses are from the source, not the docs. The version check takes the first `N.N.N` in the first 4096 bytes of `opencode --version` (on 2.2.7 the whole output is `opencode v2.2.7`; a 1.x or older than 2.2.3 is refused) and compares it with 2.2.3. Only 2.2.7 was run (10.42); 2.2.3 to 2.2.6 are allowed but were not seen, and no version is capped from above. A newer release may rename a hook or change the config order. The canary and the gate checks fail closed when that happens, but they cannot catch a change that keeps the names and loosens the behaviour. The real `--version` output is still to be recorded in the owner's check.

### 188. Muse Spark Open: the local server is trusted as it is

umwayi checks that `base_url` is a loopback or private address, not what is behind it. It does not check that the served model really is Muse Spark Open. Plain `http` to a private address sends prompts and code across the owner's network unencrypted (MS7). The licence was read only through summaries; the owner reads `LICENSE.md` before the notice is added (MS4).

### 189. Muse Spark Open: free means local only, on large hardware

No free hosted route was confirmed on Nov 9 and none was looked for again on Nov 11. The local route needs about 300 GB of memory or more. The V2 field names for tool calls and settings on a custom provider are not confirmed, so the route stays refused until a real install confirms them (10.52).

### 190. Code Mode runs JavaScript whose inner tools ask no permission

OpenCode's `execute` tool (Code Mode) runs JavaScript that can call `fetch` and OpenCode's own tools, such as `worktree_create`, `worktree_remove` and `session_move` (seen on 2.2.7 in 10.42). `execute` itself asks no permission, and neither do the inner tools.

- The first gate sees `execute` and each inner tool under its own name (`opencode_worktree_list`). With the starter rules (Ask me first), the plugin throws and they do not run.
- A rule that says Yes to `tool_execute` lets the model run any JavaScript that the inner tools and `fetch` allow. A `fetch` then asks as the `execute` tool call: the owner sees the code, not the URL, and the rules see only `kind: other`.
- No setting to turn Code Mode off was found (OC15).

### 191. OpenCode downloads ripgrep from the network on its own

On its first use in a fresh home folder, OpenCode 2.2.7 fetched `ripgrep` from the network and saved it as `bin/rg` under its cache folder (`~/.cache/opencode/bin/rg`), seen in 10.42. This is network access by OpenCode itself, and it is outside umwayi's control.

- umwayi cannot stop it or see it. It happens inside the `opencode` process, before or apart from any tool call, so neither the plugin nor a permission request is involved, and nothing about it reaches the logbook.
- The policies in umwayi's inline config cover providers and integrations (`provider.use`, `integration.use`). They do not cover this download.
- What would fix it later: a cache folder with `rg` already in place, inside a private `HOME` that umwayi gives OpenCode, so there is nothing to fetch; or a network sandbox around OpenCode, after Dec 3.

## Layer 13: courts and the rules change log (found while building L13.3)

### 192. Petition limits stop a flood, not a patient helper

A helper name is a label the helper gives itself, so the per helper limits are bounded only by the totals (10 open, 10 a day). A refused petition writes nothing, so a flood leaves no trace in the logbook. The day of the daily limits is the date of the entry: a helper that passes a later `--date` gets a new day, and the logbook dates then move forward for every command. The reason is untrusted text in `queue.md` that an owner, or an AI helper that reads the queue, can still take as an order.

### 193. The rules change log shows a weakening and does not hold it

A rule weakened by an edit (`no-money` from no to yes) is used at the next check, after its entry is written. The entry makes it visible and dated; it does not stop it (L13-Q11). A process of the same user can also write a well formed `umwayi rules` entry with the new hash before the check, so the change is not listed (item 135 again).

### 194. Only ids, verdicts and review dates are listed

A change of a rule's matchers, title, text or cause shows as `no rule changed` with a new SHA-256. A No rule whose matchers were narrowed to match nothing is a weakening that the entry does not name (L13-Q20). Compare the file with an older copy (for example git) to see what changed.

### 195. A dry run neither logs a rules change nor falls back

`umwayi check --no-log` writes nothing, so changed rules are not logged by it and its answer comes from the new rules as they are (L13-Q19). A dry run approves nothing in umwayi, but a script that treats its Yes as a permission would use rules that are not logged yet.

## Layer 13: graded autonomy (found while building L13.5)

### 166. A process of the same user can write well formed, chained score inputs

The record is chained and read line by line in fixed shapes, so a hand edit, a deleted entry, a forged line or an unchained entry makes the whole record invalid and nothing moves. A process that runs as the owner can still call the same append umwayi uses and add well formed `umwayi autonomy record` entries, chained and recorded like the owner's own. Graded autonomy would then move on a record the owner did not write. This is item 135 again: nothing here protects against a process of the same user. The anchor of the chain (`umwayi logbook anchor`, kept outside the machine) shows that entries were added, not who added them.

### 167. The score is a statistic of the past, and a class that is too wide mixes histories

The score counts what the owner did with earlier proposals of one class. It cannot see that today's action differs from the last eighty, that the context changed, or that one rule's matchers catch more than the owner meant. A class is only as narrow as the matchers of the rules that name it; `umwayi autonomy status` shows the counts, so a class that grew is visible, not prevented.

### 168. Reversibility and cost are the owner's declaration

`reversible` and `cost_uu` are written by the owner in the rule. umwayi does not check that an action of the class can really be undone or what it really costs. A rule that says `reversible: true` for something that cannot be undone lets the score move it. The never list keeps money, publishing, an install, a spending approval and the start or permission of an agent out, by action type only.

### 169. Careless approving builds a high score

The owner's record is the input. Approving without a look counts as approved as proposed, and the score rises. The bound is cautious (a lower bound, z 2.58 suggested, a revert weighs 3 and starts a cooldown), and nothing here checks whether the owner's record is wise.

### 170. The moves of one day are capped, but a wrong move is still a wrong move

`max_moves_per_day` caps the moves of one class on one logbook day, and a `rejected` or `reverted` outcome stops the class for the cooldown. A move that was wrong has still happened: turning graded autonomy off takes effect at the next check and undoes nothing. The owner records `reverted`, which holds the class for the cooldown and lowers its score. A move is also made only in a check that logs; a script that reads the answer of a dry run never sees a move.

## Local backend (W6): `umwayi serve` (built Nov 12 in W6.1 to W6.6; the page client W6.9 and the chat and intake routes are not built)

These are the limits of [serve.md](serve.md). Items 196 to 212 were written before any code (W6.0 pull request) and are confirmed or corrected by the build (W6.1 to W6.6, Nov 12); items 233 to 236 are new from the build. Items about the chat (206, 207, 209, 211) and the page (197) describe parts that are not built yet. Numbers are never reused.

### 196. Whoever has the token is the owner, as far as the backend can tell

The token is checked, not the person. A process of the same user that learns it (from the terminal scrollback where it was shown once, the clipboard, a shell history, a screen capture) can send any request the table allows. In a chat that is at most a reject of an Ask me first (item 211); the page cannot approve one. The raw token is never on disk and never in a child's environment, and the example rules keep an AI helper from `umwayi serve` and from the token file, but those rules match text (item 12). The same kind of limit as items 1 and 15.

### 197. A script that runs inside the page can use the token

The page holds the token in memory, so any script that runs in the page can send requests with it. What stands in the way is that the page sets all text as text, loads no script from outside, has a Content-Security-Policy, and is tested for it. That is a list of checks, not a proof, and a flaw in the page's own code or in a package it bundles would defeat it.

### 198. The port is open to every user of the machine

127.0.0.1 is shared. Another user of a multi-user machine can connect, send requests and try tokens (5 failures a minute, then 429, and a 256 bit token). They cannot do anything without the token, but they can use up request slots (item 199). A Unix socket with file permissions would stop that and a browser cannot use one.

### 199. Any local process can crowd out the owner

The server handles 16 requests at once and answers the 17th with 503 without reading it. A process that holds 16 connections open for the 10 second deadline, over and over, keeps the owner's page waiting. Nothing identifies the caller on loopback, so nothing can tell it apart.

### 200. A request changes the real files, exactly as the command line does

The queue, the kill switch and (later) a chat are real. A wrong click in the page is a wrong command. The rules check adds Ask me first by default, but a Yes rule written for `serve_request` by type alone says Yes to every route of its class. The page shows the route and the words, and the owner writes the rules.

### 201. Each request adds logbook entries, and each append reads the whole logbook

A read adds two entries (the rules check and the request), a write up to three. Item 4 applies: every append reads and hashes the whole file. Requests with no valid token, and requests over the rate, are counted in one summary entry a minute, so a flood cannot add an entry each, but a long session of authenticated use grows the file. **Measured at the build (Nov 12, the in-process tests, one machine):** a read costs about 10 ms while the logbook is under 600 entries (180 KB) and about 28 ms between 600 and 1200 entries (360 KB), because each of its two appends reads and hashes the whole file; one request pair adds about 600 bytes. A thousand requests a day would add 0.6 MB a day. The owner approved logging every request on Nov 12 and asked for this volume to be looked at again after the build (W6-Q10); the numbers are for that look.

### 202. No TLS on loopback

The token and the responses travel as plain HTTP on 127.0.0.1. A user who can read loopback traffic (root, or a process with packet capture rights) sees them, and could replay the token until it expires or is rotated. Such a user can usually do more than that already. A certificate for 127.0.0.1 needs a local certificate authority, which W6 does not build.

### 203. A tunnel that rewrites `Host` can carry reads

The gate refuses any `Host` that is not `127.0.0.1:PORT`, which stops a tunnel or reverse proxy that passes the public name through. A tunnel that rewrites `Host` to the local address, and a client that has the token, can send `GET` requests, which need no `Origin`; a `POST` or `DELETE` from a remote page carries the page's own origin and is refused. The docs say never to carry the port out. Nothing in umwayi can detect a tunnel.

### 204. The page and its fingerprint sit in the same folder

`GET /` serves the built page only if its SHA-256 matches `ui/dist/build.json`. Someone who can write one can write the other. This is item 3 again (a record next to the file it protects), and the owner's build is the only source of both.

### 205. Browser behaviour comes from documentation

How a browser sets `Origin` and the fetch metadata headers for `http://127.0.0.1`, what it does with a private network request from a public page, and how it treats `frame-ancestors` were read, not tried. The server relies on the token, the exact `Host` and the exact `Origin` on `POST` and `DELETE`, and checks the other headers only when present. The by-hand pass (W6.10) uses one headless Chromium; Firefox, Safari, a real phone browser and an extension that rewrites headers are not tested ([NOTES-w6.md](../adapters/NOTES-w6.md)).

### 206. A web chat holds the run lock

One run at a time for the root, so while a chat started from the page is open (up to its 10 minute idle stop), a scheduled job, `umwayi run` or a command line chat gets the lock's answer (Ask me first, exit 3).

### 207. Only ACP chats work over the web

An agent with `transport: cli` needs the owner's terminal and is refused. The limits of items 52 and 53 apply to Kiro (the hook may not run in an ACP session, and permission requests are advisory), and OpenCode waits for task 10.48.

### 208. "Clear" in the intake step is a checklist, not understanding

The first intake slice asks fixed questions and has a pure function judge that each has an answer of reasonable length. A long, vague answer passes. The owner's commit, which shows the exact title and recommendation first, is the real check.

### 209. A server killed with SIGKILL leaves a reservation open

Ctrl-C and SIGTERM stop each chat and settle its budget before the process exits. SIGKILL cannot be caught, so a live chat's reservation stays open until the owner runs `umwayi budget settle-lost`, as for a command line run (item 36).

### 210. Dates use the system date

A token's expiry and the logbook date come from the system date (taken with the newest logbook date, so a clock set back does not revive an expired token or make an old one valid). A clock set far forward expires the token early, which is the safe direction. The rate windows use a monotonic clock.

### 211. The page can only reject an Ask me first of a chat; approvals are at the terminal

By the owner's answer of Nov 12 (W6-Q12), a request from the page can answer an Ask me first of a chat with `reject_once` and nothing else. A holder of the token can therefore stop an AI helper's tool call and cannot allow one, and a stolen token cannot approve. The approval is made at the terminal where `umwayi serve` runs (W6-Q28, answered Nov 12: at the console of `umwayi serve`, with the prompt `Allow once? [y/N]`; with no terminal attached the request is rejected); a process of the same user that can type into that terminal, or an AI helper that can read it, is the same limit as items 1 and 15. A holder of the token can also deny every Ask me first, which makes a chat unusable until a Yes rule exists (a nuisance, not a way in). Allowing from the page waits until the page's threat model has been tested by hand and the owner approves.

### 212. Login for a deployed interface is not built (W7)

By the owner's answer of Nov 12 (W6-Q22), W7 version 1 is login plus the public site with sample data, and does not control a local backend. A relay, or any way for a deployed page to reach a local backend, is decided after Dec 3 and nothing of it is built. Any of them would be a second door with its own limits, an outbound network import in the core, and a third party in the path of the owner's data. The spec only fixes what they may not do: open the local backend to the internet, or relax a check of W6.

## Goal orchestration (W9): `umwayi goal` (known from the spec, Nov 12; nothing is built)

### 213. The owner commands trust a terminal

`goal approve`, `answer` and `merged` refuse unless standard input and output are terminals, and the example rules of the three adapters deny an AI helper from running them. A process of the same user that opens a pseudo terminal, or an AI helper whose command the rules text match misses (item 12), can still run them. This is the same limit as items 1 and 15: nothing proves the person typing is the owner.

### 214. The tester is an AI helper, and a pass is a claim

The tester says pass, fail or unclear for each acceptance check, with a line of evidence. umwayi checks that every check has an answer and that the answer carries the nonce of the run, and cannot check that the tester looked. A tester on the same platform and model as the builder can share its blind spots, and a tester can be talked into printing a pass by text in the repo. The owner's review before the merge is the real check.

### 215. The files a task may touch are checked after the run

During a run the gate is `rules.yaml`, as for every run, and it knows nothing of the packet. The scope check compares the branch with its base afterwards. A builder that changes a file outside its packet is found and failed, but it did change it, on its own branch in its own worktree. Damage outside the checkout is for the rules to stop. A rules overlay per task is W9.16.

### 216. Error recognition is a list of line markers

On a `cli` run umwayi sees only the lines the AI helper prints. An error is a line that starts with one of nine markers, and two identical signatures in a row stop the run. A builder that varies its error text, or prints none, escapes that rule and is caught only by 30 minutes without a change of the work tree.

### 217. Progress is a changed work tree, and a tree can be changed for nothing

A builder that rewrites a file back and forth counts as making progress, until the agent's own `timeout_minutes`, the budget cap or the owner stops it. Output alone is not progress, so a silent builder that is working only by thinking, for more than 30 minutes, is stopped too.

### 218. Cost is attributed by a window of the ledger

The supervisor gives each child a run id and counts that run. When the ledger holds no reservation under the id, it counts the runs of that agent that appeared between its two readings, so a run of the same agent that another process started in that window (a scheduled job) is counted in the task. That over-counts, so the cap is smaller, never larger.

### 219. A deadline is enforced when a command next runs

There is no daemon. A deadline that passed while no `umwayi goal` command ran is already No (an answer after it is refused), but the denial is written to the logbook when the next command runs, with the deadline's own time. Between the two, the queue row is still open.

### 220. A merge is seen only on the local `main`

umwayi never fetches or pulls. A merge on the remote is not seen until the owner updates the local `main`. The `stale` check of a start has the same limit: it compares `main` with the remote-tracking ref `origin/main`, which is as old as the owner's last fetch. A squash or rebase merge leaves the branch tip off `main`, so it is not seen either, and the owner declares it with `goal merged G T --commit SHA` (checked only to be on `main`).

### 221. `git` is trusted

umwayi starts `git` by a fixed argument list with the hooks path, the file monitor, the global config and external diff turned off. A filter driver or other program named in the repository's own config can still run. Its three writes are `git worktree add` (with a new branch, or detached for the plan) and `git worktree remove`, without force. They change the repository's metadata (a branch and a worktree entry) and never the owner's working copy.

### 222. The shared docs are stale until rebuilt, and the status paragraph stays by hand

After a task merges, `docs/status-log.md` and `docs/KNOWN-LIMITS.md` do not change until `umwayi goal docs build` runs (the last step of a goal). In between, `docs check` and `status` say so. The hand-written head of the status log (the "Status" paragraphs) is not generated and is edited by the owner, so it can still conflict. Two rebuilds started at once conflict, and the second is redone.

### 223. A model word is checked for shape, not for being honored

umwayi checks `^[A-Za-z0-9._:/-]{1,64}$` and the five effort words, and passes them to the platform's own flag. Whether the platform accepts the model, and whether a level is supported by that model, is the platform's answer, and an unsupported value shows as a failed builder (adapters/NOTES-w9.md). The UU of an unknown model is the worst case of the governor (items 111 and 121).

### 224. The event log is not tamper evident

Each line has a CRC to find a torn or garbled line. A process of the same user can rewrite a log with a matching CRC. The logbook (chained once the owner starts the chain) is the record of every state; if the event log and the logbook disagree, the logbook wins.

### 225. One goal, one task, and the owner is the wait

One goal runs per root and one task at a time, and the next task waits for the owner's merge. A goal of five tasks needs five runs and five merges. This is the cost of "the owner merges". Working ahead needs the overlap rule of W9.12 (`--ahead N`); the worktree per task is already core.

### 226. OpenCode is not a builder yet

An OpenCode agent is refused by `agent run` today, and its chat is task 10.48. Until a non-interactive ACP run exists (W9.13), a goal uses Claude Code and Kiro. An effort for an OpenCode agent is refused until a flag is confirmed on a real install.

### 227. The plan's quality and the AI helpers' reading are not judged

The checks on a packet are character rules: lengths, one line, files that exist. They cannot tell a good split from a bad one, or a vague acceptance check from a sharp one; the owner reads the plan before approving it. Text in the repo that the guide, builder or tester reads can steer it (prompt injection). The nonce only stops a forged result line left in the repo; it does not stop a helper that is persuaded, and a Claude Code run shows its prompt, nonce included, in the process list to the same user (item 35).

### 228. A killed supervisor leaves a child

SIGKILL or a power loss while `goal run` works leaves the task `running` with no supervisor; the next command marks it `stopped` (`supervisor`). The child `agent run` is in its own session and ends by itself at its timeout, or by the kill switch, and until then it holds the run lock, so the next start gets `busy`. The task's worktree stays (item 230). Its reservation is settled by `umwayi budget settle-lost` if it was killed too (item 36).

### 229. Each worktree is a full checkout and uses disk

Each task's worktree holds every tracked file of its base, and the plan's does too until the plan is decided, so each live worktree costs the size of the tracked tree plus whatever the helper builds in it. A start is refused as `leftover` at eight worktrees in the root, and `status` lists the disk used by each leftover (counted only for listed worktrees, up to 10 000 files). umwayi does not check the free space of the disk, so a large repository or a build that fills a worktree can still fill it.

### 230. Leftover worktrees stay until removed

A failed, stopped, needs-owner or in-review task keeps its worktree, and a crash can leave one. umwayi removes a worktree only after the owner's merged (and an unused one it made itself), never with force, so a worktree that git refuses to remove stays. The next start for that task, and any start once eight exist, is refused as `leftover` until the owner removes the worktrees with `git worktree remove`. umwayi never deletes a branch, so the branches stay too.

### 231. Untracked and ignored files are not in a worktree

`node_modules`, build folders, caches, `.env`, local config and any file the owner did not commit are neither copied nor linked into a worktree. A helper that needs them has to make them, which costs time and disk and may need the network (a package install is the helper's own act under the rules). A gate check that needs an untracked file, for example a Kiro hook file that was never committed, fails and the task is `needs owner` with the reason `config`.

### 232. Worktrees share the repository's metadata

A linked worktree shares objects, refs and config with the root repository. A helper that can run git write commands in its worktree can change refs or config of the shared repository (a branch, a tag, a hook path; umwayi turns the hooks path off only for its own git calls). The gate (`rules.yaml`, which should say Ask me first for git writes) is what stops that. The scope check looks only at the files of the task branch, not at other refs.

## Local backend (W6), items from the build (233 to 236)

### 233. Requests run one at a time, on the main thread

A logbook write holds the termination signals off and can only run in the main thread (`logbook._held_off`), so the handler threads of `umwayi serve` do the reading and the gate and hand every request that may write to the main thread, which runs them one after another. A read waits behind a write, and a slow command (an agent check starts programs) delays the next request for as long as it runs. A write that has not started within 5 seconds is answered `busy`. Relaxing the rule in the logbook would change crash safety code and is not done here.

### 234. A locked-out caller with a token of the right shape is still compared

After 5 failed token checks in a minute, failures are answered 429 (`rate`) for the next minute. A token of the wrong shape is refused without a comparison, but one of the right shape is compared with the stored digest, because a valid token must never be slowed by someone else's failures (W6.R5.2, W6.R16.1). The comparison is a constant-time compare of two SHA-256 digests, and a guess still has 256 bits to find.

### 235. With a broken logbook the page can read only the status

A request is rules-checked and the check is logged before the route runs, so when the logbook cannot be written (a hand edit, a failed tamper check) every request but `GET /v1/status` and the page is answered `logbook` (exit-equivalent 2) and the server goes into the degraded state. The page cannot show the owner what is wrong with the logbook; `umwayi logbook verify` at the terminal says. `snapshot` and `logbook.verify` therefore cannot give `refused` (1) on a broken logbook, which the table of the design had.

### 236. The reader strips the whitespace around a header value

The server's own reader takes the bytes on the wire and cuts spaces and tabs from both ends of a header value, as HTTP says. The pure gate sees the cut value, so `Host: 127.0.0.1:PORT ` with a trailing space is accepted. Everything else the gate refuses is refused as it arrived: a fold, a bare line feed, a space before the colon, a duplicate.

## Layer 12: the phone layout (found while building W1)

### 237. The phone layout is checked in one emulated browser, not on a device

The overlap, sideways and touch size checks (`ui/test/phone.test.mjs`, `site/test/phone.test.mjs`) run in headless Chromium 158 with the phone sizes 375 by 667, 390 by 844, 412 by 915 and 360 by 640 and the same four on their side, with touch and a mobile viewport emulated and the pixel ratio at 1. No real phone, real touch, real GPU, Safari (iOS) or Firefox (Android) was used. Fonts are those of the machine, and they matter: on GitHub's runner one Chrome version (157) put the name of the selected feature a few pixels over the station panel at 640 by 360 where Chrome 156 and the headless shell used here (158) did not, so the page now moves that name out of the panel's way and a test forces the case, but another font could find another near miss. a phone with wider system fonts or a larger text size setting can wrap a button label onto more lines, which the layout allows (the bar is in the page and grows) but no test measured. A layout that fits in the emulation can still differ on a device with a notch, a rounded corner or a browser bar that changes the height while scrolling (the first screen uses `100svh`, the smallest height).

### 238. The phone tests need a Chromium and skip without one

`ui/tools/browser.mjs` finds Google Chrome, Chromium or a Playwright headless shell on PATH or in `~/.cache/ms-playwright`, or the file named by `UMWAYI_BROWSER`. With none, the four phone tests report as skipped and print the steps for the check by hand, so a machine without a browser sees a green run that did not look at the layout. `UMWAYI_REQUIRE_BROWSER=1` makes a missing browser a failure. The CI workflow was not changed (it is outside `ui/` and `site/`); the runner image normally has Chrome, and whether the tests ran there is read from the "skipped" count of the Node step. The tests add about 50 seconds to `ui/` and 60 to `site/` (the site is also built and served on 127.0.0.1).

### 239. On a phone the top bar scrolls away with the page, and the Standard first screen is shorter

Below 700 pixels wide, on a touch screen and in a window under 520 pixels high the top bar is part of the page instead of floating over it, so it can never cover the title. The cost is that the View switch, Owner checks and Calm mode are not on screen once the visitor has scrolled down; there is no sticky bar. On an upright phone the bar is two rows (116 pixels), so the picture is shorter than before (at 360 by 640 about 440 pixels instead of 470) and the strip below shows a heading instead of its first row. The camera still picks its narrow framing (picture taller than wide; the hero has a minimum height of 120 per cent of the width for that reason). Wide screens with a mouse keep the floating bar: the screenshots at 1440 by 900 and 1024 by 768 are the same bytes as on main.

### 240. The tick box is drawn by the page on touch screens

To give the owner checks a 44 pixel target without making the box big, `appearance: none` and a drawn 24 pixel box are used below 700 pixels and on touch screens (a ticked box is filled, with an inner ring). It was seen in one browser; a browser that ignores `appearance` on a checkbox shows its own box inside a 44 pixel area. The tick box itself is the target, with negative margins to keep the text column wide, so on a 360 pixel screen it overlaps the padding of its neighbours, which holds nothing to touch.

### 241. Two phone rules use `:has()`, and a short window gets the side card

While a station panel is open the "sample" tag is hidden with `:has()` (Chrome 105, Safari 15.4, Firefox 121 and later); in an older browser the tag stays visible behind the panel's glass. In a window under 520 pixels high, which includes every phone on its side, the station panel is a card at the right (at most 360 pixels, 48 per cent of the width) and the title and promise are narrowed to what is left, so on a 667 pixel wide screen the promise wraps to about five lines. The side card scrolls inside itself; nothing was done for a window that is both narrow and short beyond the same rules.

## OpenCode chat start (part 8), items from the build (242 and 243)

### 242. An error that mentions "auth" is shown as a sign-in request

In an OpenCode chat, an error answer to `initialize`, `session/new` or `session/prompt` whose code is -32000 or whose message contains the letters "auth" in any case ends the chat with "Run opencode auth login first, then try again." The same text test is used for the Kiro chat. An error that merely contains a word such as "author" or "authority" gets this line too, and the real cause is only in what OpenCode wrote to its own stderr. Nothing is sent after the error and the chat ends with exit 2, so the cost is a wrong hint, not a wrong action. Not seen on a real OpenCode: only the fake answers `auth_required` (10.47).

### 243. The model must be reported as exactly the agent's model

The chat start compares the `currentValue` of the `model` config option in the `session/new` answer with the agent's `model`, as text, with no case folding or trimming. 10.42 saw OpenCode 2.2.7 replace a model it could not find with one from its own catalogue and report that, which is what the check is for. If a later version reports the same model under another spelling (an alias, a variant suffix), the chat is refused with exit 2 before the first prompt: safe, but the owner has to write the model as OpenCode reports it. Only the fake and the one 10.42 observation stand behind the format `provider/model`; the owner's own run (10.51) is the first test against a real chat.

## CI path filters and shards (W20), items 244 to 246

### 244. What the path filter and the test map cannot see

The decider skips tests only from a map that a scanner builds by reading test code (`tests/test_ci_map.py` keeps it true). The scanner sees a path built from the repository root in the test code, an import of `adapters`, a walk of the whole repository, and the Node equivalents. It does not see a path that a child process reads from its working directory, or one built from data. If a test reads `docs/`, `ui/` or `site/` that way, a change there can skip that test on the pull request. Every route outside `ui/`, `site/`, `docs/`, `README.md`, `PROJECT.md` and `.kiro/` runs the whole Python suite, which limits the gap to those six areas. Inside `umwayi/`, `tests/` and `adapters/` the filter selects nothing: a change there runs the whole Python suite, so `tools/affected_tests.py` also gives you the whole suite for such a change. `affected_tests.py` also depends on an up to date `origin/main`.

### 245. Skipped jobs run on main, not on the pull request

When the plan leaves out a Python version (3.11 and 3.12 for a change that only touches `ui/`, `site/`, `docs/`, `README.md`, `PROJECT.md` or `.kiro/`), a Python test file, or the Node job, that part does not run on the pull request. The `result` check passes and its summary lists the part as NOT RUN. The part runs when the pull request is merged, because a push to main always runs everything on 3.10 to 3.13. A break that only the skipped part would find is therefore found after the merge, not before. Merging is still guarded by `result`, but `result` can only vouch for what was planned.

### 246. The required check names changed

Before W20 the required checks were `tests / test (3.10) (pull_request)` to `tests / test (3.13) (pull_request)`. They no longer exist. The new checks are `tests / plan (pull_request)`, `tests / test (V, shard K/3) (pull_request)` for each planned version V and shard K, `tests / node (pull_request)` (only when planned) and `tests / result (pull_request)`, and the same names with `(push)` on main. The owner changes the branch rule by hand to require `tests / result (pull_request)` only. Until then a branch rule that names the old checks waits for checks that never come. Requiring the shard checks by name would not work either, because a skipped part creates no check. A test file added without an entry in `tools/ci_shards.json` fails `result`.


## Shared docs builder (W9.9), found while building

### 247. Two branches that each run the build give the same number twice

`umwayi goal docs build` writes the number of a new limit into its part file and never changes it later. If two branches each run the build with a new limits part, both parts get the same next number, and the second merge puts two parts with one number in `main`. The build then refuses (exit 2, "a number that another part also has") and writes nothing, so no entry is lost or renumbered silently; a part that was deleted after it had a number is refused the same way, as a gap.

- What protects you today: the design lets one place run the build, the last step of a goal on its own branch (W9-Q10), and a task never runs it. Nothing stops the owner or a task from running it early.
- What it does not protect against: the collision itself. The fix is by hand: delete the `number:` line of the part that merged last and run the build again.
- A later fix: give numbers only on `main` (a step after the merge), or keep a reservation file per number.

## OpenCode chat end to end (part 8, 10.49)

### 248. A request with no `name` is capped after the check, so its entry can say Yes

In an OpenCode chat, a permission request with no `name` (OpenCode had no tool for it) never gets Yes: when the rules answer Yes, umwayi asks the owner instead, as for Ask me first. The cap is applied after the check, so the `umwayi check` entry of that request still names the Yes rule, and the logbook does not say that the owner was asked. A No stays No. A request whose `name` is present is not capped, even when it is not a plain word (a name with `:` or over 40 characters): the rules then see only its kind. An MCP name such as `mcp__x__y` is a plain word and is sent to the rules as `tool`. Only the fake sends a request with no `name`; a real OpenCode was seen to do so only in the source (10.42).

## Page client (W6.9), found while building

### 249. A bad answer or a failed request stops the page until it is reloaded

The page client fails closed. If an answer from `umwayi serve` has the wrong shape or status, or a request fails, the client forgets the token, the panel shows one message and disables its controls, and nothing more is sent until the page is loaded again and the token is pasted again. A server that is stopped and started again therefore needs a reload.

- What protects you today: nothing can be sent after a doubtful answer, and the token is not kept.
- What it does not do: tell a short network fault from tampering, and it has no timeout (no timer in the page, W6.R14.6), so a server that never answers leaves the panel waiting. Stop everything is never held back by a request on its way.
- Not tried in a browser here: the panel was tested against a fake document and the client against the real server from Node. A password manager may still offer to save the token field. The by-hand pass is W6.10.

## OpenCode planted faults and mutation checks (part 8, 10.50)

### 250. The fault runs are manual, and four guards have a twin that hides them

`tests/agents/opencode_mutants.py` plants 153 faults in a copy of the source and reports which tests notice. It is a helper that a person runs (`python -m tests.agents.opencode_mutants`, about 10 minutes with 6 jobs on 8 cores), not part of the test suite or of GitHub CI. The suite checks only that the fault table is still true (`tests/agents/test_opencode_mutants.py`: every edit still matches the source, every mutated file compiles, every named test exists). A later change that loosens the gate in a way the table does not list is not found by it.

- **Four survivors.** Each is a guard whose twin refuses the same case, so removing one alone changes nothing a test can see. B3b: the "is a link" refusal for `index.js` or `hook.py` (the "not a regular file" check refuses a link too, only the wording differs). B3e: `lstat` becoming `stat` in the same check (the real-path check refuses a link whose target has another path). B5l and B5m: the size limit on a global config file is checked from the file's size before the read and again on the text after it (the second only matters if the file grows between the two). Removing both guards of each pair is caught (faults B3x and B5lm), so each pair is tested as a whole. They stay as defence in depth.
- **Not reachable as root.** A plugin folder that can be entered but not listed cannot be made by a test running as root, so that check (fault B3h) is tested by making the listing itself fail, not with a real folder mode.
- **One catch depends on timing.** The test for the last look at the agent's descendants before a clean exit (fault S2) needs the whole chat to end within the one-second watcher interval. On a machine that is much slower the fault could survive that test; the code itself passes either way.
- **Only the fake.** All of this runs against the fake `opencode` and the plugin under `node`. What the real OpenCode does is the owner's check, task 10.51.

## OpenCode docs and the real check (part 8, 10.51)

### 251. OpenCode runs with the owner's own HOME, and its stderr reaches the terminal

umwayi gives an OpenCode chat the allow-listed environment (`opencode_env()`), and `HOME`, `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_CACHE_HOME` and `XDG_STATE_HOME` are on that list, so they are passed through exactly as they are in the shell that started umwayi. umwayi does not make a home folder of its own for OpenCode. The design said it would discard OpenCode's stderr; the code does not: `opencode acp` has its stdin and stdout as the ACP pipes and its stderr is umwayi's, so OpenCode's own error text appears on the owner's terminal.

- **OpenCode writes into the owner's real folders.** It keeps its database, logs and repositories under `~/.local/share/opencode/`, an empty config folder at `~/.config/opencode/`, and the downloaded `ripgrep` at `~/.cache/opencode/bin/rg` (seen in 10.42, in a throwaway home; see 191). In a real chat these are the owner's real folders. Nothing in the gate depends on them being empty, except gate check 5, which refuses a global config folder that holds a plugin or agent entry or a listed key (181).
- **A saved account in that database counts.** An account the owner connected earlier (182) is in the same database. umwayi neither reads it nor hides it.
- **What would change it.** A private `HOME` for OpenCode, with its cache and data inside it, would also give 191 a fix (an `rg` already in place). That is a change to `umwayi/agents.py` and a decision for the owner; nothing here does it.
- **stderr.** What OpenCode prints to stderr is not logged and not filtered, and it is not checked for control characters the way agent text on stdout is. Nothing of it is sent anywhere by umwayi.
- **To check.** What OpenCode wrote in the folders above on the owner's first real run is a line in the owner's check (`adapters/NOTES-layer10.md`).

## Whole-system scenarios and the mutation pass (W6.10), found while building

### 252. The checks of the backend are not a browser test, and the mutation pass is run by hand

The scenarios of `tests/serve/test_scenarios.py` start a real `umwayi serve` and speak the page client's requests, but the client is Python's `http.client` or the real `ui/src/api/client.js` run by Node, not a browser. Node's `fetch` sends no `Origin` and no fetch metadata, so the test driver adds the ones a browser adds to a same-origin request. What a real browser does with the `Host`, `Origin` and `Sec-Fetch-*` headers, the Content-Security-Policy, a password manager or a second page on another port is therefore still read from documentation (item 205), and the by-hand pass (`docs/serve.md`, "The by-hand browser pass") is the owner's and has not been run.

- What protects you today: 96 planted faults in `servegate.py`, `serve.py`, `servetoken.py` and `client.js` (`tests/serve/faults.py`), each applied to a throwaway copy of the tree and tried against only the tests named for it; 93 were caught, and the 3 that were not are shown equivalent in the catalogue. `test_mutation.py` runs the tool on a tree of its own and four real faults in CI.
- What it does not do: the full pass takes about 25 minutes and is not in CI, so a later change to the four files can weaken a test without anything failing until someone runs `python -m tests.serve.mutation`. A planted fault is a text edit that someone thought of; it is not a proof that no other fault exists, and an edit that no longer matches the source is reported as not found and fails `test_mutation.py`, not silently skipped. The faults of W6.R16.10 about a chat (`a chat message logged with its text`, and the kill switch for chats) wait for the chat routes (W4); the kill switch fault is tried on the write routes meanwhile.
- Platform: the loopback scenario reads `/proc/net/tcp` and is skipped where that file is missing; the scenarios that make a logbook that cannot be written use a folder in its place, which works as any user; the Node scenarios are skipped without Node.

## Board status (W16), found while building

### 253. The board status shows the time of the last commit, not of the last push, and it may run out of unauthenticated requests

`tools/board_status.py` reads only the public GitHub API with no token. That keeps it simple and safe, and it has two limits.

- The time is the committer date of the head commit, because the public pull request data has no push time. A commit made long ago and pushed just now (a branch built locally over a long time, for example) can show as a stall when it is not, and a push of nothing new cannot be seen. The stall line is a prompt to look, not proof.
- Without a token GitHub allows 60 requests an hour per address. One run uses 1 request plus 4 or 5 for each open pull request, so ten open pull requests cost about 50 and a few runs in an hour hit the limit. The script then prints the reset time and exits 2; it never shows an old or guessed state.
- Only GitHub check suites count for CI. An old style commit status from another service is not read, and a head commit with no check suite yet shows `ci none`, which is not green.

- What protects you today: every failure prints one line and exits 2, so the guide cannot mistake a failure for a clean board.
- What it does not protect against: a long wait between a commit and its push, a busy board in one hour, a service that reports only as a commit status.
- A later fix: an optional token read from the environment (a decision for the owner, because the script reads no secret today), and the push time from the repository events.

## Concerns record (W19)

### 254. The concerns checker proves the form of the record, not that it is true

`umwayi concerns check` shows that a concerns record is complete and well formed. It cannot tell whether a row is true.

- What protects you today: the record must have exactly one row for each of the 111 numbers, each with one of three answers, a reason that is not empty, a real date, and, for Applies, a regular file that exists inside the repo (no `..`, no absolute path, no link that leads out). Any failure exits 2.
- What it does not protect against: a reason that is wrong or careless, an Applies row that points at a file that has nothing to do with the concept, a file that exists but is empty, a concept marked Not applicable that does apply, and a record that was true once and is now out of date (the date is checked for its form only, not its age). The reason is checked for being present, not for being one sentence.
- A later fix: none planned. A judgment about whether an answer is true stays with the owner. The record is checked only when the owner runs the command; nothing runs it on a schedule.

## Model routing and task log (W19)

### 255. The routing checker proves the form of the table and the log, not that they are true or current

`umwayi routing check` shows that a model routing table or a task log is well formed. It cannot tell whether a row is true.

- What protects you today: every routing row has a known platform, task types from a fixed list, a source that is an https page of the vendor of that platform, real dates, and a `review_by` date that is after the source date, at most 45 days after it and not yet past. Every log row has an allowed outcome and review result, a credits value that is `unknown` or a plain number, and a real date that is not in the future. Any failure exits 2.
- What it does not protect against: a strength that is wrong or out of date (the vendor page is not fetched), a source address that is a real page of the vendor but the wrong one, a model name that does not exist, a task type that does not fit the model, a model or credits value in the log that is wrong, and a review result that does not match what really happened. The model cell of the log is not checked against the table. The starter log says `unknown` for the model and the credits of PRs 66 to 79, because history does not hold them.
- The check can start failing without any change to the file: a row whose `review_by` has passed fails until its page is read again. That is intended.
- The 30 day wait and the 45 day limit are the builder's proposal, not an owner decision. Other OpenCode models are not listed, because the OpenCode page states no strength for them.
- A later fix: none planned. Choosing a model, and judging whether a row is true, stay with the owner. The command runs only when the owner runs it.

## Guidance (W19), found while building

### 256. The guidance check proves a field is there, not that it is true, and only some rules are loaded yet

`umwayi goal guard` runs the enforce rules of `guidance.yaml` against a task record. It is a shape check and a first step, with these limits.

- A field passes if it is a string with something other than white space in it (or, for acceptance checks, a list of such strings). "x" passes. A zero width character passes. The code never judges whether the goal is one good sentence, whether the consequences are real or whether an undo step would work.
- `open_prs` is filled by whoever calls the check. umwayi makes no network call here (steering rule 5), so it does not look at GitHub: a caller that sends an empty list for a task with two open pull requests passes.
- `source_hash` covers the one numbered line of the source file, not the lines that continue it. A change to the continuation of a rule is not seen. A source that is moved to another number or section stops the loader, which is the intended Ask me first.
- A hub entry is only as good as the last `verify`. The loader reads no hub file, so a normal load, `goal guard` and `list` without `--hub` trust the stored hub hash and say nothing about the real file; `list` shows such an entry as unverified. The hash is of the whole hub file, so it says that the file changed, not which rule, and a changed hub file makes every entry of that file mismatch together. The hashes were taken from a local hub clone at hub commit 658a799 that may be behind the real hub, so the first `verify` may report a mismatch, which is correct. Nothing checks that the rule number exists in the hub file or says what the entry's text says; the text is our own words.
- `guidance.yaml` holds nine entries: four enforce, four advise and one owner. The brief asked for six advise and three owner examples, the owner named four and one, and no rule was invented. The acceptance checks entry is tier 3 as the owner assigned it, while the tier list puts agent-practices in tier 5.
- `resolve` ranks two entries by tier and kind only. It does not read `overrides`, and it cannot decide two enforce rules of one tier: that is always Ask me first. The tier of an entry is the owner's word in the file; the code checks that it is a number from 1 to 6, not that the tier suits the rule.
- The goal flow of W9.8 does not exist yet. Nothing calls `guard` by itself; today it is a command the owner or a script runs, and the later `goal start` and `goal run` are to call the same function.

- What protects you today: a missing, malformed or changed guidance file stops everything (exit 64 or 3), and a task record that cannot be read is Ask me first.
- What it does not protect against: a task record whose fields are filled with meaningless text, and a caller that hides an open pull request.
- A later fix: add the two missing enforce entries and the advise and owner examples once their source file is in the repo, and call `guard` from `goal start` and `goal run` when W9.8 is built.

## History backfill (W19), found while building

### 257. The backfill records have no model field, the task kind is a weak guess, and one run reads only about 19 pull requests an hour

`tools/backfill_history.py` writes derived records from public GitHub data with no token. That keeps it safe and it has limits.

- The output has no model field because GitHub does not record which model built a pull request. A routing table that needs it must get it from somewhere else, and the records must not be read as saying anything about models.
- The task kind is guessed only from the title prefix (W9, W16, L13, UI, CI, docs). A title with no such prefix, or a wrong prefix, gives `unknown` or a wrong kind. It is a weak guess, not evidence of what the work was.
- Without a token GitHub allows 60 requests an hour per address. Each pull request costs 3 requests plus the list pages, so one run reads about 19 pull requests an hour. The run then stops cleanly: it writes what it finished with `complete` false in the header, prints one line and exits 2. `--after NUMBER` carries on in the next hour.
- Check counts use the check runs of the head commit only, and a check that was re run is counted once, by its latest result. A page of 100 reviews or check runs may hide more, and then the value is `unknown`. Checks of an old commit that GitHub has dropped count as zero.
- Label names are kept only if they look like plain tags; any other becomes `unknown`.

- What protects you today: the allow list of fields, the tests that plant private text in a title, body, comment and file name and search the whole output, and exit 2 on any failure.
- What it does not protect against: private text placed in a label name that looks like a plain tag, a wrong task kind, a pull request changed on GitHub between two runs.
- A later fix: an optional token read from the environment (a decision for the owner), and a cache so a run can carry on without repeating requests.

## Stall checks (W19 part 5), found while building

### 258. The stall checker judges a file nobody writes yet, and a finding is only as good as the events in it

`umwayi stalls check` reads a JSON list of builder events and reports four kinds of finding. It trusts the file.

- Nothing produces the events file yet. The W9 event log is not built, so today the owner or a script writes the file by hand. The shape in `docs/stalls.md` is the builder's choice, approved by the owner, and may change when the log is built.
- It cannot tell whether the events are true. A file that leaves out an event can hide a stall, a loop or an unanswered approval. A file with an invented push can reset the stall timer.
- The error signature is given to it. It does not compute one, so it cannot tell whether two different errors were given different signatures by mistake.
- A stall is measured against the system clock when the command runs. A wrong clock gives wrong ages. A time in the file that is in the future gives exit 2, not an age.
- A builder is checked for a stall and a loop only while its last state, started or stopped event says it runs. A builder with no such event counts as running.
- The limits (30 minutes, two errors, 1,000,000 bytes, 20,000 events) are starting values from the W9 spec and the builder, not measured ones.
- It reports and exits. It does not stop a builder, answer an approval or tell anyone. Any finding gives exit 3, so a script that treats 3 as Ask me first sends it to the owner.
- A later fix: none planned until the W9 supervisor and event log exist.

## Command map (W2), found while building

### 259. The command map shows names and the first sentence of each help line, and it is only as true as the last run of the script

`ui/dist/cli-map.html` shows the umwayi command line as a mind map. It is a reading aid, with these limits.

- It lists groups, commands and the first sentence of each help line, and nothing else. It shows no flags, no arguments, no exit codes beyond what a first sentence says, and no example. A command that `umwayi --help` hides is not listed either.
- The first sentence is cut at the first semicolon or full stop outside brackets. Some cut lines still carry words the owner may find hard, such as "layer 13", "W19.1", "SHA-256", "ACP" and "transport cli". The wording is the help text in `umwayi/cli.py`, which this task did not change.
- A command with no help line is listed as "no help line yet". No command is in that state today, so that branch is covered by a test with a made up command and was never seen on the real page.
- The data file `ui/src/data/cli-map.json` is written by `python ui/tools/cli_map.py`. If a command is added and nobody runs the script, the page is old, but `tests/test_cli_map.py` fails until the file and the page are rebuilt. The test is only as good as the run: if the test is not run, nothing warns.
- The page is built by `node build.mjs`, which only the owner runs. The built page is checked against `ui/dist/build.json` without npm, so a page edited by hand is found.
- The phone test `ui/test/climap-phone.test.mjs` needs a Chromium and skips without one. In the build sandbox the repo's own driver could not start the browser, so the repo's phone audit function was run in a Playwright browser at 375 by 667, 360 by 640, 390 by 844, 412 by 915 and the two small ones on their side, with every group closed and then open, and it found nothing. The skipped test itself was not run, and nobody has looked at the page on a real phone.
- The groups open and close with the browser's own details element. In a browser that does not support it, the groups show as plain text and every command stays readable.

## Concerns record (W19 part 6), found while building

### 260. The draft concerns record is the builder's reading of the repo, and the checker passes it whether or not it is true

`docs/concerns-record.md` is a first draft of the 111 rows, written by the builder for the owner to review. It passes `umwayi concerns check`, which checks form only (see item 254).

- Every answer and reason is the builder's judgement from a search of the repo. Nobody has run the code paths named in the Applies rows to confirm them, and an Applies row names one file, not every file that matters.
- A Not applicable answer says why the concept does not fit a stdlib Python command line tool with a small web page. If the tool grows (a database, a deployed service, more than one user), those rows must be looked at again.
- Some rows are Deferred because the builder could not tell, not because the owner decided. The owner has not read any of them.
- The record is not run by any job or schedule, so it can go out of date unnoticed.
- A later fix: the owner reviews the draft, and the record is re-read whenever a layer is added.

## Guidance (W19)

### 261. The steering entries are advice, the coverage test checks that a rule has an entry and not that the entry is right

W19 part 3a gave every numbered rule of the builder workflow and steering rules 1 to 13 a guidance entry. In part 3a only builder rule 1 had an `enforce` entry (a check that runs at the start of a goal; this is the guidance kind, not the enforcement mode of W78), and the other 22 were `advise` entries. Later parts added more entries; `guidance.yaml` holds the current count. An `advise` entry is text for the helper and is not checked.

- What protects you today: each entry is tied to its rule by a hash of the rule line, so an edited, moved or removed rule stops the loader (Ask me first, exit 3). A test lists the numbered rules of both files and fails when one has no entry and is not on a reasoned exclusion list, so a new rule cannot be added unseen.
- What it does not protect against: an entry whose one sentence says something different from its rule (the wording is ours and nobody checks it by machine), an advise line that an AI helper ignores, a rule added in a form the test does not read (a numbered line outside the builder file, the section "Safety rules" and the indented rules of the Layer 13 section of the product file), and a hash that is updated by hand without reading the change. Tiers are as the owner decided: builder 4, safety 1, rules 5 and 10 tier 2. Nothing checks that a tier is the right one.
- The loader now accepts spaces before a rule number. A section that holds both a flush and an indented rule of one number is refused as ambiguous.
- Fields `worktree` and `model` of the task record are written down but no check reads them.
- A later fix: new enforce checks (only the owner decides them), and the call from `goal start` and `goal run` (W9.8).

## Frontier practices tracker (W10), found while building

### 262. The frontier practices table is the builder's reading, and the test checks form and evidence existence, not truth

`docs/frontier-practices.md` marks each of the ten practices Covered, Partly covered, Not covered or Not applicable. The builder wrote every state from a search of the repo, and the owner has not read it.

- `tests/test_frontier_practices.py` checks that the table has ten rows, none missing or twice, that each state is one of the four, that each evidence file exists and that each guidance id is in `guidance.yaml`. A wrong state passes. A file that exists is not proof that the practice is met.
- The ten titles are taken from the ten pages linked from the kiro.dev page, in its order, on 2026-11-13. The page can change and nothing re-reads it.
- The Covered rows (4 and 8) rest on files the builder read, not on a run of the code paths. The gap sentences are the builder's judgement.
- No job or schedule runs the test beyond the normal test run, so the table can go out of date unnoticed.
- A later fix: the owner reviews the table, and it is re-read when a layer is added or the W9 goal flow is built.

## Goal orchestration (W9), found while building W9.6

### 263. A cap on one run is a stop that comes late and a count; for Kiro it is only a number in the ledger

`agent run --cap-uu N` reserves N UU and, for Claude Code, stops the run when its own report passes N. That is as strong as the report, and for Kiro there is none.

- The watch reads the report once a second, so a run can spend more than N before it is stopped. The settle counts what was measured, which is above N, and the run ends with exit 3. The caps the supervisor hands out can add up to more than the goal budget by that overshoot.
- A Claude Code run that sends no report settles at `unknown_worst_case`, which can be above a small N. The ledger counts more than the cap (the safe side), and a goal budget can be used up by runs that did nothing.
- Kiro sends umwayi no cost (KNOWN-LIMITS 117), so nothing can stop a Kiro run at N. The only protection is the refusal at the start: a declared or worst-case reading above N is exit 3 with nothing reserved. A run that is let in can still spend more than `run_micros` says, and nothing notices.
- That refusal is `Ask me first` with one entry and no queue item, so the owner has no row to answer: the owner raises the cap, changes `units.yaml`, or does not run it. Whether it should add a queue item, as the `budget_check` ask does, is open for W9.7.
- `--model` and `--effort` are passed as written. umwayi checks their shape only; a model or level the platform refuses ends the run with the platform's own non-zero exit, after the reservation was made and settled (KNOWN-LIMITS 223).

## Goal orchestration (W9), found while building W9.1 to W9.5

### 264. Four readings in the pure core that are choices, not facts

The pure core of W9 (`goalpacket`, `goallog`, `goalwatch`, `goalstate`, `goalbudget`) makes four choices where the spec left room. 1. `goalwatch.signature` masks a hex word as `H` only when it holds both a letter and a digit, and does it before digits become `#` (W9.R10.4 lists digits first, which would spoil a hash). 2. `goalpacket.parse_result_line` refuses two different tagged lines (`doubled`), so a forged line cannot win by being first or last. 3. `goalpacket.roles_ok` requires the tester and the guide each to differ from the builder, as W9.R2.2 is written, and does not require the guide to differ from the tester. 4. `goalstate.start_goal` writes `goal.json` first and the `started` entry second.

- What protects you today: the same error with another number, hash or path still gives one signature, so a loop is seen; a forged result line never counts as the answer; the builder is never the tester or the guide; a goal folder with no entry is never used as a goal and its id is never reused.
- What it does not protect against: a hash of only letters or only digits is not masked, so two such errors that differ only there are two errors and make no loop; a tester that quotes the example line of its prompt makes its answer `doubled`, which costs the owner a look (the nonce still does not stop a tester that is talked into a good line, KNOWN-LIMITS 214 and 227); a guide and a tester that are one agent check each other's view of one result; a crash between the two writes of `start_goal` leaves a goal folder that the owner deletes by hand.

## Progress page (W8 slice), found while building

### 265. The progress page counts boxes and copies the first sentence of rows, and it is only as new as the last build

`ui/dist/progress.html` (built, not committed) shows work done and open per group, the latest ten status log rows, the highest known limit number and the date it was built. It is a reading aid, with these limits.

- A task is a line that starts with a checkbox in `.kiro/specs/umwayi-os/tasks.md`, counted under the nearest heading that starts with two hash marks. A task written in another form, such as a table row or plain text, is not counted. The Status table at the top of that file has no checkboxes, so it has no group on the page. Sub-headings with three hash marks count inside their group.
- The group name is the heading cut at its first bracket, so the words in brackets (dates, PR numbers) are not on the page.
- The latest ten rows are the first ten rows of the pull request table in `docs/status-log.md`, in file order. The file is newest first, but one row has an older date above a newer one, so file order and date order can differ. The page does not sort.
- Each row shows only its first sentence (cut at 240 characters), not the tests column.
- The highest limit number is the largest number in a heading of `docs/KNOWN-LIMITS.md`. A gap in the numbers is not shown.
- Since W22 the page is built by `node build.mjs` and is not committed: `ui/dist/progress.html` is in `.gitignore`, and `ui/dist/build.json` holds no hash of the page or of what it shows. A pull request that adds a status row, ticks a box or adds a limit therefore changes no committed ui file and cannot fail CI as stale. The page exists only after a build (`npm ci --ignore-scripts` then `node build.mjs` in `ui/`); a checkout that has not been built has no page. Nothing in this repository builds or publishes it at deploy time yet: there is no deploy workflow, so whoever deploys must run the build step.
- The two readers (one in `ui/src/data/progress.js`, one in `tests/test_progress_page.py`) are separate code that has to agree. `tests/test_progress_page.py` runs the JavaScript one with node (no npm) on the real sources and compares the string with its own; when node is missing that test is skipped and says so. A matching string shows the two readers agree, not that the page text is right. The node test `ui/test/progress.test.mjs` runs the build and checks the page it wrote.
- The date is the day of the build and is not checked against anything. Because the page is not committed, a rebuild of unchanged sources changes no committed file.
- The page was not looked at in a real phone or browser, and no phone audit was run on it.

## Goal orchestration (W9), found while building W9.6b

### 266. A worktree is proven by its place, name and repo, git is given 20 seconds, and an undone start leaves a branch

`agent run --workdir` and `agent check --workdir` take only a path that `umwayi/goalgit.py` would make, and the module makes, checks and removes the worktrees of a goal. These are the limits of that proof and of the lifecycle.

- "Made by umwayi" is proven by place, not by a record. The path is the exact `<root>-worktrees/g-0007-t-02`, a real folder, in a root of mode 0700, whose toplevel is itself and whose common dir is the root repo's. A worktree that the owner made by hand with `git worktree add` under that exact name passes too. The check also looks at the folder at one moment: a folder swapped between the check and the start is not seen.
- The folder is only the working folder. A helper's tools can still read and write anywhere its rules allow, and the `.git` metadata is shared with the root repo (KNOWN-LIMITS 232). `--workdir` does not confine a helper to its worktree.
- Every git command has 20 seconds and 1 MB. A `worktree add` of a very large repo can run past that. The command is then stopped, the start is `config`, and a half-made folder, registration or branch may be left. The next start of that task finds it as a leftover and stops; the owner removes it by hand. Whether the three writes should get a longer limit is open for W9.7.
- When a new worktree does not check out right, umwayi removes the worktree without force but never deletes a branch. The task's branch at BASE stays, and the next start of that task is a `leftover` until the owner deletes the branch with git.
- A task file of any goal that cannot be read stops every start (`leftover`, kind `task-file`), because umwayi cannot show that the path and branch are free. A folder or file that someone put in the worktree root, and a worktree that git lists there, count toward the cap of eight; so does a registration whose folder was deleted, until the loop prunes it (G-0520: one `git worktree prune` per task, only when it is the one missing record) or the owner runs `git worktree prune`.
- The worktree root must be exactly mode 0700 and owned by the user who runs umwayi. One made with a looser or narrower mode is refused as `config`; umwayi never changes the mode of an existing folder. A path must be spelled with the real path of the root: the same folder reached through a link is refused.
- This task builds the git list, the path and cleanup functions and the two options. The entries, events, queue rows and exit 3 that a refusal becomes, the child process, and the list of left over worktrees with their disk use in `status` and `report` belong to W9.7 and W9.8 and are not built yet. A start that is refused here is an error (`Refused`) that the supervisor must turn into `needs owner`.
- Tested with the system `git` of a Linux machine only. Windows paths, a case-insensitive file system, a root on a network drive and a git older than 2.17 were not tried.

## Merging main (W21), found while building

### 267. merge_main repairs generated files only, and some of its guarantees are narrower than they sound

`python -m tools.merge_main` clears a conflict only in a file of `tools/generated_files.json`. These are its limits.

- Any other conflict is exit 3 and the merge is aborted. This includes prose in `docs/testing.md` outside the generated table block, and a conflict in `tools/generated_files.json` itself.
- Taking main's version of a generated file drops that branch's own version of it. This is right only because nobody edits those files by hand; a hand edit of `docs/status-log.md` is lost.
- `ci_shards assign-missing` puts a new file on the lightest shard and counts it as the average. It never rebalances, so repeated merges can leave the shards less even than `balance`. `tests/test_ci_shards.py` pins the file as a fixed point of `balance`, so after a merge that assigned a file, `balance` must be run again for that test to pass. This was not changed because it would change what an existing test means. Since 2026-11-25 `python -m tools.ci_shards check-balance` fails when the file is not that fixed point and `python -m tools.ci_shards rebalance` repairs it from the file's own seconds; `merge_main` runs `rebalance` after `assign-missing` and verifies with `check-balance` as well, and `tools.pr_open` runs the check before it pushes, so a merge no longer reports a shard file as passed that CI then fails. `assign-missing` itself is unchanged.
- `ci_map update` keeps an entry that is still true, even one that lists more than the scan found, and rewrites one that is false. It reads only what the scanner sees (see the W20 limits).
- A verify that passes shows a file is current, not that its content is right. `ui/dist/build.json` is checked only by the hashes in it (`tests/test_ui_package.py`). The progress page is built and not committed since W22, so `merge_main` does not list it.
- A listed regenerate may write other files only if the entry names them under `writes`; the check finds a stray file after the commands and verify, not while they run.
- The ui files need node and npm. `npm ci` reads the npm registry or its cache, so the rule of no network except `git fetch` holds for `merge_main` itself and not for that command. If node or npm is missing the run is exit 3, never skipped, and a branch that needs the ui files cannot be repaired on such a machine.
- `merge_main` makes a merge commit even when the branch only had to catch up (no fast forward), so the branch history shows it.
- Commits need a git user name and email; without them the commit fails, the tree is put back to the last commit and the run is exit 2.
- It was tested with git 2.50 on Linux against a bare folder as origin. Other git versions, Windows paths and a real GitHub origin were not tried.
- The two parallel limits parts of one merge are numbered by the builder in the order of its own sort (date, then part name), not in the order the pull requests landed.

## Progress page at build time (W22), found while building

### 268. The progress page is built and not committed, and nothing here publishes it yet

Since W22 `ui/dist/progress.html` is not in git. These are the limits of that.

- This repository has no deploy workflow, so no job builds or publishes the page. The build step is `node build.mjs` in `ui/` (after `npm ci --ignore-scripts`). Until a deploy step runs it, there is no page to look at except one a person built by hand.
- A checkout that has not been built has no `ui/dist/progress.html`. `tests/test_progress_page.py` skips its check of the built page then, and says so; the page rules are still checked on a sample page made from `ui/src/progress.html`, and the node job checks the page its own build wrote.
- Nothing can now tell that a published copy of the page is old. The hashes that did this were removed from `ui/dist/build.json` on purpose, because they were what failed CI on every pull request that added a status row. A deploy that builds on every run has no old copy; a deploy that reuses one does.
- The page still shows only the first ten rows, the group counts and the highest limit number, and its date is the day of the build. Limit 265 lists the rest.
- `ui/test/progress.test.mjs` runs `node build.mjs`, which rewrites `ui/dist/index.html`, `cli-map.html` and `build.json` with the same bytes when nothing changed. A node test run therefore touches those files' timestamps, and a ui source change that was not built shows as a changed file after the test run.
- The test that a pull request adding a status row does not fail CI works on the committed files at HEAD in a temporary copy, with the Python tests of `ui/` only. It does not run the node job or the whole CI.

## Goal orchestration (W9), found while building W9.7

### 269. The supervisor took the reading that fails closed where the spec was open, and some of it waits for the commands

`umwayi/goalrun.py` is built and no command calls it yet. These are the choices it made and what it leaves to W9.8.

- A task stopped by the kill switch gives exit 2, not 3. W9.R3.2 says a stopped task is 2, the switch is 3, and a command with both gives 2. A `run` that finds the switch on before it starts anything gives 3.
- A goal marked stopped by the kill switch or by its budget stays stopped. `goalstate` has no entry that lifts a goal's stop, so "after kill off the owner runs goal run again" holds for the goals the switch did not mark, not for the ones it did. W9.R16.2 reads as if it could be lifted.
- The planning run's spend is counted at the owner's plan budget, because nothing records what it really spent: the goal file has no field for it and the `planned` entry has no UU. It can count more than was spent (the safe side). A task's spend is written to its task file only when its state changes, so a crash between two runs of one task keeps the ledger right and the file behind.
- The plan line, the verdict line and the guide's check line have a bound of their own (32 KB, 8 KB and 4 KB) when the child's output is read. The stream bound of 4096 bytes in W9.R12.5 would cut a plan, and W9.R5.2 allows 32 KB on one line. At most four different tagged lines are kept for a run, so a flood of forged lines cannot grow memory.
- The supervisor tells a timeout or a stop at the cap from another failure by the fixed sentences of `agent run` in the child's output. A helper can print the same words. That only changes the reason word of a task that already failed (`timeout` or `budget` in place of `builder`).
- `goal_start` joins `NEVER_AUTONOMY` in W9.8. Until then the supervisor treats a decision that graded autonomy produced as Ask me first, and no command calls it.
- The queue row of a task that needs the owner for the reason `ask` is the text of `goalstate`, which does not say that a Yes rule for `goal_start` is what allows the start (W9.R7.3 asks for it). A cap refusal by `agent run` (exit 3, the open point of KNOWN-LIMITS 263) now gets that row from the supervisor.
- The entry of a stall or a loop names only the reason word. The seconds without progress, the signature and the count of errors that W9.R10.5 puts in it have no place in the fixed entry shapes; the event log holds the signature.
- A task that the owner answers `yes` after its builder ran goes back to `queued` with its worktree and branch still there, so the next start is `leftover` until the owner removes them with `git worktree remove`. W9.R9.6 and W9.R8.12 together say this and neither says what the owner should expect.
- A planning run that is refused before it has a plan (a rule, the lock, `stale`, a config problem) leaves the goal in `plan` with no packets and one queue row, and there is no way to run it again: the owner starts a new goal.
- The guard that names the modules allowed to start a program (`tests/test_automation.py`, the subprocess list) was widened by the owner's decision of Nov 13 2026 (option A) to add `umwayi/goalrun.py`, for its one child `umwayi agent run`. The list is now `agents.py`, `goalgit.py`, `goalrun.py` and `report.py`. What keeps that start narrow is `tests/goal/test_goalrun.py`: one `Popen`, `shell=False`, the fixed prefix `[sys.executable, "-m", "umwayi", "agent", "run"]`, and no git word that writes. A later change to `goalrun.py` could start another program and that list would not catch it; only those guards would.

## CI (W24)

### 270. A pull request is tested on Python 3.10 and 3.13 only, so 3.11 and 3.12 run only after the merge

Since W24 a pull request runs the Python suite on 3.10 and 3.13 only, and a push to main runs it on 3.10, 3.11, 3.12 and 3.13. This cuts the wait on a pull request, and it moves two of the four versions to after the merge.

- A change that fails only on 3.11 or only on 3.12 can pass `tests / result` on its pull request, be merged, and fail on main. The merge is then already done, and the fix is a new pull request. The oldest and the newest version catch most such faults, because a behaviour that changed between 3.10 and 3.13 usually shows at one of the two ends, but a fault inside the range is not caught before the merge.
- The main run is the only record for 3.11 and 3.12. Someone has to look at it after a merge. A red main for a version that no pull request ran is the expected way this limit shows itself.
- A full local run before a merge still covers every version that is installed (`python tools/affected_tests.py --run --python python3.11 --python python3.12`). Nothing makes a session do it.
- The versions are chosen in `tools/ci_plan.py`, not in the workflow, and `tools/ci_shards.py verify` refuses a plan whose versions do not match its event. A third kind of event (a manual run) runs all four.
- The required check is still only `tests / result (pull_request)`. A branch rule that required a name of a 3.11 or 3.12 job on a pull request would wait for ever, because those jobs are no longer created there.

## Steering and guidance (W23), found while building

### 271. The guidance hash covers only the first line of a steering rule

`guidance.yaml` pins a steering rule by the SHA-256 of one line. These are the limits of that.

- The hash is of the first line of the rule only. A sentence added on a later line of the same rule (as W23 did to rule 9) changes no hash, so the loader does not stop and no test fails if the sentence and the guidance entry drift apart. Keeping them together depends on the rule 9 sentence being followed.
- Rule 9 itself cannot be enforced by a check: nothing finds a steering edit that has no matching guidance edit when the edited line is not the pinned one.
- `docs/kiro-issues-log.md` is written by hand from pull requests and CI logs. Nothing checks it against them.

## Goal orchestration (W9), found while building W9.8

### 272. The goal commands call the guard without a task record, and an AI helper is not yet denied the owner commands by the example rules

`umwayi/goal.py` is built. These are the choices it made where the spec was open, and what waits for the owner.

- `start`, `approve` and `run` call the guard of W19.1 before anything else, as the design says, but without a task record. A packet has no `consequences`, `undo` or `open_prs`, so a record built from it would fail every start. The guard therefore checks only that `guidance.yaml` loads and that its sources match; the four enforce checks do not run on a goal yet.
- W9.R2.6 asks the example rules of the adapters to deny an AI helper every `umwayi goal` command except `status` and `stop`. Adding those words changes rules whose hashes `tests/test_starter_rules.py` pins, and a new rule changes the pinned list of ids, so it waits for the owner. Until then the only guards of `approve`, `answer` and `merged` are the terminal check and the goal lock; a helper that has a terminal is not stopped (KNOWN-LIMITS 213).
- `approve --plan-hours N` is accepted and kept in the goal file, but the plan's deadline was set when the plan was made, so it changes nothing. `--wait-hours` sets the deadline of a later `needs owner`.
- `goal stop` does not take the goal lock. It records the stop and marks the queued tasks; a running `run` reads the goal file every second and stops its child with the reason `owner`. A run that holds the lock and has no child at that moment sees the stop at its next start step.
- The report shows the tester's verdict words and the guide's word but not their reasons or evidence, because the supervisor keeps no text of a helper. W9.R20.3 allows that text, cut and cleaned; nothing records it to show.
- `status` shows the spend of the goal as the planning budget plus what each task spent, because the planning run's real spend is not recorded (the W9.7 entry).

## Tester feedback (W26), found while building

### 273. The feedback path asks the tester to remove secrets by hand, and there is no safe export yet

The tester feedback path is an issue template and a page. These are its limits.

- The only protection against a secret in a report is the warning, the checkbox and the tester reading what they paste. Nothing scans an issue. A tester who ticks the box without reading can still post a secret, and a public issue cannot be unsent.
- The logbook summary export (counts per entry kind, counts per verdict, the date range, the chain status, the budget spent in UU, and no path, command text or rule text) does not exist. `docs/feedback.md` says Not yet available. `umwayi view snapshot` is not a substitute: it has no per kind or per verdict count and no date range, and it writes a logbook entry.
- The template cannot make GitHub require the answers: a tester can delete any question, and a blank issue stays allowed on purpose. `tests/test_feedback.py` checks the template file, not what a tester sends.
- The template has no label, so a report is not found by label. The template was not opened on GitHub in this task, so how GitHub shows it was not seen.

## Tester quickstart (W25)

### 274. The quickstart is checked against the command line, not against a real agent, and a tester copies three files by hand

`docs/quickstart.md` is for a stranger who installs umwayi-os from the public repo. `tests/test_quickstart.py` keeps every quoted command real, and the page was run command by command on a fresh clone. That proves less than it sounds.

- The test proves that each quoted command line parses against the real command line, not that it works or that the output in the page is the output you get. The outputs were checked by hand on one day, on Linux, and the page can go stale when a message changes.
- The agent section was run with a stand-in program for Claude Code, not a real one, so what a real `agent check`, `agent run` and cost report print was not seen (KNOWN-LIMITS 117 and the owner's real runs 10.21 and 10.31 are still open). The page says so.
- There is no `umwayi init`. A tester copies `rules.yaml`, `umwayi.json` and `jobs.yaml` into a scratch folder by hand, and a worktree for `--workdir` is made by hand with `git worktree add` under the exact name `ROOT-worktrees/g-NNNN-t-NN`. A wrong mode or name gives exit 64 with one fixed sentence and no hint which part was wrong.
- The page tells a tester that the logbook export is not available yet. When the exporter is built, nothing fails until someone reads the page; the open questions of the page say so. The goal section shows only `goal status` and a refused `goal start`: `approve` and `run` were not run for the page, because they need real agents and a terminal.
- Only Linux was tried. macOS, Windows and a Python older than 3.10 were not.

## Progress page artifact (W27), found while building

### 275. The progress page workflow was never run here, and its artifact is not a public page

`.github/workflows/progress-page.yml` keeps the progress page as a workflow artifact on a push to main. These are its limits.

- A workflow cannot run in this environment. `tests/test_progress_workflow.py` reads the file as text and pins what it must and must not contain. Whether the first run on main builds the page, uploads it and shows it in the Artifacts list was not seen.
- The artifact is not a public page. A person with read access to the repository downloads a zip from the Actions tab. It has no stable address, and it expires after 30 days. Publishing is the owner's decision and is not built.
- The workflow runs the build on every push to main, even a push that changes nothing the page shows. It also runs `npm ci`, which reads the npm registry or its cache.
- The build writes `ui/dist/index.html`, `cli-map.html` and `build.json` too, but only `progress.html` is uploaded. If the build wrote a different `progress.html` path, the step would fail (`if-no-files-found: error`) and no page would be kept.
- The page shows the sources as they are on main at that push, with the build date. A run that is cancelled or fails leaves the last artifact of an earlier run as the newest, so an old page can look current.

## Web interface (UI.8), found while building

### 276. The High step down is a frame time rule, so it can step down a good device and miss a bad one

`ui/src/engine/stage.js` takes High off after a slow window (KNOWN-LIMITS 156). The rule is small on purpose, and it is wrong in both directions sometimes.

- A window is 20 frames that the loop reports while the picture moves, averaging over 34 ms. A tab that was in the background, a machine busy with something else, or a first frame that compiles shaders can fill a window with slow frames, and a good device then loses High until the visitor asks for it again.
- A device that draws High slowly only at rest, or only when it is not moving, is never measured: the loop reports no frame time then.
- The step down is not undone when the machine speeds up. One slow window ends High for the session. The visitor can click High again; nothing else will.
- The notice is one line of text in the page. A screen reader that is not reading the notice area will not announce it, and the pressed state of the switch is what changes for it.
- A forced detail mode in the address (`#detail=high` or `#detail=low`) is kept, so a visitor who forces one never steps down, even on a very slow device.
- The 20 frames and the 34 ms are starting values, chosen with the ladder's own 34 ms. They were not tuned on a real device. The tests use fake frame times and a fake page; the change was not run in a real browser.

## Feedback export (W33), found while building

### 277. The feedback export prints no text of the logbook, and it still says when and how much you worked

`umwayi feedback export` prints counts and dates for a tester to paste. These are its limits.

- The summary shows when umwayi was used (the first and last date), how often (the counts) and which commands were used (the kinds, from a fixed list). That is a pattern of work, and the tester should read it before sharing, as `docs/feedback.md` says. A kind that is not in the fixed list is counted as `other`, so a new command shows as `other` until its name is added to `KINDS` in `umwayi/feedback.py`.
- The verdict of a check is read from the start of the Added line of a `umwayi check` entry. An entry in another form counts as `unreadable`. The count of `Yes`, `No` and `Ask me first` is only as true as the logbook, which the tamper check shows is unchanged and not that it is right.
- The chain line says intact and the number of chained entries, or not started. It does not say who started the chain or when.
- The budget figure sums every day of the ledger in whole UU, rounding up each day, with an open reservation counted in full. It can differ by a few UU from the sum of the settled runs, and it says nothing of the units file in use.
- A missing logbook is exit 2 with a fixed sentence, as a logbook that failed its check is. A tester who has not run anything yet therefore gets a refusal and not an empty summary.
- `logbook.verify` and the checked reader both stop a hand edited logbook, so a test that disables only the first of them still passes. The two are kept on purpose, and the second alone is enough.
- It does not check the kill switch and asks the rules nothing, as `umwayi view snapshot` does not. It is a read only command for the owner, and no rules action was added for it.
- Nothing was sent anywhere. Sending the summary to the owner (W29) is not built.

## Web interface (W38), found while building

### 278. The goal map is drawn from a file until W37 lands, and its pictures and timing were checked in one browser only

`ui/dist/goal-map.html` draws one goal as a map (W38). It is built against the W37 contract as the owner gave it, before W37 exists.

- It is not live yet. The "Live" source sends nothing: the route `GET /api/goal-map` does not exist, and the page client has no route for it. The page says so in one line and tries again after 15, 30 and then every 60 seconds. Until W37 is merged and the route is added to the page client, the map is only as new as the file the visitor opened.
- It reads only the fields of the contract, and a field it cannot read is drawn as unknown. If W37 ships other field names or other words for the kill switch than `on` and `off`, the map shows unknown, and a kill switch it cannot read is drawn as on.
- The page cannot be opened from `umwayi serve` today: the server serves only the live view. Opened from disk it has nothing to ask.
- The supervisor is grey when its last event is 300 seconds old or more, from the age the file gives. The page never compares any time with its own clock, so a file that is days old still shows the ages it held when it was written.
- Readable at 12 tasks means one card size, words cut to fit with three dots, and a taller drawing; on a phone the drawing keeps a width of 900 pixels and scrolls sideways. More than 50 tasks are counted and not drawn.
- The layout tests prove no overlap for 0 to 12 tasks in the drawing's own units, with a character width that is a little wider than the monospace font. A system font that is much wider would make a cut line run past its card; the browser check found none in one Chromium on Linux.
- The live view does not link the page yet, because the page rule of the live view allows the Repo and Docs links only. The owner decides.

## Goal orchestration (W9), found while building W9.10

### 279. The whole-system scenarios use a fake Kiro for every role, and a stall is tested with a lowered time

The scenarios of `tests/test_whole_system.py` (class GoalWholeSystemTests) run the real commands and the real `agent run`, but not a real helper.

- Every role is a Kiro agent, because a Kiro run has a declared cost (10 UU) and so the budget scenarios are exact. A Claude Code run settles from the helper's own report, which the fake does not send, so no whole-system scenario starts Claude Code. The unit tests of the supervisor cover its argument list and caps only.
- A stall is tested with a stall time of a few seconds, set through a test-only sitecustomize that replaces `goalwatch.Policy.for_role`. The real time of 1800 seconds is only tested by the unit tests of `goalwatch` (the judge is pure) and by the mutation pass, never by waiting for it.
- An approval that passes its deadline is tested by moving `time.time` forward in the child with a test-only sitecustomize. The date of the entries comes from the election clock, which also reads the system date, so a deadline moved by days would show a date that is not the logbook's newest.
- The mutation pass was run by a script kept outside the repository. It changed the code 48 times and 47 were caught. One survivor is equivalent: removing the tamper-checked read at the start of `supervise` changes nothing, because `goalstate.repair` reads the logbook with the same check on the next line.
- The fake agent prints its script; it never tries to act against its rules. What a real helper does with its tools is checked only by the rules and the adapters, not by these scenarios.

## Scheduled runs (layer 11), found while building W35

### 280. An `@` in a schedule path is safe for the files umwayi writes today, and only for them

The path rule 11.R1.4 allows `@` since W35, so a Homebrew Python path passes. The reading that makes it safe is about the three outputs umwayi writes today: a systemd service, a systemd timer and a printed cron line.

- A path always starts with `/`, so `@` is never the first character of an `ExecStart=` command, where systemd reads `@` as a prefix, nor of a cron line, where `@daily` and the like start a line. systemd specifiers are `%` and variables are `$`, both still refused; `/bin/sh` gives `@` no meaning outside `$@`.
- A unit name never holds a path (it is `umwayi-ROOTID-NAME`), so the `@` of a systemd template unit name cannot arise.
- umwayi writes no launchd plist today. A plist is XML, where `@` has no meaning, but a future writer of another kind of file must check the rule again for that kind before it reuses `_safe_path`.

## Budget governor, found while building W45

### 281. Whole-number asDouble token counts were seen on Claude Code 2.1.322 only

umwayi accepts a `claude_code.token.usage` count sent as `asDouble` when it is a whole number from 0 to 10^12 (W45). The shape was traced on one real run: Claude Code 2.1.322 on the owner's Mac, Nov 15 2026.

- Older and newer versions of Claude Code are unchecked. One may send `asInt`, `asDouble`, or something else; anything other than these two keys with a whole number is still refused, so the run is marked invalid and settled at the full reservation (the safe side).
- A whole-number double above 2^53 cannot hold every integer exactly. The cap of 10^12 is far below 2^53, so every accepted count is exact.
- A point that carries both `asInt` and `asDouble` is refused even if they agree, because umwayi cannot know which one the sender meant.

## Goal map data (W37), found while building

### 282. The goal map shows the newest goal only, guesses the supervisor from a lock, and hides words by their shape

`umwayi goal map` and `GET /v1/goal-map` give the document of `docs/goal-map.md`. These are its limits.

- Only the newest goal (the highest id) is shown. An older goal that still runs or needs the owner is not on the map; `umwayi goal status` lists every goal.
- `alive` means a process holds a lock on `.umwayi/goal.lock` now, read from `/proc/locks` without taking the lock. It does not show the holder is a healthy supervisor, and another program that locks the same file would read as alive. Where `/proc/locks` cannot be read the supervisor is `unknown`, with a note. On macOS there is no `/proc/locks`, so once a goal command has made the lock file the map always shows the supervisor as `unknown` there, never alive or lost, even while a supervisor runs; only `umwayi goal status` (which takes the lock for a moment) can tell. `pid_known` says the table named a process, and the number is never sent.
- `worktree.clean` and `pr` are always null: the first needs a git process, which the map never starts, and the goal files do not record a pull request number. The page shows neither yet.
- A title shows the owner's own words. The label hides words by their shape (a digit, a slash, a sign, a leading dash, 8 or more capitals, more than 24 characters), so a secret written as an ordinary word in a goal or a task sentence would be shown. The cut at 80 characters hides what comes after it.
- Every call of the route writes two logbook entries (the rules check and the request entry), as every read does under W6.R7.7. A page that asked often would grow the logbook; there is no stream and no polling for that reason.
- Through the route, a logbook that fails its check refuses the request (500, `logbook`) before the map is read, so the page shows the refusal and not the document with its note. The command shows the document.
- The event text is a fixed label per kind, so the page cannot show what changed (from which state to which, how many lines). `umwayi goal status` shows those words.
- The ages count from the newest event and the last state change in the event logs. A clock set back gives `null` for an event dated after now, never a negative age.

## Layer 10 front door (W28), found while building

### 283. The login wizard asks the same checks as agent login, so it knows no more about an account than they do

`umwayi login` reports every agent and, on a terminal, runs `umwayi agent login NAME` for each yes. It adds nothing that reads an account, and these are the limits that follow.

- It never says which account a tool is signed in to, or offers a list of accounts. The tool's own sign-in screen shows its choices. The owner who has two accounts with one tool chooses there, and umwayi cannot tell afterwards which one was chosen (only that a subscription pays, for Claude Code, and that `whoami` exits 0, for Kiro).
- An OpenCode agent is "not offered": the wizard checks nothing for it and its line does not change the exit code. An OpenCode agent whose route needs a sign-in shows up only when its chat fails (10.R13.12).
- A Claude Code agent with transport cli is never offered a sign-in, because no login command is approved for it. Its line says how to sign in by hand (`claude`, then `/login`).
- The report runs the login probes in each agent's folder with the environment that agent gets. For a Claude Code agent with transport cli that environment is umwayi's own minus the Claude credential names (10.R12.6), so a `KIRO_API_KEY` that is set in the owner's shell still reaches `claude -v` and `claude auth status` (as it reaches every Claude Code start today). It never reaches a Kiro program or the Claude Code ACP sign-in.
- The answer is read from standard input in the terminal's line mode. A sign-in that leaves the terminal in another mode can make the next question hard to answer; the agent login code puts the terminal mode back after each sign-in, and the wizard asks the next question only after that.
- The exit code joins several agents into one number: 2 wins over 3, so a run where one sign-in failed and another waits for a rule answer is 2. The lines say which agent is which.
- Tested with fake `node`, `claude`, `kiro-cli` and `opencode` programs on a pseudo terminal on Linux. No real sign-in was run, and a real terminal of macOS was not tried.

## Less waiting on CI (W47a), found while building

### 284. Most generated files still make every open pull request conflict after a merge

W47a removes two sources of conflict and leaves the others for the owner. These are the limits of that.

- `docs/status-log.md` and `docs/KNOWN-LIMITS.md` are still built and committed by every pull request. Every new status row goes to the top of one table and every new limit to the end of one file, so two open pull requests always conflict there after the first merges. `merge_main` clears it, but the branch then has a new commit and CI runs again.
- `tools/ci_shards.json` still changes with every new test file, and `tests/test_ci_shards.py` requires it to be what `balance` writes, which can move many files at once.
- `.kiro/specs/umwayi-os/tasks.md` is written by hand, so a conflict there still stops `merge_main` with exit 3.
- `ui/dist/build.json`, `ui/dist/cli-map.html` and `ui/src/data/cli-map.json` still conflict when two pull requests change the command line or the ui sources.
- The renumbering of a clashing limits part changes its number after the merge. A status row or a doc of the same branch that names the old number is not changed by it.
- GitHub merge queue is not available for a public repository owned by a personal account, so it cannot test pull requests in merge order here.

## Shard balance (W47b), found while building

### 285. The shards are balanced by one run, and the slowest file is most of one shard

The shards of `tools/ci_shards.json` are balanced by the measured seconds of one full run of main. These are the limits of that.

- The seconds are the mean over Python 3.10 to 3.13 of one run (Actions run 43723336890). One file can take a third more on one version than the mean, so a shard can still take longer than the others on that version.
- `tests/test_merge_main.py` takes 529 to 901 s on its own, most of the 927 s of its shard. No shard can be faster than that file, whatever the balance.
- A new test file is still counted as the average by `assign-missing` until someone runs `times` and `balance` with new reports, as W47b did. A slow new file can make its shard the bottleneck again.
- The reports must be downloaded by hand from the run's artifacts (they expire after the retention time). Nothing updates the seconds on main by itself.
- Running test files in parallel inside a shard was looked at and not built (see the pull request of W47b): the gain is bounded by the slowest file, one test binds the fixed port 8765, about 20 test files assert on real elapsed time, and the test runner and its check that every test ran work in one process.

## Goal orchestration (W9), found while building W55a

### 286. The shown spend of a goal is the measured one, while the caps still count the whole plan budget

Since W55a, `goal status`, `goal report` and the goal map count the planning run at what it really spent, read from the budget ledger when the run ended and kept in `goal.json` as `plan_spent_uu`.

- The supervisor's caps still count the whole plan budget against the goal budget, the safe over-count of the W9.7 entry. So the "left" of a report can be more than the next cap a run is given.
- A goal file from before W55a has no `plan_spent_uu`; for it the old reading (the whole plan budget once a plan exists, 0 for a refused plan) is shown.
- The cause word is written only into the entry of a task that failed. A task that needs the owner or was stopped still shows its reason word only.
- `PYTHONDONTWRITEBYTECODE=1` stops Python from writing bytecode. A helper that runs another tool that leaves files (a build folder, a cache) still makes the tree not clean, and the task fails with the cause `tree_not_clean`.

## Feedback send (W29), found while building

### 287. The feedback filter hides what looks like a secret, and the tester is the last reader

`umwayi feedback send` writes a bundle after a typed yes. These are its limits.

- The filter finds secrets by their shape: known key and token prefixes, a value after a key word, a password in an address, emails, home paths, any word of 32 or more letters and digits, the tester's own home folder, root path and user name. A secret written as an ordinary word, a short password with no key word before it, or a name of a person is not found. That is why every line is shown before the yes.
- A hidden word is replaced, never shortened, so the owner cannot tell two hidden values apart. The count of hidden things is shown to the tester, not written into the bundle.
- The user name is hidden as a whole word, so a user named like an ordinary word (for example `check`) also hides that word in the note.
- The bundle is a file in `.umwayi/feedback/` (or the file named with `--out`). It stays there after it is sent; nothing removes it. It is mode 0600, but anyone who can read the tester's files can read it.
- The terminal check is that standard input and output are terminals. It cannot tell a person from a program that drives a pseudo terminal; the test of this command does exactly that.
- Nothing is sent. The network mode is designed (in the pull request of W29) and not built, and the owner has not chosen a destination.

## Layer 10 front door (W59), found while building

### 288. A slow Kiro whoami now makes every Kiro start wait up to 30 seconds before it is refused

The Kiro login check waits up to 30 seconds for `kiro-cli whoami` before every Kiro start, `agent check`, `agent login` and `umwayi login`.

- A whoami that hangs costs 30 seconds each time before the refusal, twice as long as before. A goal run with Kiro agents pays it at every start.
- 30 seconds is a value from one report (about 10 seconds on a Mac), not a measurement over many machines. A machine where whoami takes longer than 30 seconds is refused every time, with the words that the sign-in could not be confirmed.
- No answer is still a refusal. umwayi cannot tell a slow network from a signed out account, so it starts nothing (fail closed).

## Rules (W58a), found while building

### 289. rules validate checks the form only, and a matcher with an unknown operator passes it and never matches

`umwayi rules validate` uses the gate's own reader, so it accepts what the gate accepts and refuses what the gate refuses. Two things follow.

- A matcher name that ends in an unknown `__word` (for example `command__endswith`; `__startswith` became an operator in W57) is not refused: it is read as an equals matcher on a field with that whole name, which no action has. The rule loads, `validate` says ok, and the rule never matches. For a No rule that is a rule that silently does nothing. Whether it should be refused is the owner's decision (W57); this task did not change the reader.
- It checks the form, not the meaning: a well formed rule that matches nothing, two rules that contradict each other, or a Yes rule wider than meant all pass.
- It reports the first problem only; fixing it can show the next one.

## Rules (W57), builder rules and the new matchers

### 290. the builder rules trust the cwd that Claude Code reports, and they match text, not shell syntax

- `cwd` is what Claude Code puts in the hook input. umwayi does not check it on disk, so a `cd` that the owner allowed changes where the next call counts as running. The builder rules allow no `cd`.
- `__prefix` does not resolve links: a link inside a worktree that points outside it is matched by where it sits.
- The No list is plain text. Shell syntax the list does not name is allowed when the line starts with one of the five commands, for example input from a file with `<` or `<<<`. A here document is not Yes, because it needs a newline and `__startswith` takes one printable line. Other options of the five commands are allowed, for example `git commit --amend` or `git add -f`.
- An unknown matcher `__word` still loads and is read as an equals matcher on that field name; it is not refused (the request assumed it was). Refusing it at load would change which existing rules files load, so it is left for the owner.
- `cwd` reaches the rules only from the Claude Code hook. Kiro's docs show `cwd` in one example only, so the Kiro hook does not send it, and the builder rules do nothing for Kiro.

## Goal orchestration (W9), found while building W56

### 291. A blocked builder is found from the logbook entries written while it ran

Since W56, a task whose builder was blocked by the rules gate needs the owner instead of failing. How the block is found sets its limits:

- The supervisor reads the `umwayi check` entries written between the builder's start and its end. Any check of a tool call in that time counts, also one by another helper or by the owner in the same root. A logbook that cannot be read with its checks gives no block, and the task ends as it did before W56.
- Only the last block is named. Earlier blocks of the same run are in the logbook as `umwayi check` entries.
- A block counts only when the builder then exited with 2, 3 or another code that is not 64, or exited 0 with no commit. A timeout, a budget stop, a stall or a loop keeps its own cause, and a builder that worked around a block and committed goes on to the tester.
- An action type outside the fixed list of `goalstate.BLOCK_TYPES` is shown as `tool_other`, and a Kiro MCP tool as `tool_mcp`; the logbook's `umwayi check` entry has the full type.
- With Kiro, an Ask me first also gives the hook's own queue row (`Kiro asks first: may it do TYPE?`), so the owner sees two rows: that one and the task's.
- The worktree of the blocked run is kept. After the owner adds a Yes rule and answers yes, the next `goal run` stops with `leftover` until the worktree is removed, as for any builder that asked the owner (exit 3) before W56.

## Goal map live read (W38b), found while building

### 292. The goal map page reads on open and on Refresh only, one page per server

`umwayi serve --page ui/dist/goal-map.html` serves the goal map page, which reads `GET /v1/goal-map`. These are its limits.

- The page shows the goal map as it was when it was last read. Nothing moves by itself: the owner presses Refresh. The line says when it was read (the `now` of the document).
- The read on open sends nothing until a token has been pasted, so a freshly opened page asks for the token first. A reload forgets the token.
- One server serves one page. To see the live view and the goal map at once, two servers are needed, each with its own root or port. The live view does not link the goal map (the owner decides that).
- Each Refresh is one logged read: two logbook entries, as for every read of the page (W6.R7.7).
- The page is served only if its SHA-256 equals `goalMapPage` in `build.json`, so a build of the ui that is not committed (or an edit by hand) makes the server answer 503 with the word `page`.
- The screenshot of W38b was taken in a browser that could not reach the sandbox's 127.0.0.1, so the page bytes and the `/v1/goal-map` answer were first fetched from a real `umwayi serve` and then handed to the browser for the same address. The requests the page sent were recorded: one `GET /v1/goal-map` with the token and no body, and nothing more.

## Goal orchestration (W9), found while building W55b

### 293. The first word of a blocked shell command is kept only when it looks like a program name

Since W55b, a `umwayi check` entry for a shell call that gets No or Ask me first ends with the first word of the command, and a refused plan names the place of its first bad context entry.

- The first word is kept only when it is lowercase letters (and `_ . + -`) with at most two digits at its end, 24 characters at most. Anything else is `other`. A lowercase word of letters only is kept even when it is not a program name, so a secret that is the first word of a command and has that shape would be written. A secret in any later word, in a `NAME=value` before the command, or in the folders of a path is never written.
- Only the first word is read. In `cd src && git push` the word is `cd`, and in `sudo rm -rf x` it is `sudo`.
- The shell types are `tool_bash`, `tool_powershell`, `tool_execute_bash`, `tool_execute_pwsh` and `tool_shell`. A tool of another type that runs a command (an MCP tool, for example) gets no command word.
- A plan refused for a context entry names only the first such entry. A context list that is too long, or files that are too big together, is still only `context`, with no entry named.
- `missing` also covers a context entry that is a link or not a regular file.

## The front door (W44), found while building

### 294. umwayi up checks what exists and makes nothing, so a fresh clone still needs three files copied

`umwayi up` is a thin layer over the existing commands. These are its limits.

- It makes no root. There is no `init` command, so a fresh clone still needs `umwayi.json`, `rules.yaml` and an `agents.yaml` (with working folders outside the root) before `umwayi up` passes its config steps. A missing or bad file is exit 64 at that step, after the lines before it.
- The ten minutes from a clone to a running goal were not measured on a clean machine. The agent sign-ins, the guide's first run and the owner's approval take most of that time, and none of them is done by `umwayi up`.
- "A running goal" here means a goal whose plan waits for approval: `umwayi up` stops after `goal start`. The owner still runs `goal approve` and `goal run`.
- The agent lines are the login check of `umwayi login`: they run each agent's version and login probes, which can take a few seconds each and may use the network of the agent's own tool. They do not run `agent check` in full (the rules check of a run is not asked).
- The supervisor and goal lines are those of `umwayi goal status`. With more than one goal they are all printed.
- Between the checks of `umwayi up` and the start of `goal start` the state can change (the kill switch turned on, a sign-in run out); `goal start` checks again and refuses on its own.

## The logo on the pages (W51), found while building

### 295. The logo on the pages is a drawing of the file, not the file

The owner's logo appears on the four local pages as an inline SVG made from the same shapes. These are its limits.

- The SVG was drawn by measuring the PNG (two dark rounded squares, the amber square and the hook), not traced. At the size of the pages (about 22 pixels) it matches the file; a large copy would show small differences in the curve of the hook and the corners. If the owner changes the PNG, `ui/src/logo.svg` has to be drawn again by hand; `tests/test_logo.py` pins the PNG's SHA-256, so a changed file fails until then.
- The pages do not use the PNG itself, because an image element is refused by the page tests and three of the four page policies allow no image at all. Using the file would mean changing those policies.
- The pull request template is used only when a pull request is opened on GitHub's own page. A pull request opened through the API or by a session with its own body text does not get it, and the logo there is loaded by GitHub from the raw address of main.
- No commit made for a goal carries a Made-with line: umwayi makes no commit, and asking the AI helper for one would be a request it may not follow.
- The goal map at phone width is wider than the screen (the map drawing, 920 pixels), as it was before W51; the logo does not change that, and there is no phone test of the goal map.

## Model routing (W48), found while designing

### 296. the records cannot yet show which model failed, how often a task was reviewed, or how big a change was

These are facts of the code today, found while writing the W48 design note. Nothing was changed.

- The model behind a run is known only for Claude Code, from its telemetry (`models` in the budget settle entry). Kiro sends nothing, so for Kiro, and Kiro Auto above all, only the word the owner typed is known.
- A task that fails is never run again (`failed` has no way out), so review rounds per task are always 1. A rejection is seen only as `Cause: guide_rejected`.
- No record says how many small facts were wrong; only pass, fail and unclear exist.
- The lines a task changed are not recorded (only the count of files), the context size is checked when the plan is read and not kept, and spend per role is kept only in memory. Budget settle entries carry no goal or task and are matched to a task by agent name and time window (the over-count of item 218), so a route record could name the wrong run's model.

## Goal orchestration (W60), the idle line

### 297. the idle line is printed only when someone runs goal status or umwayi up

- umwayi says a goal is idle only when the owner (or a script of the owner's) runs `umwayi goal status` or `umwayi up`. Nothing watches the goals, no timer or job prints the line, and nothing is sent anywhere. A goal can stay idle for days if nobody looks.
- The line names the next command but never runs it: `goal run` still needs the owner.
- A goal with a failed or stopped task before its queued tasks prints nothing new, because `goal run` would not start the next task; the failed or stopped task line above it is what the owner reads.
- It reads the task files. While a task file is behind the logbook (the status says so), the line follows the file, not the logbook.

## Enforcement (W41), found while writing the design

### 298. Enforcement is cooperative, and nothing counts the tool calls that never reached a hook

The design of W41 (`docs/enforcement.md`) is written; none of its options is built. Until the owner picks one:

- A rule is checked only when a hook asks. A program that a checked command starts (a test run, a script, a Python that writes `__pycache__`) reads, writes and connects without a check of its own. In a goal run the scope check after the builder sees only what landed in the worktree.
- Nothing in umwayi counts tool calls that ran with no `umwayi check` entry, so the absence of a recorded bypass in the real runs of Nov 15 is not evidence that none happened. The logbooks of those runs are not in the repo.
- Claude Code `agent run`, its cli chat and every Kiro start get umwayi's whole environment less a few credential names, so any other secret in the owner's shell reaches the helper and the commands it runs.
- The files that guard umwayi (`rules.yaml`, the logbook, `.umwayi/`, the hook files, the settings files) can be changed by a program a helper runs. The tamper check and the chain show an edit of the logbook; a change to another guard file is not detected after the run.

## Provenance and verify (W49 and W50), found while designing

### 299. No file has a provenance record yet, and AI helpers can use the owner's SSH agent

The design is in [provenance-design.md](provenance-design.md). Nothing of it is built. These are the limits now and the ones the design keeps.

- No file umwayi produced has a record, and `umwayi verify` does not exist. Nothing today can tell a file of a goal task from a file written by hand.
- Every AI helper umwayi starts gets the owner's `SSH_AUTH_SOCK`: `claude_env` and `kiro_env` in `umwayi/agents.py` remove only credential names. A helper whose rules let it run a command can ask the owner's agent to sign with any key it holds, for example a git commit signing key. Removing it is open question 7 of the note and needs the owner's word.
- When built, a record proves only that bytes came out of a checked umwayi task and that the owner's key signed its record. It does not prove the code is correct, safe or original, it is only on this machine, and the logbook that seals it can be rewritten in whole by someone who can write the root, unless an anchor kept elsewhere is checked.
- The Python structure fingerprint ignores comments, and some comments change what tools do (`# type: ignore`, `# noqa`). It differs between Python minor versions (3.10 and 3.11 agree, 3.12 differs, 3.13 and 3.14 agree), so a record made under one is compared by bytes only under another.

## Agent environment (W64), the SSH agent

### 300. removing SSH_AUTH_SOCK does not stop a helper from reaching an SSH agent or a key another way

W64 removes the two names `SSH_AUTH_SOCK` and `SSH_AGENT_PID` from every helper environment umwayi builds. That is all it does.

- A helper still runs as the owner's user. It can look for an agent socket by itself (for example under `/tmp/ssh-*` or a path the owner's shell config names), or open a socket of another program (gpg-agent, a keyring, a password manager) by its own path. The file permissions of the owner's user allow it.
- It can read a private key file the owner's user can read, such as `~/.ssh/id_ed25519`. The starter rule for secret paths makes the tool call a No only when the call goes through the hook and names the path in plain text.
- A name that points to an agent under another name (for example a variable the owner's tools define) is passed on as before; only these two names are removed.
- The removal is cooperative: it holds for helpers umwayi starts. A helper started another way gets whatever environment its starter gives it.

## Connectors (W72), found while designing

### 301. umwayi has no connector, and the gh login in the builder's sandbox is the owner's full account

These are facts of main `6525606`, found while writing `docs/connectors.md`. Nothing was changed.

- umwayi sends no message, mirrors no status and runs no scan on a timer: there is no email, push, Notion, error monitor or scan connector, and jobs allow only `report`, `check` and `queue-list`.
- The only GitHub reader in the repo is `tools/board_status.py`, which uses the public API with no token and so cannot read a private repository.
- In the builder's sandbox the `gh` CLI acts as the owner's full account, so a "read only" GitHub connector built on it would be read only by its argument list, not by the token's scope.
- An error monitor would end the line "no telemetry sent anywhere" of `docs/what-it-is.md`.

## Operations (W71), found while designing

### 302. a helper may outlive a killed supervisor, and the pid check needs /proc

The design is in [operations.md](operations.md). Nothing of it is built. These facts were read from the code at main 6525606 and were not run.

- The helper child is started in its own session (`start_new_session=True`, `umwayi/goalrun.py`). When the supervisor is killed, the next goal command marks the task `stopped` with reason `supervisor` (`goalstate.mark_lost`), but nothing stops the child. It may keep running until it ends by itself.
- `goal status` decides whether a child is alive by reading `/proc/PID/stat` (`umwayi/goal.py` `_pid_alive`). Without `/proc`, as on macOS, a live child is shown as `not running`.
- Nothing checks free disk space before a start, and `LOGBOOK.md` has no size cap.
- There is no backup of `.umwayi/goals/`: it is ignored by git, and no command copies it.
- `LOGBOOK.md`, `queue.md`, `rules.yaml` and `agents.yaml` carry no format version, and there is no migration code, while `docs/what-it-is.md` says formats can change.

## Signing (E5), found while designing

### 303. an SSH signature holds no trusted time, and nothing refuses a private key in the repo today

These are facts measured or read on Nov 16 while writing `docs/signing.md`. Nothing was changed.

- `ssh-keygen -Y verify` (OpenSSH 9.9p1) compares a key's `valid-before` and `valid-after` with the time of the verify, not the time of the signing. After a key is retired, every old signature fails a bare verify unless the verifier passes `-O verify-time` with a trusted date, which for umwayi is the date of the logbook entry.
- In an allowed signers file the options must be joined by commas with no space; a space makes the line an invalid key.
- No check refuses a private key header in a tracked file today; the W62 secret scan is designed, not built.
- The starter secret path rules name `id_rsa` and `id_ed25519`, not a key file under another name.

## Merge gate (W63), found while designing

### 304. an agent can act as the owner on GitHub today, and a merge-ready pass says nothing about whether the work is right

These are facts read on Nov 16 and limits of the design in `docs/merge-ready-design.md`.

- Any token on the machine where helpers run can be used by a helper. In today's build sandbox, `gh api user` returns the owner's account, so any GitHub review, label or comment the owner can make, an agent there can make too, and none of them shows the owner's approval.
- The ruleset requires only `result`, and does not require a branch to be up to date with main (`strict_required_status_checks_policy` is false). The branch on GitHub at merge time may not contain main.
- A merge-ready pass would check form, not truth: an invented claim in a design note, a test that proves less than its name, or an unwise design all pass.
- A limits part cannot stay unnumbered: `goal docs check` fails until the build numbers it, and `tools/merge_main.py` renumbers it. So the design checks that the number is the one the build gives, not that the part has none; the owner decides which reading is meant.

## Guidance (W66), the merge main wording

### 305. the merge main entry says the supervisor records the paths and asks the owner, but no supervisor runs merge_main yet

- The new wording of `merge-main-before-push` says that on exit 3 the supervisor records the printed paths in the logbook and asks the owner. Today `tools/merge_main.py` is run by a builder session by hand; the goal supervisor (`umwayi/goalrun.py`) does not run it, so no code records those paths or adds the question. Until it does, the owner sees the paths only in the session's report.
- The steering line the entry comes from, rule 2 of `.kiro/steering/builder-workflow.md`, still says "ask the guide with those paths". A builder that reads the steering file gets the old words. The entry's `source_hash` pins that line, so changing it needs the hash updated in the same commit.
- `text` is limited to 200 characters, so it says "logs the printed paths"; the prompt line has the full words "records the printed paths in the logbook".

## Goal orchestration (W54), found while building the proposed budgets

### 306. A proposal has history only from tasks run after W54, and its history is per task

The proposed task budgets of W54 read the measured spend of each role from the task files (`measured_uu`). What follows:

- Only tasks run after W54 have it. Until 5 tasks of the same platform, model and effort reach review, a Claude Code role comes from `umwayi budget calibrate` (20 measured runs over 7 days) or is `no history`, and the owner types the number.
- The tester's and the check's history is their spend per task, not per run. A task whose tester ran twice (after the owner answered yes) counts both runs as one sample.
- A role's history counts only when every one of its runs was settled with a measured reading. A run settled from token counts at the rates in units.yaml (`declared`) or at the worst case (`unknown`) is not history.
- The design note said the `started` events give the model and the effort; they do not. The builder's model and effort come from the packet, the tester's and the guide's from `goal.json`.
- A Kiro term is the declared run or the unknown worst case, capped at per_run. A declared Kiro run above per_run gives a term of per_run, and that run is still refused at its start, as before.
- `calibrate` names Claude Code's own model id in its settle entries (for example `claude-sonnet-5`), while the owner gives a model word (for example `sonnet`). They match only when the words are the same; otherwise the number for all measured runs is used.

## Rules library (W76), found while designing

### 307. a rules set applies to the whole root, not to one agent, and rules cannot express a budget size

These are facts of main `25b3a47`, checked while writing `docs/rules-library.md`. Nothing was changed.

- The action an adapter hook sends names the platform and the tool, not the agent of `agents.yaml`, so a rule cannot single out one Claude Code helper of a root. A read only set makes every Claude Code helper of that root read only.
- Rules match words: there is no less-than matcher, so a budget size cannot be a rule; it is set in `units.yaml`.
- A matcher with an unknown operator is read as an equals matcher on a field no action has, so a copied rule that uses one never matches and nothing says so.
- Text matching cannot see network use by code that names no listed word: `python3 -c "import urllib.request"` matched no rule of the no network set.

## Owner status (W77), found while designing

### 308. no single place lists what waits for the owner, and queue rows have an age but no deadline

These are facts of main `25b3a47`, found while writing `docs/owner-status-design.md`. Nothing was changed.

- What waits for the owner is spread over `goal status` (plan approvals and tasks in needs owner), `queue.md` (decisions and tasks, many added by an Ask me first), `umwayi rules due`, `umwayi kill status` and `umwayi logbook verify`; no command lists all of them.
- A queue row has no deadline, only the date of its `umwayi queue add` entry, so a waiting decision can stay open for ever without anything saying it is late.
- `umwayi stalls check` reads a JSON file of events that nothing produces, so no command lists stalled sessions across goals.
- Exit 2 already means a No, a refusal or an unexpected error in every command (product rule 8), so a new command that also uses 2 for "items wait" must say which in its output.

## Shared memory (W70), found while designing

### 309. no note between sessions is hashed when written or checked when read, and helpers may write memory and steering with an Ask

These are facts of main `6525606`, found while writing `docs/memory-supply-chain.md`. Nothing was changed.

- `memory/`, `docs-parts/`, `.kiro/steering/` and `tasks.md` hold the notes a helper or a later session reads, and none of them is hashed in the logbook when written or compared when read. A note changed in between is used as it is. The packet of a goal task is the exception: its approval holds its SHA-256.
- The starter guard lists do not name `memory/` or `.kiro/steering/`, so a helper's write to them is Ask me first, not No.
- Claude Code, Kiro CLI and OpenCode are checked for a minimum version, not pinned by a hash; OpenCode also downloads `ripgrep` by itself (item 191).
- umwayi-os itself is built by AI builders in branches and merged by the owner; that process is not an app and is not covered by an app's permissions.

## Verification (W73), found while designing

### 310. umwayi-os is not yet built under its own gate, and its mutation passes were chosen by the writer of each change

These are facts of main `6525606`, found while writing `docs/independent-verification.md`. Nothing was changed.

- The builder sessions that build umwayi-os do not run through umwayi's gate; they follow the written builder rules, CI checks each pull request and the owner merges. The repo does not show that their tool calls were checked by umwayi, so "built under its own rules" cannot be claimed for them.
- The mutation passes the repo records were planned, run and reported by the builder of that change, on its own tests.
- In a goal run the tester runs in the builder's worktree, so it can read the builder's status and limits parts, and the guide's check is given the tester's evidence text.
- A tester on the same platform and model as the builder is a warning only (W9-Q2), and the model is not in the in-review entry.

## The work ledger and stall handling (W65), found while designing

### 311. umwayi has no record of pull requests, and a stalled task cannot be restarted

The design is in [work-ledger-design.md](work-ledger-design.md). Nothing of it is built.

- No umwayi file holds a PR number, a branch head on origin or a CI result, so umwayi cannot say which branch is next to merge. `goalgit` has no read of whether a branch contains main, and none of `refs/remotes/origin/`.
- A stalled helper ends its task `failed`, which is terminal, and the goal halts. W9.14 retry is not built, so nothing can start the task again except a new goal.
- The stall time is the constant `STALL_SECONDS` (1800) in `umwayi/goalwatch.py`; the owner cannot set it. The supervisor stops a stalled helper without asking the rules gate.
- `umwayi stalls check` still reads a JSON file that nothing writes.
- The core may not import a network module, so a probe of PR checks cannot be a command of `umwayi/` without the owner's word.
- Every `kiro-cli` session fact in the design is from the Kiro docs and was not tried: the fields of `--list-sessions`, whether `--resume-id` works with `--no-interactive`, the fields of `diagnostic --format json`, and what SIGTERM does to an unsaved turn. Whether `--resume-id` reaches a Kiro web session is an owner test.
- No measured quiet gap per role exists; the proposed default of 30 minutes is today's constant, not a measurement.

## The stalls producer (W65, E6), found while designing

### 312. no helper says whether it is thinking or hung, and no session list is confirmed

The design is in [work-ledger-design.md](work-ledger-design.md), "The producer for the stalls check (E6)". Nothing of it is built.

- None of Claude Code, Kiro or OpenCode reports whether a quiet run is thinking or hung. The producer sees only output bytes, the worktree head, tool call entries and check results, so a long silent thought looks like a stall.
- No helper's session list is confirmed: Kiro's `--list-sessions` fields are unknown, Claude Code's transcript format is not documented in the repo, and whether OpenCode offers a session list over ACP was not checked.
- The `umwayi check` entries of tool calls carry no goal or task id, so they show life only by time.
- OpenCode cannot report to a goal at all until W9.13 is decided by the owner: `agent run` refuses it.
- Kiro gives no spend per run; units.yaml counts its runs.

## Guidance audit (E3 and E4), found while designing

### 313. seven advise rules have no built machine check yet, and the idle line can run at most daily on today's schedule

These are facts of the W62 branch, found while writing E3 and E4. Nothing was changed.

- For seven advise entries whose only check is Claude or the guide, nothing built replaces it yet: explain-ai-output, rewrite-broken-base, check-output-against-goal (only an agent's verdict exists), questions-carry-recommendation, do-it-yourself-first, pr-description-sections and safety-no-secrets-in-repo.
- The schedule allows `daily`, `weekly` and `monthly` only, so a timer for the idle line can run at most once a day without a change to the schedule spec.
- Jobs may run only `report`, `check` and `queue-list` today, so the idle check needs a new job word.

## Guidance audit (W62), found while designing

### 314. most advise entries are checked by tests the loader cannot name, and five rules cannot be checked by a machine

These are facts of the code at main `7bca468` and limits of the design in `docs/enforce-audit-design.md`.

- An `enforce` entry must name a registered task-record check, so a rule that a CI test already proves can only be labelled advise today. 11 of the 26 advise entries are such rules.
- Five advise rules leave no record a machine could read: explaining AI output, rewriting a broken base, writing tests first, doing it yourself first, and a question in a chat carrying a recommendation.
- A `proof` would show that a named test exists, not that it still tests what the entry says, and a passing test shows the behaviour only on the inputs it tries.
- Whether a person pushed to main is held only by GitHub branch protection, which the repo cannot show.
- The pull request headings of builder rule 8 (Built, Not built, Could not verify) differ from the headings recent pull requests use.

## Threat model (W67), found while writing it

### 315. a helper can pass the owner's terminal check, answer the queue, edit units.yaml and guidance.yaml with an Ask, and reach the owner's SSH agent on main

These are facts of main `4f6ab21`, found while writing `docs/threat-model.md`. Nothing was changed.

- The owner commands of `umwayi goal` check that stdin and stdout are a terminal. A pseudo-terminal passes that check, and a helper with a shell can make one (for example with `script`). No test covers this, and no starter rule denies these commands, `umwayi queue answer` or `script` to a helper.
- `umwayi queue answer` has no terminal check. Answering does not start anything, but it can close or answer a question before the owner sees it.
- The guard lists of the starter rules do not name `guidance.yaml`, `units.yaml`, `agents.yaml`, `tools/`, `.kiro/steering/` or `umwayi/`, so an edit of them is Ask me first, not No. A change of `units.yaml` is logged, not refused.
- On main every helper still inherits `SSH_AUTH_SOCK`; W64 removes it on its branch.
- An AI session that the owner opens outside umwayi is gated only if its own settings name the umwayi hook; the repo cannot show whether it does.

## Untrusted content (W68), found while designing

### 316. the gate cannot see what an agent read, and a Claude Code or Kiro run gets every credential variable the owner's shell holds except a fixed list

These are facts of main `4f6ab21`, found while writing `docs/untrusted-content.md`. Nothing was changed.

- The hooks check a tool call before it runs and see only its type and a few input fields. They never see a read's result, keep no memory of earlier calls in the session, and cannot tell whether a call was caused by something the agent read.
- `claude_env` and `kiro_env` remove a fixed list of names (the Anthropic and Claude Code credential names, `KIRO_API_KEY`, and the telemetry names). Any other credential in the owner's environment, such as `GITHUB_TOKEN`, `GH_TOKEN`, `AWS_*` or `SENTRY_*`, reaches the run. The ACP chat and OpenCode use allow lists and do not pass them.
- No starter rule refuses `gh pr merge`, signing commands, or an edit of `units.yaml`, `guidance.yaml`, `agents.yaml` or `.kiro/steering/`; they are Ask me first.
- The fixed prompts of the guide, the builder and the tester do not tell the helper to treat files and tool results as data.

## Network and credentials (W69), found while designing

### 317. a helper can reach any host and cloud metadata address, and holds every credential variable but a fixed list

These are facts of main `4f6ab21`, found while writing `docs/network-credentials.md`. Nothing was changed.

- umwayi sets no network limit on a helper. Shell commands, web tools and MCP tools are Ask me first by the starter rules, but the owner's Yes rules and the programs a checked command starts reach any host the owner's user can reach.
- No rule or check names a cloud metadata address such as `169.254.169.254`. On a cloud machine a helper can ask it for the machine's credentials.
- Claude Code `agent run`, its cli chat and every Kiro start get the owner's environment minus a fixed list of names, so other tokens and cloud keys in the owner's shell reach them (item 88 for Kiro).
- There is no way to give a run a credential for that run only: a credential reaches a helper only if it is already in the owner's environment or on disk.

## CI (W47c, W47d), found while measuring tests/test_merge_main.py

### 318. The ui verify in merge_main runs once when no ui file changed, and twice when one did or the tool cannot tell

`tests/test_merge_main.py` took about 860 s after W47c (1299 s before). Most of that was the ui verify, `python -m unittest tests.test_ui_package` (about 20 s), which `merge_main` ran twice in every run: once in its verify pass and once in the final pass that checks every file again.

After W47d the final pass skips a `python -m unittest tests.NAME` verify when no file of its path list changed since that verify last passed, and prints one line: `skipped the last verify of python -m unittest tests.test_ui_package: no file of its path list changed since it passed`.

- **The path list** is the one `tools/ci_map.json` already holds under `python` for `tests/NAME.py`. For the ui verify it is `.gitignore`, `ui` and `ui/dist`. The verify has no other list and none was made up. It is fixed in `verify_paths` in `tools/merge_main.py`.
- **Changed** means the content hash of any file under those paths differs between the moment just before the verify last ran and the final pass. A rewrite with the same bytes is no change; a file added, removed or edited is.
- **The verify still runs** (as before W47d) when a file of the list changed, when the tool cannot tell (no `ci_map.json` or no entry for that test, a file it cannot read, a file that is not a file, a folder or a link, an `OSError`), and for every verify that is not `python -m unittest tests.NAME` (for example `tools.ci_map check`, which has no path list).
- Not changed: the exit codes (0, 2, 3, 64), the first verify pass, the regenerate commands and the checks that a command wrote only listed files. A merge that regenerates `ui/dist` is verified once, after the build; the final pass skips it if nothing changed since.
- The seconds in `tools/ci_shards.json` are from CI reports and were not changed. The new time of `tests/test_merge_main.py` on CI is known only after a CI run.
- Still open: most of the time of the ui verify itself is its own regular expressions and the copies of the ui tree for each planted fault in `tests/test_ui_package.py`. Changing that file is the owner's decision.

## Enforced by default (W78), found while designing

### 319. enforcement is cooperative today; the enforced default, the mode switch and umwayi enforce check are not built

These are facts of main `8b6e079`, found while writing `docs/enforced-default-design.md`. Nothing was changed.

- There is no `enforcement` setting. Every helper start is gated by hooks the helper's platform runs, and umwayi confines no helper process. Until the build tasks of the note are done and one real enforced run has finished a goal, every page says enforcement is cooperative today.
- A confined helper would need a broker to protect the logbook and the guard files. No broker exists, and a helper that can write them can edit them (the chain shows an edit; it does not prevent one).
- The owner terminal check can be fooled by a pseudo-terminal, and a session opened outside umwayi has no run marker. Both stay limits until confinement is built.
- On Linux, Landlock limits TCP by port, not by host name, and only from kernel 6.7 (ABI 4). Seatbelt on macOS is deprecated and no CI runs on macOS.
- Kiro web sessions cannot be confined or inspected by umwayi-os.

## OpenCode as a goal helper (W9.13), found while designing

### 320. OpenCode cannot take a goal role, and its spend can only be declared, never measured

These are facts of main `7616643`, found while writing [the W9.13 design note](opencode-goal-helper-design.md). Nothing was changed.

- `umwayi agent run` refuses an OpenCode agent (exit 64), so no goal role can use OpenCode. Only the chat start of 10.48 exists.
- umwayi reads no usage report from OpenCode. When W9.13 is built, an OpenCode run is declared by a `units.yaml` rate or unknown, never measured, and `budget calibrate` cannot propose a rate for it.
- No effort flag for OpenCode is confirmed on a real install, and the owner's real check of 10.51 (version, a non-interactive run, its exit code, its output shape, whether it needs a terminal) is not done.

## Enforced by default (W78a), found while building step 1A

### 321. the enforcement mode is only recorded and shown; nothing is enforced yet, and the switch is not protected from a helper

These are facts of main `7616643` plus step 1A. The setting, `umwayi enforce check` and `umwayi enforce set` exist. Nothing else of `docs/enforced-default-design.md` is built.

- No part of enforced is built (launcher, platform sandbox, confined process, broker, detect-after), so `umwayi enforce check` reads `refused` for every part, and no start is gated by the mode. Every page still says enforcement is cooperative today and enforced where built.
- `.umwayi/enforcement.yaml` is not on a guard list, not denied to helpers by a rule, and not on the C1 watched list (that list is not built). A helper that can write it can write `cooperative`. Two things limit this: a file that no logbook entry explains is Ask me first (exit 3) at `umwayi enforce check`, and an `until` more than 30 days ahead is exit 64. Closing it is step 1B (the owner's decision) and the later steps.
- The terminal check of `umwayi enforce set cooperative` is the one of the goal owner commands (stdin and stdout are terminals), unchanged, plus a typed word. A helper that fakes a pseudo-terminal passes both (open question 1 of the design note).
- The mode in the start entry names the agent's mode only. A mode set for one goal shows in the goal prompts, `goal show` and the status line, not in the start entry.
- A settings file that cannot be read shows as `enforced` in the status line, the prompts and the start entry, with its reason, and is exit 64 at `umwayi enforce check` and `umwayi enforce set`.

## Enforced by default (W78b), found while building step 1B

### 322. the owner's commands are denied by text match only, and umwayi queue answer still has no terminal check

These are facts of the W78 step 1B branch.

- The twelve new No rules and the always owner stop match plain text, like every `__contains` rule. A command written to avoid the words (a variable, another spelling, a script written first and run later) gets past them. Ask me first for every shell command stays the real guard, and only confinement (W78 step 6 on) closes it.
- `umwayi queue answer` has no owner terminal check. A helper's shell call that names it is No by rule and never Yes by the always owner stop, but a process that does not go through a hook can still run it. Adding the check changes the command for the scripts and the fourteen test files that run it without a terminal, so it is the owner's decision (see the W78b status part).
- The terminal check of `umwayi enforce set cooperative` and of the goal owner commands is stdin and stdout being terminals. A helper that opens a pseudo-terminal passes it; the new rules deny `script` and `unbuffer` by name only.
- The edit rule for the tools folder matches any path with `tools/` in it (for example `ui/tools/`), so it refuses more than the root's `tools/` folder.
- The twelve rules are in the repo `rules.yaml` only, not yet in the example files under `adapters/` that an owner copies.
- `.umwayi/enforcement.yaml` was already denied to helpers by the `.umwayi` entries of the older guard rules; limits part W78a said it was not on a guard list, which was wrong for edits and named shell commands.

## Enforced by default (W78c), found while building the queue answer terminal check

### 323. umwayi queue answer requires the owner's terminal; the adapters example files have the W78 guard rules but are not tested against a real install

These are facts of W78c.

- `umwayi queue answer` now exits 3 from a pipe or any non-terminal context. Scripts, CI jobs and tests that ran it without a terminal must use `tests/ptysupport` or give the command a real terminal.
- The owner terminal check is stdin and stdout both `.isatty()`. A helper that opens a pseudo-terminal passes it; the new rules deny `script` and `unbuffer` by name only (limits part W78b).
- The 12 W78 No rules in the four `adapters/*/rules.example.yaml` files are copies of `rules.yaml`. They are tested in `tests/test_starter_rules.py` for the OpenCode example. The other three examples are only compared by verdict and matchers, not by an instruction-level test on a real install.

## Test support without /proc

### 324. product code still reads /proc and is unverified on macOS; the tests no longer need it

- Three test helpers used to read `/proc` and now fall back to `ps` where `/proc` is missing: `alive` in `tests/agents/support.py`, `wait_quiet` in `tests/whole_system_support.py`, and the fake agent in `tests/agents/fake_agent.py`. Where `/proc` exists (Linux) they read it exactly as before.
- Product code still reads `/proc` and is Linux only: `umwayi/agents.py` (descendant scan), `umwayi/logbook.py` (the writer's start time, `unknown` without it) and `umwayi/goal.py` (`_pid_alive` and the lock holder). What these do on macOS is not verified. Items 48 and 302 describe the effect.
- Other tests also read `/proc` and are not changed: `tests/test_scan_receiver.py`, `tests/serve/*`, `tests/adapters/test_opencode_plugin.py`, `tests/goal/wholesupport.py`.

## Goal orchestration (W9), found while building the goal command words

### 325. a refused protected path is named by the protected list entry, not by the path the plan gave

These are facts of the change that made the goal commands say what they know (R2.2 and R2.3 of the 2026-11-18 recordings).

- A plan refused as `protected` names the task and the protected list entry that matched (`protected: task 2, docs-parts/`). It does not name the path the guide wrote, because that text comes from the guide (W55b). When the guide listed `docs-parts/known-limits/X.md`, the owner sees `docs-parts/`.
- Only the first protected path of a plan is named, as with a context entry. A plan with a bad `files` entry that is not protected is still only `files`.
- `goal approve` prints its summary after every check has passed and before it writes. It asks no question: the owner's approval is still the typed command at a terminal. The summary is for the owner to read in the record of the terminal; it cannot be answered.
- The enforcement lines show the mode as umwayi reads it for each agent. Nothing is enforced yet, so the lines say what is recorded, not what is stopped (item 321).

## Goal orchestration (W9), found while building the failed-task report

### 326. the tip of a failed task is read when it ends, and option (b) is advice to a model

- The branch and tip of a failed or stopped task are written when the task ends, by reading the head of the kept worktree. A task that failed before this change keeps `(none)` in its file and report. A failure with no commit, or a worktree that is gone or cannot be read, also records nothing, and the report says `(no commit was recorded)` when a builder ran.
- The tip is the head at the moment the task ended. It is not checked against what the scope check or the tester saw, so a head that moved after a failed check is shown as it is.
- `Worktree:` shows `(exists)` or `(removed)` by looking at the path once, when the report is made. It does not show that the worktree is clean or that it is the one the builder used.
- Option (b) is text in two prompts. A tester can still read "only" literally and fail a check, and it can say pass for a task that changed another file. The guide's wording of the check is not changed (option (a) is not built). Only a real run with an unhelped guide shows whether the problem is gone; none was made.
- A stopped task whose builder was killed in the middle can record a head that holds half of the work.

## Enforced by default (W78d), found while fixing the umask of the terminal test helper

### 327. the terminal test helper passes the umask only where Popen does, and only to the child it starts

- `tests/ptysupport.py` now gives `umask` to the child on both paths. The umask is the one `subprocess.Popen` sets in the child after the fork. It does not change the umask of the test process, and a grandchild that sets its own umask is not affected.
- `subprocess.Popen(umask=...)` needs Python 3.9 or later. The CI runs 3.10 and 3.13.
- The test shows the mode of a file made by a `python3 -c` child. It does not run `umwayi` on a terminal with a umask, so a mode of a file written by umwayi itself on that path is not checked here.

## Goal orchestration (W9), found while building the F1 follow-ups

### 328. option (a) is advice to the guide, and the worktree line states the rule of the code at the time of the report

- The sentence in the planning prompt is advice. A guide can still list a part file in `files` (the plan is then refused as `protected`) or write a "no other file" check (the plan is accepted, and the tester is told in option (b) to judge it without the part files). Nothing refuses such a check at the plan stage, by decision: word matching misses and hits wrongly.
- Only a real run with a guide that gets no help shows whether (a) and (b) together remove the failure. None was made.
- The `Worktree:` line says what the code does at the moment the report is made: a failed, stopped or needs-owner task keeps its worktree, and a task in review loses it after the merge when the tree is clean. A later change to the cleanup would make the line wrong until it is changed too; the test `test_a_failed_tasks_worktree_is_still_there_after_another_run_and_the_report_says_so` fails then.
- A merged task whose worktree could not be removed (not clean, or git refused) shows `exists` with no rule.

## Enforced by default (W78), found while building step 2

### 329. the allow list applies only under a mode file that says enforced, and it is a guess for Claude Code and Kiro

- The scrub applies to a start only when a mode file (`.umwayi/enforcement.yaml`) exists and says `enforced` for the agent, or cannot be read. With no mode file, which is today's default and which reads as enforced everywhere else, and for a `cooperative` agent, a start keeps the old deny lists and gets no `UMWAYI_RUN`. The default is not applied here because no part of enforced is built yet. Build step 10 flips it with the README and the other pages. Until then a root with no mode file is as it was.
- The allow list is the one of the ACP chat plus `TERM` and `COLORTERM`. One tiny real Claude Code goal (a file and a unittest, a Claude subscription, no `env_keep`) passed under it on 2026-11-22, after two bytecode fixes (`adapters/NOTES-layer10.md`). Kiro, a larger goal, a toolchain or a proxy were not checked. A helper or a tool it runs that needs another variable (a toolchain, a proxy name, `GH_HOST`) fails until the owner lists it in `env_keep`. Each case found in a real run belongs in `adapters/NOTES-layer10.md`.
- A goal set to `cooperative` does not relax an agent's start: `agent run` does not know the goal, so only the agent's own mode counts. That is the stricter way.
- `env_keep` passes the value the owner's shell holds when the start happens. It does not read any file and never logs a value. A name that is listed and not set passes nothing.
- The allow list stops secrets in the owner's environment. It does not stop secrets on disk (`~/.aws`, `~/.ssh`), network use, a hook that does not run, or an agent the owner starts by hand.
- `UMWAYI_RUN` is made by umwayi from the run id of the budget entry. A hook that reads it is not built; nothing yet uses it, so it only lets a later step tie a call to a start. A helper can read and copy it, so it is not a secret and not a proof.
- The goal supervisor sets `PYTHONDONTWRITEBYTECODE=1` for its helpers, so the allow list passes it (`agents.SUPERVISOR_ENV`). The first real goal run found this: without it the tester's Python wrote a `__pycache__` into the worktree and the task failed with `readonly_role_changed_tree`. The tests with fake agents could not show it. A new name the supervisor starts to set must be added to that list, and nothing checks it by machine.
- `umwayi enforce check` still reports every part of enforced as refused; it does not yet say that the environment part is built.

## OpenCode as a goal helper (W9.13), found while building it

### 330. an OpenCode role was tested against a fake only, its spend must be declared, and nothing confines it

- No goal was run with a real OpenCode in a role. The run of `agent run` and the goal scenarios use the fake `opencode acp` of `tests/agents/fake_opencode.py`. The real check of 10.51 (OpenCode 2.3.0, 2026-11-22, `adapters/NOTES-layer10.md`) shows `opencode acp` over pipes, one prompt, one `stopReason` and exit 0 when standard input closes; it was not run through `agent run`. The first real goal run with an OpenCode role is the owner's stop 7.
- A run is never measured. With no `run_micros` for `opencode` in `units.yaml` it settles as `unknown` and counts at `limits.unknown_worst_case` (100 UU by default), which is more than most task budgets: the budget then stops the task. Declare a rate first (the note proposes 150000 micros, 15 UU, labelled a best guess).
- Ask me first is rejected in a run, not queued as a question: nobody is at the terminal. A task whose OpenCode role was blocked ends at the supervisor's own checks (no tag, or the tester's verdict), not at a prompt.
- The supervisor's own rules decide what a tag is (the nonce of the prompt, one tag, the role's limit), and an OpenCode role is read like a Kiro one: no tag, a second tag or a tag over the limit is the same failure word. A reply that quotes a tag line of its own is read by the same rules.
- Descendants are tracked through `/proc` once a second, as in the chat (limit 324): where `/proc` is missing (macOS) only the agent itself is stopped.
- Nothing confines the helper (W78 B2 is not built). A program an allowed command starts can do what the owner's user can do. "Tester and guide first, a builder after five clean tester runs" is advice; no rule or check enforces it.
- `agent check` of an OpenCode agent still says "chat" in its last lines; the checks are the ones a run uses.
- `PLATFORM_OPTIONS` (the platforms that take a model and an effort from `goal approve`) is unchanged. A model for an OpenCode role comes from `agents.yaml`; an effort is refused until a documented flag is confirmed on a real install (it was not, on 2.3.0).

## Enforced by default (W78), found while building step 3

### 331. the watched files are read twice, so a change made and undone, and a change by another process, are not told apart

- The files are read before the helper starts and after it ends. A change that is made and undone inside the run is not seen. Nothing stops the change as it happens, and nothing undoes it afterwards: it is seen at the end, and the task stops there.
- The finding does not say who changed the file. The owner, a script or another goal can change a watched file while a helper runs, and the finding is the same. That is the stricter way: the owner decides.
- Only the files of the list are read: the mode file, `guidance.yaml`, `units.yaml`, `agents.yaml`, `rules.yaml`, `autonomy.yaml`, `.kiro/steering/umwayi` and the `tools/` folder. The hook files of Kiro and the Claude Code settings files, `umwayi.json`, `.git/config` and `.git/hooks/` of W41 C1 are not on it. The list is fixed in `umwayi/watched.py`.
- A folder is read as a whole (every file by name and content, links not followed). More than 2000 files, or a file over 32 MiB, are not read in full: a change in the part that is not read is not seen, and a file that cannot be read counts as changed when it was readable before.
- A planning run that changes a file has its plan refused (`guard`), and the plan worktree is removed when it is clean, as for any refused plan.
- A watched file changed by the helper inside its own worktree (a copy of the repository) is not the file of the root and is not seen here; the scope check of the task refuses a protected path in the worktree.
- C2 (a tool call that no hook checked) is not built, and `umwayi enforce check` still reports `detect-after` as refused.

## Guidance items of W78 point 5

### 332. The task card, the refusal step and the counts are guidance and bookkeeping, not enforcement

These are facts of the code of this change.

- The task card is text. A model can ignore it. The gate and the scope check decide.
- The rules in the card are matched by the `platform` of a rule. A rule written with another matcher is counted as a general rule and its text is not shown.
- The `Allowed next` step is one fixed sentence for each answer. It does not say which action would be allowed.
- Refusals written by `umwayi check` itself, without the adapter gate, have no step. Only the adapters add it.
- The counts cover calls that went through `umwayi check` while the task ran. A helper whose calls never reach the gate is counted as zero. A count of zero is not proof of obedience.

## Enforced by default (W78), found while building the broker (step 5a)

### 333. the broker exists and is tested on its own, but nothing starts it, nothing asks it and nothing is confined

These are facts of the code of this change.

- `umwayi/broker.py` is built alone. No supervisor starts it, no hook of Claude Code, Kiro or OpenCode connects to it, and no confinement stops a helper from writing the logbook itself. So it protects nothing yet.
- Only `check` and `answer_status` are served. `log` is not built (open question 3 of the design: recommendation, add it when a fact is found that only the hook knows).
- The cause word `broker_lost` is not added. `Handle.lost()` says the broker has ended, and `ask` gives No when no answer comes, but no task is stopped by it.
- Every request is answered in the broker's main thread, one at a time, because the logbook write must run there. A slow `check` (a logbook lock held by another process) delays the next request. A reader thread holds one of the 16 connections for up to 10 seconds, so 16 clients that send nothing keep every other client waiting for that time; the 17th is told `busy`.
- The deadline and limits are constants of the broker's code, not settings.
- A Unix socket path is short (104 bytes on macOS), so the run folder must be a short path.
- It was run on macOS here and in CI on Linux. Nothing was run in a confinement. Whether the platforms let a hook connect to the socket is not checked.
- The queue row of an Ask me first holds the run id and the action type only. The row title is `Ask me first in run RUNID`, so one run has at most one open row at a time.
- `answer_status` reads the newest row of the run; it never returns the answer text.

## Enforced by default (W78), found while building W41 B1

### 334. the Claude Code sandbox settings are passed and the tools are looked for, but nothing tests that the sandbox holds

These are facts of the code of this change. No real Claude Code ran with the sandbox on.

- A start under a mode file that says `enforced` passes `{"enabled": true, "failIfUnavailable": true, "allowUnsandboxedCommands": false}` with `--settings`. A cooperative agent and a root with no mode file are unchanged.
- umwayi reads back the settings text it would pass and looks for `bwrap` and `socat` on PATH (Linux). It does not run them, so a tool that is on PATH and broken, or an Ubuntu AppArmor rule that blocks `bwrap`, shows up only when Claude Code itself refuses to start (`failIfUnavailable`).
- A managed setting of Claude Code, which beats `--settings`, can change the sandbox. umwayi does not read managed settings.
- The sandbox covers the shell commands Claude Code runs and what they start. The built-in Read, Edit and Write tools, hooks and MCP servers stay outside it (Claude Code's own docs). The write access of the sandbox is Claude Code's default (the working folder); umwayi sets no `filesystem` keys.
- The Claude Code ACP adapter takes no `--settings`, so an `enforced` ACP agent is refused with reason `profile`. The owner sets that agent cooperative, or uses transport cli.
- `umwayi enforce check` still reports confinement as refused for Claude Code: the sandbox is one of the parts of confinement, not all of it.
- Kiro and OpenCode have no such sandbox. They need B2.

## Enforced by default (W78), found while building W41 C2

### 335. unchecked tool calls are found after the run, from the platform's own report, and only for Claude Code

These are facts of the code of this change. No real Claude Code ran with it; the tests use a fake `claude` that reports the events the Claude Code docs describe.

- It is applied only to a `claude -p` run under a mode file that says `enforced` (or cannot be read). A cooperative agent, a start with no mode file, a chat and Kiro and OpenCode are not checked.
- It finds a call after it ran. It does not stop it and does not show what it did.
- It depends on Claude Code sending the log events `tool_result` and `tool_decision` with `tool_use_id` and `tool_name`, and on the hook input carrying `tool_use_id`. The names were read from the Claude Code docs (part of those pages was a summary); a real run has not confirmed them. If the names are different, every run reads as "cannot tell" or finds nothing.
- Without a log report (no `api_request` event counted), or with a tool id that is not plain, the run says "cannot tell" and exits as it would have. A helper that turns off telemetry therefore hides its calls. Telemetry is set by umwayi's environment, but a managed setting of Claude Code can override it.
- `tool_result` is not emitted for a rejected call; a `tool_decision` event is. A call the hook denied has a check entry, so it is not a finding.
- A helper that never runs a hook and also never reports (both turned off) is not found. This is the same gap as with watched files: a process that does not ask is not checked.
- The cap is 20000 ids a run; a run with more reads as "cannot tell".
- Each unchecked call counts as one guard finding in the task's counts entry. A count of zero is not proof of obedience.

## Provenance record (W49), found while building the record

### 336. the record exists but nothing signs or verifies it, and it is off unless the owner turns it on

These are facts of the code of this change. The record is made by the supervisor and read by nothing yet.

- `umwayi.json` must say `"provenance": {"record": true}`. Off, no task has a record and nothing changes. The design note makes it always on; this is the deviation, so no existing root breaks for lack of a hash chain.
- A record needs the hash chain (`umwayi logbook seal --chain`). With the setting on and no chain, the task goes to `needs owner` (config, cause `provenance_not_recorded`) and no record is written.
- The record is not signed. `umwayi provenance sign` and `umwayi verify` are not built: they need the owner's key, and their tests need keys. A record on its own does not show that a file came out of a umwayi task. Anyone who can write the root can write a record and its entry.
- `provenance.compare` says whether bytes match a record. It is a comparison, not a proof, and no command calls it yet.
- The records are on this machine in `.umwayi/provenance/`. A clone has none. `.gitignore` ignores the folder.
- The structure hash of a `.py` file is compared only under the same Python minor version. A docstring change counts as a structure change.
- The record holds paths, hashes and sizes of the files a task changed. It holds no content. The entry holds the hash of the record and counts, no path.

## Enforced by default (W78), found while wiring the broker (step 5a2)

### 337. an enforced Claude Code run asks the broker, but the helper can still write the logbook itself

These are facts of the code of this change. No real Claude Code ran with it.

- Only a `claude -p` run under a mode file that says `enforced` uses the broker. Chats, the ACP adapter, Kiro and OpenCode do not.
- Nothing confines the helper, so it can still write `LOGBOOK.md` or call `umwayi check` itself. The broker adds an answer path that confinement will need; it adds no protection by itself.
- The socket is in a folder of 0700 in `/tmp` and its path is known to the helper (it must be). What protects the broker is the fixed request set and the run table, not the path.
- The run table holds one row, for this run, with task `none`. A goal run does not give the broker its task id yet.
- A broker that dies during a run makes every later hook call No. The run ends with exit 2 and a line that says so; the cause word `broker_lost` and the stop of the goal task are not built.
- The `umwayi agent check` output does not show the broker.
- The hook of the broker path does not add the tool_use_id to the check entry unless the C2 change (PR 183) is in.

## Enforced by default (W78), found while building broker_lost (step 5a3)

### 338. a lost broker is found when the run ends, not while it runs

These are facts of the code of this change.

- The run is told its broker is gone only by the hook's answers: every call after the loss is refused. The supervisor learns of it when the run ends and stops the task then, not at the moment of the loss.
- A broker that ended and was started again is not a case: a broker is started once per run.
- Only a `claude -p` run is covered. The task id is still `none` in the run table.

## Enforced by default (W78), found while building the Landlock confinement (step 5b)

### 339. the Landlock program exists and is tested on its own, but no helper is started through it

These are facts of the code of this change.

- `umwayi agent run` does not use `umwayi/confine.py`. Nothing is confined by it yet, and no real Claude Code, Kiro or OpenCode was run through it. The allow list a real helper needs (its interpreter and libraries, its config and cache folders, `/proc`, the broker socket) is not written.
- A path that is not listed is refused, reads included. A start with a list that misses something fails when the helper first needs it, not at the start.
- Network: the flag is `--no-tcp`. Only TCP bind and connect are handled, and only on ABI 4 or later (kernel 6.7). UDP, raw sockets and abstract or path Unix sockets are not restricted by what this module sets. A confined helper can still talk to the broker's Unix socket only if the folder is listed; whether the kernel's Landlock then lets a connect through is not checked here.
- Only filesystem rights and the two TCP rights the ABI knows are handled. A right a newer kernel adds is not handled and stays allowed.
- It restricts one process tree from its start. A process outside the tree (the owner's terminal, the supervisor, the broker) is not confined, and a helper cannot be confined after it started.
- `no_new_privs` is set, so a setuid program in the helper's tree does not gain privilege.
- Linux only. macOS has no Landlock; Seatbelt is step 7 and has not been checked on a Mac.
- The tests that run a real child need Landlock and skip with a fixed reason without it. The CI runner reported ABI 8 for the probe of PR 187; a skipped test shows nothing.
- The table of handled rights was reviewed for Landlock ABI 8, which the CI runner reports. The kernel documentation lists newer ABIs (9 adds `LANDLOCK_ACCESS_FS_RESOLVE_UNIX`, 10 adds UDP rights) that this module does not handle: on such a kernel they stay allowed, and a test fails with "table needs review" when a kernel reports a higher ABI. The ABI 9 and 10 text was read from a summary of the kernel page, not verbatim.
- The wrapper's refusal is the exit code 125 with a fixed line; a bad argument list is 124. The caller (`agents.py`) does not read that line yet: a refusal of the wrapper at runtime shows as the helper's own exit code 125.

## Enforced by default (W78), found while starting a run through Landlock (step 5b2)

### 340. a confined run needs `confine: true`, and the allow list for a real Claude Code is a guess

These are facts of the code of this change. No real Claude Code ran confined.

- Confinement is off unless the agent has `confine: true` in `agents.yaml` and its run is `enforced`. Today's enforced runs do not change.
- The allow list is: read and execute below `/usr /lib /lib64 /bin /sbin /etc /opt /proc /dev /sys`, the folders of the command and of Python, `sys.prefix`, and the umwayi source; write below the work folder, a private temporary folder and the helper's own config (`~/.claude`, `~/.claude.json`, `CLAUDE_CONFIG_DIR`). A real Claude Code may need more (a Node install under the home folder, a cache folder, a keychain helper). When it does, it fails when it first needs the path, not at the start. The measured list for a real run is for the owner to take.
- Claude Code gets no network rule: it needs its API, so a confined run can still reach the network. The broker's Unix socket needs no right on this kernel (checked in CI, ABI 8); an older kernel was not checked.
- A work folder that holds the umwayi root, or is the root, is refused (`profile`): Landlock can not take a path out of a listed tree. A plain `agent run` in the root is therefore refused when `confine: true`. Goal runs use worktrees outside the root.
- The helper's temporary files go to its own folder (`TMPDIR`). A program that ignores `TMPDIR` and writes to `/tmp` is refused by the kernel.
- Where Landlock is missing (macOS) an enforced run with `confine: true` is refused, never run unconfined. macOS (Seatbelt) is step 7.
- Only `claude -p` runs. Chats, ACP, Kiro and OpenCode are not started through it.
- The wrapper stays as the parent of the helper. A signal to the run reaches the wrapper and is passed on.

## Scope during a run (W9.16), found while building it

### 341. the scope overlay stops a file-writing tool call outside the packet, and nothing else

These are facts of the code of this change. No real Claude Code ran with it.

- Only the file-writing tools of Claude Code are checked (Write, Edit, MultiEdit, NotebookEdit). A `Bash` command that writes a file (`sed -i`, `>`, `tee`, `git checkout`) is not read. The scope check after the run still finds it and fails the task.
- Paths are compared as written, made absolute against the call's `cwd` and normalised. A link in the worktree that points outside is not followed here, so a write through it is not caught.
- Only Claude Code has it. Kiro's hook is a file the owner makes, and OpenCode's plugin is not given a scope file; `--scope-file` for them is refused (64) and the supervisor does not pass it. Their runs still get the scope check after the run.
- The scope file is written by the supervisor next to the goal's records (`.umwayi/goals/G-NNNN/scope-TASK-ROLE.json`). A helper that can write the scope file (it sits next to the goal's records) or the run table of the broker can widen its scope until confinement is on.
- A tester, a guide's check and a planning run have an empty scope, so every file write of theirs is No. A tester that is told to write a file in its prompt is stopped.
- A scope file that cannot be written ends the task before the run (`agent_cannot_be_gated`). A scope file that cannot be read by the hook makes every file write No.
- A run under a mode file that says `enforced` asks the broker, and the broker checks the scope file named in its run table row as `umwayi check --scope` does (W9.16 with step 5). It is a check, not an enforcement: A helper that can write the scope file (it sits next to the goal's records) or the run table of the broker can widen its scope until confinement is on.

## Enforced by default (W78), found while building Seatbelt (step 7)

### 342. Seatbelt is built and measured with a Python child on one Mac, and no helper is started through it

These are facts of the code of this change.

- `umwayi/seatbelt.py` makes a Seatbelt profile and runs a command through `/usr/bin/sandbox-exec`. `CHECKED_ON_MAC` is True since 2026-12-08 (token test two passed), so a run with `confine: true` under `enforced` on a Mac starts under Seatbelt; no real enforced run is recorded yet. A later pull request wires it after the owner's check.
- Measured on one Mac (macOS 27.0.1, Homebrew Python 3.13): a Python child under the profile writes inside its work folder, is refused writing elsewhere and reading an unlisted file, and with `no_network` is refused a connection. A Python child needed the folders above every listed path to be readable by name (the profile lists them as `literal`), or it did not start. Claude Code 2.1.330 also ran `--version` under it, with its own install folders listed for reading. Not measured: a Claude Code session (its API calls, `node` helpers, its sign-in in the Keychain), any Kiro or OpenCode helper, other macOS versions.
- `sandbox-exec` is marked deprecated by Apple (F3c: the steps are on `docs/seatbelt-check.md`) and its profile language is not documented by Apple. A macOS update can change it.
- The profile allows `mach-lookup` and `sysctl-read` without limit. Reading the names of the folders above a listed path is allowed.
- CI has no macOS, so the real-command tests are skipped there.

What the owner checks on the Mac, step by step (nothing here needs a password, a key or a sign-in):
1. `git pull`, then in the umwayi-os folder run `python3 -m umwayi.seatbelt selftest`. Expected: `write_inside: ok`, `write_outside: refused`, `read_unlisted: refused`, and `network: refused` in the `no_network` block (in the `with_network` block it is `error 61` or `ok`, not `refused`). Send the output.
2. Run `python3 -m unittest tests.test_seatbelt -v`. Expected: all pass, including `RealMacTests`.
3. To try Claude Code (not done by this change): make a scratch folder with a throwaway git repo, `cd` into it, and run
   `python3 /PATH/TO/umwayi-os/umwayi/seatbelt.py run --read /usr --read /bin --read /System --read /Library --read /private/etc --read /dev --read /opt --read "$HOME/.claude" --write "$PWD" --i-am-testing -- "$(which claude)" --version`.
   Expected: it prints a version. It may fail (the Keychain, `node` paths): write down the message. Do not paste anything that holds a token.
4. If 1 and 2 pass and you want it wired, say so: a pull request sets `CHECKED_ON_MAC = True` and starts an enforced `confine: true` Claude Code run through `sandbox-exec` on macOS, with the allow list measured from step 3.

## Provenance (W49, W50), found while building signing and verify

### 343. a signature proves that the key in the agent signed, and nothing about the code

These are facts of the code of this change. Tested with throwaway keys; the owner's own key has not signed a real record.

- A signature proves only that a key held by an `ssh-agent` signed these record bytes. Anyone who can use that agent can sign. umwayi removes `SSH_AUTH_SOCK` from the environment of every helper it starts, but a helper that finds the socket by other means can ask the agent.
- `verify` trusts the logbook of this machine. Someone who can write the root can rewrite the chain, the records and the signatures together; only an anchor kept elsewhere (`--anchor`) catches that. Without `--anchor` the chain is only checked for itself.
- "Unchanged" does not show a file was never changed: a file changed and changed back looks unchanged. A structure match hides changed comments, and comments can matter (`# type: ignore`, `# noqa`, a shebang).
- A `.py` structure hash is compared only under the same Python minor version; under another one the bytes are compared.
- Only files a goal task produced have a record, and only when `provenance.record` is on in `umwayi.json`. The records are on this machine and not in git.
- It needs `ssh-keygen` at `/usr/bin`, `/usr/local/bin` or `/opt/homebrew/bin` (a regular file not writable by others). Old versions without `-Y sign -U` fail and the signing is refused.
- A hardware key waits for a touch (60 seconds). A key with a passphrase is the agent's business: umwayi never sees it.

## Bypass paths (J1), found while writing the design note

### 344. A confined run has the network open, and the no-tcp option cannot be used as it is for a helper that needs its model

These are facts of the code of this change.

- `confine.argv` has a `no_tcp` option that makes the kernel refuse a TCP connect (Landlock ABI 4 or newer), and a kernel test shows it works in the wrapper. `umwayi/agents.py` builds the command of a confined enforced run with `confine.argv(read, write, argv)` and never passes it, so inside a run with `confine: true` a TCP connection is not refused. The option refuses ALL TCP, with no allowed port, so passing it would also stop a helper that must reach its model over HTTPS; a port allow list is not built, and one that allows 443 would still allow any host on 443. So: a command could reach the network without the broker, and a `git push` with a stored login is limited only by GitHub (no push to main, a required check) and by what the run is allowed to read.
- Even with the option, UDP and Unix sockets are not blocked by it, and the option needs a kernel with Landlock ABI 4 or newer.
- Confinement is off by default (`confine: false`) and no real enforced goal run has finished (W40). Read with the six paths of `docs/bypass-resistance-design.md`: three have a kernel test in the wrapper (write outside, read an unlisted file, a child inherits the limit); the network path has the option but not the wiring; a stored-token push and the credential read of a real run are not proven.

## Goal publish

### 345. The task branch push is not yet proven against GitHub, and some docs and checks do not know about it

- Only a local bare repo was tested. The push runs with the clean git environment of `umwayi/goalgit.py` (no global or system git config, no HOME) and a 20 second limit. A push to GitHub with the owner's `gh` login is likely to fail with this environment. Question Q-p2 of `docs/goal-publish-design.md` is still open.
- A push that fails or times out is recorded as not confirmed. After a time-out, the remote may still have the branch.
- `umwayi/goalpush.py` starts `git push` through the private runner of `umwayi/goalgit.py`, with its own argument lists. The text of `goalgit.py` still says that it is the only place git is started for a goal and that no list holds push.
- `docs/goal-publish-design.md` still says that nothing is built.
- The builder did not give `tests/test_goalpush.py` an entry in `tools/ci_map.json`, because that is a guard file it may not edit. The entry and the shard registry entry were added afterwards, by hand, in a separate commit of a chat session (4e5dde6), and the CI map, shard and docs tests pass. The builder did not run the tests outside the two named modules.
- `umwayi/goalpublish.py` checks names with `match` and `$`, so it accepts a name with a newline at its end. `goalpush.py` refuses such names itself. `goalpublish.py` was not changed.
- `goalpublish.decide` records the kill switch state but does not stop on it. A caller must check the switch itself, as `goalpush.py` does.

### 346. umwayi goal publish is a command anyone can run, without the guard, a terminal or the goal lock

`umwayi goal publish GOAL TASK --repo OWNER/NAME` does not call the guard of W19.1, does not ask for a terminal and does not take the goal lock. What stops a push is the push module itself: the kill switch, the task in review at its reviewed tip, `origin` being the repo, and a Yes rule for `goal_publish` on that repo (no rule is Ask me first). A helper that may run shell commands could run it, so the rules that deny it to a helper matter. The design note recommends that the supervisor publish after the guide accepts (option 1); this command is closer to option 2, and nothing calls it by itself yet. It opens no pull request.

### 350. The push signs in with whatever account gh has active, and no real publish has run yet

These are facts of the code of this change.

- The credential helper is `gh auth git-credential`, so the push signs in as the account that is active in the owner's `gh`. On the owner's Mac two accounts are signed in; on 2026-12-08 the owner made the repo owner's account the active one (Q-p4 of docs/goal-publish-design.md). umwayi does not choose or switch the account, so a later switch changes who pushes.
- No real publish to GitHub has run with this change: the tests push to a bare repo on this computer, where git asks no credential helper.
- The helper path goes through a shell, as git runs every `!` helper. Only an absolute path of letters, digits and `._/-` is used; any other path gives no helper.
- `HOME` is passed to the push so `gh` finds its config; `gh` can then read anything its config points at.

### 359. goal publish checks behind against the last fetch, and a merged tip is not reviewed again

- The check for a branch behind origin/main reads the local `refs/remotes/origin/main`. umwayi does not fetch before the check, so a stale ref can say "not behind" when GitHub's main has moved. The merge tool fetches by itself once it runs.
- After the merge tool runs, the pushed tip is the merged commit. The tester and the guide reviewed the tip before the merge, and the logbook still records that tip. The pull request's CI checks the merged commit.
- Because the logbook keeps the reviewed tip, a second `goal publish` of the same task after a merge refuses with `moved`.

### 364. umwayi goal sync trusts the merge commit GitHub names and checks it nowhere on the local main

`umwayi goal sync --repo OWNER/NAME` records a task merged (observed) when `gh pr list --state merged --head BRANCH` names a merged pull request for its branch. It records the merge commit that GitHub gives, or the reviewed tip when GitHub gives none, and it does not check that this commit is on the local `main`, because the local `main` may be behind until the owner pulls. `goal merged` does check it. The answer of `gh` is the owner's own login, read only, and a shape it does not expect is Ask me first, but it is still the word of GitHub, not of git. Sync also asks GitHub once for each task in review, so many tasks in review make many calls. Sync takes the goal lock only while it records merges; the publish after it runs as `goal publish` does, without the lock. Oldest means the first move to `in review` in the logbook, not the goal or task id.

### 370. A deleted worktree that git still lists is not made again

Publish makes a missing task worktree again with `git worktree add PATH BRANCH`. When the folder was deleted by hand (for example with `rm -rf`) and git still lists it, git refuses the add, and publish stops with the word `worktree`. The owner must run `git worktree prune` first. Publish runs no prune. Only the loop's leftover step (G-0520) runs one `git worktree prune` per task, and only when that task's record is the one missing record, because a prune also drops the records of other folders.

Publish also makes the folder again only at the merge tool step (when the task branch lacks `origin/main`). `number_pr` after the pull request opens still refuses a missing worktree with the word `worktree`, and only warns.

### 375. An add-only conflict is resolved narrowly, and the merge is not reviewed again

Publish resolves a merge conflict only when the merge tool exits 3 and every conflicted file passes all of these: the base, the task and main hold it with one mode, it is not protected or generated, and neither side changed or deleted a base line anywhere in the file. A file that both sides added new is not resolved. Everything else is Ask me first.

Keeping both sides puts the task's lines first. The result can be wrong in a way no line rule sees, for example two functions with one name. Only the task's own check looks at it. The tester and the guide do not review the merge commit.

The task's own check is each acceptance check of the approved packet that is exactly `python3 -m unittest tests.NAME passes` (`-B` or `-b` allowed, several names allowed). A task with no such check is always Ask me first.

After the resolution the generated files are not rebuilt, so a clean part of the merge can leave one stale until `python -m tools.merge_main` runs again. A file that the check creates stays in the task's worktree after a refusal. If the push fails after the merge was committed, the branch is no longer at the reviewed tip and the next publish says `moved`, as it does after the merge tool.

### 378. The tests after the merge of main run only when publish itself merges

- Publish runs the task's test files only after its own merge. After a fix try passes, the branch already holds that main, so the next publish merges nothing and runs no test unless main has moved again. The tester of the fix try judges only the acceptance checks.
- A fix try may not edit a test file. When the failing test itself is wrong for the new main, the tries cannot fix it.
- When the merge has a conflict, a failing acceptance check of the conflict step still asks the owner, as before. It is not a failed fix try.
- The goal loop's merge into a conflicting pull request does not run these test files. It runs the acceptance checks, as before.
- A listed folder such as `tests/` runs every test file in it. Each file has the time limit of a repo tool, one hour.

### 379. The number step can leave a worktree behind

The number step removes only a worktree that it made itself, and only a clean one.

- When publish first merged `origin/main`, the merge step made the worktree. The number step finds it there and leaves it.
- A number tool that fails or changes another file can leave the tree with a change. It then stays until you remove it.
- By reading the code, not by a test: the real `tools.pr_number` runs `umwayi goal docs build`, which can also write limits parts and `docs/KNOWN-LIMITS.md`. The step then refuses with `path`, so a task with a new limits part may keep its worktree and get no number.

### 386. A pull request found after a failed open is printed but not recorded

When `gh pr create` gives no number and `goal publish` then finds an open pull request on the task branch, it prints the number only. The logbook still says that no draft was opened, and the number is not written into the status part of the task. So `goal status` still counts the task as not published, a later publish of it answers that the pull request is open and waits, and the CI and conflict steps of `goal loop` do not look at it. Write the number into the status part by hand.

The lookup does not check that the pull request it finds is still a draft.

### 431. What one pull request at a time does not cover

- Only `goal publish` looks at pull requests from outside. The outside builder keeps its side by its own rule (it opens one only when none is open); nothing in the repository stops a person from opening a second.
- Both sides read the list and then open. Two that read it in the same moment can both open one. Nothing holds a lock between the read and the open.
- A pull request from outside that stays open holds back every publish of umwayi for as long as it is open. umwayi goes on building; the work waits in review, not published.
- A task whose own pull request is open still pushes its fix while one from outside is open, so two can be open for that time.
- The repair steps (CI, conflict, ready) and the panel do not look at a pull request from outside. Who opened it merges it.
- None of this ran against GitHub: `gh` is a double in the tests.

## Sign-in

### 347. A token login is accepted on a measured shape, with no plan word to check

- The accepted shape was measured once, on one account, on 2026-12-07. If Claude Code changes what `auth status --json` reports for a token, the check refuses it as not confirmed, and the shape must be measured again.
- A token login reports no plan, so umwayi cannot tell which subscription the token belongs to. The plan word `owner token` is fixed text, not read.
- Build 4 passes the token only on a Seatbelt start. Seatbelt starts are allowed since 2026-12-08 (`CHECKED_ON_MAC` is True); a start that is not under Seatbelt still signs in by its subscription.
- Once passed, the helper and every process it starts can read the token from its environment, and the network is open (limit 344). Nothing stops a helper from sending it elsewhere.

## CI (G-0142), found while waiting on PR 276

### 348. A Node test can hang once; the node job now stops after 15 minutes, and the hanging test is not yet known

On 2026-12-07 the node job of run 47912507808 (PR 276) printed passing tests up to the client tests (about line 114 of its log, "the word token forgets the token") and then nothing for 1 h 17 min. A normal run takes 3 to 4 minutes. PR 276 changed no file under `ui/` or `site/`. The owner cancelled it and a re-run passed in about 4 minutes, so the hang has not repeated.

- The cause is not found. It may be a Node test that leaves a handle, a server or a timer open, or a stalled runner. If it hangs again, the next test after the last printed line is the first to run alone with `node --test --test-timeout`.
- Since this limit, `timeout-minutes: 15` ends the node job. A hang then shows as a failed node check after 15 minutes, not as a check that runs for hours. A re-run is still a person's choice.

## Goal orchestration

### 349. The guide_check event kind sits in a second table of goallog, ADDED_KINDS, not in KINDS

tests/goal/test_log.py checks that its sample events cover exactly the kinds of goallog.KINDS. That test was outside the scope of task G-0014 T-01, so the new guide_check kind was put in a second table, goallog.ADDED_KINDS. The reader and the writer accept both tables through goallog.kind_spec, which reads KINDS at each call, so a test that patches KINDS still works. A later task that may change tests/goal/test_log.py should move guide_check into KINDS, add a sample for it there, and remove ADDED_KINDS. Until then the table test of test_log.py does not cover guide_check. tests/goal/test_guide_why.py checks the shape of the kind instead.

### 353. The merge tool step of the supervisor reuses the stale reason and runs the worktree's own code unconfined

Task G-0034 T-01 made the supervisor run python -m tools.merge_main in the task's worktree after the scope check. These limits remain:

- A failed merge tool ends the task with the cause main_behind_origin, so the task shows needs owner with the reason stale. A cause of its own needs a row in the CAUSES table of umwayi/goalpacket.py, which was outside the scope of the task. The queue row names tools.merge_main and its exit code.
- The tool is the copy in the task's worktree, and it runs the regenerate and verify commands of tools/generated_files.json from that worktree. It runs as the supervisor, not confined, and it uses the network for git fetch origin. A builder whose packet lets it change tools/ could change what runs here.
- The kill switch and a signal are not watched while the tool runs. The tool has a time limit of one hour, then its process group is killed and the task stops. The kill switch is read again before the tester starts.
- The scope check reads the builder's own commit, before the merge. The in review entry counts those files. When owner records are on, the provenance record lists the changes from BASE to the merged tip, so main's files are in it too.

### 361. A task card may list tools files that the guard rules refuse to edit

The task card of G-0052 T-01 listed `tools/ci_map.json`, `tools/ci_shards.json` and `tools/ci_map_table.md` as files the builder may change. The rule `cc-no-guard-file-edits-w78` refuses any edit in the `tools` folder, so the builder could not make them. A new test file needs an entry in `tools/ci_map.json` and `tools/ci_shards.json`, so `tests.test_ci_map` fails until the owner adds them at the owner's terminal (`python -m tools.ci_map update`, then the shard entry and the table).

### 362. The parser does not refuse a quoted sentence whose full stop is followed by a closing quote

The planning prompt tells the guide never to put a quoted sentence that ends in a full stop inside a goal or a check. The parser (`goalpacket._text_ok`, pattern `[.!?]\s+\S`) refuses a second sentence only when whitespace comes straight after the full stop. So `The tool prints "Done." and then exits` passes the parser. The prompt is stricter than the parser, which is safe, but the two are not the same rule. `tests/goal/test_planning_prompt_limits.py` records today's parser behaviour for this case.

### 381. A resumed stale task has limits on what it resumes and what it checks

- The scope check of a resumed task judges the builder's recorded commit only. Commits added to the task branch after it, by hand or by the merge tool, are not scope checked. The tester sees them in the tip, and you see them in the pull request.
- A stale stop of a fix try is not resumed. Neither is a task in a repo with no `tools/merge_main.py`, or with a removed worktree. Each takes the old path after `yes`.
- A resumed task that then stops for another reason, such as an unclear tester, is not resumed again.

### 387. A repair beside a builder is not fully apart from it

- Only a second process can repair beside a builder, for example a second `goal loop`. The loop that runs a task waits for it and repairs after it.
- The repair and the merge step of the running task both fetch `origin/main` in one repository. If the two fetches collide, the repair is tried on a later pass, but the running task can stop as `needs owner (stale)`. This is not tested.
- `goal publish` run by hand does not take `goal.repair.lock`, so do not run it for a task while the loop repairs that task's pull request.

### 388. The 120 second repair try of the goal loop

- A CI fix try runs a builder, a tester and a guide check. With real helpers it will often be cut off before it ends.
- A helper is stopped with SIGTERM, then SIGKILL to the group of `agent run`. If `agent run` has to be killed, an AI
  helper in a group of its own may be left. This is the same stop as for a stalled run.
- A git call has its own limit of 20 seconds. One that starts near the end of the try can pass 120 seconds by that
  much. Only the push is held back for this.
- A merge tool that is killed half way can leave the task's worktree with a change. A merge whose check was cut off
  can stay as a local commit. The worktree and the branch are then yours to clean.
- A cut off main merge writes no record, so a restarted loop tries it again.
- After a fix try that did not pass, a task stacked on that task starts from the head the try started from. Commits you
  add to that branch by hand afterwards are not in its base.
- The publish of a passed fix try, on a later pass, has no time limit.

### 389. The publish slot goes by the branch name

- An outside pull request made from a branch under `umwayi/` holds the slot of umwayi-os, and one that umwayi-os made from another branch would not. umwayi-os makes only `umwayi/` branches.

### 390. A fix publish beside a builder is not fully apart from it

- Only a second process can publish beside a builder. The loop that runs a task publishes after it.
- Which task is running is read once, when the locks are taken. The run lock is not held after that, so another run can start while the publish goes on.
- A publish that merges main runs the merge tool, which fetches `origin/main` in the same repository as the running task. If the two fetches collide, the loop does not try that tip again, or the running task can stop as `needs owner (stale)`. This is not tested.

### 392. The why is kept for results of the tester and the guide only

- A builder or helper that exits with an error, a scope failure, a merge tool or a git or GitHub call still keeps only a fixed word. Its output is not kept.
- The why file holds a helper's own words. Redaction is a pattern filter and can miss a secret.

### 401. A pull request that the goal loop records is recorded in the words of a draft that umwayi opened

- The entry says `Opened as a draft: 1`, with `asked for: 0`, also when the pull request is not a draft or umwayi did not open it. The readers of a publish record in `umwayi/goal.py` know only those words.
- The base of the pull request is not read, so one that targets a branch other than `main` is recorded too.
- Its head is not compared at recording time. When it is not the tip of the local task branch, no repair runs, as for any pull request.
- The number is not written into the task's status part.
- A loop that looks while another process is between opening a pull request and writing its entry records the same number first, so the logbook holds it twice.

### 420. The stop cleanup of worktrees runs only from `goal stop`

- Only `umwayi goal stop` removes the clean worktrees of a stopped goal. A goal stopped by its budget, by the kill switch, by an owner answer or because a plan was denied or not answered keeps them until `goal stop` is run on it.
- A task that is still running when `goal stop` runs keeps its worktree. Its supervisor does not remove it when the child ends. Run `goal stop` again afterwards.
- With the kill switch on or unknown, no task worktree is removed. The plan worktree step is as it was before and does not look at the switch.
- A worktree counts as clean as `git status` sees it. Files that git ignores are deleted with the folder.
- Removing a task worktree here is printed and writes no logbook entry: the one entry shape for a task says `removed after merged`.

### 421. The sweep of stopped goals runs at the start of a goal run, not of a deploy slice

- The sweep is in the start steps of `umwayi goal run`, before the pick. A slice of the deploy driver in which no goal run starts sweeps nothing. With the kill switch on or unknown the run ends before the sweep.
- A kept worktree is printed again at every run for as long as it is there. It is not written to the queue or the logbook, and a removal writes no logbook entry.
- A plan worktree has no branch. It is removed when `git status` shows nothing, so a commit made inside it is left with no name. `goal stop` and the reclaim at the cap do the same.
- Files that git ignores are deleted with the folder.

### 427. What recording a merged task that needs the owner does not cover

- Only a task in `needs owner` takes the new move. A task that is `failed` or `stopped` whose pull request is merged stays as it is.
- The commit must be named and be on the local main. The command does not ask GitHub whether it is the merge of the task's own pull request; the driver does that read before it calls the command.
- An ask whose deadline has passed is denied first, as for every writing command, and the task is then `stopped`, not merged.
- It needs the owner's Yes rule for `panel_merged`, as the record of a task in review does. Without it the task waits as before.
- The task's cost of the day and its fix tries are not changed.
- None of this ran with a real helper.

### 445. The repair lock has no timeout

- A umwayi process that hangs while it holds `goal.repair.lock` holds it until someone stops it. The steps are in `docs/review-queue-design.md`, under "Clearing a stale repair lock".
- `RepairLockGuideTests` in `tests/test_docs.py` runs the `lsof` and `kill` steps against a process that holds the lock and only sleeps. No one has run them against a real hung repair, and Ctrl-C is not tried.
- Those tests need `lsof` on the machine that runs them.

## Cloud runs (G-0170), found while building the Modal test app

### 351. The Modal test app is written but has not run, and Modal spend is not counted

These are facts of the code of this change.

- `deploy/modal_app.py` was not run by this change: CI has no `modal` package and no Modal account, and the builder never signs in. The first run is the owner's.
- The Modal API calls (`Image.debian_slim`, `add_local_dir` with `ignore`, `Volume.from_name`, `App.function`) are written from Modal's documented interface and are not checked by a test; a Modal release can change them.
- Modal containers run under gVisor; Landlock may be missing there, and the `landlock` suite may fail or skip for that reason alone.
- Modal spend is not counted by umwayi's budget governor; each run is bounded by its 30 minute timeout and one CPU.

## Goals

### 352. Fix try events cannot be written or read from a real event log yet

`umwayi/goalfix.py` counts the tries of a task from `fix_try` events with the data `{"try_n": N, "result": "failed"}` or `"passed"`. `umwayi/goallog.py` does not list `fix_try` in `KINDS` or `ADDED_KINDS`, so the writer refuses such an event and the reader skips it with the reason `kind`. Until a later task adds the kind to `goallog.ADDED_KINDS`, `read_fix` on a real goal folder always sees try 1, and the cap applies only to events passed to `fix_packet` directly.

Two older tests assert the behavior this task changed and now fail: `tests/goal/test_goalfix.py` (`test_a_task_that_is_neither_failed_nor_needs_owner_is_refused`, the `in review` case) and `tests/goal/test_packet.py` (`test_reasons_are_a_closed_list_per_state`, which lacks `fix_cap`). Both files were outside this task's scope.

### 354. The fix worktree's git write sits outside the design.md list of 18

`goalgit.make_fix` runs a fourth write, `git worktree add PATH BRANCH`, kept in `FIX_COMMANDS` and not in `COMMANDS`.
This keeps the design.md list of 18 and the three writes unchanged, because `tests/goal/test_worktree.py` checks them word
for word and this task could not change that test or design.md. A later task should add the write to design.md "The git
commands" and to that test, then decide whether to merge the two lists.

`make_fix` is not called by any command yet. The fix loop (`umwayi goal fix G T --run`) will call it.

### 355. the fix try result words are written twice

`FIX_TRY_RESULTS` lives in both `umwayi/goallog.py` and `umwayi/goalfix.py`. `goallog` cannot import `goalfix`, because `goalfix` imports `goallog`. `goalfix.py` was outside the scope of G-0036 T-01, so it still has its own copy. A test in `tests/goal/test_fix_transitions.py` fails if the two lists drift apart. A later task can make `goalfix` read the list from `goallog`.

### 356. A stacked task does not follow later changes to the branch it was stacked on

A task that starts while an earlier task is in review takes the tip of that task's branch as its base, once, at its start.
If the earlier branch changes afterwards (a fix try, or the owner's own commit), the later branch keeps the old tip, and
the owner merges or rebases it. If the owner merges the later branch first, the earlier task is seen as merged too,
because its tip is then on `main`; a squash merge is not seen, as before.

### 357. The tester and the check are told the builder's own diff, but nothing forces them to use it

G-0043 names the builder's own diff (BASE to the builder's tip, before the merge step) in the tester and check prompts.
It is guidance, not enforcement: a helper can still run git diff against main or the merged tip, and then see the files
the merge step regenerated. The provenance record (umwayi/provenance.py) still lists the diff from BASE to the merged
tip, so when the merge step made a commit it includes the merge step's files.

### 358. what the fix try runner does not yet check or count

- **Only a try that ends `failed` counts.** A fix try that ends `needs owner` (for example `check_unclear`) or `stopped` (kill switch, signal) writes no `fix_try` event, so it does not count toward the cap of 3. The owner's answer decides what happens next.
- **A reused worktree is checked by commit, not by branch name.** When the task's own worktree is still there, `run_fix_try` uses it if it is clean and its head is the recorded tip (or the recorded base when there is no tip). It does not ask git which branch that worktree has checked out.
- **The fix scope lists are fixed in `umwayi/goalrun.py`.** A test is a path under a `tests` or `test` folder, or a file named `test_*.py`, `*_test.py`, `*_tests.py` or `conftest.py`. The other classes are a `workflows` folder, a rules file, a budget file (`units.yaml` or a YAML or JSON file with `budget` in its name), and the protected list plus the watched files. Guard code such as `umwayi/rules.py` or an adapter hook is not in the list.
- **The failing names are check numbers today.** The fix packet of `umwayi/goalfix.py` holds the numbers of the failing checks. The runner also passes a `names` list when a fix packet has one, filtered to plain names with no colon and no `--`, at most 20.
- **Not wired yet.** No command calls `run_fix_try`. The `goal fix --run` command and the change to the W9 text in `docs/goals.md` are later tasks.

### 360. goal fix --run starts a try only for a failed task, with the task budget

`umwayi goal fix G T --run` refuses a task that is in review, even when its pull request failed in CI: the reader of a failed CI run is not built, so there would be no failing names to hand to the builder. The supervisor's `run_fix_try` can fix a task in review; only the command does not offer it yet.

Each try gets the task budget. The fix budget named in the approved plan (`--fix-budget-uu`) is not built, so the owner cannot set a smaller budget per try from the command line.

A try that ran exits 0 whether it passed or failed; the printed line says which. A script that wants to know must read the line or `goal status`, not the exit code. The third failed try exits 3 (fix_cap).

### 419. What the check of a task's files against the rules does not see

- It asks the rules about a write of each listed file by its path and action type only. A rule that refuses by a command word, a count or a time is not seen, and the builder meets it as before.
- A plan is refused (`ruled`) only when every platform in `goalrefuse.WRITES` is refused the file. A file that one platform may write passes the plan; the check before the builder starts then uses the goal's real builder.
- A platform whose write action is not in `goalrefuse.WRITES` is not checked.
- The check after a builder looks for a listed file that does not exist. A refused edit of a file that already exists is not seen there; the check before the builder covers it when the rules refuse by path.
- A task that waits for the owner for this reason cannot be finished by a helper. The owner makes the change, or answers no and plans the work without that file.
- `tools/fixed_date_tests.py` is not run in CI. Its 18 findings of 2026-12-13 are places to look, not proven faults.
- A panel vote with no answer from a judge is tried once a day for a head. On a day with no budget left, the pull request waits for the next day or for the owner's merge.

### 423. What the quick tests before a publish do not cover

- The list is the `quick` job of CI, at most 180 counted seconds of test files. A failure that only a full shard finds still reaches the pull request, and the CI step of the loop handles it there.
- The list comes from `tools/ci_plan.py` of the task's own branch, as the merge tool and the tests do. A builder that changed that tool changes the list; the pull request's CI on GitHub is still the record.
- The tool compares the branch with the `origin/main` the root last fetched. A list made on an old `origin/main` can name more files than CI will.
- A worktree that is not clean, is not at the branch tip or cannot be made again runs nothing, and the push goes on. So does a tool that fails or runs too long.
- A publish now takes up to a few minutes longer. A quick test file that does not end in the tool time limit counts as failed, as a listed one does.
- `tools.ci_shards check` compares bytes. It does not say which entries are out of order.
- None of this ran with a real helper.

### 432. What the check for a build that made nothing does not cover

- It ends a build only when no file of the packet changed and a listed file is not there. A build that changes one listed file with one empty line is work to it, and goes to the tester as before.
- A task whose listed files are all there and unchanged is not judged: its work may already be on main. The tester decides, as before.
- The next try has the rights of a first build, so it may also change a test file the packet lists that was already there. That is what a first build may do; the fix scope would have refused it.
- A task ends this way at most as often as the fix cap allows: three tries that make nothing still go to the owner.
- The plan is not checked. A packet that lists the wrong files (G-0193 T-02 listed files that do not hold what its checks name) still fails later, at the tester.
- Why the builder made nothing is not looked at. A helper that ran with its workspace untrusted made nothing; this change only stops paying for what follows.
- None of this ran with a real helper.

### 498. A spent task budget gets one allowance on yes

When the owner answers yes to a task whose spent UU is at or over its task budget (2026-12-17), the answer grants one allowance: the task budget becomes spent plus the original budget, so the rerun has the full original budget again. The grant is recorded in the task file as `allowance_uu` (the UU added) and `allowance_at` (the day), and the rerun lines name it before anything runs. A task with budget left gets no allowance, and answering no changes nothing.

- One per task only. A second yes after the allowance was granted adds nothing and says `The task already got its one allowance on <day>. Raise its budget in the goal instead.`
- Capped by the goal budget left. When the goal has less left than the original task budget, the answer grants what is left and says so; when nothing is left it grants nothing and says `The goal budget is spent too.`
- The grant lives only in the task file and the printed lines. The goal record and the logbook carry no allowance entry, because the logbook words are a closed list: adding a new entry shape would change the strict entry tables. The file repair keeps the grant, since it only syncs state, reason, sequence and branch fields from the logbook.
- The packet sha is renewed with the new budget, so the next start does not stop for a changed packet. The raised budget may pass the per-day limit; each run is still capped by the per-run and day limits.
- The allowance line also shows on the resume paths (a yes that goes on from a kept commit), since those print the same budget lines. Only the answer yes path grants; every other command is unchanged.

## Agents

### 363. tests/agents/test_launch_env.py still expects other credentials to reach a cooperative helper

G-0024-T-01 makes claude_env, kiro_env and muse_env drop every name in OTHER_CREDENTIAL_ENV. Four tests in `tests/agents/test_launch_env.py` assert the old behaviour, so they now fail:

- `EnforcedEnvTests.test_planted_fault_a_deny_list_builder_passes_the_planted_names` (line 74 expects GH_TOKEN and AWS_SECRET_ACCESS_KEY to pass through claude_env)
- `RealRunTests.test_with_no_mode_file_the_old_environment_is_kept_and_there_is_no_marker`, subtests reviewer and helper (line 290 expects GH_TOKEN)
- `RealRunTests.test_a_cooperative_agent_keeps_the_old_environment_and_gets_no_marker` (line 300 expects GH_TOKEN)

That file was outside the scope of this task, so it was not changed. A follow-up task should change those assertions so that GH_TOKEN and AWS_SECRET_ACCESS_KEY are absent. The planted-fault test should then plant a name that is not on any deny list.

Also: the `agent check` line "key variables" of a Muse agent lists only the names muse.child_env removes. It does not list the OTHER_CREDENTIAL_ENV names that muse_env now drops as well.

### 436. Two updates at the same instant can add the notes exclude line twice

`_exclude_notes` in `umwayi/modelturn.py` reads `info/exclude` and then appends, with no lock. Repeated updates one after another add the line once. Two updates running at the same moment on one repository could both add it. Git treats the second line as harmless, and no other line is changed.

## Goal orchestration (W9)

### 365. A gap row is not added again once the owner closes it, and a failed row write is only said

The gap row of a known limit or of `fix_cap` is deduplicated by title against open rows only. When the owner answers or closes the row and the same gap shows up at a later end of the task, a new row is added. A known limit that stays in the branch can therefore come back as a new row after each close.

The row is added after the task has ended. If queue.md cannot be parsed or written, umwayi says so in one line and does not change the state or the exit code, so the gap then has no row until someone adds one by hand.

A task that fails before the scope check has read its limits part adds no row, even when the builder wrote one, because the part was never read.

## Goal refill (G-0052)

### 366. The new refill test is not in the CI map and shard files until the owner adds it

The task card lets a builder change `tools/ci_map.json`, `tools/ci_shards.json` and `tools/ci_map_table.md`. The rule `cc-no-guard-file-edits-w78` refuses every edit under `tools/`, so the builder of G-0052 T-02 could not add `tests/goal/test_run_refill.py` to them. `tests/test_ci_map.py` and `tests/test_ci_shards.py` fail until the owner runs `python -m tools.ci_map update`, then `python -m tools.ci_shards assign-missing` and `python -m tools.ci_shards rebalance`, at the owner's terminal.

Two readings of the refill are choices, not facts from the spec. The goal budget counts as passed when less is left than the next task's own budget, not only when none is left. With no GitHub origin nothing is published, so the first task in review stays ready and no second task starts by itself.

## Goal run locks (G-0063)

### 367. The planning run of goal start still holds the goal lock for its whole time, and the watch writes its events without it

`goal start` now takes the run lock first, so it cannot overlap a run, but it still holds the goal lock while the guide's planning child runs, as before. During that time `approve`, `answer` and `merged` are refused as "Another umwayi goal command holds the goal lock". Only `goal run` and the fix try were changed.

The watch of a run appends its own `poll`, `output`, `fingerprint` and `error` events to the task's event log without the goal lock, once a second at most, because they are not state changes and only the run writes them. A command that repairs the files from the logbook (`repair`) may append a missing `state` event to the same log while a run is going, under the goal lock. Both write whole lines, so the log stays readable, but their order in the file is not guaranteed.

The run lock and the goal lock are two files. A tool that reads only `.umwayi/goal.lock` to find a supervisor sees none during a run. `goal status` and the goal map read both. Not checked by a test: the fix try and `goal start` commands under the new run lock (their test files were not run in this task).

## Goal loop (G-0052 T-03)

### 368. goal loop is hidden from the help and the command map

A new `umwayi goal` command changes `ui/src/data/cli-map.json`, which changes `ui/dist/cli-map.html` and `ui/dist/build.json` (tests/test_cli_map.py and tests/test_ui_package.py pin their hashes). The task card did not list `ui/dist`, and the build needs `node build.mjs`, so `goal loop` is registered with `help=argparse.SUPPRESS`. It works and is documented in docs/goals.md, but `umwayi --help` and the command map page do not list it. To show it, give the parser a help line, run `python ui/tools/cli_map.py` and `node build.mjs` in `ui`.

## Goal fix failure line (G-0073)

### 369. The Failure line lives only in the event log

The checker error line of an invalid part file is kept in the task's state event, not in the logbook entry or the task file. A state event that the repair writes again from the logbook has no error line, so `goal fix` then shows no Failure line. An umwayi from before this change skips a state event that has the new key as a bad line.

## Tests on a case insensitive filesystem

### 371. Case only file name cases are not tested on a default Mac

`test_ids_that_differ_only_in_case_are_two_parts_for_one_task` in `tests/goal/test_docs_parts.py` is skipped when
the temporary folder is case insensitive. The refusal of two such parts is then not tested on that machine.

`test_source_is_a_private_path` in `tests/test_archive.py` writes `secret.md` and `Secret.md`. On such a folder the
second write replaces the first file, so the two names are not tested as two files there.

## Worktree cleanup (G-0061)

### 372. A task in review has no worktree, and other tests were not run

A task that reaches review clean now has its worktree removed at once. Two things follow.

- The builder's files are only on the task branch until a fix try makes the worktree again. A tester or the owner who looks for the folder finds none.
- Only the two test files of this task were run. Other tests that may assume a worktree for a task in review (for example report, status, whole system and publish tests) were not run and may need the same update.

## Goal loop over every goal (G-0076)

### 373. A halted goal still takes the ready slot, and a stopped goal does not count in the exit code of loop all

- A task in review of a halted goal that has no draft pull request still counts as the one ready task. Until it is published,
  no goal starts anything. With no GitHub origin it holds the loop until the owner merges it.
- `goal loop all` leaves out stopped goals. A goal that was stopped by its budget while the loop ran does not make the loop
  exit 2, even though one of its tasks did not finish.
- `docs/goals.md` does not describe `goal loop all`.

## Goal loop and CI

### 374. The CI step of the goal loop is tested with a fake GitHub only and does not push its fix

- No run against real GitHub was made. The shapes of the `gh` answers and of the failed job log are assumed.
- A fix that passes stays on the local branch. The owner publishes it with `umwayi goal publish`. Until then the loop says the pull request does not have the tip of the branch.
- A fix try that fails leaves the task `failed` and the loop of that goal ends. The draft pull request stays open.
- Only a job named like `test (3.13, shard 1/3)` counts as a shard, and only unittest failure headers of tests under `tests.` give names. A repo with other names gets no rerun or no fix try.
- Test ids come from a run of the branch under test, so whoever wrote a test chose its words. The shape allows dotted Python names only.
- A fix try may not edit a test, so a failure caused by a wrong test ends as a failed try.
- The goal map does not show the `ci` events.

## Goal loop main merge (G-0081)

### 376. The loop's merge of main is checked only by the task's own tests and can leave local state behind

- When the merge tool merges by itself and the task's check then fails, the local task branch keeps the merge commit. Nothing is pushed. umwayi has no git command that moves a branch back, so the owner does.
- The merge commit is not seen by the tester or the guide.
- The fetch of `origin/main` leaves the local `main` behind it. The next task start is then refused as `stale` until the owner updates `main`.
- The worktree made for the merge stays until the pull request is merged. It counts toward the cap of eight.
- The merge tool does its own fetch with no credential helper. On a repo that needs a sign-in to fetch, the tool fails and the owner is asked.

## Goal loop

### 377. The update of main by the goal loop has gaps

- A root with any changed or untracked file is never updated. This includes a tracked `rules.yaml` that was replaced by the goal root's own rules.
- The running loop keeps the code it already loaded. After a fast-forward that changes umwayi itself, the loop mixes old and new code until it is restarted. The helpers it starts use the new files.
- The fast-forward has the 20 second limit of every git list. A merge that is cut off can leave a half written tree or an index lock for the owner to clear.
- The update asks no rule and writes no logbook entry. The only record is the line the loop prints.
- It runs only when a task is about to start. A loop that waits for a merge does not fetch.
- git's own error text is dropped, so a refused fetch does not say whether the network, the sign-in or the history was the cause.
- The new test file has no row in `tools/ci_map.json`, because this task may not change the tools folder. `tests/test_ci_map.py` is expected to fail until `python -m tools.ci_map update` is run.

### 398. The plan the loop asks for can repeat a queue row and can leave an empty goal

- Since 2026-12-12 `goal next` passes over a row whose goal waits, is approved or runs, and closes a row whose goal is
  merged. What stays: the already done answer is the guide's judgment. A guide that is wrong closes a row whose work is
  not done; the closed row and the goal that closed it are in the logbook.
- A daily budget refusal comes after `goal next` made the goal. An empty goal and its queue row stay. A row whose plans were
  refused or stopped is planned again with the reason, up to 5 rounds (G-0503), then closed.
- The lines of the planning run are printed when it ends, so the loop says nothing while the guide plans.
- `loop all` takes the guide and plan budget of the newest approved goal that is not stopped.

### 400. The loop restart follows only its own updates of main, and an idle loop holds the run lock while it fetches

- A `main` that the owner moves by hand does not make the loop ask to be started again.
- Before each wait the loop fetches `origin` while it holds the run lock. A `goal run`, `goal start` or `goal fix --run`
  started in those seconds is Ask me first.
- A restart forgets what the loop held in memory, so a repair, a rerun or a refused publish may be tried once more.
- The new process is `python -m umwayi`. It finds the package as that command does from the same folder and environment.
- Two lines of the G-0084 limit are out of date: the loop now restarts after it moves `main`, and a loop that waits now
  fetches.
- The loop does not start itself again. Until something outside it does, you start it with the line it prints.

### 406. What the Part C rows cover and what they leave

- One fix try on a code conflict (Q-0174, Q-0197, goal G-0127) is the task branch of G-0127 applied here. It ran with fake helpers only.
- The loop marks its own open draft ready, once (Q-0180, goal G-0131, owner 2026-12-12). The guard test allows that one call and still refuses any merge or push word. It was never run against GitHub.
- A plan refused on an Ask me first is planned once more after a rule answers Yes (Q-0104). The rules are asked about the action type and the first command word only, so a rule that looks at the whole command may answer otherwise for the real call.
- Q-0189: a scope failure now names its files and a failed helper its exit code, in the owner's why file only. The last five lines of a failed child's error output go there too. That output is what `umwayi agent run` wrote; whether a helper's own error text reaches it depends on the helper.
- Q-0198 is closed with no change (owner, 2026-12-12): a fix try may change no test, also not one the plan lists. A task that changes a behaviour on purpose must get the old test right in its first build; when it does not, a person fixes the test.
- Goal G-0098 (the tester's reason) is not applied: PR 355 keeps the tester's line in the why file another way, and the two do not fit together.
- The loop's own fix try is for a failed task. A stopped task still halts its goal.
- A fix try takes the run lock alone, so the loop's own fix try waits for every other task run of the root.
- The owner list is said by the loop that waits. A loop that is not running says nothing; `deploy/review.py` gives the same facts for a root.
- The terminal session on Modal relies on the Volume being committed when the session's container ends. That was not seen.
- Goal pull request mode (`"goal_pr": "goal"`) publishes and marks ready only. A conflict with main, a red check and a fix after review are not repaired on a goal's pull request: the loop says it waits. A fix try of an earlier task leaves that task's branch off the straight line, and the goal is then `not_straight` until a person sorts it.
- In that mode the pull request's text is each task's own text one after the other, and it is written when the pull request is opened: later tasks are commits, not new text.
- In goal mode the loop says one line for the goal's pull request and runs none of the repair steps of a task's own pull request (the conflict step, the CI step, the ready step).
- Not tested: git older than 2.38 (the merge check uses `merge-tree --write-tree`; on an older git that command fails and the step that uses it refuses), and a computer with no `fcntl` (Windows), where the queue lock, the budget step and every goal lock refuse.
- Review points of the guide that are not built: the content check of a regenerated file after a hand merge (pull request 356), one test that plants a flake and a spent fix count together (pull request 360), the wording of goals.md against the review queue note (pull request 359), and measured times in `tools/ci_shards.json` in place of the 19.5 second place holders.

### 408. Answers to the guide's review points on pull requests 355 to 361, and what is still open

- Without `fcntl` (Windows) no lock can be taken: a queue write, a budget reservation and every goal run refuse with `file locking is not available here` and change nothing. umwayi-os is not run there.
- The main merge reads git's own merge with `git merge-tree --write-tree`, which needs git 2.38. On an older git that command fails, the branch counts as `moved`, nothing is pushed and the loop asks the owner.
- A generated files commit after a merge of main is accepted by its message and by the files it touches. Its contents are not compared with what the merge tool would write.
- Two planning runs of one goal cannot be going at once: `goal start` holds `.umwayi/goal.plan.lock` for the whole run, so the nonce kept on the run is one run's.
- With the kill switch on, the main merge step reads only the logbook to name the pull request, asks GitHub nothing and does nothing else.
- A line of the loop that went through `st.note` was only printed (and not printed again while it stayed the same). No record was ever written by it.
- A helper whose environment is an allow list gets no run id, so its check entries name no run. `deploy/review.py` counts such entries for a day; how often it happens in a real goal run is not measured.
- Still open: a test with a flake and a spent fix count in one task; one planted fault for each close condition of the old start rows; the wording of W9.R15.2 checked against goals.md by a test; the shared fixtures of the loop tests; measured times in `tools/ci_shards.json` in place of the 19.5 s that new files get.

### 410. The start gate for a broken pull request can miss a failure

- When GitHub cannot be read, or does not show the pull request as open on its branch, nothing is held back.
- A CI run that is still going holds nothing back. A task can start right after a rerun is asked or a new head is pushed, and that run can still fail.
- Only the newest run of each workflow is read, at most the 30 runs `gh` lists for the head. A cancelled run is not a failure.
- With two or more open published pull requests, and in goal pull request mode, nothing is held back.
- A failure the loop cannot repair holds every new task until you repair the pull request, merge it or close it. `loop all` holds the tasks of the other goals too.
- The refill of `goal run` does not ask this.

### 418. What the changes from the scan of 2026-12-13 do not do

- Q-0383: only `loop all` narrows the gate of a broken pull request to its goal. The pull request still holds the one pull request slot, so nothing else is published until a person or a fix repairs it. The retry memory of the repair steps is still in the loop's memory, not on disk.
- Q-0368: a task over its budget is named in the owner's list and left out of the queued count. No queue row is written, and nothing raises a budget.
- Q-0369: a run lock that is held is waited for 60, 120, 240 and 480 seconds, 15 minutes in all. A holder that takes longer still ends the task as `needs owner (busy)`.
- Q-0370: worktrees are given back only when the cap is met, not on a schedule. A tree with a change, or one whose head is not its branch tip, is never removed, so such trees can still fill the cap.
- Q-0371: the wish for the run lock is a plain file. It is honoured by task runs of umwayi only, it is one file for all wishers, and it counts for 90 seconds. A long task that is already running is not cut short.
- Q-0372: a watcher reads the logbook in full only when its files changed (number, size, time of change) or 10 seconds passed. A logbook that can no longer be written while nothing changed is found up to 10 seconds later than before. An edit that keeps a file's number, size and time is found at that full check, not at once. The lock is still polled, so waiters are not served in order.
- Q-0373, Q-0374, Q-0377: the waits are counted in passes of the loop, not in seconds, and are kept in the loop's memory. A loop that is started again starts them again.
- Q-0376: the read-only steps of one pass (ready, the conflict step, the CI step, the start gate) use one answer of `gh pr list`. Every publish path ends that and reads again. A pull request that was opened or closed by someone else in the middle of a pass is seen in the next pass.
- Q-0378: the watchdog ends a loop that only waits for the owner or for CI as well, every 30 minutes. The next round starts it again, which costs its start steps.
- Q-0379: the intent is kept only for a root with a `.umwayi` folder. A cut change is settled when the next change takes the queue lock, not when the queue is read.
- Q-0381: the supervisor keeps its hold on the run lock, as a reader, from its probe until the helper has ended. A run that wants the lock alone (a job, a chat, a workflow) is therefore refused for the whole helper run, as it was once the helper held it. A helper that still meets a busy lock is started again, up to three times.
- The guide's check beside the tester: a task that passes now has two guide runs, one beside the tester and the final look at the tester's evidence, so it spends more than before and the wait is the longer of the two side by side plus the final look. The gain is on a task that fails: the guide's reject is known when the tester ends. When the tester fails, the check's spend up to that moment is lost. A fix try still runs the two one after the other. The check's watch reads no logbook state itself; the tester's watch does. Side by side the tester's cap is a half of what the task has left, so a tester that needs more than that ends for budget where the old order would have let it finish; `UMWAYI_REVIEW_BESIDE=0` gives the old order.
- The panel's answer to a read-only ask (Q-0317): it reads only the fixed words of the block, so a shell command counts as a read by its first word alone (ls, cat, head, tail, grep, rg, wc, pwd, stat, file, which, tree, diff, cmp), whatever follows it. The answer changes no rule: the rule still says No, so a builder that asks for the same call again waits for the owner, because the panel answers once for a task.
- The quick CI job is an early answer only. `result` does not read it, so a pull request can still only merge on the full shards.
- Q-0355: more than one open pull request needs `open_pull_requests` in `umwayi.json`; the default is still 1. With several open, a repair step reaches each pull request only every Nth pass. When one merges, the others are behind main until the conflict step merges main into them, one in a pass. The driver's panel steps (`deploy/driver.py`) were not run with two pull requests open. `umwayi/prqueue.py` still allows one open row.
- None of this ran with a real helper.

### 425. The slice start fast forward moves whatever the root has checked out

- The root care step of `deploy/driver.py` does not check that the root is on the branch `main`. A root that someone left on a work branch with no commit of its own is moved forward to main. No merge commit is made. `umwayi/goalsync.py` refuses such a root; the driver does not.
- "Local edits" has one exception. When the only changes are to the owner's `credits.yaml` or `main-goal.md`, and main did not change the same file, the root is moved forward and the changes are kept.

### 433. What the fix try of an answered task with a kept branch does not cover

- It needs the branch in the root. A task whose branch was deleted is built from the start, as before.
- The try counts toward the fix cap of three, and it runs on the budget the task has left. A task that spent most of its budget before it stopped can run out in the try.
- The fix try has the fix scope: it may not edit or make a test file. A task that stopped before its tests were written cannot be finished this way and ends at the fix cap.
- `goal answer` still prints that the builder starts the task over from its packet and that a kept branch stops the next start as leftover. For such a task that text is no longer what happens.
- Only the loop does this. `goal run` typed by hand still builds from the start and stops as leftover.
- None of this ran with a real helper.

### 446. What the own cause of a failed fix try does not cover

- The next try is not told why the last one failed. The cause is only recorded and printed. The prompt of the next fix try is unchanged (steps 2 and 3 of this try are not built; step 4 is below).
- Only the first out-of-scope path is recorded. A diff that breaks the fix scope in several places names one path.
- The own cause of a try that never started is not recorded. A refusal before the start writes no `fix_try` event, as before.
- Old event logs have `fix_try` events with no cause. For those the cap message prints `fix_cap`, as before.
- The record still names `fix_cap` at the cap. The status line, the counts and the outcome word are unchanged.
- None of this ran with a real helper.

Step 8 (2026-12-14): what the longer repair limit for a builder does not cover

- A repair that starts no builder still gets only 120 seconds. The longer 900 seconds apply from the moment the builder starts, counted from when the repair limit began.
- The longer limit does not raise the builder's spend cap. A builder that runs out of budget still ends the try as before.
- Only one old cut try is forgiven. A head cut off twice while its builder ran counts, and a cut that happened before the builder started counts too.
- The forgiven try is only the merge fix try counted in `_merge_open`. The CI fix try of the same head is not forgiven by this step.
- No real helper ran to prove the 900 seconds. A fake clock stood in for the wait.

Step 2 (2026-12-14): what the next fix try is told about the earlier tries

- Only failed tries with a try number below the current one are told. A passed try leaves no line, and a try that never started still records nothing, as before.
- A `check_failed` try is told the failing check commands of the fix packet, not the checks that failed in its own run. All tries of one task usually fail the same checks, so the current failing checks stand in for each of them.
- An old `fix_try` event with no cause is told as `unknown`. The cap word `fix_cap` is never told as a cause.
- A log that cannot be read tells the try nothing. The builder prompt is then the same as before this step.
- No real helper ran to prove the block. Fake agents stood in for the builder, the tester and the check.

Step 5 (2026-12-14): what a plan that names a file that is not there does not cover

- The planner is told the files the tree defines for the names in the goal text, before it plans. The list is built from `planfiles.index`, so it names defining files only, at most six names of two files each, and nothing when the tree cannot be read.
- A missing listed Python file is never a fault. The facts mark every such file as made, so a typo in a `.py` path still sails through to the judges, as before.
- A task that adds a new test or doc file pays one replan. A missing file the facts stay silent about sends the plan back even when the file is genuinely new; the second plan goes on to the judges.
- The replan runs the guide a second time in the same planning run, with its own budget step. A plan that is refused by a check is not replanned, and over budget the second run can itself be refused as budget.
- The elsewhere fault reuses the judges' line. A task whose words match a short or common name is left out, as for the judges, and a second plan with the same fault goes on with the facts, as today.
- No real helper ran to prove the replan. Fake guides stood in for both runs.

Follow-up (2026-12-14): the older slow helper repair test runs past the new limit

- `CiRepairTests.test_a_slow_helper_is_cut_off_counts_no_try_and_leaves_no_process` moves its fake clock past `REPAIR_BUILDER_S` through the constant and still proves the same three things: the try is cut off, it counts no try, and no process is left.
- A repair with no builder is still cut off at `REPAIR_S`. The slow check merge repair test in `tests/goal/test_goal_loop_repair.py` proves it, so no new test was added for that case.

Step 6 (2026-12-15): what the open plan listed test file does not cover

- The fix builder prompt said a fix try may not edit a test file. The follow-up of step 7 below changed that sentence, so the prompt now names the test file the list above allows.
- A plan listed test file is open to the whole edit, not only to added lines. After a `tests_missing` reject the add only rule still holds for every other test file, but a file the plan lists is allowed before that check is reached.
- A plan that lists a folder opens the tests under it, not only named files. A bare `tests/` entry opens every test file under it, as the scope gate already does.
- No real helper ran to prove the opening. Fake builders stood in for the builder in every new test.

Step 7 (2026-12-15): what the chained command line does not cover

- The line only warns. A builder that chains still stops for the owner under `builder-no-chain`, as the two builders of Q-0315 did. The line tells it before it runs into the rule. It changes no gate.
- The merge fix prompt holds no such line. A merge builder that chains is still refused with no new warning. Only the builder prompt and the fix builder prompt hold the line, once each.
- The line names the search tool, not a command. A builder with no search tool still must run one command at a time, and a piped `rg` or `grep` is still refused.
- No real helper ran to prove a builder obeys the line. The new tests read the rendered prompts only.

Follow-up (2026-12-15): what the true test file sentence does not cover

- The sentence names the list of files above, which is the task's own packet files. A test file the plan lists but the packet does not name is still refused, as before.
- The open case after `tests_missing` is unchanged. It still allows only added test lines and still closes workflows, rules, budget and guard files.
- The merge fix prompt still says nothing about test files. A conflicted test file stays refused there, since it has no plan scope.
- No real helper ran to prove a builder follows the new sentence. The new tests read the rendered prompt and the scope gate only.

Step 11 (2026-12-15): what the one clock for logbook dates does not cover

- The clock is the latest of the date given and the newest logbook date, without the system date that `election_clock` adds. A stale date given on a root whose logbook is older stays stale, so older fixed-date tests keep passing; every caller in production passes a live date, where the two agree.
- A UTC date ahead of the local date still dates the entry ahead. A later writer that dates by the local day then fails, as before; only goal commands write that way, and they are outside this step.
- The vote file day, the day budgets, the state reads, the credit notes, the proof rows and the trouble log keep their own UTC dates. Only logbook entries and gate asks go through the one clock.
- The plain message on an unwritten gate entry carries the reason the rules gave, not the lock or disk error itself. A No whose entry cannot be written is still no merge, and it is looked at again like a Yes.
- No real helper ran. A planted logbook entry stood in for the local date, and a locked logbook stood in for the failed write.

Step 12 (2026-12-15): a helper umwayi would refuse for its cap is not started

- A builder (task build, fix try, merge fix try, CI fix try) or planning guide whose cap is below what umwayi counts for one run of its platform starts no helper, except on claude-code, which umwayi reads while it runs. The step ends the way a spent budget ends it: a task build asks the owner (`budget_said_ask`), a fix try is refused with the budget word and no state change, a spent goal budget stops the goal, and one plain line names the cap, the counted cost and the short budget (task, goal or day). The recorded cause is the budget word, never `agent_exit_3`.
- A cap refusal is not a budget race: `run_child` tries it no further. A real budget race is still tried again, and the run lock race is unchanged.
- The reader keeps the last 8 printable stdout lines, each cut to 200 characters. `after_exit` adds them to the why log when a helper ends with a non zero exit code, labelled as helper output read as data. An exit 0 leaves none. The why log redacts every line as before (`goalwhy.write` through `feedback.redact`), so no new redaction was added.
- The tester and the check beside a builder keep the old path: their small caps are their share of the task, and `agent run` judges them when they start. A planning guide that dies leaves nothing new in the why log: the plan run refuses the plan with its own word and never calls `after_exit`.
- No real helper ran to prove any of this. Fake agents stood in for the builder, the tester, the check and the guide.

Step 10 (2026-12-15): what the answered-after-cap resume does not cover

- The resume is only for tasks answered after their fix tries ran out. An answered task with tries left still goes to a fix try first, and its plain start still stops as leftover.
- The resume needs the task's own worktree on its branch, at the branch tip and clean. A task whose worktree is gone but whose branch is there still stops as leftover, and the owner removes the branch by hand.
- The resume runs the tester and the guide's check on the kept work with no builder. Work that failed its checks three times fails again unless the branch changed since.
- The no-start naming cannot read what cannot be read. A pass whose records cannot be read still says only that the view cannot be read.
- The release of the holder only covers branch holders at the cap. A task with an open pull request still holds its goal for its fix try.

Step 10, the repair (2026-12-15): what the single line repair for two waiting tasks does not cover

- The repair only trims the pass that waits on two finished tasks. That pass keeps its single line and names no queued wait there.
- The merge wait pass still names each queued task. It names the holder fix try, the owner, a busy lock, or the publish backlog once per task and state.
- A pass that cannot read its records still says only that the view cannot be read. The naming adds nothing there.
- No real helper ran for this repair. The fakes stood in for the wait.

Step 4 (2026-12-15): what the other helper for a repeat does not cover

- Only a repeat of the same cause and detail rotates, and only `fix_scope` on the same path or `tool_blocked_by_rule` with the same fixed words. Two `check_failed` tries keep the same builder for the third try, as before.
- The rotated builder is never the task's tester, guide or judge. When no other known builder may build, the goal's builder runs the third try, as before.
- What may build is read statically: a platform `agent run` starts, and for Muse Code one that writes. The normal start steps still gate the other builder; one that cannot be gated ends the try as before.
- The builder's name is recorded only on a try that ran with another helper. Tries with the goal's builder hold no such key, as before, and old logs without it still count.
- The rotated try gets the same prompt as the goal's builder would. Step 2, which tells the next try why the last one failed, is on another branch.
- Only a known builder runs a rotated try. Known means an approved goal of the root names it as a builder (its own or a task turn). An agent only agents.yaml lists, such as a judge of the panel or a tester of another goal, never builds a fix try; a judge that built one would later judge its own work. With an unreadable source nothing rotates. The judges come from the logbook role entries of the goal.
- No real helper ran. Fake child doubles stood in for the builders.
- Late in a task, with little budget left, a turn that goes to a Muse or Kiro builder is refused for its cap. The cap is below what umwayi counts for one run, so the try starts no helper and ends as a budget stop.

Repair (2026-12-15): what the kept first plan does not cover

- A false elsewhere fault still spends a second run. The clash tests failed on the name `one_line` (task words "one line" matched `umwayi/agents.py`), not on a missing file. The first plan now stands, but the second run still starts when the budget covers it.
- A missing file outside `docs-parts/` and outside the tests still faults. A new code file under another folder, or a typo in any other path, sends the plan back as before.
- A second run that ends valid still stands even with the same fault. Only an unusable second answer keeps the first plan.
- A stop of the second run still stops the run. A kill, a signal, a log failure or an owner stop raises through the replan as before; only a worded refusal keeps the first plan.
- The recorded plan spend now covers both runs. `plan_spent_uu` holds the first and the second run together, where step 5 held the second run alone.
- No real helper ran to prove the repair. Fake guides stood in for both runs, and the short budget test uses a plan budget of 5 UU.

Second repair (2026-12-15): what the hard fact rule does not cover

- An elsewhere line alone never starts a second run. A plan whose only fault is a name the words match in a file the task does not list stands with one guide run, and the facts still carry the line to the judges, as before step 5.
- Only a listed file that is not in the tree and that the task does not make sends the plan back. The `task_made` and `marked_new` rules still decide what the task makes, so a new docs part or test file is no fault and a missing doc outside `docs-parts/` still faults.
- A hard fault carries the elsewhere lines of the same plan as data. The replan block holds the missing file lines first, then the elsewhere lines, capped as before.
- No real helper ran to prove the second repair. Fake guides stood in for both runs, and the elsewhere-only plan is proved with one guide run against a holder file that defines the matched name.

Step 13 (2026-12-15): what the missing test repair does not cover

- The tester and guide block is fixed text built from the recorded panel codes only. It names no judge text and no plan check text, so a renamed plan check is still read by the same block.
- The open scope case after `tests_missing` is still add only for test files the plan does not list. A removed line, a deleted file and a skip line still fail the try, and only a new test file is covered, never an edit of an existing test file.
- The regenerate step runs only the CI shard and map commands from the generated list, and only after a recorded `tests_missing` reject. Any other generated file is left for the merge tool, and a failing command ends the try as a check failure.
- The number restore runs the repo number tool and commits the status part with the rebuilt status log, and it never pushes. The publish step pushes after it, as when the pull request was opened.
- No real helper ran to prove any of this. Fake builders, testers and checks stood in for the helpers, and a fake number tool stood in for the pull request number step.

Repair of step 12 (2026-12-15): the cap pre-check refuses only what `agent run` surely refuses

- The pre-check (`budget.cap_doomed_reading`, called from `goalrun._cap_reading` with the same `units.reading` arguments `agent run` uses) covers only `kiro` and `muse`. Claude Code is read while it runs, and opencode needs the agent provider, model, route and public mark, which a platform and cap alone cannot decide. `umwayi/agents.py` is unchanged: its W9.R15.5 refusal still holds for every platform other than claude-code.
- An opencode run with too small a cap is still started and refused by `agent run` with `agent_exit_3`, as before step 12, minus the race retry, which step 12 removed for every platform: the helper starts once and is not tried again. The kept last lines still reach the why log; both are checked for opencode.
- An opencode guide with a plan budget of 20 UU and no units.yaml (worst case 100 UU) starts its planning run again, as on main. A kiro or muse builder or planning guide below the worst case still starts no helper, and the tester and check beside a builder keep the old path.
- No real helper ran to prove this repair. Fake guides and builders stood in for the runs. One direction is proved below, at and above the counted reading for each platform: whenever the pre-check refuses, the `agent run` condition holds too. The pre-check never refuses claude-code or opencode.

### 447. What the amendment step does not cover

- The loop never applies a due amendment by itself. `amend.maybe_apply_due` lists what the switch would apply, but only the owner's `umwayi amend apply` runs it; with the switch off an accepted amendment stays recorded in shadow.
- No real judge voted. The vote path runs through `deploy.amendvote.start_vote` (drawing judges with `shadow.judges_for`, parsing with `panel.parse_verdict`), but every test uses made-up verdict texts; no helper was asked. The vote is started with `python3 -m deploy.amendvote`, not from the `umwayi` command: the core does not import the deploy layer.
- The owner notice is best effort. `amend.record_vote` tells the owner through the sender that `deploy.amendvote` passes in (one ntfy message with the veto line), but with no topic configured it only counts the message; the veto line is also in the logbook entry.
- Evidence reads only what the records hold. A harm counts only with a well formed date inside 14 days; a task file that cannot be read gives no task and no failed-or-capped count; free text anywhere never counts.
- The floor revert fires only in `umwayi check`. Other paths that lower a call through the always owner stop record nothing on the amendment; the answer they give is unchanged either way.
- A guard change is only filed, never shaped. Apply writes one queue task that names the amendment, but nothing checks that the later pull request carries the `Amendment: A-NNNN` line; that check belongs to a later step.

What a green pull request of a lapsed task does not cover

Step 4 (Q-0582, 2026-12-15): the merge step looks at every open pull request of a task of the root whose head is green, whatever the state of the task.

- A failed task whose pull request the panel merges is not recorded as merged. The state table has no move from `failed` to `merged`, and this step adds none, so `record_merged` reports the merged pull request through the same refused-record path as before ("could not be recorded as merged ... It waits for the owner"). A task that needs the owner is recorded as before (`merged_while_waiting` drops the ask and closes its queue row as "Merged").
- A reject on the head of a lapsed task still blocks, and no fix try starts for it. `fix_after_reject` only runs for a task still in review, so the refusal is remembered at its head like any other, and the task stays as it was.
- Only pull requests of the root's own tasks are covered. A pull request from outside (`fix/...`, `muse/try-NN`) is untouched by this step; step 5 decides that lane.

What voting on outside pull requests does not cover

Step 5 (Q-0463, 2026-12-15): the panel votes on every open pull request of the project's repository that is not a draft, in shadow form first.

- The vote needs the author's helper to have a seat, as for the loop's own. A pull request whose author sits on no panel helper gets two judges of two platforms drawn by seed; a panel that spans one helper, or names that are no panel, judges nothing and the pull request waits.
- A kept vote is read only at the very same head and only when the kept seed still draws the same judges for the same author. A panel that changed since, or an author login that changed, gets a new vote with a fresh seed, so its judges may differ from the shadow vote's.
- An outside wait holds no slice. The veto window of an accepted outside pull request is finished by a later pass of `merge_judged`; `panel_work` does not keep a slice alive for it, so with no other panel work the window ends on the next slice, not the current one.
- Drafts are never voted on, and a pull request the loop already counts as its own is never handled as outside, even when its branch is named `fix/...` or `muse/try-NN`: outside means not any task's own number.
- No real helper ran and no real pull request was merged. Every new check uses a fake pull request list, fake facts, made up verdicts and a fake merge step; the switch-on merge path was shown with the same gate call the loop's own uses, not with a real merge.
- The vote still needs the diff and both judges. A head the panel has not judged gets its vote first through the same `vote_at` path, so an unreadable or too large diff, a silent judge, or a missing seat sends the pull request back or to the owner exactly as today.
- No real helper ran. Every new check uses a fake merge step, a fake vote, and a fake GitHub head.

What a merge step that waits for the checks does not cover

Step 6 (Q-0478, 2026-12-15): while a check of the head still runs and none has failed, the merge step asks nothing and records no refusal; it says once per head that it waits for the checks. Only a failed check or a finished red result is `ci_not_green`.

- A waiting head is looked at again every pass. Nothing is recorded for it, so a head whose checks read as ended still counts as panel work and the lane re-reads it each pass; the cost is read-only GitHub reads and no helper runs, and the line is not said again at the same head. A head whose checks still read as running is passed over by the existing `checks_still_run` path instead.
- Facts without a check list refuse as before. A fake or older reader that gives no `checks` list still gets `ci_not_green` for a red head; only the real `shadow._gh` list, which now carries the raw `statusCheckRollup`, tells pending from failed.
- An empty check list is not a wait. With no checks at all nothing is pending, so the head is refused for `ci_not_green` as today instead of waiting forever.
- A draft waits. A draft's skipped jobs read as still to come (`checks_not_started`), so a draft with no failure waits instead of refusing; the merge still needs green checks at the same head, which a draft never has.
- `merge-asked.json` keeps no `checks_running` word. The wait is kept in `merge-checks-said.json` instead; a `not_green_now` refusal of `finish` still records and still tells the owner.
- No real helper ran. Every new check uses made-up check lists, a fake merge step, and a fake GitHub head.

What asking a silent judge again does not cover

Step 7 (Q-0479, 2026-12-15): a missing answer is not a vote; with day budget left the same judges vote again on the next pass, a second silence reseats each silent judge to the next panel member of another platform, at most two more asks per head and day.

- The budget check reads the day's spend at the moment of the ask. A pass that starts under the cap can still run out mid-pass; the asks already kept stand, and the next pass asks no more.
- The reseat only looks at the panel list as named in the projects file. A list with no member of another platform than the silent judge and the answering judge leaves the seat as it was, and the same judges are asked again within the two-ask bound.
- A hand-edited votes row never seats anyone. Rows that fail the shape check are passed over for the retry and for the standing silence; at most one fresh vote goes out over such rows, and once a sound row is kept the bound holds again.
- The owner still hears once when the silence stands. While an ask is left the merge step stays silent; only the standing silence goes to the owner, with the word `unclear`.
- No real helper ran. Every new check uses made-up verdict texts, a fake judge run, and a fake merge step; the two-ask bound was shown by counting rows and runs.

What merging only at the tip of main does not cover

Step 9 (Q-0469, 2026-12-15): before the panel's merge the head must hold the tip of `origin/main`; a head behind it is refused with `behind_main` and no judge runs, and a kept vote carries to the new head only when the change against main reads the same apart from the merge.

- Nothing here merges main into the branch. Step 8 builds that lane in another worktree; a `behind_main` refusal waits for it, and the head it makes is judged (or carried) then. Until it runs, a behind head stays refused.
- The tip is read from the local `origin/main`, never fetched. A root that has not fetched since main moved refuses a head that GitHub would call current, and the refusal stands until the next fetch moves the local ref.
- The change comparison is byte exact. A merge that shifts hunk line numbers the judges never saw still counts as changed, so the panel votes again; that is the safe side.
- A silence never carries. Only a kept vote in which both judges gave a verdict is copied to the new head; a silent head is asked again by its own rule.
- No real helper ran and no real pull request merged. Every new check uses temp git repos, made-up verdict texts, a fake merge step and fake GitHub heads.

What a stopped task that frees its goal does not cover

Step 2 (Q-0553, 2026-12-15): a task the system stopped or gave up on (stopped signal or supervisor, failed for budget or with no fix try left) no longer holds a later queued task of the same goal when their plan files do not overlap. A task the owner stopped, or in needs owner for any reason, still holds the whole goal.

- A shared listed file holds, even a shared notes file. The check compares the packet `files` lists only, never context: two tasks that list the same file free nothing, even when that file is a notes file every plan lists. The fake guide used in the loop tests lists `umwayi/notes.md` in every task, so those fixtures free nothing without an edit.
- Failed means for good. A failed task with a fix try left still holds its goal: the loop's own retry runs first. Only a failed budget, or MAX_TRIES failed fix tries, counts as given up. An unreadable task file or event log holds too; the loop says the plan cannot be read instead of ending on the record.
- A task in needs owner holds everywhere. Nothing starts past an ask, in `goal run` or the loop; a goal that waits for the owner waits at the gate as before. The freed line is said by the loop only.
- No leapfrogging. A queued task that cannot start past the blockers stops the search: a later queued task behind it does not jump the queue, even when its own files are disjoint.
- No real helper ran. Every new check moves task records by hand and uses a fake supervisor.

What a new merge of main when main has moved does not cover

Step 8 (Q-0477, 2026-12-15): the one try is per pair of head and tip of `origin/main`, not per head. When main has moved since the newest record, a new merge may run through the same merge tool and fix try, at most `MAIN_MERGE_MAX` (3) times per pull request and day.

- An old record stops every pair. A `main_merge` record without a tip names no pair, so the loop refuses as before and runs no extra fetch; only records written with a tip allow a retry at a new tip.
- A refusal after the owner was asked stays refused. When the records hold `asked` for the head, the loop keeps pointing at the queue row even after main moves; the retry needs a head with no ask on it.
- A loop that ended during its try asks first when main stands still. When the tip is unchanged or unreadable, or the day cap is reached, the unfinished-try path asks the owner as before instead of retrying.
- The extra fetch reads only. It fetches `origin/main` and reads its tip, the same fetch the merge itself runs; a failed fetch refuses as before and starts no retry.
- The in-memory held set still stops repeats in one run. A pass that already tried the pair says the old line again; only a fetch that shows a new tip drops the held key for a retry.
- No real helper ran for the pair rules. Every new record-level check uses made-up tips and hand-written records; the loop-level checks run the real merge tool and fix try with fake helpers against a local bare origin.
- The CI fix-try gate is unchanged. `goalci` still blocks a fix try after any main merge of the head; the merge queue behavior belongs to step 9.

Step 10 (Q-0511, 2026-12-15): both judge prompts list the root's open goals with the files of their tasks, capped; a reject with the code `scope` counts only when its line names a file of the diff that the task's plan does not list, else it is recorded as `unclear` and the judge is asked once more.

- The block reads live goal state at vote time. A file renamed or removed after planning still lists, and a file the builder already made but the plan never listed still does not; the judges see the plan's words, not the tree.
- A last part shared by two paths counts for either. When an out-of-plan file and an in-plan file share a name, a line naming that name alone counts as scope; that errs toward hearing the scope claim.
- Kept votes keep their codes. A vote kept before this step with a nameless scope reject is not reprocessed; the rule bites only on fresh votes.
- An unreadable plan skips the check. When the task's files cannot be read the verdicts stand as before, so a broken record never costs a judge run.
- One re-ask per judge, then `unclear` stands. A second nameless scope reject is not asked a third time; the fix try gets `unclear` instead of `scope`.
- No real helper ran. Every new check uses made-up verdict texts, a fake judge run, and a patched goal state.

What the panel's logging follow ups do not cover

Step 11 (Q-0506, 2026-12-15): the head of a pull request is read once per pull request and pass; a failed merge-ask write is said with its reason; an exception in the panel's work names its type and the pull request; a moving head is judged at most three times per pull request and day.

- The head memo lives for one panel pass only. A new pass reads the head again, so a push between two passes is still seen; a slice still reads GitHub once per pass, not once per slice.
- The day cap counts judging asks only. A veto finish and a waiting head cost nothing against it, and the shadow vote of `judge_new` is untouched by it.
- The exception line names only the exception type, never its message and never a traceback. Two different failures of one pull request read the same.
- A failed write is said on the slice output only. When the home directory itself is gone, the line still prints but nothing is kept, and the next pass tries again.
- No real helper ran. Every new check uses a fake merge step, a fake GitHub head, and made-up home files; the three asks a day were shown with moving fake heads.


Step 12 (Q-0590, 2026-12-15): every path in `deploy/panelstep.py` that sends a plan to the owner names one fixed reason word and one plain sentence, in the driver's log, the logbook entry and the message the owner sees.

- The word rides in the logbook result as `owner (why)` on a decided plan and `approve (why)` on an accepted plan that waits; the shadow row keeps the plain vote word, so `settle` and the matching counts read exactly what they read before.
- A retried approval writes a note, not a vote. `approve_voted` takes no new vote, so its waiting paths log one `Panel plan wait` note entry instead of a vote entry; the gates and the return values are unchanged.
- The never word is the reason. A plan that names a never file keeps that file's never word (for example `budget`) rather than one of the fixed seven; the tuple test pins the seven only.
- `answer` is untouched. A task that waits for an answer still goes to the owner with its old lines; this step covers plans only.
- No real helper ran. Every new check uses made-up verdict texts, a fake judge run, and a patched `judges_for`; the owner's message is captured by a fake post, never sent.

What a plan lane that keeps three plans ready does not cover

Step 3 (Q-0554, 2026-12-15): when a pass ends with no task started and no pull request open, the plan lane starts goals from the next open queue task rows until three plans or goals with a runnable task exist. Only rows of the module the root's `main-goal.md` names when it names one; every plan spends the recorded plan budget through the same `goal next`, so no budget number changes.

- The fill tops up only right after the single keep made a fresh plan. While a plan waits for the panel, or anything else stops the keep, the keep's own gates stay authoritative and nothing more is planned that pass. Repair (2026-12-15): a plan the panel sent to the owner no longer stops the fill; the lane reaches three from empty and refills while the owner is asked, and it refills while owner-waiting plans exist. This keeps the panel-waits gate pinned by `tests/goal/test_loop_lanes.py` (its fixture plans wait for the panel); refilling while a panel-waiting plan waits would need that test changed.
- The module is the first line that is not empty under the heading `## Current module` in `main-goal.md` (matched without regard to case, up to the next heading), the owner's own shape: "Shadow mode" in the real root. A row is of the module when its title starts with the first word of the name and a colon without regard to case ("Shadow: ..."), or its title or recommendation holds the whole name without regard to case; nothing else matches, so a row that only mentions the word in passing is passed over. A missing file, heading or part means no module, and the old `Module:` line reading is gone: one place holds this fact.
- A pull request list that cannot be read stops the fill silently for that pass. The publish lane already says the list could not be read, so the owner still hears it.
- The peek that avoids a `goal next` call when no row is plannable runs the row choice on muted lines. A row it closes as already done or merged still closes, with its record and logbook entry, but its `Queue row ... is closed` line is said nowhere; the loop's companion line is still said when the guide itself reports covered.
- Runnable means approved and not stopped, with a queued task, no task in needs owner, and the next queued task free and within budget. A failed or stopped sibling does not disqualify the goal: step 2 lets a later task start past it. Repair (2026-12-15): the next queued task must also start past the earlier tasks (`gr.start_past`), so a task behind an owner stop counts nothing. The count is recomputed every pass from the records, never asserted by a helper.
- Every plan still waits for the owner's approval. The loop never approves; the panel approves a plan only with `panel_approves` in the projects file, `panel_after` (default 20) matching shadow rows of the plan class, no never-listed file, and the owner's Yes to the `panel_approve` rule. So this step only helps when the owner approves; what would let the panel approve a plan is that switch, those rows, and that Yes. The rules file is the owner's and differs per project: the self root's `rules.yaml` has `owner-lets-panel-approve` and `owner-lets-panel-answer`, a project without such a Yes rule only votes.
- No real helper ran. Every new check uses a fake guide (`plan_line`), a fake pull request list, and made task records; the budget refusals use the real budget readers with spent ledgers.

What sending an oversize plan back once does not cover

Step 13 (Q-0591, 2026-12-15): a plan refused because one task's context passes the 200 KB limit goes back to the planner once with the refused task's number, each context file with its size in KB, the total and the limit, and the instruction to split the task or name fewer files.

- Only a size refusal sends the plan back this way. A context refusal for a missing, private or bad path still ends at once with no second run, as today.
- The second run costs plan budget like any replan. Its cap is counted from the budget left after the first run; when the rest covers nothing, no second run starts and the refusal stands with one plain line.
- A second plan that is still too large is refused with its own fresh counts; any other unusable second answer (unclear, no answer, another refusal, a helper error, a cut off, over budget) leaves the first refusal, task number and counts, as they were.
- A valid second plan still passes the missing-file check. When it names a file that is not in the tree, the fault replan may run after it, each run budget checked, so one planning can spend at most two extra guide runs.
- The owner never sees a path from this. The status, logbook and ask lines keep only the task number, the total and the limit, as today; only the guide's prompt names the files.
- No real helper ran. Every new check uses a fake guide with made-up plan bodies and a fake plan worktree; the 251 KB file is made bytes committed to a temp root.

What running Muse on its stored sign-in does not cover

Step 16 (Q-0595, 2026-12-15): `MUSE_API_KEY` leaves the container and the doc, and the slice start checks each installed helper's own sign-in: a variable for Claude and OpenCode, `muse usage` as the project's user for Muse. One line per helper, names only, and the slice starts with one sign-in; fewer than three panel platforms prints the panel line.

- A fresh project with only Muse signed in cannot start its first slice alone. The usage check runs before the user and the home exist, so `runuser` has nobody to run as; the owner's shell session (docs/modal-deploy.md step 7) or a helper variable carries the first slice, and later slices sign in from the snapshot.
- `muse usage` exiting 0 is the whole proof. A sign-in that exists but whose allowance is used up still starts the slice; the credit gate refuses the run later, as today.
- kiro-cli has no sign-in check. It prints an installed line and never counts toward the three platforms.
- OpenCode still signs in by variable only. A stored `opencode auth login` sign-in is not detected, so the same gap stays open for it; that is a later task.
- The snapshot keeps the sign-in place because it holds the whole home, modes included. Nothing filters dotfiles; a test pins the round trip of `.config/muse/auth.json` at mode 0600.
- No real `muse` ran. Every new check uses a fake `muse` script with a made exit code, a made environment, and a planted credential name; the real launcher was read only for the path name, and no credential was opened, read or run for real.


Step 14 (Q-0593, 2026-12-15): on the start of a task queued by an answer, when its own branch exists with no worktree of it registered and nothing else holding the branch, the worktree is made again from the branch with work on it and the task goes on with no builder, and the worktree is made again from an empty branch too and the task builds from the start in it.

- An answered task with fix tries left still stops as leftover. The orphan point needs the cap used up, like step 10; a yes with tries left and no worktree asks the owner exactly as today.
- The empty call needs the record base on main. A branch at a base that main does not hold (for example reset to a fix-try base that holds refused commits) is not an orphan at all: a doubtful branch still asks as leftover, and the ancestor check is the backstop.
- Extra commits on top of the recorded tip are let through. Only the recorded tip must still be held; the scope check judges the tree only up to the recorded tip, so refused content between the tip and the head is not re-judged for scope, though the tester still sees the whole tree.
- A remake that fails does not retry. Kill, cap, an unreadable branch, or a branch that moved under the remake falls back to a plain build, which stops as leftover; the next start tries the remake again from the unchanged state. No branch is ever deleted; the empty branch stays and the task builds on it.
- The answer lines are decided at answer time. A branch that is removed or a worktree that is made between the answer and the start changes what the start does, not what the answer said.
- No real helper ran. Every new check uses temp git repos with fake builder, tester and check scripts; no real task ran and no real branch was merged.

What a skip check on code, a told refusal, a rotated third try and a named builder does not cover

Step 17 (Q-0601, Q-0600, 2026-12-15): a fix try passes a test file only when the added lines hold a real skip construct in code (decorator, call, raise, `__test__ = False`, a renamed test), judged on the parsed file; the next prompt holds the earlier refusal lines from the events with the plain word that the refused commit is still on the branch; a `no_commit` after a refusal rotates the third try to the other builder; the pull request names the task's own builder and tester and counts its diff against main.

- The 442 fixture is rebuilt from the step's description, not the lost file. That pull request's exact added file is not in this tree, so the test fixture holds its described shape: tests asserting on strings with "skipped", a docstring with "skipped", a method named `test_a_skipped_result_is_2`; a word in any other place would behave the same.
- The refusal lines are rebuilt from the events, never read from the why file. The owner's why file can hold helper text, which never goes into a prompt, so the prompt holds the fixed refusal shape with the recorded path only; the exact kept line is not reproduced word for word.
- The refused commit is never reset by umwayi. The next try is told the commit is still on the branch and must be corrected by a new commit; nothing checks whether the commit was pushed, and nothing force pushes or rewrites history.
- The fork point needs the local main. When git cannot name a merge base (no local main, no branch), the file count falls back to the task's start base, which counts main's newer files too.
- No real helper ran. The rotation is shown with made-up agents, the prompt with made-up packets, the body with made-up roles and events, and the file count on a small made git tree; no refused branch was rebuilt for real.

What a periodic scan for deprecated and harmful code does not cover

Step 15 (Q-0594, 2026-12-15): `umwayi scan run` reads the tree with fixed rules, counts harm from the typed records, writes one report `.umwayi/scans/S-NNNN.json` plus a logbook entry, and by default only reports: it says which rows it would queue and which proposals it would file, and queues and files nothing. Only with `scan_fixes: true` in the owner's `autonomy.yaml` does it queue at most five `Scan:` rows and file amendment proposals for rule and guard harm candidates instead of rows. The driver runs it at most once a day in an idle pass. G-0722a adds the kind `inefficient`: five fixed code rules (I1 poll, I2 serial slow calls, I3 repeated read, I4 flat floor, I5 pass count wait) whose findings are candidates, not verdicts; a line with the comment `scan: ok` is never reported, and I3 is proven by planted tests. A poll with a lower-case variable delay, a sleep hidden in a helper and a slow call reached through a name the rule cannot see are not found.

- The scan cannot write replacement rule or guard text. A rule or guard harm proposal carries the current text plus one fixed template sentence naming the scan and the counted harm; the panel judges it and the owner can veto or repeal. A scan key that outlives its wording gets no new proposal by itself: one open or accepted proposal per target.
- Harm counts read the typed event logs and the structured logbook entries the goal loop itself wrote for a block, by their kind: a queue title that says "Blocked: rule X" and a helper's words never count. Guard harm reuses the typed event counters of step 1. A blocked call that named a never file or followed an owner no is a real catch. Check and cause harms need at least two runs or tries in the window; a check that ran once, or a cause tried once, is never a candidate.
- Attribution is by packet file or by the evidence tasks. A key fixed by a task whose packet never named its file, or by a change outside any goal, closes its row without a pull request number; "fix did not remove it" is said once per key, and twice-failed means two failed attributed tasks. The close loop works on rows that exist: with the switch off there are no rows, so nothing closes and no third goal is refused.
- Each file is read once per scan; later phases share the cached text. Deprecated (rule c) is a MARKER, not a mention: one comment or docstring line of the named thing itself holding `deprecated:`, `DEPRECATED`, `legacy:`, `temporary:`, `remove after <date>`, `until <date>` or `no longer used`. A string constant, a word list, a regex, a test fixture, a variable name, or prose that merely uses the word is never a finding, and the scan never reports a line of itself or of its tests. A future date stays silent.
- Unused is a guess, and the scan only reports it until the owner turns scan_fixes on. Rules (a) and (b) survive every way a name is reached: any other file in the tree holding the name as a whole word (code, a string, a doc, a workflow, a yaml or json file, a test), getattr and dict dispatch, `__all__`, cli wiring, dunder and protocol methods, test names, dataclass fields, in-module use, and registering decorators. Only a name NOWHERE else as a whole word, and nowhere else in its own file besides its definition, is a finding, and every finding says it is a guess.
- No real helper ran and no real scan row was planned. Every new check runs on made trees and made records; the real-tree counts come from one read of this worktree (see MUSE-REPORT.md), then the artifacts were removed.

What an open budget mode does not cover

Step 19 (Q-0616, 2026-12-15): `limits.mode: open` in the owner's `units.yaml` lifts umwayi's own counted limits, so a spent task, goal, plan, fix, replan or day budget starts the next run with the per-run cap; every gate reads the one switch `budget.limited(units)`. Each pass writes one `umwayi budget open` logbook line plus one log line; `budget status`, the slice review and the goal report show the over-spend and the mode.

- A direct `agent run` over a spent day budget starts with no pass line. The `agents.py` gate is byte for byte unchanged, so the open fit it sees leaves no would-have-stopped record; only goal-supervised starts (task, fix, plan, replan, slice) write one.
- A stopped goal is not reopened by the step. The wait text names `goal answer` (needs owner), `goal fix --run` (failed) and a new `goal start`; `goal approve` still refuses a stopped goal, and no state or move was added.
- Approval-time budget numbers are still validated. `approval_problem` and `plan_budget_problem` stand: inconsistent budgets are refused at approval in both modes; open mode only stops spends from refusing runs.
- The pass line for a day bind names no single limit. The day figure is the smallest of the three day limits, so the line says the day budget with the left figure and no `of X` total.
- The per-task spend lines of the goal report are unchanged. Only the goal and planning lines carry the open note; a task over its own budget shows as today under the goal-level open line.
- No real helper ran. Every new check runs on made roots, ledgers and records; the day-spent ledger is two hand-written reserve entries, the fix path a failed task with a recorded check verdict, the slice a driver shell with a mocked pass.

What one goal pull request for a combined goal does not cover

Step 18 (Q-0604, 2026-12-15): off by default. With `pr_per_goal: true` in `autonomy.yaml`, a goal approved with two or more tasks is a combined goal (`pr: goal` in the goal record): its tasks in review wait for the goal and are not published alone, and when every kept task is in review, dropped, or given up by the system with no file in common with the rest, the goal branch `umwayi/g-NNNN` is cut from the tip of main, each task branch is merged into it in task order through the fixed git runner, and the goal goes out as ONE pull request `G-NNNN: <title>` with one story per task. Absent or false, every goal is published one pull request per task, exactly as before, and its record holds no `pr_mode` key. The goal pull request is built and published and then waits for the owner, because the recheck on the combined tip (point 4) and the panel single vote and merge (point 6) are not built.

- No new state and no new lane. A waiting task stays `in review`; the loop still counts it as waiting, and disjoint tasks run in the lanes the loop already has while tasks that share a file stay stacked. A goal with one task, and every goal approved before, behaves exactly as today.
- The merge needs repo-local git identity. `commit-tree` writes the merge commits without checking anything out, so it reads the identity the existing merge tool reads; without it the combine stops as `commit`.
- The shared number lives in the publish record, not in the status-part files. Like goal mode, every task's logbook record carries the one number; writing the `pr:` line of each status part would need a commit on the task branches, which stay unpushed, or a new commit on the goal branch, which would move the judged head.
- The panel's single vote and merge are not built. The panel still judges task pull requests as today; a combined pull request waits for the owner until the vote and merge path lands. The combined-tip recheck with its fix try is not built either.
- A conflict sorts by hand. A real conflict stops with one line naming the two tasks and the file; the goal branch keeps the earlier tasks, nothing is force pushed, and no task branch is pushed or rewritten.
- `pr_per_goal` is ignored by graded-autonomy scoring. Settings validation accepts the boolean switch next to a valid file, but the score never reads it; an unknown key of any other name is still refused as before.
- No real helper ran and no real pull request was opened. Every new check uses temp git repos, fake builders and testers, a fake push and a fake GitHub answer; the older loop, publish and merge suites were re-run unchanged.
- The guide's combined read is booked to the last task. The guide reads the combined result once for the goal and its spend is booked to the last combined task, not split across the tasks; each tester's spend stays with the task that owns each check. Pinned by `tests/test_muse_try_06.py` (`Q0604RecheckTests`).

### 448. what the owner-wait repair of the plan lane does not cover

Repair of step 3 (Q-0554, 2026-12-15): a plan the panel sent to the owner neither counts as the kept plan nor stops a new planning run, so the plan lane keeps filling up to three ready while the owner is asked. A plan that still waits for the panel still counts and still holds. A queued task counts toward the keep only when it may start (`gr.start_past`). At most five owner-waiting plans may exist; at that number the lane plans nothing new and says so in one line. Each pass says one line with the counts and what came of the planning.

What the repair does not cover

- Owner-sent is read from the logbook only. A plan counts as waiting for the owner only with a panel vote on the plan of that goal with result `owner (why)` or `approve (why)`, or a retried-approval wait note for it (step 12 writes both). A plan the owner holds for any other reason, or whose entry is missing, still counts as waiting for the panel and still holds the lane.
- An unreadable logbook keeps every waiting plan on the panel side. The lane then holds as before; the records gate stops the planning anyway before the counts matter.
- The cap is fixed at five with no env switch. At five owner-waiting plans the lane plans nothing new until the owner answers or approves one; no plan is dropped or approved by the lane itself.
- Stacked work still counts. A queued task behind queued or running siblings of its own goal still counts toward the keep: its turn comes. Only a task behind an owner stop, a task that needs the owner, a stop it shares files with, or unreadable records counts nothing.
- No budget changes. Every plan still spends the recorded plan budget through the same `goal next` as the first; the kill switch, the plan lock, the plan misses, the pull request rule and the module scoping are unchanged.
- The per-pass line names the row only when a plan was made. Otherwise it names the owner-waiting count, the ready count of at most three (and the module when one is named), and what came of the planning.
- No real helper ran. Every new check uses a fake guide (`plan_line`), made task records and hand-written logbook vote entries; the budget refusals use the real budget readers with spent ledgers.

### 449. what the open-budget doomed-cap pass and the refused-branch rename do not cover

Repair of step 19 (Q-0641, 2026-12-15): in open mode a cap above 0 and below what umwayi counts for one run of the platform is treated the same as a spent budget. The first build, the fix try, the planning run and the replan start with the per-run cap, with the same open mode line and logbook entry as for a spent budget. In capped mode the doomed start refuses as before, through the same refusal lines. The one switch is `budget.limited`; `_cap_reading` stays mode blind on purpose and every caller passes the doomed cap through `open_pass_doomed`.

Repair of step 14 (Q-0639, Q-0640, 2026-12-15, repair Q-0642): a task the owner answered yes whose branch sits with no worktree at its recorded base while main does not hold that base is the refused kind. On start the branch is renamed to the first free kept name `umwayi/kept/<goal>-<task>-<N>` in lower case with plumbing only (`update-ref`: `kept_create` makes the kept name at the tip and fails when that name is taken, then `kept_drop_old` drops the old name only while it still points at the same tip), one plain line says so and names both branches, and the task builds from the start on a fresh branch from main. If the drop fails, the kept name is removed again only with the same guarded form and the branch still stands, and the task asks as before. When only a branch is left over, the leftover line names the branch and says `git branch -d`, not `git worktree remove`.

What the repair does not cover

- The pass still caps at the per-run cap. When even the per-run cap is below what umwayi counts for one run, the helper starts with the per-run cap anyway and `agent run` judges it as today, exactly as for a spent budget in open mode.
- The pass needs what a spent budget needs. An unreadable units file still gates the run, and a logbook that cannot be written still ends it as an unwritten record.
- The rename needs git to answer and the branch to be still. A branch checked out elsewhere, a branch that moved after the answer, tries left, or unreadable records ask as before, and no kept branch is made when the rename fails. A kept name is taken only by an existing kept branch; nothing else can take one because no check here builds that name except the rename.
- A kept branch is an ordinary branch the owner removes by hand. No sweep, reclaim, listing, removal or push counts it as a task branch, and `git branch -d` refuses a kept branch that holds unmerged work, so refused work stays until the owner decides.
- The module-wide git-word guard forbids the word `branch` in any argument list, and the rename passes it: no list holds that word. No guard test was edited.

### 450. what the guide-turn pass, the failing-guide stop and the builder-refusal record do not cover

A real run on 2026-12-15 showed three faults. The guide `u-guide2` (Claude Code) had its plan runs refused as `builder` 14 times in three hours (goals G-0263 to G-0280), each costing 15 to 100 UU, while the other guide `u-muse` was never asked. The owner changed the Claude default model and the guide ran out of its `max_turns: 12`; the cause of the failures is not fixed here, only what the loop did about it.

Repair of step 9 (Q-0654, 2026-12-15): a refused plan is never approved, so the turn never moved and the same guide planned again. The turn now passes from the guide of the newest goal that started a planning run (any goal that has a guide and was made by `goal next`, planned or refused, newest by creation time), not only from the approved template. Model and effort still come from the rule that is there today. With one guide in the list nothing changes.

Repair of step 9 (Q-0656, 2026-12-15): the plan lane made a goal every pass for a guide that always fails. The back-off (`PLAN_AGAIN_PASSES`, `plan_misses`) never engaged there, because the plan lane resets `planned` every pass, and a loop restart makes a new state. After the same guide fails the same way (a plan refused as `builder`, or the planning run failed) 3 times in a row, and every guide of the list has failed at least once since the last plan that was made, the plan lane plans nothing more in this loop run and says one line: which guides failed, how many times, and that the owner should look (`umwayi goal show GOAL` of the last refused goal and the logbook). The count is kept in the loop's state and also read from the goal records on a restart (the newest goals in a row that were refused as `builder`), so a restart does not forget it. A plan that is made clears it. Nothing is written to a file of the owner.

Repair of the refusal (Q-0655, 2026-12-15): a plan refused as `builder` recorded the last Ask me first only when one was seen. It now also records the exit code of the guide's run and the number of requests it made, read from the settled report of the run in the logbook (never the helper's output), and the fixed word `max_turns` when the requests equal the guide agent's `max_turns`. The one refusal line the loop says for it gains the same words, for example "the guide used all 12 of its turns". The record keys are optional, so older goal records stay valid.

What the repair does not cover

- The turn passes only over goals made by `goal next` (their text names the queue row they were planned from). A goal started by hand never moves it. An unreadable goal record is skipped, so a corrupt record keeps the older turn.
- The stop counts only plans refused as `builder` and failed planning runs. Any other refusal word breaks the row it belongs to. A failed run that leaves no goal record counts only in the loop's own state, so a restart forgets it.
- A guide of the list that was never asked holds the lane open: until every guide of the list has failed at least once, planning goes on, so one unknown name in the list keeps the lane planning.
- The requests count needs the settled entry of the guide's run in the logbook. A run that never settled records the exit code only, with no `max_turns` word.
- `tests/test_muse_try_06.py` proves each repair (`Q0654GuideTurnTests`, `Q0654LoopTurnTests`, `Q0656PlanGiveUpTests`, `Q0655RefusedRunTests`). One older test changed because it pinned the replaced refusal line (`tests/goal/test_plan_refused_ask.py` now expects the exit code and the requests).

### 455. what the closed pull request, the merged failure, the behind-main hold, the answer wait, the stale shard and the timed tests do not cover

Repair of the loop (Q-0646, 2026-12-16): a pull request closed without a merge left its task in `in review` for ever (pull requests 444, 448, 454), while the loop kept saying `Main merge waits: pull request #448 of a task in review is not open`. The loop reads the state of the pull request through `goalpr.pr_state`, the same read family the main merge step uses. When GitHub says CLOSED, the task records a `pr_closed` event with the number only and moves out of `in review` to `needs owner` (reason `pr_closed`, under the fix try mark, which is the table's way from `in review` to `needs owner`), with one line naming the number, the goal, the task and the reason. The stale line stops. A MERGED pull request, an unreadable answer and a lock held at that moment still wait as before: the merge is the sync step's record, and the next pass looks again.

Repair of the record (Q-0592, 2026-12-16): a failed task whose own pull request was merged was not recorded as merged. Step 4 of try 6 listed failed tasks beside the waiting ones, so the merge step looks at their green heads; the record itself still refused every state but `in review` and `needs owner`. With the merge commit on the local main, `goal merged --commit` now records a failed task as merged (declared) too, with the number only, as the driver's `record_merged` runs it. Anything else still refuses as before.

Repair of step 4 (Q-0645, Q-0447, 2026-12-16): after both judges rejected a green pull request the loop started no fix and did not merge main into the branch, so the open pull request sat and held the one slot; the same held for a red pull request behind main. When a pull request is mergeable but behind main and held (its CI is red, or both judges rejected it with fix tries left), the main merge step takes it like a conflicting one: main is merged into the task branch once, through the step that already merges a conflicting pull request, before the next fix try. No new git words: the behind read is the one `goal publish` already uses, and the merge below is the existing conflicting path with its once-per-pair records and its daily cap. A branch that holds main, a green pull request with no reject, an unreadable answer and a reached fix cap still take the old path.

Repair of the owner command (Q-0629, 2026-12-16): `goal answer` was refused at once while the loop held the goal lock. It now waits a bounded time (30 seconds, polled every half second) for the lock and then refuses with one fixed line: `Goal answer waited 30 seconds for the goal lock. Nothing changed.` It stays an owner command: the terminal check runs before the wait, so non-terminal use is refused at once with no waiting.

Shards (Q-0627, 2026-12-16): after a rerun of only the failed CI job, the `result` check still read the old report of that shard. The reports are collected in the tooling, not in the workflow file: the `result` job downloads every `report-<python>-<shard>` artifact of the run into one folder (`merge-multiple: true`) and `tools/ci_shards.py` reads every report keyed by (python, shard), failing on a missing or second report. On a rerun of only the failed job the passed shards upload nothing new while the failed shard's upload of the same artifact name fails, so `result` reads the old report. The workflow file is the owner's and is not edited here; the exact change is in the status log part. The collection contract in `tools/` is pinned by `tests/test_muse_try_06.py` (`Q0627ShardReportTests`) and unchanged.

Timing (Q-0628, 2026-12-16): tests that count events against a clock failed now and then (`test_resume_lost`, the restart cap test of `tests/test_deploy_driver.py`). They run on a fake clock now. The death wait of `test_resume_lost` stands the fake clock still while the real helper starts (bounded by real time, so a stuck run still ends), and the restart cap test waits out the reader threads with the fake clock kept exact. Only those two tests changed, minimally.

Repair of the ask without a folder (Q-0682, 2026-12-16): when no rule matched an action, the logbook named the action type and the command word but not the folder the call came from, so the owner could not write a rule row that fits (the judge asked tool_bash and tool_write_file four times with no way to see from which folder). A no-rule `umwayi check` entry now ends its Added line with one fixed segment: `Matcher fields: platform P; type T; folder F; command word W`. P is the platform word the action carried and T the action type, both already known there. F is the working folder (`cwd`) of the action, and when the action has a path, also the folder of that path (its directory only, never the file name). Each value is bounded to 200 characters, one line, with no quotes or newlines; a value that holds a secret marker (`.env`, `.pem`, `id_rsa`, `id_ed25519`, `.aws`, `.netrc`, `serve.token`, `token`, `secret`) is written as `[secret]`, and a missing value is written `none`. The command text, the file name and the action JSON stay out of the logbook, and the old lines are unchanged. An entry with a matching rule logs as before, and the block readers read the longer line.

What the repair does not cover

- The closed record moves only a task-branch entry in `in review` whose own pull request GitHub says CLOSED. A combined goal's pull request, a MERGED pull request and an unreadable answer are left to their old paths: the goal branch is brought up on its own, the merge is the sync step's record, and the wait line stays.
- The closed entry carries the fix try mark, because the state table reaches `needs owner` from `in review` only under that mark. No try ran; the mark is the way, not the history.
- The failed merge needs the merge commit named and on the local main, as any declared merge does. A failed task without a commit, a stopped task and a queued task are refused as before.
- The behind-main merge needs the remote tracking as fresh as the last fetch, as the merge itself. It fires only with fix tries left: at the cap no fix try can start, so no merge starts for one. A split vote (one reject) does not hold; only both rejects do. After the merge the new head is judged and checked again from the start, so a first red merges before its rerun and the rerun runs at the new head.
- The answer wait polls the lock 60 times, half a second apart. A terminal is still required first; a lock held past the wait refuses with the fixed line and changes nothing.
- The shard fix needs the workflow file: give the failed job's upload `overwrite: true` so the rerun replaces the old report instead of failing beside it. Until the owner applies it, a rerun of only the failed job still reads the old report.
- The death wait moves the fake clock again past a real minute, so a helper that never starts ends the run instead of hanging the test.
- `tests/test_muse_try_06.py` proves each repair (`Q0646ClosedPrTests`, `Q0646ClosedPrLoopTests`, `Q0592MergedFromFailedTests`, `Q0645BehindStuckTests`, `Q0645BehindMergeLoopTests`, `Q0629AnswerLockWaitTests`, `Q0627ShardReportTests`, `Q0628FakeClockTests`). Three older pins moved with the contract they pin: `tests/goal/test_packet.py` allows `failed` to `merged` and the `pr_closed` reason with its cause, and the two flaky tests above run on the fake clock. Fix 4b adds `Q0682MatcherFieldsTests` (`tests/test_check_log.py`).
- The Matcher fields line covers platform, type, folder and command word only; the command text, the file name and the action JSON stay out of the logbook. A value with a secret marker reads `[secret]` even when the rest is harmless, and an action with no folder reads `none`.

### 457. What the code map does not know

- A test found by name may not really cover the file. The `names` rung matches when a test file holds the full relative path, imports the file's module (the dotted path for Python, a quoted relative import that resolves to the file for JS and TS), or carries the file's base name with a test mark. A passing mention of the bare base name counts the same as a real import only when it is one of those: a bare stem in prose is no longer a match. The map never runs the tests and never parses them.
- The `folder` rung is only nearness. Test files of the same folder are listed even when they cover a different file of that folder, and a test in another folder that covers the file is missed unless the text or the name matches. Only files whose own name carries a test mark count: helpers in test folders never appear.
- A test map is used as written. Its entries are not checked against the tracked files: a source it names that is not tracked is ignored, and a test it names that is not tracked is still listed. A bad map file refuses the whole build.
- The rules answer is for one builder write. Every file is asked as a builder of this project writing it in its worktree, through the rules decider with no logbook entry. The builder is the first builder the project's own goal records name; with none named the record says `rules_as: null` and the bare write event is asked instead. An ask through the project's blanket write gate counts as yes, because a task's builder rules replace that gate. A project whose rules never speak of such a write answers `ask` for every file; that is the fail closed default, not a reading of the project policy.
- Untracked and ignored files are invisible. Only `git ls-files` counts, so a new file that is not yet added and anything the ignore file drops never appear, neither in areas nor in skipped.
- Skipped files are not searched. A test file that is binary or over the size limit is not read, so it covers nothing; the `folder` rung only ever lists test files the map could read.
- One language table only. The ending decides, through a fixed list of sixteen endings with `other` as the fall back; a project with more endings still maps them all, but only to those names.
- Twelve tests per file at most. A file many tests touch lists the first twelve, sorted, and `tests_total` holds the real count, so one popular file does not bloat the record.
- Only the record is deterministic, not the clock. Two builds of the same tree give byte equal JSON apart from `made`, which always holds the build day.

### 459. What the goal tree of a module does not hold

- Claims are names only. The tree never checks them against the files on disk: an area may name files that are not there, and `new` lists the claimed files that do not exist yet. Only the shape of each claim is checked (a relative folder or file path, no absolute path, no dot dot part, no backslash, no control character).
- Inside is text only. A file is inside a folder claim that is a prefix of it, or equal to a file claim; a folder is inside a folder claim that is a prefix of it. There is no normalization past that, and no reading of the tree.
- State moves are checked at the move. A leaf follows the table (draft to vetted, vetted to queued or draft, queued to building or back, building to done or back, done to back, back to vetted or draft). A node with children follows the parent table (draft to vetted, vetted to draft or done, done to back, back to vetted or draft): a parent is never queued or building, vetted to done is refused while a child is not done, and a done parent is never derived on its own. A child of a done parent is refused the move to back until the parent moves to back first. `ready_parents` lists vetted parents whose children are all done, deepest first, so a caller can close them in order.
- One word and one line per refusal. Every refusal carries one fixed word (shape, depth, width, outside, depends, state, size) and one fixed line that never holds a claim, a title or any other text from the file.
- Four levels, seven children, numeric order, file and count caps. A node deeper than 4 levels fails, a node with more than 7 children fails, and the nodes stay sorted by id in number order (1.2 before 1.10). A record over 400 nodes fails with the size word, and a record file over 2 MB fails on read and on write.
- No command writes the tree yet. `umwayi tree show` reads only; nothing in this step creates or changes the record file.

### 460. What the deterministic vet of a leaf does not cover

- Claims are names only. The vet compares the leaf area, new list and checks against the code map paths and marks; it never reads a file and never runs a check. A map that is stale or built from another root gives a wrong pass or a wrong refusal with no warning from this step.
- Flags are not refusals. A leaf flagged ask or guarded still passes the exit code; the caller attaches the guard tests as checks. A leaf with only flags prints its words, not ok, yet the command still exits 0.
- Twice sees leaves only. A claim shared with a node that has children is not reported, and a depends line excuses the pair in both directions, through a chain. The check is text overlap of claims, not file identity on disk.
- Open and recent see only what the caller passes. The vet keeps no history itself; goals the caller does not list never refuse, and a goal id in the detail is only the caller own label.
- A check runs when its first word is found. The vet asks the finder (the system which by default) for the first word, or accepts a first word that is a file of the map; it never checks the rest of the line and never runs anything.
- Big counts only what the map holds. A folder claim counts every mapped file under it; files outside the map count nothing, and a limit key the caller leaves out is not checked at all.
- Own is the caller word. A claim listed in own is never owner and never missing, even inside a locked folder; the vet knows no such folder itself and never grants own on its own.
- A new file takes the mark of its place. A file in new is not in the map yet, so the vet reads the nearest folder above it that holds a mapped file; when every file under that folder needs the owner the new file is refused, and a mixed folder or no such folder passes this check.
- No command writes. `umwayi tree vet` reads the tree and builds the map of the root and prints one line per draft or back leaf; a leaf in any other state gets no line.

### 461. What the leaf integrity check does not cover

Step 12 (2026-12-15): integrity names what a leaf that changes code that already exists must keep holding. keep holds the test modules that cover the leaf claimed files that exist in the map, taken from each file tests list, with the always tests first. add holds the claimed files with no test found that are code. frozen holds every mapped test file not in the leaf own claims and not in always, minus the files freed by why. partial holds the claimed files where tests_total is larger than the listed tests. checks_line returns the keep list, the add list, the frozen rule and one fixed sentence when partial is not empty that says the map was cut and to build it with no cap, within a fixed byte cap, and allowed_test_changes returns the changed test files the record does not allow. `umwayi tree keep ID [--always PATH]` builds the map with no cap, passes the always paths, prints the counts and the prompt lines of one leaf and reads only. `codemap.build` takes max_tests (12 by default); max_tests=None holds the full sorted list for every file.

- keep trusts the map tests lists. A name match that does not really cover the file still lands in keep, and a covering test the map missed never does. more counts only the truncation the map reports (tests_total minus the listed tests); it never re counts the map. The command builds the map with no cap so the leaf sees every guard; a caller that builds the map with a cap reads the cut files in partial instead.
- add trusts the map lang names. Code means any lang but md, json, yaml, html or css; a data file under another lang name still asks for a test, and a code file the map calls other still does too. A claimed test file never lands in add.
- frozen is every mapped test file not claimed and not in always, so a covering test that stays green is still frozen until the leaf frees it with why. why and always work by path string only; they never check that the reason matches the change. An always path that is not a test file of the map is refused with the always word.
- The prompt lines hold within the cap by cutting frozen to a count first, then keep, then add. A cut keep line ends with a count of what was left out; the full record still comes back to the caller. The partial sentence is fixed and appears at most once.
- The scope check is later work. allowed_test_changes only reports the changed paths that sit in frozen; nothing here stops a write, and the command takes no why, so freeing stays in the caller hands.

### 462. What the leaf order of a goal tree does not cover

Step 13 (2026-12-15): plan_order groups the draft, vetted and back leaves into waves from their claims and depends lines. Leaves with no claim in common and no depends path between them share a wave. Leaves that share a claim form a pair (earlier, later): the depends line sets the direction when there is one, else the lower id in number order (1.2 before 1.10). Waves are the layers of a topological order of the depends lines and the sharing order, each wave in id order, so a wave never holds two leaves that share a claim and never holds a leaf before a leaf it depends on that is also ordered. A leaf that shares a claim with a queued or building leaf is blocked by that leaf id and gets no wave. A leaf is also blocked when a leaf it depends on, directly or through a chain, has no wave before it. A depends on a queued or building leaf blocks it by that leaf id, and a depends on a blocked leaf blocks it by the nearest blocked leaf id. A depends on a done leaf never blocks. forecast names, per ordered leaf, the other ordered leaves it shares a claim with, and queue_order flattens the waves.

- Claims are names only. The order compares claim text with the vet overlap check; it never reads a file and never checks the map, so a claim that names nothing still orders.
- Pairs see ordered leaves only. A claim shared with a node that has children is not a pair, and a depends line excuses nothing: it sets the direction of the pair instead. A done leaf neither blocks nor joins the waves.
- Blocked leaves get no wave and no direction. A blocked leaf still appears in pairs, but the waves order only the leaves that are free to run.
- Two refusals only. A cycle through depends, or through the sharing order together with depends, is refused with the word cycle; an empty tree is refused with notree. Each refusal is one fixed line that names no path and no title.
- No command writes. `umwayi tree order` reads the tree and prints the waves, the pairs, the blocked leaves and the free leaves; a missing tree prints one line.

### 463. What the split of a goal node does not cover

Step 9 (2026-12-15): goalsplit names when a node claims more than one pull request holds and asks the panel for children of one area each. too_large returns files when the mapped files under the claimed areas pass the file cap (20, the plan size cap for the files of a task) and areas when the claimed areas pass the area cap (2), else None, with the files check first. split_prompt sends the node aim and only the slice for the node own areas, with the map data tagged by a nonce and the answer shape before it. parse_split keeps at most 7 children, drops a child that claims outside the parent and counts it, and keeps only the parsed fields. split adds the children with the tree module and returns split, fits, deep or bad: a node at depth 4 that still does not fit is deep with no children added, and an answer with nothing usable is bad with no second call. split_all repeats to a fixed point and returns the deep node ids. No command is built here.

- The area cap is the module own narrow reading. The plan size rule names no area count, so 2 is chosen so a claim of three areas always splits; both caps ride in as arguments and callers set their own. A claim of two areas with few files fits, and a one area claim with many files still splits by files.
- Claims are names only. The split never reads a file and never checks the map is fresh; a stale map splits the wrong files and no step here warns. Files outside the map count nothing toward the file cap.
- The panel is only an argument. ask(prompt) returns text and tests pass a fake; nothing checks the panel is wise. A child that claims outside the parent is dropped, but a child that claims a useless sliver inside the parent is kept: the split checks geography, not sense.
- An echoed prompt never parses as an answer. Only lines after the last line holding the nonce are read, and with no nonce line every line is a candidate; lines that are not of the answer shape are skipped, not counted. The nonce is random per split call.
- No retry and no write. A bad answer leaves the tree unchanged and the caller decides; split_all leaves a bad leaf alone. Children are added with the tree module, so its depth, width and claim rules still refuse, and nothing is written to disk.

### 464. What the panel vote on a goal node does not cover

Step 10 (2026-12-15): goalvote lets two judges vote on one node of a goal tree. Each judge reads the node aim and only the slice for the node own areas, nonce-tagged as data, and answers accept or reject with one reason line in the panel verdict shape. Two accepts keep the node with its state unchanged; anything else removes the node with its children and keeps the reason. A text already dropped (title, aim and area, normalised and hashed) is removed at once with the word again: no judge is asked and no vote is spent. The vote row holds the node, the hash, each judge word, the rule word, the accept count and the fixed day; no path and no prompt text. The function reports the judge calls made: 2 for a fresh text, 0 for a seen one.

- The brief names a kept state of vetted-pending. The tree module has no such state (draft, vetted, queued, building, done, back), so a kept node keeps its state and no new state is introduced. A kept draft stays draft.
- Depends lines that named a removed node are cut so the record stays valid. Dropping the root has no valid empty record, so the tree is returned unchanged and the caller treats kept False on the root as dropping the goal.
- A double reject is the only fix; a split is again and a silence is owner, by the panel decide words. A judge that raises or answers nothing readable counts as no answer, never an accept.
- Claims are names only. The vote never reads a file and never checks the map is fresh; a stale map judges the wrong files and no step here warns.

### 465. What the current module of the main goal does not cover

Step 4 (2026-12-15): the file names one current module under `Current module`, and each module of the file is a second level or deeper heading. `current_module` returns the name, or raises ModuleError with `none` (no line or an empty one) or `unknown` (not a heading of a module in the file). `ask` and the talk refuse before any helper runs when the module is bad, and `ask` drops rows of other modules, counted in one line. `module_root` says whether a tree record root title is the current module (`same`, `other`, `empty`).

- Modules are headings only. A module is any second level or deeper heading outside the fixed parts, so a typo in a heading is a new module and a module written only in prose is not one. An `unknown` name stays refused even when a row or a tree names it.
- Rows are matched by text only. A row is of a module when its title starts with the first word of the module name and a colon, or the whole module name sits in its title or text. A row of two modules counts as of the current one when it names the current one too.
- Drops are silent past one line. A dropped row is counted in one line, but the answer that named it is otherwise kept as is, and rows already in the queue are never changed.
- The root check reads no file. `module_root` compares the raw names without regard to case and writes nothing, so a stale file or a stale record gives a wrong word with no warning from this step.

### 466. What the are-we-there check of the main goal does not cover

Step 5 (2026-12-15): goalthere reads one row per bullet or numbered line under `Where this ends` (at most 40, each cut to 200 characters) with the main goal section reader, asks the panel once for `row N|yes/partly/no|proof path|proof test or command|one line` with the rows and the whole map slice as nonce-tagged data, and returns the record of the lines met, the lines not met and the proof. A yes whose proof path is not a file of the map, or has no path, counts as no and is counted as downgraded. When every row is met with proof the record says so in one line and has no `not_met`, so the caller adds no node.

- Rows are bullets and numbered lines only. A row written as prose under the part is not a row, and a file whose part holds no such line asks the panel about nothing and reports every row (none) met.
- Proof is a path in the map. A yes that points at a test run, a command, or a file outside the map still counts as no; a partly with no proof stays partly and is listed unproven, never silently dropped.
- The map is names only. The check compares proof paths with the map file list; it never reads a file and never runs a command, so a stale map proves the wrong files with no warning from this step.
- The panel reply is read after its last nonce line. An echoed prompt never parses as an answer, and a row with no readable answer counts as no without counting as downgraded.
- No command writes. The module reads and writes nothing and starts no helper; the panel is an argument, so a missing or raising panel counts every row as no.

### 467. What the failure evidence for the flawless ask does not cover

Step 8 (2026-12-15): goalevidence gathers, per area of the code map, what went wrong since the last ask: refused records by refusal word, stopped or failed tasks, tasks that need the owner, and fix tries from the fix try events, plus conflicts and scan findings the caller passes in. The counts order most events first, then area name; the prompt lines hold fixed words and counts only, never a title or a task text path. One ask is keyed on the sha256 of the main goal text, the tree and the gathered counts, with a bound on asks per day.

- The record reader only turns records into events. It never reads a file: the caller reads the goal and task files and passes them in. A stale or partial record set gives a short list with no warning from this step.
- An event path maps to the longest map area that holds it, and an event with no area counts as outside. An event that touches several areas counts once in each, so shared trouble is louder than solitary trouble by design.
- The module knows no clock. Days arrive as strings on the events, and an event with a bad day is left out rather than guessed at.
- No helper runs and nothing is asked here. The key only says whether the state was seen before; it cannot say whether the panel answered well.

### 468. What the gap goals for the lines not met do not cover

Step 6 (2026-12-15): goalgaps asks the panel for goals of the current module that close each line not met of the step 5 record, with the unmet rows, the module name, the step 8 evidence lines and the whole map slice as nonce-tagged data. The answer is one line per goal: `goal|module|title|aim|area|checks|clear yes or clear no|open question`. parse_gaps returns goals, open question lines and a dropped count: a goal for another module is dropped and counted, a goal with clear no becomes one open question line and never a goal, the area must sit inside the map, at most 7 goals are kept, and checks must hold at least one line. add_goals adds each goal as a child through the tree module and returns the new tree, the ids added and a note word. No file is written; the caller files the open questions.

- An answer is read after its last nonce line. An echoed prompt never parses, lines that are not of the answer shape are skipped and not counted, and a row with no readable goal simply adds nothing.
- A clear no goal is filed, never queued. Its line holds only the module, the title and the question, cut to 200 characters, so no path from the answer lands in the open questions file; a clear no with no question is dropped instead.
- The map check is names only. An area counts when it is a mapped file, a map area, or a folder holding a mapped file; a new file that is not tracked yet counts as outside and is dropped. The check never reads a file and never runs a command, so a stale map proposes goals for the wrong files with no warning from this step.
- The tree rules still refuse. A parent at depth 4 or holding 7 children takes nothing, goals past the width cap are left out, and a goal outside the parent area is left out for the next goal; the input tree never changes.
- The module match ignores case and extra spaces. A goal naming another module is dropped even when its area and checks are usable, and the count says how many were dropped.

### 469. What the proven system register does not check

Step 7 (2026-12-15): goalproven keeps one row per area of the code map with the problem, the proven system, its mechanism, what the project does today, and the gap as a goal. The panel is asked only for areas whose area hash changed since the kept rows. Each gap becomes a goal dict with title, aim, area and checks for the step 6 path.

- The panel answers from its own knowledge and nothing checks the answer. A named system may not use the named mechanism, and a free word mechanism is unchecked text of at most 80 chars.
- The area hash sees only file paths, sizes and line counts. A change that keeps every size and line count is not asked again.
- A kept row is reused verbatim. A better panel answer does not replace it until the area code changes.
- An area with no files gets the reason no code, and a reply that names no usable mechanism gets refused:nomech. Both add no goals, so silence from the panel means silence in the plan.
- Gap goals carry the panel check command when one was stated, else an empty checks list. The step 6 path still needs to shape them into real checks.

### 470. What the terminal talk that turns an idea into a tree does not cover

- The panel is one answer per round. The talk asks one panel member each round and reads only the tagged lines with that round nonce; an untagged line or a line with another nonce is not read, and a round with no readable answer still spends the round.
- The owner text is data with a bound. Each owner line is cut to a fixed length and carried between nonce-tagged data markers; a line the terminal cannot read counts as stop, and an empty line counts as stop too.
- Agree builds from the latest answer only. Earlier rounds shape the talk but only the latest parsed answer proposes goals; a goal proposed earlier and dropped later is not built.
- Clear no never becomes a goal. A proposed goal marked clear no is raised as an open question line and is never added to the tree, even when it would pass the vet.
- The vet sees only what the caller passes. Every new leaf is vetted with the caller vet arguments (open and recent claims, guards, limits, own); what the caller does not list never refuses, and a leaf that still fails stays in draft unless the owner drops it, so nothing unvetted is returned as vetted.
- A proposal out of tree shape is left out. A goal whose area sits outside the root area or breaks another tree rule is reported with the rule word and skipped; the talk agrees on the rest.
- The tree talk asks the first panel member. The `tree=True` path of the main goal talk builds one map and reads one tree, asks the first named member each round, and writes the tree file only on agree; without agree the file keeps its bytes.
- No command writes. The module starts no helper, writes no file and keeps no history; the open questions live in the returned record, not in a file.

### 471. What the tree status view does not check

Step 19 (2026-12-15): goalview counts the leaves by state, prints the one fixed status line and the indented view lines with the state beside each node, and `umwayi tree status` prints the view lines then the status line.

- The counts cover leaves only. A parent in any state never counts, so a tree of one root with no children counts that root as its one leaf.
- The status line names the module and the leaf counts for vetted, queued, building, done and back, but never the draft count: draft is the leaves minus the rest. The draft count is still in the counts record.
- Each view line is cut at 200 characters. A node with many claimed areas can lose the later areas and their file counts off the end of its line.
- The file count of a claimed area counts only the files of the code map built in the same run. Skipped files and files added after the build are not counted, and a code map the command cannot build refuses the whole command.
- The driver line is read only. `driver_line` reads the record file and returns None when there is none; the later step that wires it into the driver decides what the driver shows then.

### 472. What the dated agree part added to the main goal file does not cover

Step 15 (2026-12-15): on agree one dated part is added at the end of main-goal.md through goalagree, and one logbook line goes out with the hash before and after.

- The owner text is never rewritten. The new file holds the old bytes byte for byte, then one blank line, then the part; the part is always added after the whole old text, never inside it, and the prefix is checked byte for byte before the write.
- The part holds only the agreed tree and the open questions. It starts with `## Agreed YYYY-MM-DD`, then a module line, one `- id title (area)` line per leaf and one `? line` per open question; there is no helper text beyond those lines.
- Lines and counts are capped. Each line is cut to 300 characters, at most 100 leaf lines and 32 question lines are kept, so a wide tree or a long talk cannot grow the part without bound.
- Agree twice is refused with one word. A part for the same day with the same hash that already ends the file is refused with `again`; a part that would push the file over 60000 characters is refused with `big`, the same limit the main goal module reads with.
- The log line carries both hashes. `hashes` returns the first 16 hex characters of the sha256 of the file text before and after, and `log_line` returns one fixed line with the day, both hashes and the leaf count; the module itself writes nothing.
- The write is atomic or nothing happens. The file is read, the part is built, the prefix is checked, then the new bytes go through a temp file and rename, and only then is the log callback called once; when any step fails nothing is written and no log line goes out.
- The tree talk keeps its old write. The `tree=True` path still writes the vetted tree file first and prints the open questions; the dated part is added after that, and a repeat agree for the same day and hash keeps the file as it is.

### 473. What the in place edit of a tree that exists does not cover

Step 16 (2026-12-15): goaledit changes the named nodes of a tree that exists in place, and the talk with existing=True applies only the named proposals on agree.

- One change names one node. A change dict carries an id plus only title, aim, area, checks and depends; a change with no id, an unknown id, a key outside that set, or a change the tree refuses reports its word and changes nothing.
- Only draft, vetted and back move, plus queued with the flag. A changed leaf in those states goes back to draft for vetting and keeps its id; done is done and never changes, and a node in building is never pulled.
- Waiting changes are kept, not applied. A change to a building node, or to a queued node without queued_ok, reports waits and is kept in waiting; release_waiting retries each kept change and returns only the ids applied, so entries that still wait stay with the caller.
- The talk names the round. The record named list joins the ids carried by the latest panel answer nodes with the ids typed as change id in the owner lines of the last round; earlier rounds do not count.
- Existing agree skips the vetting loop. Named clear yes proposals become in place changes, the rest are dropped and counted, and a changed leaf stays in draft for a later vet, so every other node keeps its bytes.

### 474. What drawing the queue from the vetted leaves does not cover

Step 17 (2026-12-16): goaldraw draws the next queue rows from the vetted leaves of the current module in forecast order, and reads the node area and checks a plan must keep.

- Only vetted leaves of the named module are drawn. Draft, back, queued, building and done leaves are never rows, and neither is any node with children; a tree of another module draws nothing, since the whole tree is that module work.
- The forecast order decides. A plan order dict reads wave by wave and a forecast dict reads in id number order; rows skip the ids already queued and stop at the limit, while every vetted leaf in that order whose depends are not all done is held back with the word depends.
- The row carries the node id. The row holds id, title, a one line text of at most 200 characters with no queue separator, and node; queue_line renders the queue text with the fixed tail [node NODE-ID] and node_of reads it back, with None when a row drawn by hand carries no tail.
- The node area limits the plan files. plan_limits returns copies of the node area and checks; refuse_plan names the first file outside every area path with a fixed line, using the same inside rule the code map slices match areas with, and refuses a plan that drops a node check with a second fixed line.
- The parser wiring is left to the owner. The committed purity test pins the plan parser imports to five standard modules, so the parser cannot use refuse_plan without breaking that older test; the exact change sits in the step report, and the two refusal shapes are pinned by tests for it.

### 475. What the one command start of a project from nothing does not cover

Step 20 (2026-12-16): projectstart runs five parts in order after an agree recorded in the talk, once per agreement id, and resumes a stopped start without creating a second repository.

- Agree and id gate everything. The record must carry outcome agreed and a non empty agreement id; without either the start writes nothing and runs no command. The talk record of this codebase carries no id, so the caller names it and a second run with the same id ends at once with no call.
- One line per part, before the next part. The state file start name holds the agreement, the request fingerprint and the record lines; a rerun skips recorded parts and stops at the first missing one. A changed request under the same name is refused, so a retry never builds a second repository.
- Public and open source only. A private flag or any named plan is refused with one fixed line before any call; a name outside letters, digits and dash is refused; a licence outside the driver open list is refused.
- Secrets never reach files or lines. Free text is scrubbed of key value secrets and known token shapes before any write, and the record lines and the workflow carry names only, never the talk text.
- The caller owns the outside. The module takes gh, the file store and the request as arguments and starts no process itself; the registry helper returns the new list text and the caller writes it, so the module imports no driver code.

### 476. What sending a merge, a refusal, or a conflict back does not cover

Step 18 (2026-12-16): goalback sends one pull request event back to the tree: merged marks the leaf done and closes each parent whose children are all done up the tree; refused twice or conflict sends the leaf back for vetting with the reason and stops fix tries; refused once changes nothing.

- The event is given, never learned. apply_event takes node, queue text, kind, count and reason as arguments; it never reads a pull request, never counts refusals and never asks whether a branch conflicts. The loop must map what it learned to the event, and the exact hook points sit in the step report.
- A first refusal changes nothing. Refused with count below 2 returns wait with an unchanged tree; the caller keeps the refusal count itself, since the tree holds none.
- Parents close whatever state they sit in. A merge writes states directly (the tree is validated for shape, not stepped through the transition table), so a parent whose children are all done goes to done even from draft; a parent with one open child stays.
- Done dominates. A node already done answers already to any later event, and a leaf back for vetting can still merge later when its new try is merged.
- The reason sits on the leaf and in the result. The tree record allowlists one optional node field, reason, checked like every other field (one line, at most 120 characters); result["reason"] carries the same word and result["stop_fix_tries"] tells the caller to start no more fix tries. A merge clears a stale reason from every node it marks done.
- The next step reads the current module tree only. tree_done is true when every leaf is done; next_step answers are_we_there then (run step 5 again), else more. A tree of another module is never mixed in.

### 477. What one grow pass from a main goal to a vetted tree does not cover

Integration A (2026-12-16): goalgrow runs one pass from the main goal file to a saved tree with vetted leaves, asking the panel through the injected ask and writing the tree and one small state file only.

- One module per pass. The pass reads the current module of main-goal.md and adds proposals under the tree root it names for that module; a tree of another module is never mixed in, and a main goal with no readable module stops the pass before any ask.
- The same key asks nothing again. The pass is keyed on the main goal text, the tree and the gathered evidence, the step 8 key; a repeat pass with the same key returns at once with no ask. Proven rows are kept by area hash, so an area whose code did not change is not asked again.
- The pass never queues, plans, builds or publishes. It adds draft nodes, splits what is too large, vets before any judge, votes, attaches integrity counts and marks kept leaves vetted in forecast order; the queue, the plan and the build belong to later steps.
- A refused leaf never reaches a judge. The deterministic vet drops refusals first; a judge that errors or answers unreadably counts as no answer, so the node is dropped with its reason kept in the summary.
- A stopped pass still saves. A bound on asks per pass caps the panel calls; an ask that raises, or a pass that reaches the bound, still writes the tree it holds, so the record on disk stays valid.

### 479. What tree grow, draw and sync with named helpers do not cover

Integration B (2026-12-16): tree grow runs the real goalgrow pass with a named guide and two named judges; tree draw queues vetted leaves with the node tail and marks them queued; tree sync sends recorded goals and tasks back through goalback and saves the tree.

- Names come from the command line only. Nothing picks or seats a helper. The guide and the two judges must name three different agents, else one fixed refusal line. Helpers run read only through the same agent run path the main goal talk uses, so the kill switch and the budget checks of that path apply.
- Draw is forecast order with if-not-open. Only vetted leaves of the current module queue, at most the max rows, each with the [node ID] tail; queued ids and held depends lines are skipped. A dry run writes nothing, and a second draw adds nothing.
- Sync maps through the queue row. Each goal maps to its node through the [node ID] tail of the queue row it was planned from, then each mapped task event runs goalback.apply_event. A merged task marks its leaf done, a twice refused one goes back, and the tree says are_we_there when the last leaf is done. The same event twice gives the same tree.
- No loop is touched. Sync never starts, plans, builds or publishes; it reads goalstate files, queue rows and task event logs, applies the mapped events and writes the tree only.

The real pass is `python3 -m deploy.maingoal grow --guide NAME --judges A,B [--max-asks N]`, not `umwayi tree grow`: that command reaches the helper through deploy/shadow._agent_run. It is the same path the main goal talk uses, so the kill switch and the budget checks of that path apply. `umwayi tree grow` with a guide and judges refuses with the one line that names that pass; only --dry-run is shipped in the core, which starts no program itself.

### 480. What the project start and lessons commands do not cover

Integration C (2026-12-16): `umwayi project start` runs projectstart with the recorded agree of this root, and `umwayi project lessons` prints and files the rows of goallessons.

- The agree must already be on file. The start command reads the talk record copy at the dot folder of this root and the aim from the main goal file; without an agree record it prints the no agree line and creates nothing, and without a Where this ends section it stops with usage.
- A dry run only prints. It calls no hosting command and writes no file, and it needs no terminal; the terminal check and the typed name check run only for a real start.
- The typed name must match exactly. A wrong or empty answer stops with a fixed refusal and no hosting call; the match is on the repository name alone, not on owner and name.
- The hosting runner is outside the core. project.py holds the small gh runner while projectstart stays free of processes and the network; the tests pass a fake and assert a public create plus the first README write with no second repository.
- Lessons print titles only. The rows carry fixed words, so the secret check is inherited from goallessons; filing goes through file_lessons with its open row and cap rules, and a second filing files nothing new.
- No real helper ran. Every new check uses a fake hosting service, temp roots, planted projects, and made up talk answers; the agreement id is checked for shape, determinism, and day sensitivity only.

### 482. What a project brief copied from event rules does and does not cover

Step 21 (2026-12-16): goalbrief reads project-brief.md of a project root, copies it with umwayi project brief, and carries it into the talk and grow prompts as nonce marked data with the days left.

- Four parts and one list. End date holds one real day, Must build, Judged on and Not allowed hold plain text, Never touch holds up to 32 path prefixes. A file out of shape is refused with one fixed line, and a missing file means today conduct exactly.
- Data, never an instruction. The brief text rides in the same fenced nonce marked block the panel prompts use for text to read, and the prompt says it is data. With no brief the prompts are byte equal to before.
- Copy is bounded. The brief file is at most 20000 characters, each spec file at most 20000 bytes and at most 20 files. Links, dotfiles and secret looking names are not copied. Dry run writes nothing.
- The vet knows Never touch. A leaf that claims a path under a Never touch prefix is refused with the new fixed word never. Past the end date the grow pass asks nothing and says so in one line.

### 483. A main goal module is a second level or deeper heading, not a bullet under Context

A main goal whose modules are listed as bullets under Context names no module that the tooling accepts. `current_module` in `deploy/maingoal.py` and `_module_of` in `umwayi/goalgrow.py` read the one name under `## Current module` and match it against the second level or deeper headings of the file, skipping the fixed parts (`Where this ends`, `Context`, `What the panel said`, `Current module`). A name that matches no heading is refused with the word `unknown`, before any helper runs, and the refusal line names the heading to add (`## NAME` with its text under it). The dry run of `tree grow` says the same. A bullet list of modules under Context keeps being refused until one of its names becomes a heading.

- What happens today: on a root that lists its modules as bullets under Context, `ask`, the talk and `grow` all refuse with `unknown`, and `tree grow --dry-run` prints the one line with the heading to add. Nothing is asked and nothing is written.
- Why it matters: the real root hit exactly this on the dry run. Bullets read as intent to a person but are not modules to the code, and the old line did not say what to do, so the refusal looked like a dead end.
- A later fix: accept a bullet list of modules under Context as modules, or read the module from the tree record when the file has none. Until then the heading rule stands and the refusal line carries the repair.

### 484. Not every held pass is named, and a lane in the shell changes loop tests

The plan lane's line names four causes of a pass that planned nothing: the owner gate, no row, a plan waiting for the panel and enough queued tasks. Other causes still read only `nothing was planned`, for example a root with no approved goal to take the guide from, or a loop of one goal whose own task failed or was stopped. When two causes hold at once, the line names the first one the loop checks.

A builder started by a build lane inherits `UMWAYI_LANE=build`. Loop tests that assume no lane is named then fail for a reason unrelated to the change under test. `tests/test_muse_try_06.py` now clears the variable for its own run. Other loop test files were not changed or run for this.

### 485. What the --tree flag of the talk command does not cover

- The flag only routes. With `--tree` the command runs the goal tree talk about the owner idea; without it the plain talk about main-goal.md runs unchanged. The flag carries no other meaning and changes no default.
- One extra word only. `--tree` is the only word allowed after `--panel A,B,C`; any other extra word, or `--tree` twice, is the usage error (exit 64) and starts nothing.
- The tree talk still needs a terminal. With no terminal the command refuses before reading the draft and starts no helper; the owner agree is never a file or a helper.
- No tree names the grow command. The refusal is one line and carries the fixed text `python3 -m deploy.maingoal grow --guide NAME --judges A,B`.
- The idea rides whole. The draft is read under the 60,000 character bound of the main goal file and the prompt carries the idea uncut, so an idea of 8,000 characters is never cut or refused.

### 486. The goal flow runs on a project that is not this repository

The goal flow assumed this repository: two docs parts by right for
every task, `python3 -m unittest` as the only test command, the repo
tools whenever the worktree holds them, and the supervisor pair as the
only author of number commits. A planted project that is not Python and
has no docs parts or tools folder could not run the flow: the plan named
files by right the project does not have, the scope check required a
status part that does not exist, and the config refused the project's
own file for its new keys.

- What happens today: the project's own file `umwayi.json` holds
`project_name`, `pr_header`, `own_files`, `test_command`, `tools` and
`commit_author`. Each is bounded and validated, unknown keys are
ignored, and a bad file falls back to today's values the way the brand
does. `own_files` holds at most 4 path templates with `{goal}` and
`{task}`; an empty list means none, and the default is today's two.
Callers that know the root ask `umwayi/anyproject.py` for the
project's list; `goalpacket.own_files` is unchanged. A project with
none skips the status and limits requirement, the builder card, the
tester scope lines and the docs part of the pull request text. The plan
prompt names the project's own files and test command, or today's
words when the file is absent. The merge tool, the number tool and the
generated list run only when the worktree holds them and the project
uses them; otherwise the step is skipped with its fixed word, never an
error. The number step does nothing for a project with no own files.
Number commits by the project's author are recognised next to today's
pair; the `umwayi/` prefix stays a push guard. `umwayi project start`
clones the new repository through the injected gh runner before writing
the root files into the clone, resumable by its own state record.
- Why it matters: umwayi-os exists to build other people's projects
and this repository is only the first test case. Without the project
file the flow cannot start, build, or publish anywhere else.
- A later fix: the grow fixes, which ride another branch.

### 489. What the loop now runs by itself in the goal creation flow

- The plan lane syncs the tree and draws rows on its own. After the merges are observed, `treesync.run` runs once per pass and `treedraw.run` queues the missing rows up to the ready count. Each prints one fixed loop line; a problem prints one fixed waits line and the pass goes on. With no tree file neither step runs and nothing is printed.
- A grow pass never starts by itself. `grow --auto` runs one only when a tree exists, no leaf is open, the grow day bound is not used, and the guide and two judges seat from the project's panel. Otherwise one line says which condition held and nothing runs. A refused current module never starts.
- `stale` is the reason of the cause `main_behind_origin`, not a decision of its own. When the root holds origin/main again, the loop requeues the task with the new reason `root_current` and says one line; no answer is recorded. While the root stays behind, the task waits for the owner as before.
- A panel-run answer or merge that is refused or fails leaves one logbook entry with the fixed word `refused`, the goal and the task, and no helper text. Person-run commands write no such entry. The merge step itself is unchanged: its refusal words stay in the driver's log for the owner to record.

### 497. What the standalone grow runner covers and what the tree lock does not cover

- The settings of `grow --auto` come from the root itself, first non empty answer wins: the flags `--guides` and `--panel`, the environment (UMWAYI_GUIDES and UMWAYI_PANEL), the projects file named by `--projects` or UMWAYI_PROJECTS, the default projects file, then the root's agents.yaml (every name in order as the panel, the first claude-code agent else the first agent as the guide). The printed line of a pass names the source with one fixed word (`flags`, `env`, `projects`, `agents`): the later of the two settings' sources. The two helper call cap lines keep no source word. The goal records' guide is kept after the projects file guides and counts as `projects`.
- The grow runner (`python3 -m deploy.maingoal keep` in the root) calls `grow_due` once per round and sleeps `--every` (default 900, bounds 60 to 86400) between rounds. It ends on the stop file `.umwayi/grow-stop` (checked before each round and every second of the sleep), after `--rounds N`, or after 20 failed rounds in a row, and only then: there is no idle gate. One runner at a time holds `.umwayi/grow-runner.lock`; a second runner refuses with one fixed line and exit 0, a lock with no live pid is taken over. `stop` and `go` set and remove the stop file.
- The driver no longer runs grow: `Driver.grow_auto` and its call are gone. The driver's `keep` start and the deploy docs say to start the grow runner with `python3 -m deploy.maingoal keep` in the root.
- Locked: each read-modify-write of the goal tree in a grow pass (`deploy/maingoal.py grow`), in `treesync.run` and in `treedraw.run`, under one advisory exclusive lock (`umwayi/fsutil.py file_lock` on `.umwayi/goal-tree.lock`), so a grow pass and a loop step cannot lose each other's change. Every tree write was already atomic (temp file then rename), so no write path changed.
- Not locked: pure reads of the tree (atomic writes mean a read never sees torn data, only possibly a slightly stale tree), dry runs, the tree talk writes (`_tree_talk`), any direct `goaltree.write` caller outside the three locked paths, and the runner pid lock against two runners starting in the same instant (atomic write is last-writer-wins). On a platform without fcntl the tree lock is a no-op. A grow pass holds the tree lock for the whole pass, so a loop step waits while a pass runs; passes only run when no leaf is open, so contention is rare.

### 573. the scenario helper reads rules text by pattern, so four layouts differ from the rules engine

Found while answering the guide's row G-0396 (ask 3). `person_needed` in `tests/goal/wholesupport.py` finds a publish or merge step that asks first by reading `rules.yaml` as text. It does not call `umwayi.rules`. `tests/test_g0690i_tester_rules_engine.py` loads the real engine on the same planted text. The two agree on every planted case that has a matching Ask rule. They differ on these layouts.

- No rule at all for `goal_publish` or `goal_merge`: the engine answers Ask me first (no rule matches), the helper sees no ask rule and says nobody is needed.
- A No rule for `goal_publish`: the engine refuses, the helper reads only `verdict: ask`.
- An ask rule with a second matcher the action lacks (for example `repo: other/name`): the engine does not match it, the helper names publish.
- The list form `matchers:` then `- type: goal_publish`: the helper reads it, the engine refuses the whole file ("matchers must be a mapping"), so a world planted that way is not a valid `rules.yaml`.

Why it matters: a scenario day can read as "needs nobody" while the real engine would ask. A later fix: make the helper call `rules.decide` for the actions `goal_publish` and `goal_merge`, once the planted world carries a Yes rule for each.

## Goal loop fix publish (G-0090)

### 380. The loop tries to publish a fix tip once and does not fetch main first

- The loop does not fetch before it publishes. "Lacks origin/main" means as of the last fetch. A pull request that then conflicts is left to the main merge step.
- A tip is marked before the publish. A push that fails, or a kill switch turned on in that moment, is not retried by the loop. The owner runs `goal publish`.
- When main was merged and the push then failed, the local branch is past the recorded tip. `goal publish` by hand then answers `moved`, and the owner pushes the branch.
- While a task of any goal needs the owner, the loop publishes no fix.

## Goal publish after the number step (G-0093)

### 382. Only number commits are accepted after the reviewed tip, and they are known by author, message and files

- A merge commit after the reviewed tip is `moved`. So after one publish has merged main into a branch that holds a number commit, the next publish of that task answers `moved`. The same holds when the first publish merged main before the number step ran.
- A number commit is known by its author, committer, message and files. Anyone who can write to the local repo can make such a commit. Its content is not checked beyond the two file names.
- Publish does not fetch. "Main ahead" means `origin/main` as of the last fetch.

## Goal planning refusals

### 383. The Ask me first named by a refused plan is read from the logbook by time, and only for tool calls

A plan refused as `builder` names the last Ask me first that `umwayi check` logged for a tool call while the guide ran.

- It is the last one, not a proof that it made the guide's run fail.
- A check logged by another session in the same root during the guide's run counts too.
- A permission request (`acp_permission`) is not named, only a `tool_` action type.

### 422. The guide is told sizes only for files the goal text names by full path

The planning prompt lists the size of a file only when the owner's text writes its path from the top of the repo. A bare file name such as `goalrun.py`, a module name such as `umwayi.goalrun` or a folder gives no line. A file the guide picks on its own has no size in the prompt. The plan check still refuses a context over the limit.

### 442. A size refusal names only the first task over the context limit

The plan check stops at the first problem, so a later task that is also over the context limit is not named. The numbers are not added to the reason given to the guide at its next plan. A task that lists more than 12 context files is refused as `context` with no numbers.

### 453. The unrunnable check is found by its wording only

The plan parser refuses a check as `unrunnable` when it begins with the task, goal, run or build as its subject and then says what becomes of that run, such as reaching review, being merged or needing no fix try (`umwayi/goalpacket.py`, `_LIVE_RUN`). A check that asks the same in other words, or in the middle of a sentence, is not refused. A check about another task that happens to begin with `The task is merged` would be refused.

## Old could not start rows (G-0096)

### 384. No test covers a refusal by agent run after the supervisor started it

`helper_started` in `umwayi/goalrun.py` decides whether the guide started. It reads the budget reservation of the run and the words of the `umwayi agent run` entries. No test makes that child refuse, because the fix try that added the check may not edit tests. A new refusal in `agent run` that comes after the reservation and uses other words would count as a start.

Cases that `helper_started` reads wrongly today, found by reading the code, not by a test:

- Counted as a start, though the guide never ran: the start entry cannot be written, `agent run` hits an unexpected error between the reservation and the start, or it is killed there.
- Not counted, though the guide ran: another `agent run` of the same agent is refused during the window, or OpenCode refuses after its process started. The rows stay open for a later run.

## Goal report

### 385. Files changed also counts what a merge of main brought into the task branch

The `Files changed:` line of `goal report` compares the base of the task with the tip of its branch. When main moved after the task started and was merged into the branch, the files that only main changed are counted too. So the number can be larger than the work of the builder.

## Known-limits numbers in a main merge

### 391. A taken number is repaired only after the merge tool fails with exit 2

`goalpush.merge_open` renumbers the task's own known-limits part only when the merge tool exits 2. When the tool exits 3 and the add-only conflict step finishes the merge, no docs build runs, so a repeated number can be pushed. `goal publish` does not renumber either. A number that leaves a gap, but is not taken, is not changed. A repeated number in a part of another task is left for the owner.

## Goal publish after a stopped publish (G-0129)

### 393. Only a merge of main that git makes with no conflict is accepted past the reviewed tip

- A merge that had a conflict is still `moved`, also when the merge tool or the keep both step of publish resolved it. The branch then needs the owner.
- The generated files commit is known by its whole message and by its files. A hand edit of a covered file in a commit with that message is accepted. That includes any file under `docs-parts/`. The content is not checked.
- The generated files are not verified again before the push.
- The check needs `git merge-tree --write-tree` (git 2.38 or later). With an older git such a branch is `moved`.
- `docs/goals.md`, section "A branch past the reviewed tip", still says that a merge commit is `moved`. It was outside the files of this task.
- This replaces the first point of the G-0093 limit.

## Concurrency step 1 (queue lock and one-step reservation)

### 394. Spend, blocked calls and failures are still matched to a run by time and helper name

`queue.md` has one writer at a time (a lock on the root folder, so no lock file appears) and a budget reservation is checked and written in one step.
AI helpers still take turns on `.umwayi/run.lock`. Before they may run at once, each log entry needs a run id.
A trouble between two runs is one line in `.umwayi/trouble.log` and one open queue task.

## Own could not start rows (G-0130)

### 395. No command can reach a could not start row of the goal whose guide starts

`goal start` and `goal next` make a new goal and run its planning run once. No command runs that planning run again. A `could not start` row is written only when that one run does not start the guide. So through the commands the guide never starts while an open row of its own goal exists, and the close step closes nothing. The tests seed the row before the run. Old rows now stay open until the owner answers or closes them.

The entry `Old could not start rows (G-0096)` describes which rows closed before G-0130. Its case "counted as a start, though the guide never ran" now closes a row only if the run also exits 0. A guide that ran, printed no `UMWAYI-PLAN` line with the nonce and ended with a failing exit is read as not started.

## Why the goal loop leaves a pull request

### 396. The CI and main merge steps say nothing when the records of published pull requests cannot be read

Both steps learn from the logbook and the goal records which pull requests umwayi published (`goalci._published` and
`goalpr.own_number`). When those cannot be read, the answer is the same as "none", so neither step prints a line. They
touch nothing on GitHub then.

## Concurrency step 2 (run ids on entries)

### 397. spend and some entries are still not matched to one run

- Spend counts the child's own run. When the ledger holds no reservation under its id, every new run of that agent in the window counts, as before.
- A helper whose environment is an allow list (an enforced start without the broker, an OpenCode run) does not get the supervisor's variable, so its hook's `umwayi check` entries have no id. They count against every run whose window holds them.
- An entry with no id, an id with no reservation (a refusal before the reservation) or the id of an ended run counts as before.
- A started helper is still told by any new reservation of the agent when the child's own id has none.
- The id comes from the environment. A process that is given another unsettled run's id writes entries that this run leaves out.
- A process that is given a run's id can add to that run's spend count (its reservation names the id as its parent), so it can use up another task's budget. It cannot lower the count. Each case is one `run_id_taken` line in `.umwayi/trouble.log`.
- The parent is read from the Checked line of the reservation entry. A reservation written before G-0256 names none.

## Goal planning beside a task run (G-0120)

### 399. A planning run and a task run may go at once

`goal start` and `goal run` no longer refuse each other.

- Since G-0256 the two helpers run at the same time: each takes `.umwayi/run.lock` as a reader and the lock of its own
  worktree alone. Before that, the second run waited for the first.
- The tests of this goal use a fake child that takes no lock. `tests/test_run_lock_shared.py` shows the locks with the
  real `agent run`.
- The plan worktree counts toward the cap of 8 worktrees. At the cap, one run can be refused because of the other.
- `goal approve`, `goal answer`, `goal merged` and `goal sync` do not wait for the goal lock. One of them can be refused
  while a planning run writes a record. Run it again.

## Goal supervisor

### 402. The usage limit pause is not proven against a real limit

- The usage limit lines are fixed patterns taken from what Claude Code has printed. No helper was run to its real limit, so the patterns, the exit code and the reset time are not proven. A helper that says it another way fails the run as before.
- The supervisor stays alive and holds the run lock for the whole wait, so no other task of that root runs meanwhile. A supervisor that is killed during the wait leaves a lost task, as any killed supervisor does.
- A helper that prints one of the lines for another reason and exits with a code that is not 0 is paused too, up to 8 times.
- A planning run that pauses adds the paused run's spend to what it records as spent.
- OpenCode and Kiro helpers: their limit lines are not known and not matched.

## Modal

### 403. The project runner was never run on Modal, and a cut task is not resumed

- `deploy/modal_projects.py` is read as source by its test. No real `modal` imported it, so an option name may be wrong at the first run.
- No AI helper is installed or signed in in the image. Headless sign-in of any helper on Modal is not proven.
- A task that a dying container cut goes on from the newest snapshot (limit 404). A snapshot is written every half hour while a slice runs, so at most that much is redone. Such a snapshot can hold a file that was being written; git's leftover lock files are removed at restore, and nothing else is repaired.
- The lease on a Volume is not a lock: two containers that start at the same moment can both take it. Slices are shorter than the schedule to keep them apart.
- The drain waits for the task in hand. A task longer than the drain window (a quarter of the slice, at most 30 minutes) is cut at the end of the slice.
- The daily cap is read once a minute, so a helper run that is going may pass it by its own cap.
- The blocklist scan matches plain text, whatever the case. A name that is split, encoded or inside a binary file is not found. It reads at most the first megabyte of what the push adds. A helper that runs with the loop's environment could read the blocklist variable.
- Plans are approved by a person at a terminal, so an unattended project stops at each new plan and sends a message.
- Notifications need the ntfy service. A message that cannot be sent is tried again at the next slice, not sooner.

### 527. The deploy pipeline and the helper sign-in in a container (G-0304 PR 4)

Main deploys to Modal at midnight UTC (or by hand), and a scheduled run deploys only a commit whose tests passed, through `.github/workflows/deploy.yml` (owner order 2026-12-28; a push no longer deploys). Nothing in it ran for real: no image was built, no `modal deploy` was run, and the workflow has never run on GitHub. It deploys nothing until the owner sets the GitHub secrets `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET`, and the accounts web app only when the variable `DEPLOY_ACCOUNTS` is `true`.

- No API key is used anywhere. The Secret `umwayi-helper` and the key variables `ANTHROPIC_API_KEY` and `OPENCODE_API_KEY` are gone from the container. The Secret `umwayi-cli-signin` replaces it and must exist before a deploy, because Modal has no optional Secret.
- Only Claude Code can be signed in by a variable (`CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token`). Codex, Muse Code, OpenCode and the route CLIs keep login files: those live on one private Modal Volume, `umwayi-cli-logins`, in a folder per user id, never in a snapshot (the owner decided 2026-12-17; a snapshot holding a sign-in is not an option any more).
- umwayi's own Claude gate refuses that token unless the Claude agent in the project's `agents.yaml` has `token_env` and `confine: true`. `agents.yaml` is the owner's file and was not changed. Whether `confine: true` works on Modal is unverified.
- OpenCode and the route CLIs (copilot, kimi, amp, droid, vibe, agy) have no status command whose exit code means signed in, so they are reported as `sign_in_unchecked` and the panel counts at most 2 of 3 platforms in a container.
- The image installs Node 24.24.0 (an exact tarball, sha256 checked), Claude Code `2.1.346`, Codex `0.178.0`, Copilot CLI `1.0.128`, Kimi Code `2.10.1` and Amp `0.0.1797508834-gd564a8` (npm, exact versions), Mistral Vibe `3.2.4` (pip, exact), and OpenCode `2.3.0`, Droid `1.36.0` and Antigravity `1.6.0` (release files, sha256 or sha512 checked). Every install line is one of those kinds and a test refuses any other.
- **Muse Code is the one unpinned installer** (unpinned by the owner's decision 2026-12-17; the installer is `https://dev.meta.ai/install.sh`, named by URL in the test): Muse's launcher follows a moving channel (`muse-stable`) and publishes no checksum we can pin. The line downloads the script to a file (a pipe into a shell stays refused), runs it, and records the script's sha256 and `muse --version` in `/opt/umwayi-os/build-info.txt` in the image. The program lands next to the launcher in `/opt/muse/bin`, not in the home, so a snapshot restore needs no download. Unverified: whether the launcher fetches the program at build time without a sign-in. If it does not, the image has no Muse program and the sign-in check reads Muse as not signed in. The launcher also updates itself on a moving channel, so the version that runs can differ from the one recorded at build.
- **Hermes Agent is in the image as the second named exception** (G-0403, owner's yes 2026-12-21): its installer script is checked against a pinned sha256 and the checkout is pinned to one commit, but the tools and Python packages the script fetches are not pinned. Cursor and Hermes are installed by guarded lines, so a failure leaves them absent. Hermes runs from one data root that a slice hands to the project user (G-0404); UNVERIFIED on Modal: that `hermes auth list` exits 0 with no sign in, that the wrapper and hand off let the project user run it, and where `hermes auth add` writes `auth.json` (read as `$HERMES_HOME/auth.json`). **Not used: Kiro CLI and Gemini CLI**, which the owner did not confirm as installed on the Mac.
- Nothing was built or installed, so these are unverified: that the OpenCode archive holds `opencode` at its top level, that the Antigravity archive holds `agy`, that the Droid binary (its checksum comes from the same host as the file) runs on the image's Debian, that Claude Code, Codex and Kimi Code run on Node 24 here, and that `mistral-vibe` installs on the image's Python. Only top packages are pinned; their dependencies are not. The Antigravity login folder was not found on the Mac by name, so its whitelist entry is empty and its sign-in is not kept.
- Whether `claude auth status` reads `CLAUDE_CODE_OAUTH_TOKEN`, and whether `python -m modal deploy` finds the `deploy` package from the repository root on the runner, are unverified.
- The login set is per user: the admin's subscriptions are the admin's alone. A slice copies in only the folder of its project's `owner` (a user id), and a project with no owner or no folder gets nothing and is reported not signed in, never the admin's set. Each non-admin user signs in to each CLI and tool on their own; making that fast is left for later (queued as Q-0803) and is not built, so today only the admin can put a folder on the Volume.
- The private Volume is cooperative, not enforced. A slice mounts the whole Volume, so every user's folder is present in its container, read only, and the code reads only the owner's: a helper running as the project's user with network access could try to read a folder that is not its owner's if the Volume keeps loose file modes, and can read its own copy while the slice runs and send it anywhere. The damage is theft of that user's free tier quota or access to their account at that provider. Modal staff, and anyone who holds the owner's Modal token, can read the Volume. Deleting the copies and keeping them out of the snapshot lowers where a sign-in rests; it does not stop a running helper. One Volume per user, mounted only in that user's slice, would be a wall; it is an owner decision for later.
- The Claude token in the Secret `umwayi-cli-signin` is the admin's and reaches every project's slice, because each project function gets every Secret. It must go to the admin's projects only before a project owned by anyone else is enabled. Not built.
- A slice mounts the Volume read only (`with_mount_options(read_only=True)`) and refreshed tokens are kept by the function `save_logins`, which mounts it writable and takes the owner id and the files as call arguments, so they pass through Modal's call path. It accepts only existing files in that owner's folder, at most 1 MiB and 64 files per folder, and no symlink. A refresh that cannot be kept is said without a value and the user signs in again. `login_shell` has the Volume writable and no Secret.
- Whole login folders are left out of the snapshot, because the file names differ by version. A helper's own history in those folders is not kept between slices.
- The push guards refuse only the words of the owner's blocklist. Adding the login folder names to that Secret is the owner's step (docs/modal-deploy.md); a built in default would change `umwayi/blocklist.py` and `deploy/safety.py` and was not made.
- Unverified: that `with_mount_options(read_only=True)` and `modal.Function.from_name(...).remote(owner, payload)` work from inside a slice on Modal (nothing was deployed); that a Volume keeps file modes and is committed when `modal shell` ends; that Codex and OpenCode and the route CLIs have a device code sign-in that works in a container (Muse Code's launcher uses the device code grant, not run).
- Where each login folder comes from: Muse Code from its own launcher script, Codex from its docs, OpenCode from public docs and third party pages (OpenCode 2.x keeps a database in its data folder), Claude Code from its docs, Copilot, Kimi, Amp, Droid and Vibe from folder names that exist on the owner's Mac (names only, no file opened). None was read from a CLI in a container, so each folder is unverified there. Status commands: `claude auth status`, `codex login status` and `muse usage`, from each CLI's help; the others have none and stay `sign_in_unchecked`. A device code sign-in is verified in the help only for Codex (`--device-auth`), and from source for Muse's launcher; it is unverified for the rest.

### 528. The schedule is live, and the image install steps and the Modal client are pinned by version only (G-0313, G-0314)

The self project was enabled in `deploy/projects.json` by the owner on 2026-12-18 and is off again since 2026-12-23 (the owner stopped the scheduled runs until the faults of the Modal runs are fixed; a deploy now schedules nothing, and the owner turns it on again in that file with `tests/test_deploy_projects.py`). While it is on: From the next deploy a slice of it is scheduled every six hours (`0 */6 * * *`), unattended. These are the facts of the code of this change. No real slice has run.

- The schedule is live from the next deploy after the merge of the enable change. A slice with no helper signed in, or with an `owner` key that is empty or not 16 lowercase hex characters, starts nothing and prints one fixed line that names the key. The two cases are tests in `tests/test_g0313_g0314.py`. Whether a real slice with a real login folder works is not proven.
- Who can switch it off: the owner sets `"enabled": false` for the project in `deploy/projects.json` through a pull request (the next deploy removes the schedule), or stops the app `umwayi-os-projects` in the Modal dashboard at once. A flag file (`modal run deploy/modal_projects.py::flag --project ID`) ends the loop after the work in hand.
- The cost limits are a container time limit of 19800 seconds per slice and the day cap of 300 UU of AI helpers per project. In capped budget mode the day cap stops new runs. In open budget mode (`limits.mode: open` in `units.yaml`, the owner's order of 2026-12-23) it is reported only: the loop prints `day N UU (reported only, open mode does not stop at it)` and no run, fix try or start stops at it. The per run cap of 600 UU stays in both modes. At most 4 slices start a day. What Modal itself charges is not counted by the budget governor. The deploy run summary prints both limits and each enabled project's schedule and daily cap on every deploy (the step `The cost stops`).
- The Modal client on the owner's Mac is installed with `pip install modal==1.7.1`, which is pinned by version only. There are no hashes, so a changed file under the same version on the package index would be installed. The same is true of the npm and pip packages in the image (one exact version each, no hashes).
- The Antigravity step accepts the program under either name, `antigravity` or `agy`, and fails the build when none or two match. No archive of that release was listed, so which name it carries is unverified until a real build. The wrapper bakes in the path found at build.
- The end of build check is each program's own `--version`. For Antigravity that flag is unverified. If it does not exist, the build fails at that step and the line names it.
- The setup script `docs/umwayi-modal-setup.sh` refuses any word but `--fresh` and `--dry`, so a stray word cannot become a second package. It does not check hashes or the Python it finds.

### 556. What the fixes to the switch and the Modal deploy do not cover (G-0309, G-0310)

- A non zero exit of a rotating helper with no limit message is recorded as `unknown` and shown to the owner with no swap the first time. A second one in a row swaps it. Whether the owner wants a different count is a decision; the number is `UNKNOWN_SWAP_AT` in `umwayi/routeswitch.py`. This replaces the line of the limits note for the switch that said every non zero exit swaps.
- The routes file is guarded by a lock (`.umwayi/routes.lock`, waits 10 seconds). A writer that cannot get it leaves the file as it was and says so. The lock is a file lock on one machine; two machines that share the folder are not covered.
- A hand-over whose code map cannot be built passes no slice and leaves the seat empty with one fixed line. It never stops the caller.
- A user chat task never seats a helper whose data rule is not decided: `routeswitch` takes the answer as a callable argument (`umwayi/` may not import `deploy`). Nothing passes it yet, because nothing calls the switch.
- The key shape check also reads the notes with spaces, line breaks and backslashes removed, so a key split across lines is refused. That also refuses prose that names a key prefix and goes on in words (for example `ghp_` and a sentence). The over refusal is on purpose and tested.
- Nothing imports `routeswitch` yet, and a test now fails the day any other module under `umwayi/` or `deploy/` does, so the unwired claim is checked. The status note said the pull request number was stamped when opened; it now shows `pr: 492`.
- **Next part (part 3, not built):** the wiring must show the user a notice with an agree and a disagree choice that never blocks Claude Code. Add it to the limits part of part 3 when that part is built.
- Muse Code: the installer script is now pinned by sha256 and runs as the unprivileged user `museinst` with no profile edit. The launcher it downloads and the program the launcher fetches stay unpinned: they come from Meta's moving channel with no checksum we can check. The script hash comes from the file as read on 2026-12-17, not from Meta. If the script changes, the image build fails and the owner reads the new script before the pin moves. The image was not built.
- `save_logins` takes the project id, never the owner. It looks the owner up in `projects.json` and refuses an unknown project, a project with no owner and a mismatch. A slice that runs hostile code can still name another project's id and write that project's owner's refreshed files, because the Modal function cannot see which container called it. Only per project functions and a per project Volume close that.
- **Every user's login folder sits in every slice container, read only.** One folder per owner is a rule in the code, not isolation. No project owned by another user may be enabled until the folders are isolated (a Volume per owner, or a function that hands over one folder).
- The Claude token variable is dropped by `deploy/container.py` for a project whose owner is not the admin named in `UMWAYI_ADMIN_OWNER`. Modal Secrets cannot be set per project from this file, so the variable is still in the process environment of every container until the container code drops it. The owner adds the id to the Secret `umwayi-cli-signin`; with it unset, no project gets the token.
- A snapshot restore no longer unpacks symbolic links. A link a project made (a `node_modules/.bin` entry, say) is not restored; the home is rebuilt by the project when it needs it.
- Both sign in gates read the helpers' status commands. The check before the copy of login files only skips the restore when no file could change the answer; a file that is present but whose status fails is refused after the copy.
- The deploy workflow, with no Modal tokens, writes one NOTICE line to the run summary and ends green. It is a text change in `.github/workflows/deploy.yml`; it was read by a test and not run on GitHub. The scheduled midnight run (G-0722c) was not tried either: it reads as text only.
- The test of the install rule fails on an unpinned install line. Its run is in the report of this change.

### 557. A run nobody marked is treated as carrying a user's text, and a probe is not counted by the budget governor (G-0320)

A helper run through `shadow._agent_run` that does not say whether its prompt carries a user's text is treated as if it did: no free route is seated for it. The judges of a pull request are marked as code and may be seated on a free route. The merge step of `deploy/panelstep.py` still passes `shadow._agent_run`, so it counts as unmarked until that default is changed to `shadow._code_run`, an owner file. If the seat code fails, a run with a user's text starts nothing and prints one fixed line; a run marked as code runs the named helper as before.

`modal run deploy/modal_projects.py::probe_routes` uses the owner's subscription requests and the budget governor does not count them. Its worst case is 7 CLIs, 4 model tries each, 60 seconds each, 28 minutes. It prints that before it starts. It deletes the scratch homes of any earlier run first, but a container that is killed keeps its copies of the logins until its disk goes.

The `PYTHONPATH` layer of the Modal image is read as data in tests, but only a real slice on Modal shows that a container can load the project function. The `sys.path.insert` lines in the functions of `deploy/modal_projects.py` stay until that slice has run.

The shard seconds of seven test files are local wall times of three runs, not times from the CI shard reports.

## Concurrency step 3 (two goal helpers and two task runs at once)

### 404. What two runs at once share is not proven with real helpers

- Not proven with real helpers: two Claude Code processes of one account at once (their shared files in the home folder, their sign-in), and the telemetry capture file, which is one path for every run. The tests use fake helpers.
- One `goal loop` still runs one task at a time. Two builds are two loops on one root; `deploy/driver.py` starts as many as the project's `loops` says. With real helpers, two loops were never run.
- A fix try and a repair that needs the root still take the run lock alone, so they wait for every task run, and a task run waits for them.
- A writer can wait for ever: while goal helpers keep `run.lock` shared, a job, a workflow or a chat is refused each time it asks.
- The update of `main` takes the plan lock for the time of a fetch. A `goal start` in that moment is refused with exit 3; run it again.
- The reader side of `run.lock` is chosen by the run id in the environment, as the id itself is (limit 397). A plain `agent run` that is given such a value runs as a reader.
- A resumed builder is given the same prompt and finds its earlier files. Whether a real helper goes on well from half done work is not proven.
- The run that was cut keeps an open reservation. It counts in the day's limits in full, and not in the task's own budget, until `budget settle-lost`.
- A lost fix try is not gone on with: the task goes back to where it was before the try (in review or failed), no try is counted, and the loop may start a new try.
- Each task lock and each worktree lock is a small file in `.umwayi` that is never deleted.

## The panel

### 405. The panel has never run a real judge, and its merge step cannot merge until the owner allows it

- The panel is two to ten agents of at least two of the panel helpers (Claude Code, OpenCode, Copilot, Droid, Codex, Vibe, Antigravity, Cursor, Grok and the others of `panel.PANEL_PLATFORMS`). On a panel of two helpers one of the two judges is of the author's own helper: it is a different agent, but it shares that helper's blind spots, so two accepts say less than on a panel of three helpers. The vote is marked (`same_helper`); nothing else is held back for it.
- No real judge was run. The tests give made up answers. A read only judge run of Claude Code, Muse Code or OpenCode is not proven.
- The merge step (`deploy/panelstep.py merge`) was never run against GitHub. It needs 20 matching shadow rows of the class and the owner's Yes rule for `goal_merge`; neither exists.
- Only shadow mode runs by itself, for a project that names a panel, and each judged pull request costs two helper runs from the project's daily cap. Nothing draws roles or asks for a merge by itself.
- `goal approve` and `goal answer` take the panel's way on the caller's word that it is the panel plus the owner's Yes rule. The commands cannot see that two judges really voted: whoever can run them with that claim in a root whose rules say Yes can approve. The Yes rule is the control.
- A plan the panel approves gets the roles, models and task budget of the newest approved goal. A plan that needs another builder or a larger budget is approved with the wrong ones; the owner can stop the goal.
- The panel answers only `busy` and `stale`. Every other reason waits for the owner, also when both judges agree.
- A vote row is settled by reading the goal later: a plan that timed out counts as the owner's no.
- The never list is path patterns. A file that decides something and has an ordinary name is not caught by it.
- The class of a pull request is read from its paths: a change that is all docs by path counts as docs whatever it says.
- The veto is a file in the root or the kill switch. An owner who cannot reach the root in 30 minutes cannot stop a merge of a class they turned on.
- A fix try after two rejects is given the task's own fix packet. The judges' codes are in the line the step prints, not in the builder's prompt.
- The draw is not read by `goal approve`: a person types the names the draw printed.
- G-0669: the self panel holds nine names of the cap of ten (`panel.MAX_PANEL`, also the fallback of `maingoal` and `projects.py`; G-0672n, owner 2026-12-25). `u-agy`, `u-cursor` and `u-grok` sit and are skipped while out of usage or not ready; `u-hermes` has no reader row (hermes has no read only word), so it builds only. A stand-in seat is a reserve more often than a judge seat: the rotation gives two judge seats per vote.

- G-0682d (2026-12-25): a project with a `main-goal.md` and no `pr_per_goal` setting in `autonomy.yaml` now publishes one pull request per goal (an explicit `false` stays false). Goals with disjoint files publish their pull requests in parallel (`goalfiles.parallel_blocker`, up to 4 open). `umwayi/mainwatch.py` reads the CI of `main` once per slice (`Driver.watch_main`) and queues one gap row for the oldest red commit of a red main, after two reads; it never reverts. Research: [research-g0682d.md](research-g0682d.md). Test: `tests/test_g0682d_goalpr.py`.

### 412. The lanes and the per-task helper turn were never run with real helpers

- `lanes: true` was run with fake loops and fake judges only. Not proven: a real judge beside a real build (two processes of one helper account at once, limit 404), and a real planning run beside a real build.
- A judge of the review lane is given a run id so that it takes the run lock shared. Its logbook entries then carry the mark of a supervised run, though no goal supervisor started it.
- The plan lane does not take a moved `main`; the build lane does. A plan made in the minutes between is made on the older `main`.
- The review lane and the steps after the slice never run at once in one driver. Two drivers on one home are not guarded against.
- The helpers take turns for each task only when the panel approves the plan. The owner's own `goal approve` names one builder and one tester for the goal.
- The logbook entry of an approval names the first builder and tester only. A task file that is lost and made again from the logbook reads as its goal's.

### 414. What a fix try after a reject of the panel still cannot do

- A fix try may not edit a test file. A reject for `tests_missing` can therefore not be cured by a fix try: the builder is told to name the covering test in the status part.
- The builder is told the judges' words, not their line. A reason that only the line holds does not reach it.
- A fix builder that was blocked after it changed files leaves a worktree that is not clean. The next try is refused for that and, after three starts, the pull request is left to the owner.
- A split vote on a plan or on an answer still goes to the owner. Only a split in the merge step starts a fix try.
- A task that was resumed after a signal starts its builder again in the kept worktree. Work the builder had not written to disk is lost.
- Ctrl-C on a `goal run` by hand also puts the task back to `queued`. To end a task for good use `goal stop`.
- None of this ran with real helpers.

### 415. What the plan check of where work goes cannot tell

- `unused` is a rule of thumb: any existing file in the task outside `tests/`, `docs/` and `docs-parts/` counts as a caller, also one that does not call the new file. Whether the new code is really used is left to the judges.
- A plan that needs a new top folder is refused as `place`. The owner makes the folder first, or the plan puts the work in an existing one.
- A task that adds a module in one task and wires it in a later task is refused as `unused`. The guide is told to do both in one task.
- `testonly` reads the first words of the goal (`Add` or `Write`, then `test` within three words). A test task worded another way is not seen.
- The map names folders, not files. A guide that cannot search still has to open files to find what to read.
- The feedback is for the newest earlier goal with exactly the same text. A queue row that was reworded starts with none.
- The panel's words reach the guide only when the vote's logbook entry was written.
- None of this ran with a real guide.

### 416. What the add only rule for test files in a fix try does not check

- An added test is not proven to fail without the change. That check (the tester undoes the change and reruns) is queue task Q-0341.
- A new test that asserts nothing passes the rule.
- The skip check reads added lines for fixed words (`skip`, `expectedFailure`, `xfail`, `pytest.mark`, `__test__`). A harmless line that holds one of them fails the try; a skip written another way is not seen.
- A line of a test file may not be changed, also not to correct it: a change is a removed line and an added one.
- A test file whose name git quotes (odd characters) fails the try as unread.
- Only the word `tests_missing` of a panel reject opens test files. A fix try for a failing check or a failed CI run stays closed.
- None of this ran with a real helper.

### 417. What the early vote, the kept vote and the wider start gate do not do

- A vote taken while the checks run is spent when the head then moves for another reason (a merge of main, a red check that is fixed): the new head is voted on again. Two helper runs are the price of not waiting.
- The judges of an early vote do not know whether the checks pass. A reject for `tests_fail` can therefore only come from reading the diff.
- A kept vote is used again only when its seed still draws the same judges for the same builder. A panel list that changed makes every kept vote unused; nothing says so.
- `panel-votes.jsonl` is a plain file of the home, like the shadow rows. Someone who can write the home can write a row. Such a row still merges nothing by itself: green checks at the same head, the owner's Yes rule for `goal_merge`, the rows of the class and the veto window are read again at every merge. Only the newest 2000 rows are read.
- A pull request whose kept vote is not two accepts is sent back while its checks run, so its checks are never seen to end on that head.
- Pull requests are still opened one at a time on a repo. Another goal now builds past a goal with two waiting tasks, up to four waiting tasks together, but each still waits its turn to be published. More than one open pull request, or one pull request for a whole goal with its repair steps, is not built (queue task Q-0355).
- The tester and the guide's check still run one after the other: the check reads the tester's verdicts, so running them side by side would change what the check is. Not built.
- Six CI shards use twelve jobs on a pull request and twenty-four on a push to main. The seconds per file are the measured ones of three shards; the new split is balanced on those and was not measured again.
- A rule that blocks the fix builder of a failed task now costs up to three tries before the owner is asked. Each try is a helper run that ends at the first blocked command.
- The holder rule covers one wait cycle: an answered task with an open pull request. It is not a general deadlock check. A task that needs the owner while its pull request is open still holds the slot until the owner answers.
- `FIX_TRANSITIONS` lets any queued task start under the fix try mark. Which queued task may is decided before that, by `goalfix.holds_work` (answered, with a branch and a tip). The table alone no longer refuses it.
- A fix try of an answered task gets the fix packet of its last failure. What the owner was asked, and answered, is not in it.
- None of this ran with a real helper.

### 424. What forgetting a refusal for red checks does not cover

- Only the words `ci_not_green` and `checks_not_passed` are forgotten on green checks. A refusal for a conflict, a guard file or a split vote stands until the head moves, as before.
- It costs one read of GitHub for such a pull request after each slice while its checks are red.
- A `merge-asked.json` entry written before this change has no word, so it stands until the head moves.
- A pull request whose task is not `in review` (it needs the owner, or it failed) is still not looked at by the merge step, whatever its checks say.
- None of this ran with a real helper.

### 426. What passing over a rate limited preview deploy does not cover

- The rule reads the link GitHub gives for the status, because GitHub's list holds no text for it. If the host changes that link, the status counts as red again and the panel merges nothing until the rule is changed.
- Only the merge condition of the panel reads it. The `gh pr checks` command and the pull request page still show the status as failed.
- While the limit lasts no preview is built, so a change that breaks the preview build is not seen by this check that day. The `node` job of CI still builds and tests the pages.
- One host and one context are named. A second preview host needs a second rule.
- It does not make the host build less often. Each push still asks for a preview.

### 429. What the check for a taken known limit number does not cover

- It compares with the `origin/main` the root last fetched. A merge to main since then is not seen until the next fetch (the driver fetches at each slice start), so two merges inside one slice can still clash.
- Only known-limits numbers are checked. Two pull requests that are each green alone and break main together in another way (one renames what the other calls) are not seen. A full commit queue would test each entry on the tip it lands on; this does not.
- The head of the pull request must be a commit of the root's own repository. For a pull request opened from outside whose branch was never fetched, the check says no clash.
- A person who merges on GitHub by hand is not stopped by it.
- The loop's main merge is one try for a head, as before. When it fails, the pull request waits for the owner.
- None of this ran with a real helper.

### 435. What fewer asks and the line in the notice do not cover

- A notice is one way: the owner pastes the line in a terminal in the root. Nothing can be answered from the phone, on purpose: who knows the topic could then approve and answer.
- The line is the short form. A notice may hold no slash, so it has no `cd` and no path, and it works only where `umwayi` runs as a command or the owner adds `python3 -m` before it.
- A notice holds 300 characters. With many tasks or plans waiting, only the first lines fit; the rest are in the log.
- The approve line has NAME twice: the owner still chooses the builder and the tester.
- The panel answers a `leftover` wait only once for a task, only with nothing but the task's own branch in the way, and only with the owner's Yes rule for `panel_answer` and two judges that agree. Every other reason is as before.
- A conflict row is closed when a guide next starts, not at the moment its pull request merges. Until then it is still listed.
- Decision rows of other kinds (a platform that asks first, a start that failed for a cause that does not pass) are not closed by this.
- A job of the CI that was cut off (cancelled or timed out) is rerun once. Cut off again, or a job outside the test shards that failed, is still for the owner. A whole run that GitHub marks cancelled is not looked at.
- The stand-in of a silent judge is of the same helper. When that helper is down (not signed in, out of budget), the stand-in is silent too and the head waits a day, as before. Asking it costs one more run of the judge that did answer.
- What umwayi reads in the tree for a plan's judges is evidence, not a gate: no plan is refused by code for its files. Measured on sixteen real plans, the line about a name defined elsewhere came up for three of five tasks known to list the wrong files and for six sound ones, so a judge has to weigh it. It reads Python names only (a function, a class, a constant in capitals), outside tests; a task about a doc, a json file or a shell script gets no such line, and neither does a plan whose words name no function. The owner's own approval of a plan does not show these lines yet.
- `docs/goals.md` has room for about 19 more lines after the move of one section. It fills again; nothing moves a section out by itself.
- None of this ran with a real helper, a real ntfy server or the real GitHub.

## Goal loop conflict fix try (G-0127)

### 407. The fix try of a conflict has little time and no tester

- The try shares the 120 seconds of one repair try with the merge tool, the checks and the push. A helper is stopped 10
  seconds before the limit and no push starts with less than 20 seconds left. A slow helper is cut off and the owner is
  asked.
- No tester and no guide's check see the merge made by hand. Only the task's own unittest checks run on it. A builder can
  drop a line of main inside a conflicted file and those checks may not see it.
- A conflict in a test, generated, protected or other guarded file, or in a deleted or binary file, starts no helper.
- A kill switch turned on while the helper runs stops the task, as for every running task.

## Stale queue rows (G-0146)

### 409. Some stale rows stay open, and the G-0130 entry is now partly out of date

The rows are closed only by a planning run whose guide starts. Until then they stay open.

A `needs you` row is judged by the state of its task alone. A task that moved on and then needs the owner again for another cause keeps the old row beside the new one. A task whose file cannot be read keeps its row, and nothing is said about it. Both come from reading the code, not from a test.

The entry `Own could not start rows (G-0130)` says that the close step closes nothing through the commands and that old rows stay open until the owner answers or closes them. That no longer holds for the `worktree_cap` and `main_behind_origin` rows of earlier goals. Rows of earlier goals with any other cause still stay open.

## Panel shadow report (G-0169)

### 411. the report shows the newest ten votes and the logbook omits the judge sentence

- The newest votes section lists the latest ten rows only. Older votes stay in the shadow file and need a direct read of that file.
- A vote that changes in the second round keeps the final cards only. The earlier round is not stored in the row.
- The logbook entry names both judges with verdict, codes and round but not the judge sentence. That sentence lives in the shadow row file, never in the logbook.

## Muse

### 413. The trust note still has older sentences that disagree with its newer parts

`docs/muse-trust-and-hook.md` is the note the three Muse design notes now point to for the current hook and read only behavior. Its Purpose, its "What is NOT known" line, its Recommendation and Q-t2 are older than its section "A Muse agent that builds". They still say that umwayi's gate does not see Muse's tool calls and that the hook file format is not known. Read that section and the dated entries of 2026-12-12 as current. This task could not change the note.

Also, `umwayi/muse.py` still holds the reason word `hook_file_missing` and the function `check_hook_file`. I found no caller of the function in `umwayi/`, so the reason table of the route design no longer lists the word.

### 451. The kept no credits words drop only a whole echo of the prompt

`muse.no_credits_words` removes a text of 8 characters or more from a start or input event when the failing event repeats that text in full. A failure that quotes only a part of the prompt, or changes it on the way, keeps that part in `.umwayi/muse-no-credits-words`. How Muse Code words such a failure was not seen for real.

Only the first capture is kept. If the first match is a false one (a failure that uses a phrase such as "usage limit" for another reason), it holds the file until a person removes it.

### 494. A Muse model from agents.yaml and the model gone line

A Muse or Claude Code agent may name its model in agents.yaml (2026-12-16): a Muse model is one token of 1 to 80 letters, digits, dot, dash or underscore, never starting with a dash and with no slash, and a Claude Code model is the same shape `agent run --model` already accepts. A Muse run passes it as `--model` before the prompt; an explicit `--model` of `agent run` stays refused for Muse, while for Claude Code the explicit option wins over the file. A Muse run that fails with the words `does not exist or you lack access` is reported with one fixed line starting `refused: model_gone`, naming the file model, else the name Muse gave, else its default. What stays open: the read scans the run standard output only, keeps the first 1 MiB and only fires on a nonzero exit; the exit stays 2 with the word `model_gone`, and the lane stop on that word waits for the owner control files; `goal approve` still records the fixed word `muse` for a Muse builder. Kiro, OpenCode and the goal supervisor need no change: the supervisor already gives a Muse run no `--model`.

A grandchild that keeps the pipe open makes the scan run on partial output: model_gone can be missed when a grandchild holds the pipe. Every stdout byte reaches the terminal in order, but the order between stdout and stderr is not kept, because stderr stays inherited.

## Projects that run by themselves

### 428. Stale goals are ordered by their id as text

`deploy/driver.py` sorts stale goal ids as text, so `G-10000` comes before `G-9999`. This matters only once goal numbers reach five digits and more than 20 goals are stale in one slice: the 20 that are stopped first are then not the lowest numbers. The rest are stopped in a later slice.

### 430. A stopped goal cannot be started again, and the stale stop can report too few removed worktrees

- No command clears the stop of a goal, and a stopped task has no next state. A wrong stale goal stop is undone only by a new goal with the same text, which costs a new planning run and a new approval.
- `umwayi goal stop` itself removes the clean worktrees of the goal it stops. The driver's worktree step runs after it and counts only what it removes itself, so the owner's message can say 0 worktrees removed although some were. Read in the code; no test runs both together.
- A line of `.umwayi/trouble.log` that cannot be written (the file is at its size cap, or cannot be opened) is lost without a word.

## deploy driver root care

### 434. The root behind trouble word lives outside the shared kinds list

The second stay behind in a row appends the fixed word root behind to
the root trouble log with no queue row, so no uncommitted queue file
can hold the next slice back. The shared kinds list has no word for a
root behind, so the driver writes the line itself instead of going
through the shared report helper. A later kinds entry for a root
behind should replace the driver direct write and join the shared list.

The streak is said once, at the second slice behind. A root that stays
behind for a day says nothing more after that until a fast forward
clears the streak. In a root where git does not ignore the logbook file
the logbook entry is left out, and only the printed lines and the
trouble word remain. The trouble log itself is under the state folder,
which a root is expected to ignore; nothing checks that.

## End review

### 437. The day the credits ended on the review page is only the last one recorded

The Muse line of `deploy/review.py` names the day in `.umwayi/muse-no-credits`. That file is not removed when a new reading is written, so the page can name a past day after credits were added. It also holds one day only, and per docs/muse-start-design.md only a panel run is read for the words that say the credits ended. "No day of ended credits is recorded" therefore does not show that credits are left.

## Shadow mode, try 1

### 438. Three faults that kept a task from the queue to a merged pull request with no person stepping in

This try fixed three faults seen live on 2026-12-14, one test module proves each, and no older test was changed.

- Q-0534: `checks_green` in `deploy/shadow.py` now counts only the newest run of each required check, read from the entries' detailsUrl run numbers. Stale SKIPPED jobs of a draft run no longer hide a green real run. A skipped run alone stays not green.
- Q-0519: `tools/merge_main.py` now resolves a textual conflict on a `number:` line of a known-limits part by taking main's number, then lets the clash repair renumber this branch's own parts. A change past the number line still asks first.
- Q-0533: the goal loop now fast-forwards the local task branch when the remote branch is strictly ahead of it, in the worktree when one holds the branch and clean, else by moving the ref. A diverged branch is never taken.

Not covered: non-required checks still read each entry alone, so a stale FAILED non-required check of an older run still reads as not green. The fast-forward fetches the task branch on every loop pass while the tips differ.

## OpenCode models

### 439. A switch with no known run id writes no logbook entry

The switch entry needs a run id, so `mark_used_up` looks for the latest
budget reservation of the agent and for the supervised run id. When neither
exists, for example a direct call with no reservation in the logbook, the
mark is still written but no switch entry is added. A logbook that cannot be
written also leaves the mark in place and adds nothing.

A mark for a model that is not the working one writes no entry: nothing switched.
The return to the first model, once every listed model is used up for the day,
is one entry from the last model to the first. Its checked text still says the
run continues with that model, though the first model is used up too.

## Shadow mode, try 2

### 440. Two faults that kept a task from the queue to a merged pull request with no person stepping in

This try fixed four faults seen live on 2026-12-14, and `tests/test_muse_try_02.py` proves each. No older test was changed.

- Q-0520: the guide's beside check prompt carries the results umwayi itself recorded for the unittest checks, so a guide that may not run shell commands judges without running anything. Each line holds the command and the fixed word pass or fail, never helper prose. No permission was added.
- Follow up of pull request 421: `umwayi goal show` prints `read by umwayi in the tree:` lines under each task of a plan that waits for approval, the same lines the judges of the plan get. A tree that cannot be read prints nothing extra.
- Q-0505: the root is not fast forwarded while a helper run is going in it. The goal loop's update and the driver's root care step skip the update this time when a run outside the goal locks holds the run lock of `umwayi/runlock.py`, print one line, and do it at the next chance. Supervised goal runs still go through the goal locks as before.
- Q-0530: the panel answers an `unclear` wait once when the task's recorded tester verdicts all passed. A yes goes through the owner's existing Yes rule for `panel_answer`, as for an owner's yes. No rule was added or changed.

Not covered: The supervisor now runs the unittest checks itself beside the tester, so those checks run twice. The Q-0505 skip only covers runs that hold the run lock; a fast forward from any other tool still moves watched files under a helper. The Q-0530 answer needs at least one recorded tester verdict, so a task the tester never checked still waits for the owner. The agents guard tests fail in this sandbox because the telemetry receiver cannot start; they fail the same on the untouched base.

The owner said yes on 2026-12-14 to one more change, built in try 1 and held back then: a `panel_reject` event keeps each rejecting judge's own line with its codes, and the fix prompt carries each line after the fixed sentences, read as data. A line is at most 200 printable ASCII characters. It is still a helper's text: a judge that was misled by the diff can pass that on to the builder of the fix.

## Shadow mode, try 3

### 441. Three faults that kept a task from the queue to a merged pull request with no person stepping in

This try fixed three faults seen live on 2026-12-14, and `tests/test_muse_try_03.py` proves each. No older test was changed except where an old test pinned the old behaviour: two assertions that the merge tool runs as `python -m tools.merge_main` in the worktree, the fake `auto_publish` stand-ins of the loop tests, and the merge doubles of the publish suites now run through the new seams.

- Q-0542: a task branch cut before the merge-tool fix ran its own old copy and stopped on the `number:` line again. Every task-worktree merge (the tester merge, `goal publish`, the merge of an open pull request) now runs the copy of the root that umwayi itself runs from, with the task's worktree as the folder it works in. The tool still finds its work tree from the current folder, and its regenerate and verify commands still run the worktree's own code. The argument list stays fixed: no word of a packet, a goal or a helper is in it.
- Q-0543: a task in review whose publish said the merge of main conflicts went straight to the owner at every pass. Before the owner is asked, the loop now starts one fix try of the task on its own branch, whose prompt says that the merge of main conflicts and names the conflicted paths, as it already does for a conflicting open pull request (`main_merge` events with the result `try`). Once for a task and tip; after that, the owner is asked as before, and the line is printed once for a tip, not at every pass.
- Q-0541: a pull request body said the tester passed 7 of 4 acceptance checks. The body now counts each check once, by its latest verdict.

Not covered: the supervisor and fix runs of the publish suites still plant a stub `tools/merge_main.py` in the fixture only so the `has_merge_tool` gate passes; the stub never runs. The publish-conflict fix try needs the task's fix packet and a builder, so a task at the fix cap or with no builder goes to the owner as before. The `test_owner_stop` terminal test fails in this sandbox with out of pty devices; it fails the same on the untouched base.

## Shadow mode, try 4

### 443. Three faults that kept a task from the queue to a merged pull request with no person stepping in

This try fixed three faults seen live on 2026-12-14, and `tests/test_muse_try_04.py` proves each. No older test was changed.

- G-0187 T-02: the merge fix try started no builder, because every conflicted path had a `fix_scope_word`. The supervisor now resolves those paths by code first, as `tools/merge_main.py` does: a listed generated file takes main's version and is regenerated after the builder, a number-only known-limits part takes main's number, and clashing numbers are freed for the regenerate. Only the paths that are left go to the builder and into its scope. With nothing left no builder starts. A left path a builder may not touch still refuses as before.
- The same task: a head that was asked about once was never tried again. A `try` after which the task went to `running` and came back to `in review` with no builder `started` in between no longer counts, so the loop may try that head once more. A try in which a builder did run still counts, and so does a second try however it ended. A `try` with no run back to `in review` after it still counts.
- Q-0544, G-0194 T-02: a failed task whose clean worktree was still there got no fix try (`worktree_leftover`). When the leftover is the registered worktree of the same task on its branch with no uncommitted change, the try removes it and makes it again, as for a missing worktree. Anything else is refused as before.

Not covered: a merge fix try whose code resolution leaves a generated file the regenerate commands cannot rebuild still ends as a check failure, and the branch stays at its head. The loop retries a builder-less head only once.

## Story video

### 444. A read that failed before this change stays passed over

- A work folder left behind by the older code for a failed read carries no `read-failed` marker, so the driver treats it as final and never tries it again.
- Only fresh failed reads, marked from this change on, get the one more try.

## Deploy driver lanes

### 452. A restartable build exit at the hourly restart cap still ends the plan lane

The fix keeps the plan lane scheduled only when the build loop is actually
restarted. A build loop that exits with the restart line while the hourly
restart cap is already reached is not started again on that pass, so every
build loop counts as ended and the plan lane is still asked to end. In that
situation the slice then runs down with planning stopped until the cap window
moves on or the next slice starts.

## Queue

### 454. A kept No is read by simple rules, and some callers still call it an open question

- An ask title is a decision title that ends with `?` or starts with `Ask me first in run`. Any other wording is not kept.
- An answer counts as No when it is `No`, or `No` followed by punctuation and more words. `Not now` does not count.
- A revisit-if has come only when it holds a YYYY-MM-DD date that is today or past (the earliest date counts). A revisit-if in words only, such as `when costs drop`, never comes by itself. The owner ends it with `umwayi decision reopen`.
- A No typed into queue.md by hand has no logbook entry, so it is not kept.
- Only `queue add --if-not-open` says the owner answered No. Other callers of `add_once` see `added` False and keep their old words, for example `already asks the owner about this`, while the row they name is answered or closed.

### 456. Some asks still call a kept No "already open"

`taskqueue.add_once` adds no row for an ask title whose No still stands. The helper ask and the agent start and login asks tell the two cases apart. The budget ask (`umwayi/agents.py`, `_ask_budget`) and the schedule ask (`umwayi/schedule.py`, `_ask_rules`) do not. When the owner has answered one of them No, they add no row, but they print that the row "already asks the owner about this". This was read from the code and is not changed here.

## Shadow mode, try 7

### 458. What the judge slice of the code map does not cover

The plan context limit is the cap the repository already puts on what a guide may ask a builder to read first: the context of one task holds at most 12 files and 200 KB in all, and a plan over it is refused with the word context. On 2026-12-15 a plan was refused because its context held 417 KB, so it went back to the planner once with the refused task number, each context file with its size in KB, the total and the limit. A judge slice keeps at most one fourth of that cap, so the map view never crowds out the plan it helps judge.

Step 2 (2026-12-15): slice_text keeps only the areas at or under the asked folders, one line per file with its language, line count, tests and rules mark, and for_goal adds the sibling areas in one line each. When the slice would pass its share of the cap, the test lists shrink to counts first, then deeper areas fold to one line each, then whole areas drop, deepest and largest first, and the left out lines say what was cut.

- The map itself is step 1, built in another worktree. This step reads only its record shape and never the tree, so a wrong or stale map gives a wrong slice with no warning from this step.
- A slice is data for a judge, never an instruction. Paths with a line break or another control character are shown escaped and every line is cut at a fixed width, so a crafted file name cannot smuggle a new line past the reader.
- The slice never passes its share, not even through the left out lines. When the cuts cannot all be named in the room left, the printed list ends with a count of the trims not shown; the full list still comes back to the caller.
- No real judge ran. Every new check uses a planted non Python record and a made up record of 400 areas and 20000 files; the live check builds the map of this repository only when step 1 is present, and it is skipped otherwise.

### 492. What the asks first gate of the slice does not cover

The asks first gate (2026-12-16) prints the ask mark only when the map record has a rules file and names a builder; otherwise a file marked ask prints with no mark, the folded and head lines drop the asks first count, and the owner only count stays only when above zero. With both flags set every byte stays as before. No extra sentence was added to the header: a header with no counts still reads as one line. The excerpts step is untouched.

- The gate reads the record flags only. A stale or wrong map still gives a wrong slice with no warning from this step, as the slice step already records.
- The drop order still prefers owner only files last. A hidden ask file is still dropped before an owner only file when the slice is cut.
- The live tree of this repository names no builder, so its live slice now hides the ask marks. The both flags path is pinned by a test that sets a builder on the real map.
- A root with no rules file gives every file yes in the map, so its slice holds no mark either way; the gate matters for roots with a rules file and no builder, where the bare ask marks misled the guide.

## Builder lessons from projects (try 07, step 22)

### 478. Project waits and refusals return as fixed queue rows

A project records waits for the owner, refused plans, refused pull
requests, fix tries that hit their cap and hand merges. The step 22
reader turns each kind into one bounded row with fixed words only:
the cause, a title of the shape Project ID plus plain words, and a
stable key of project id and cause. No helper text, no file content,
no path and nothing secret ever enters a row.

- The home queue files at most five new rows per call through the
  queue add with if-not-open, so the same cause never opens twice.
- Two projects with the same cause file one row each, since the key
  holds the project id.
- An unreadable project root gives no rows and no error.

## Builder lessons from projects (try 07, step 0.2)

### 481. What any project pull requests do and do not cover

Step 0.2 (2026-12-16): a planted project that is not this repository
opens a pull request in its own name. The name and the header line
come from the project's own files (root umwayi.json `project_name`
and `pr_header`, read by umwayi/anyproject.py); a missing or malformed
value falls back to today's values for this repository. The task and
goal pull request builders take the brand as arguments and default to
today's text, and the open paths load the brand from the root, so this
repository's own text stays byte for byte.

- Only the task and goal pull request text is branded. goalpr.pr_text
  and goalcombine.combine_text replace umwayi-os with the project name
  and the logo line with the project header; the tool word umwayi in
  passing sentences stays, since every project on this system runs it.
- Commit authors, the task branch shape and the guidance source list
  are untouched. Changing them would weaken the publish check, the
  push guard or the guidance validation, so each stays as the known
  limit named in the step report with the exact owner change.
- Scripts outside the goal flow keep this repository's names. The board
  status, the history backfill and the green check name
  Miguel-Shinyenyi/umwayi-os; the container test user and the Modal app
  names stay. They never run between a main goal and its merged pull
  request, so they are recorded as known limits, not changed.
- Python checks are skipped, not forced. The conflict and publish
  steps only run checks the packet names as python3 -m unittest
  sentences; a planted project with no such checks opens its pull
  request without them, which the step test proves.

## Grow pass fixes

### 487. What the fixed grow pass still does not cover

The grow pass after the try 7 fixes (2026-12-16) still leaves work to later passes. The over capacity backlog in the grow state file keeps titles only, one line each and at most 300, so a later pass can read what did not fit but cannot rebuild the aim, claim and checks from the backlog alone. The proven stage asks the areas the gaps goals claim and up to 12 more by most evidence events then size, so an area with no recent evidence and a small tree waits for a later pass or the proven all flag. The twice chain orders leaves that claim the same file by id, which settles the vet but does not say which leaf the owner wants first. An ask that returns nothing readable never counts toward the day, so a panel that answers with blank lines keeps the day open while still spending the per pass bound.

### 488. What the vet fix pass still does not cover

The vet fix pass (2026-12-16) keeps product goals whose checks hold a runnable command, tells both prompts to ask for one, names refused leaves in the stage lines, keeps owner control files out of the tree, stops on repeated empty answers and lets a voteless pass run again. It still leaves work to the guide and to later passes. The vet never runs a check: a first word on PATH or a file of the map passes, and a command that fails from the project root still passes. A leaf with sentences only is refused, never repaired; the next pass needs the guide to follow the prompt and give a command. The owner filter covers the protected list only: main-goal.md and other owner-adjacent files still reach the vet when the map holds them. The empty stop counts per role, so agents that take turns answering empty never trip it. The stage lines name at most 8 refused leaves by title only, with the first table word. A pass with votes but no keeps still records its asked key; only a pass with no vote at all runs again the same day.

The excerpt step (2026-12-16, Out-9) appends the first lines of the asked source files to the there, gaps, proven and judge vote prompts, so the helpers read code instead of file names only: at most 40 lines and 2,000 characters per file, 8 files per area, 12,000 characters per ask, test-linked files first. Binary, oversized, secret-marker, owner-list, control and state files are never excerpted, and each excerpt is wrapped in the same nonce-marked data block as the slice. The project key `excerpts` in umwayi.json turns it off (prompts then read byte for byte as before), and a Muse agent on a root the owner did not mark public gets the map only, with an `excerpts off for <agent>: the root is not public` line on the pass. Slices shrink by the excerpt bytes, so prompts stay under the 51,200 byte slice bound.

### 490. What the G-0299 fixes still leave open

The G-0299 pass (2026-12-16) fails closed on excerpts, caps helper calls per day, logs stale requeues and dead helpers, and keeps reports out of the root. Excerpts go only to a public root plus a known non-Muse agent; an unreadable agents file, an unknown name, a missing or unreadable units file, a public mark that is not exactly true, or a known Muse agent all read as off with a fixed pass line per agent. A grow pass makes at most 32 asks, and a day makes at most 60 helper calls in all passes together; unreadable replies count toward the call cap but not toward the readable ask bound of 6, the day resets both, and grow minus auto refuses with calls when the cap is reached. A stale requeue writes one logbook entry with the goal, the task and root_current; any other wait reason stays waiting. A helper that answers nothing 3 times in a row stops the pass with the agent, the guide or judge role and the count on the pass line and in one logbook entry. Reports named MUSE-REPORT star md are refused at the root by a guard test.

### 491. What the stricter vet rule still does not cover

The stricter vet rule (2026-12-16) counts a check as runnable only when its first word is a program on PATH or a file of the map, the line splits with shlex, and it does not read as prose. It reads as prose when every later word is plain (letters and apostrophes only) and there are at least 2 later words. A line that equals or starts with the project test command or a tools entry still passes, as does a language runner with a second word outside a small stop list. A leaf with only prose checks is refused with the count; when a prose check starts with a program name the detail adds reads as a sentence.

The backtick split (2026-12-16) runs before the vet in the gaps and proven parsers. When a check line starts with a backtick span, the text inside is stored as the command and the rest as a sentence, both without backticks. The stricter prose rule then applies to the command, so a backticked prose span stays refused.

- The vet never runs a check. A command that fails from the project root still passes, and a first word on PATH passes even when the rest of the line names files that do not exist.
- One plain word after the program still passes. Echo hello and make test read as commands; echo it works and make sure the page loads read as sentences. A two word sentence with a runner and a plain second word outside the stop list also passes.
- The stop list is small and fixed. That, the, a, an, it, sure, all, each, every, this, if, whether and to mark prose after a runner; any other second word marks a command. A sentence that starts with a runner and a word outside the list still passes.
- The test command and tools come from the caller. The tree vet command reads the default command only; a project with its own command needs the caller to pass it, or a prose-like custom command is refused.
- Quotes inside words are read as quoting. A word that starts or ends with a single quote never counts as plain, so a quoted argument always reads as a command part. An apostrophe inside a word still counts as plain, but the line then fails the shlex split and is refused anyway.
- Only a leading span splits. A line with no leading backtick is unchanged. An unmatched backtick, an empty span, a span with a newline, or more than 300 characters stays as is and is refused.
- The gaps answer joins checks with a semicolon, so a backticked command holding a semicolon still splits at that mark. The grep example passes through proven and the vet only.
- A check longer than 300 characters cannot land in the tree, so a 400 character span is refused by the length cap in gaps and by empty checks in proven, not by the vet alone.

The owner said yes to the stricter rule on 2026-12-16: 'yes build the stricter vet rule as a separate Muse task'.

### 495. What the unreadable grow state refusal and the smaller G-0300 fixes do not cover

G-0300 (2026-12-17), the guide points on pull request 476. `grow --auto` fails the cap closed: an unreadable or corrupt grow state file refuses with one fixed line and the word `unreadable`, and no helper starts. The manual `grow` command keeps today conduct: it reads the same file as fresh state and runs. The day of the cap is UTC (`datetime.timezone.utc` in `grow_due`). The call counter is saved before each helper call with an atomic write, so a crash keeps what was spent.

- The unreadable check runs after the module, tree and open leaf checks, so a missing tree still reports `no_tree` rather than `unreadable`.
- The pre call save is best effort: when the state folder cannot be written the pass still runs, and only a crash in that state loses the count.
- The Muse model fallback of the allow list is now muse only: a `--model` value that fails the common shape is tried against the longer Muse shape only when the agent platform is muse, and callers that pass no platform get no fallback.
- The excerpt notes print only when at least one ask was made, so a pass that stops before the first ask prints its line alone.

### 496. What the root leaf slice and the created file check still do not cover

The root leaf slice (Q-0684, 2026-12-17) widens the vote slice when a leaf names file paths outside its claimed areas. Every path token in aim and checks that exists in the code map adds its area, and when a leaf claims the root only because of a new root file, folders named in checks add their area too. At most 6 extra areas, never an owner file, never a protected area, never the root itself, sorted and capped, under the same slice limit. When the leaf names nothing else, the slice is byte for byte todays. A leaf that creates check.sh at the root now shows the go, js, src and py areas beside the root README, so the judge sees the tests the aim names.

The created file check (Q-0684, 2026-12-17) counts a check as runnable when its command names a file the leaf creates. When the leaf has a new list, a later word that is file-like and not in the map still passes when it equals a path in new, a basename of new, or a word in the aim. Only the exact path or its basename. A file-like word not in new, aim or map is refused. A leaf without new keeps todays vet. The prose rule stays: test that the cart works is refused with reads as a sentence.

- The slice adds areas only from path tokens with a slash that exist in the map. A language name alone (Go, JS, TS, Python) adds nothing; the leaf must name a path like py/test_cart.py.
- The root second step adds a folder from checks only when the exact file is not mapped yet but its folder is a mapped area. A bare file name with no slash adds nothing there.
- The vet excuse needs new. A leaf with an empty new list keeps todays result even when its aim names a file; the aim excuse applies only beside new.
- The missing file refusal needs new too. Sh missing.sh passes on a leaf without new and is refused on a leaf with new that does not name it.
- File-like means a slash (relative only) or a basename with a lettered stem and a short alphanumeric extension. Flags, absolute paths, ./... and module dots like py.test_cart are not file-like and never refuse.
- The prose check runs first. A line that reads as prose stays refused even when it names a created file.

### 499. What the G-0301 fallback cap, allowance record, lock wait and vet strictness do not cover

G-0301 (2026-12-17), the guide points on pull request 478 and one real fault. The agents.yaml fallback seats at most six agents: the first agent of each panel helper in file order, then fill in file order to six, of the panel helpers Claude Code, Muse Code and OpenCode only, so `shadow.judges_for` accepts the panel. It can choose any six of the file that meet those rules, never a seventh, never a helper outside the three, never a duplicate or a bad name. A Muse agent is never seated as the guide on a root that is not public: the auto resolver drops a known Muse guide when the units `public` mark is not exactly true, fail closed like the excerpt rule, so no triple seats and nothing starts.

- The allowance grant line names the goal, the task, the UU added and the goal budget left, in the printed output and in the goal record (`allowances`, oldest first). The logbook carries no allowance entry, because the logbook words are a closed list in the strict entry tables: adding a new shape would change them. The file repair keeps the grant list, since it only syncs state, reason, sequence and branch fields.
- The packet check is renewed on purpose when the allowance raises budget_uu: the packet sha is recomputed with the new budget, so the next start does not stop for a changed packet.
- The tree lock waits 120 seconds (LOCK_WAIT_S), then raises one fixed line. Grow, tree sync and tree draw print that line and skip the step, never hang, never raise out of the loop.
- The grow runner prints each round `Main goal: grow runner round N: calls used U of 60, asks used A of 6.` After 20 failed rounds it ends with the fixed line plus `Last error: <first 200 chars>`.
- A vet check passes only when its file word equals a path the leaf lists in `new` or the basename of such a path. A word only in the aim is refused; the aim route is removed.
- The vote slice extra areas never include an owner only area (every file `rules: no`) and never a protected area (`goalpacket.is_protected`), on both the file token route and the root folder route.

### 500. What the excerpt allowance pass still does not cover

The allow pass (2026-12-17) lets the project key rule excerpts (false is off for all, true is on for all helpers on any root, a list is on for those only, absent is on for a known helper on a public root), keys the replay on the prompt templates, extends fixed claims with areas the aim or checks name outside the leaf new list (a path in new is never looked up), and repairs leaves refused only for nocheck with one guide ask each. It still leaves edges. A list entry matches a known agent name exactly, with no case folding, and an entry that names nobody never matches. The replay version hashes the guide, gaps, proven and judge prompt texts only, so a split prompt change asks nothing again. The claim step reads only tokens with a slash in them that are files of the map, so a bare file name never extends a claim, and at most four areas are added per leaf, in named order, and a path in the leaf new list never extends a claim either. A repair runs only for a leaf refused solely for nocheck, at most three per pass, and the reply parses whole, so the guide preamble lands in the leaf checks as sentences beside the new command.

### 501. What the judge future aim note and the created files block still do not cover

The judge future note (Out-17, 2026-12-17) tells both judges that the aim describes a change not made yet. Judge the aim against what the slice shows today, not whether the change already exists. A file, test or helper that the aim or the new list names is created by the goal and need not be in the slice. Reject for a missing test only when the aim asks for no test, or names a test file the slice shows already exists and contradicts. Never give tests_missing and wrong_behaviour for something the goal itself adds or fixes. The node new list is carried as the files the goal creates block when it is not empty. Without new files the prompt is the old text plus the fixed lines only. The verdict line and the nonce handling are unchanged.

- The note covers only the vote prompt. The there, gaps and proven prompts are unchanged.
- The block lists only the node new list. A path named only in the aim text and not in new is excused by the aim words alone, with no block line.
- A missing test refusal still needs judge care. When the aim asks for a test and names no file, the judge decides from the slice alone.
- A contradiction still rejects. Ask17, where the aim contradicts what the slice file says it does, stays a reason to reject.
- Number 499 is held for the parallel g301 build on another branch, so this branch alone shows a gap at 499 until both merge.

### 502. What the G-0302 fail closed pass still does not cover

G-0302 (2026-12-17), the guide points on pull request 480 (G-0302). An unreadable project file means no excerpts for anyone, with the note naming the agent and the unreadable file; a missing file keeps the old default. An unreadable agents file drops every guide name on a root that is not public, and keeps them on a public root. `excerpts: true overrides the public rule.` A grow pass with that setting on a root that is not public prints the fixed line first. A goal record that cannot take the grant still leaves the grant standing, with the fixed line saying so. An unreadable new list skips the claim extension for that node.

- The tree lock is still caught only where the pass can skip the step: grow, tree sync and tree draw print the fixed line. The goal run, plan and repair lanes take their own lock and raise their own busy word instead; they never see this lock.
- The claim extension still reads only tokens with a slash that are files of the map, at most four areas per leaf, never an owner or protected area, and never a path of the leaf new list.
- The vet aim route stays removed: a word only in the aim is refused, and a leaf without a readable new list keeps its extension skipped rather than extended.

## Helper tools and the repository

### 493. Options of the helper tools and of GitHub that umwayi-os does not use yet

Read on 2026-12-16 from `muse exec --help`, `claude --help`, `gh pr merge --help`, the repository settings, `umwayi/muse.py`, `umwayi/agents.py`, `.github/workflows/ci.yml` and `deploy/`. Each line is an option that exists and is not used. None is a defect; each is a gap for goal creation.

- Structured replies: Muse has `--output-schema` and Claude Code has `--json-schema`. umwayi asks for pipe text and parses it, so a reply with backticks, an empty reply or an unreadable line is a fault the parser must catch.
- Model fallback and effort: only an OpenCode agent can name further models used in turn. Claude Code has `--fallback-model`. The Muse launcher refuses a model and an effort option; the plan already has a model and an effort column per task.
- Long runs: Muse has context compaction settings, `--max-tool-output-bytes` and `--session-id`; Claude Code has `--session-id`. A fix try starts a new session instead of continuing the builder's.
- Cost cap: Claude Code has `--max-budget-usd`. umwayi counts UU after a run. Muse has no such flag.
- Rules as system text: Claude Code has `--append-system-prompt`. The guidance lines travel in the prompt.
- Images and a second folder: Muse `--image`, Claude Code `--add-dir`.
- Tool permissions: Claude Code `--allowedTools` and `--disallowedTools`, Muse `--permission-profile`. umwayi sets its own permission mode, settings file and hook.
- Merging: the repository does not allow auto merge and does not delete a branch after a merge. umwayi merges with `gh pr merge --merge --match-head-commit`, no `--delete-branch`. On 2026-12-16 the remote held 479 branches, 463 of them merged into main, and the clone held 124 worktrees. The ruleset on main requires the `result` check and forbids deletion and force pushes; it has no merge queue rule, so the one-pull-request-at-a-time rule is the only queue.
- CI: the workflow has no `merge_group` trigger, so a GitHub merge queue could not run the checks. A merge queue may need an organization repository; not checked.
- Modal: the app uses an image, a volume, a secret and a schedule. It sets no retries and no warm container. Not checked whether either would help.
- A project's own settings: `umwayi.json` has seven keys (project_name, pr_header, own_files, test_command, tools, commit_author, excerpts). It has no key for the default branch, the remote, the branch prefix or the code host. The code names the branch `main` in 116 places and the remote `origin` in 24, builds branch names as `umwayi/g-NNNN-t-NN`, and calls `gh` 41 times, so a project on another default branch or on GitLab or Bitbucket cannot be built yet.
- units.yaml (version, public, providers, limits, video) and autonomy.yaml (ten keys) hold the owner's settings and were read only for their key lists; their ranges and what each key is for were not checked against use.
- Not read: OpenCode beyond its ACP launch, `git` features beyond worktree, diff, log, merge, push, fetch, apply and notes, and the optional keys of rules.yaml and guidance.yaml.

## Grow pass tools

### 503. What the grow save, fresh and behind tools do not cover

- `--save-asks DIR` keeps every helper prompt byte for byte with its reply, plus `asks.json` with N, role, agent, when and char counts. It refuses on a private root without the `excerpts: true` project key, a DIR that is not empty or inside `.git`, and a DIR under the root that git does not ignore. At most 200 asks are kept and one file holds at most 200 KiB, so a very long pass is cut and the counts still name the full reply.
- `--fresh` copies the grow state and tree files to `.umwayi/backup/<UTC stamp>-...` (at most 10 stamps) and then clears the asked keys, the asked-today counter and all but the root node. It never clears `calls_today` and refuses when any node is queued or running. Manual use only: `keep` and `--auto` reject `--fresh`.
- A root behind its local `origin/main` prints one fixed line naming the count. `grow --auto` and each `keep` round then run nothing; manual `grow` prints the line and still runs. A root that is not a git checkout, has no `origin/main` ref, or whose git call fails reads as not behind and still runs.
- The save folder and the backup folder are runtime records, never tracked files: the save folder must sit where git ignores it, and the backup folder inherits the ignore mark of `.umwayi`.

### 510. What the guide's G-0305 fixes do not cover

- A root that cannot say whether it is behind origin/main (not a git checkout, no `origin/main` ref, or a failing git call) still runs the grow pass, because a project with no remote is a normal project. The pass prints one fixed line, so silence is never read as a clean answer. A root that is known to be behind runs nothing, as before.
- The saved asks hold full prompts. A prompt can hold project code and, on a bad day, a pasted secret, and the saved text is not redacted. The folder is made with mode 700 and each file with mode 600, and a private root refuses `--save-asks` unless excerpts are allowed, but nothing removes a secret that was in the prompt.
- The schema file for a Muse structured reply sits in `.umwayi/tmp` of the root (mode 600) and is removed when the process ends. A killed process leaves the file there, in the project's own ignored folder.
- `permission_profile` is not checked against Muse's own list, because the installed Muse help names none. The first run command built with a profile prints one line on standard error that says so. A wrong name fails when Muse starts.
- The config audit is a string match. It shows that a key name appears in code, not that the code reads it as a config key.
- `session: true` builds a `--session-id` only when the caller passes a task id. The goal supervisor does not pass one today.

## Goal loop and grow pass

### 504. The grow root kept 40 mixed claims and dropped whole top folders

- The tree root claim list held at most 40 entries, sorted with root
  files mixed in, so a repository with many root files lost top folder
  claims such as tests/, tools/, umwayi/ and ui/.
- Every leaf that claimed a dropped folder counted as outside its
  parent and went over capacity, and the pass line showed only the
  bare count, so the reason stayed invisible.
- The tree cap is now 200 claims, the root builder keeps every top
  folder claim first and cuts root files only, and a pass that starts
  on an older cut list refreshes the root area before placing.
- The pass line now says why leaves went over capacity, with counts
  for width, depth, outside and shape, and it names the root files
  left out when the cap still bites.

## Muse agent options (try 7, Opt-2 to Opt-4), found while building them

### 505. what the new agent keys do not do yet

These are facts of the code of this change. No real Muse or Claude Code ran with it; the flag names and value words were read from `muse exec --help` and `claude --help` only.

- `compaction: off` carries no flag. The installed `muse` binary lists no flag that switches compaction off, so `off` is accepted and builds the same list as `auto`. Only a strategy word adds `--context-compaction-strategy`.
- The Muse `--session-id` is `umwayi-` plus 32 hex digits of the task id, not a UUID as the help text says. Whether a real `muse exec` accepts it is not checked (M3 owns the real check).
- `fallback_models` is Muse only. Claude Code runs are never scanned for a gone model: no equivalent of the `model_gone` text was found in the tests or the adapter, and umwayi never reads a Claude Code run's stderr. The key is refused for every other platform.
- `session: false` on Muse carries `--no-session-log`. The task named the false mapping only for Claude Code (`--no-session-persistence`); the Muse mapping is the parallel flag from its own help.
- `session: true` carries an id only when the caller passes a task id to the argv builder. No command line flag carries one yet, so `agent run` with `session: true` still builds no `--session-id`; the goal supervisor wiring is later work.
- The plan's effort column for a Muse task is unchanged. `agent run --effort` and the agent file `effort` now reach a Muse run, but goalrun.py and goal.py are untouched, so a goal task still cannot name an effort for Muse.

## Agent options

### 506. What the try-7 agent option keys (Opt-1, Opt-5 to Opt-8) do not cover yet

Step 12 (2026-12-17): an agent entry may carry nine optional keys, each refused
on the wrong platform and absent by default (absent leaves the argv byte for
byte as before). `schema` lets one ask carry a JSON schema (Muse
`--output-schema` with a temp file, Claude Code `--json-schema` with
`--output-format json`); the vote, gaps and proposal schemas live as data in
`umwayi/agentflags.py` with a parser that equals the pipe parser on the saved
real replies, but no grow, vote or plan caller is switched to schemas.
`max_budget_usd` (0.01 to 100) passes `--max-budget-usd` on Claude Code; Muse
has no such flag, so the UU count after the run stays the cap there.
`system_text` (a project file, at most 8 KiB, read at launch) and
`exclude_dynamic` pass `--append-system-prompt` and
`--exclude-dynamic-system-prompt-sections`; Muse lists no equivalent, so both
are refused there. `images` (1 to 4 .png or .jpg, each at most 5 MiB) passes
repeatable `--image` on Muse only; `add_dirs` (1 to 4 existing folders, never
the home folder or /) passes `--add-dir` on Claude Code only. `allowed_tools`
and `disallowed_tools` (1 to 30 names) pass `--allowedTools` and
`--disallowedTools`; never looser (no bare `*`, no bare `Bash`, no overlap).
`permission_profile` passes `--permission-profile` on Muse only; the help names
no fixed profile words, so any plain id word is accepted. The other branch
(muse/try-07-agentopts) changes the same launcher lines for fallback models,
compaction, max tool output bytes, session and effort; the merge is resolved by
hand after.

- The Muse schema temp file is written at argv build time and not removed
  after the run; a later step should pass it through the run folder or remove
  it when the run ends.
- A Claude Code ACP chat ignores the new run flags the way it ignores the file
  model today; the keys are validated but change nothing on that transport.
- `parse_structured` on JSON of the wrong shape is a ValueError; only a
  non-JSON answer falls back to the pipe parser.

## The periodic scan uncalled check (muse try 7, rule u)

### 507. the uncalled check only sees merge-added public functions in three folders, and one same-file mention counts as used

These are facts of the code of this change (`umwayi/scan.py`, rule u). Nothing else was changed.

- Only functions and classes added by a merge commit are ever candidates. The scan reads `git log --merges --first-parent` since the last scan date, or the last 30 days for the first scan, and `git diff` of each merge's first parent range. A function added by a direct push to main, by an unmerged branch, or by an edit that is not a merge is never a finding.
- Only public module level `def` and `class` lines in `umwayi/`, `deploy/` and `tools/` count. Methods, nested functions, private and dunder names, `main`, and anything in a file named like `*_cli.py` are skipped before any counting starts.
- A name counts as used when any line outside its own definition line names it as a whole word, including a mention in a comment or docstring of the same file, an export through `__all__`, or a string inside `getattr`. Only test files (`tests/`, `test_*.py`) are excluded from the search, so a helper called only from tests still reports as uncalled, and a helper whose only mention is in prose docs also reports, because docs are not searched.
- A project whose code is not a git checkout gets no uncalled findings at all. Any git failure prints one fixed line (`scan: uncalled skipped, git could not be read`) and the rule gives nothing, so a finding is never invented from an unreadable history.
- Verified on this repository's own history: the guard functions pull request 477 added to `umwayi/goalci.py` would have flagged only their uncalled entry point at merge time, because the helpers already called each other in the same file; with the wiring of pull request 479 in the tree, none of them reports today.

## Muse try 7, step Opt-9: any host

### 508. Outside four git helpers the goal loop still names main, origin and gh

Found while building Opt-9 items 1 to 4. Only `umwayi/goalgit.py`, `umwayi/goalworktree.py`, `umwayi/goalpush.py` and
`umwayi/goalpr.py` build the project's own branch, remote, prefix and host names from `umwayi.json`. Every other file
in the map in `docs/any-host-map.md` still names this repository's setup.

- The branch a task file records still comes from the supervisor and the run, which still write `umwayi/` names.
- The goal branch cut and the goal worktree in `umwayi/goalcombine.py`, and the CI, conflict and loop steps that read
GitHub, still assume `origin/main` and the `umwayi/` prefix.
- The tools under `tools/` and the drivers under `deploy/` still pass `origin/main` and call `gh` directly.
- The kept branch prefix stays `umwayi/kept/`, the push refusal words stay `origin`, and the stale sentence still says
main, so a planted project sees today's words in those corners.
- A planted remote that GitHub does not serve still refuses at the rules and the URL checks, which is today's
behaviour for a non-GitHub origin.

## Config audit (try 07)

### 509. Short generic config keys match broadly, so their used verdict is weak

The Opt-12 audit counts a key as used when its string appears as a dict key
or attribute read anywhere under umwayi, deploy or tools. For distinctive
keys such as `credits_uu` or `jobs_file` that is a real proof of use. For
short generic keys such as `name`, `at`, `run`, `day` or `type` the same
match fires on unrelated code, so `used` only means no reader was proven
absent. The ratchet test still fails when any key loses every match, which
is the case that matters: a key nobody reads at all. A stricter match (the
config's own validator module first) would strengthen the verdict for the
generic keys.

## Users and user accounts

### 511. Accounts core is file backed, 10 projects per user, admin reads are audited

Part 1 of the users and user accounts module is pure code in `umwayi/accounts.py`, behind the design in [the accounts design](accounts-design.md). One JSON file per user lives under `<root>/accounts/<id>/user.json`, projects under `<root>/accounts/<id>/projects.json`, and the audit log under `<root>/accounts/audit.jsonl`. There is no sign in, no linked tool, no report, and no page yet. Those are parts 2 to 6 of the design.

- A user has up to 10 projects for now. The 11th is refused with one fixed line: `A user has up to 10 projects for now.`
- Admin is only for an email in the admin list the caller passes in. It is never self declared and never changed through the API.
- Every other refusal uses one fixed line with no detail: `The account request was refused.` It covers a bad id, another user's id, a path trick, a corrupt file, and a file over 64 KiB. Reads over 64 KiB include the audit log, so `audit_for` refuses once the log passes that size until a later part pages it.
- Every admin read of a user's data appends an audit entry, and the named user reads those lines through `audit_for`. Own reads log nothing.

### 512. Sign in verifies Google tokens, sessions are HMAC, the host holds keys

Part 2 of the users and user accounts module is pure code in `umwayi/accountauth.py`, behind the design in [the accounts design](accounts-design.md). It verifies a Google id token against caller given keys, mints and reads HMAC session tokens, and signs in through the part 1 store with sign up on first sight. There is no project, no chat, no board, no story, no linked tool, no report, no web app, and no page yet. Those are parts 3 to 11 of the design.

- Every refusal uses one fixed line with no detail: `The sign in could not be verified.` It covers a bad signature, a wrong audience or issuer, an expired stamp, an unverified email, a wrong alg, an unknown kid, a tampered or expired session, and a bad identity.
- The module holds no key and no secret. Google's keys come from the caller, the session key comes from the environment, and Modal Secrets hold both on the host. A guard test fails if a client id shape, a secret shape, or a key block shape appears under `umwayi/`.
- A token verifies only for the Google issuers, the configured audience, an expiry after now, an issued stamp at most 60 s past now, and a true email_verified. The signature check is PKCS1 v1.5 SHA-256 in pure int arithmetic, or an injected check the host passes.
- A session token is `v1.<payload>.<mac>` over HMAC SHA-256 with a constant time compare. The default life is 86400 s. The reader returns the user id or refuses.
- The first sign in creates the user. The second returns the same user. Two threads racing one email create one user. Admin is only for a listed email, and later sign ins never change the role.

### 513. Projects hold versioned main goals, modules, and a page ready outline

Part 3 of the users and user accounts module is pure code in `umwayi/accountprojects.py`, behind the design in [the accounts design](accounts-design.md). It grows the part 1 project list into real projects: `project.json` holds id, owner, name, created and modules, and `goal-versions.jsonl` holds one version per line. There is no chat, no board, no story, no linked tool, no report, no web app, and no page yet. Those are parts 4 to 11 of the design.

- Creation goes through the part 1 call, so the 11th project is refused with the part 1 fixed line: `A user has up to 10 projects for now.`
- Every other refusal uses the part 1 fixed line with no detail: `The account request was refused.` It covers a bad pid, another user's project, a path trick, a corrupt file, a bad module, and an oversize goal or file.
- `save_goal` appends a version only when the text differs from the current one, refuses text over 256 KiB, and returns the version number. The sha, the size and the gapless numbering are rechecked on every read.
- `goal_history` returns the versions without text plus added and removed line counts, so a page can show how the main goal grows. `project_outline` returns the plain tree a page draws as a mind map.
- Modules are at most 12 with unique slug ids, each with a name, a main goal of at most 8 KiB, and a state of draft, building or done. Module goals are not versioned. The project state is derived from its modules.
- An admin read of another user's project is audited with what `get_project` and visible to that user. Writes stay owner only: an admin write to another user's project is refused.
- A project file over 256 KiB and a versions file over 8 MiB are refused fail closed.

### 514. Project chat with the panel, history, the injected reply, and goal updates

Part 4 of the users and user accounts module is pure code in `umwayi/accountchat.py`, behind the design in [the accounts design](accounts-design.md). It hangs a conversation off each part 3 project: `chat.jsonl` holds one message per line with a gapless n, a role of user, panel or system, the text, the stamp, and the goal version on a panel message that saved a new main goal. There is no board, no story, no linked tool, no report, no web app, and no page yet. Those are parts 5 to 11 of the design.

- `send` stores the user message first, then runs the injected `panel_reply` with a context of project name, part 3 outline, current main goal text, and the last 10 messages. A raising panel or a bad shape stores one system line: `The panel could not answer. Nothing was changed.` The user message stays.
- A reply goal that differs from the current one saves through part 3 `save_goal` and the new version number stays on the panel message. An identical goal saves nothing. An oversize goal stores the panel message without a version plus a system message with the fixed refusal line, and the goal is unchanged.
- Every other refusal uses the part 1 fixed line with no detail: `The account request was refused.` It covers a bad pid, another user's project, a path trick, a corrupt file, an empty, blank or control character text, a message over 8 KiB, and the rate limit.
- The full chat keeps its own line: `This chat is full for now.` At most 2000 messages live per project. A secret shaped message keeps its own line and is never stored: `That looks like a secret. It was not saved. Keep secrets in the host's settings.` Shapes only; no real value is ever in a test.
- The rate limit counts 30 user messages per rolling 60 seconds per user across projects, by the passed `now`, with stamps in `<root>/accounts/<uid>/chat-rate.json`. A corrupt rate file fails closed.
- Each message appends as one full line with one write plus fsync under the part 1 file lock, like the part 3 versions file. Readers recheck the gapless numbering, so a half line fails closed.
- An admin read of another user's chat is audited with what `get_project` and visible to that user. Writes stay owner only. `history` takes no clock, so the audit stamp for an admin poll read is None.

### 515. Task board and mind map as read models, and the project work folder

Part 5 of the users and user accounts module is pure code in `umwayi/accountboard.py`, behind the design in [the accounts design](accounts-design.md). Each user project runs as a umwayi project in its own work folder, and the board and the map are read only views over it. There is no story or bible writer, no linked tool, no report, no web app, and no page yet. Those are parts 6 to 11 of the design.

- `accountprojects.project_root` returns `<root>/accounts/<uid>/projects/<pid>/work/`, derived from the store root and the validated list held ids, never from user text, created on demand. A bad pid, a path trick, or another user's pid is refused with the part 1 fixed line before any path is touched. An admin read is audited with what `get_project` and when None, and visible to that user.
- Steps are the state words of `goalpacket.STATES` in order; no new word is invented. Tasks come from the goal records and from the open queue rows no goal was planned from, which read as `queued` at step 0. At most 500 tasks, newest first: open queue rows by row number, then goal tasks by goal and task.
- Each task holds goal, task, title, state, step, step name, pr, spent whole UU, story, and video. The title is the mapped queue row's title, else the first line of the task packet's goal. The story flag parses the builder's status part, the number is its `pr` header, and the video flag checks `videos/pr-<number>.mp4`.
- Missing or corrupt records are skipped and counted under `unreadable`, never crashed on and never invented. A corrupt tree fails closed; a missing tree gives the modules only. A link inside the work folder is never followed; the task that needs it counts as unreadable. A corrupt spend counts the task as unreadable too.
- The mind map returns the part 3 outline with, under each module the tree names, the nested nodes of `.umwayi/goal-tree.json` (at most 400), each node's checks count, and the goal tasks and open rows attached to a leaf by the `[node ID]` tail tag.

### 516. Stories, videos and the project bible

Part 6 of the users and user accounts module is pure code in `umwayi/accountstory.py`, behind the design in [the accounts design](accounts-design.md). Each task keeps the builder's story where the repo already keeps it, and the project bible is built from the stories alone with fixed code: no model call, no network, no clock. There is no linked tool, no report, no web app, and no page yet. Those are parts 7 to 11 of the design.

- `story` returns one task's goal, task, title, text and video flag. The story is the free text of the builder's status part `docs-parts/status-log/<goal>-<task>.md`, read with `goaldocs.read_status_part`; the video flag is true only when the clip `videos/pr-<number>.mp4` the part's `pr` header names exists. The text is capped at 8 KiB with a fixed cut marker.
- A missing story returns None. A corrupt or oversize record (a part file over 64 KiB, a file that does not parse, a link at the part's or clip's place, or a task that cannot be read) fails closed with the part 1 fixed line.
- `stories` lists the tasks that hold a story, newest first, each with the same fields minus the text plus a first line (at most 160 chars), at most `limit` (default 100). Unreadable entries are skipped, like the part 5 board, never crashed on.
- `bible` returns the deterministic project bible text: why the project exists (the first sentence of the main goal text from part 3 `current_goal`), what was built (one line per merged task story: title and its first sentence, in task order), problems solved (the story sentences that start with a cue word from a fixed list, at most 12 lines, in order), and still open (tasks not merged, titles only). Sorting by goal and task before writing keeps the same stories on the same bytes, and no timestamps sit inside.
- Isolation follows part 1 through `accountprojects.project_root`: a user reads only their own projects, an admin read is audited and visible to that user, and another user's pid, a path trick, or a symlink out of the work folder is refused with the part 1 fixed lines.

### 517. Linked tools

Part 7 of the users and user accounts module is pure code in `umwayi/accounttools.py`, behind the design in [the accounts design](accounts-design.md). One connection record per user and tool lives in `tools.json` under the user's folder, reached through the new `FileStore.tools_path` store method. The record holds the tool name, the account label, a state of unverified or verified, a `secret_ref` into the host's secret store, the account name the tool answered, and stamps. No record ever holds a token. Verification is an injected proof call: the part 10 prover will use the WHOAMI table in this module to call each tool's own whoami endpoint with the user's own token. Tests pass fakes. No page and no web app yet. Those are parts 10 and 11 of the design.

- A good proof flips a record to verified and stores the answered account name (it may differ from the label: both are kept). A bad proof, a raising prover, or a bad shape raises `The tool could not be verified.` and leaves an unverified record unchanged. A verified record whose proof later fails is set back to unverified with its account and stamp cleared.
- A tool account may differ from the sign in account. `other` takes a short tool name and its proof is always refused because it has no endpoint.
- At most 16 records per user and 3 per tool, one record per (tool, label). Five tools times 3 caps the reachable total at 15; the 16 cap guards future tools.
- Writes are the owner's only. An admin list of another user's tools is audited (what `get_user`) and visible to that user through `audit_for`.
- Isolation follows part 1: bad ids, other users' ids, path tricks, and corrupt or oversize files are refused with the fixed line. Token shaped text in a label, a ref, or an answered account is refused with the part 4 secret line through the part 4 check itself, and stored bytes never hold a token shape.

### 518. Issue reports and the admin handoff

Part 8 of the users and user accounts module is pure code in `umwayi/accountreports.py`, behind the design in [the accounts design](accounts-design.md). One report record per user issue lives in `reports.json` under the user's folder, reached through the new `FileStore.reports_path` store method. The record holds n, the kind, the redacted text, an owned pid or None, the state, the queue id or None, and when. The text is redacted before anything is stored, so no token, key, email, long run, path, or control character ever lands in a record. The admin handoff calls the injected `queue_add(title)` once with a title built from the redacted text only; the real wiring in part 10 will point that at the queue's own add command with kind task. Tests pass fakes. No page and no web app yet. Those are parts 10 and 11 of the design.

- Redaction reuses the part 4 secret patterns through substitution, then replaces emails, long runs of 24 or more chars, and `/Users/` or `/home/` paths, drops controls, collapses whitespace, and cuts at 500 chars. A text that redacts to nothing is refused with `The report had no text after redaction.` and nothing is stored.
- At most 10 reports per rolling hour per user pass, counted in `report-rate.json` by the passed `now`, and at most 200 reports per user are kept. The stored record holds no user id and no email; the admin list attaches the user id in memory only.
- Writes are the owner's only. A non admin is refused with the part 1 fixed line. An admin list or handoff appends one audit entry per user with a listed report (what `reports`, the one new word in the part 1 audit set), visible to that user through `audit_for`.
- The handoff title is `User report (<kind>): <text cut to fit>`, at most 200 chars with pipes flattened to spaces. Only a `new` report passes, so a queued report is never queued twice. A raising writer or a bad return leaves the report `new` with `The report could not be handed off. It is still new.`
- Isolation follows part 1: bad ids, other users' ids, path tricks, and corrupt or oversize files are refused with the fixed line. No module of the accounts set writes a queue file: the guard test strips docstrings and fails on `queue.md`, `taskqueue.add`, or `queue add` in code, plus on any queue file written during a handoff.

### 519. The admin view

Part 9 of the users and user accounts module is pure code in `umwayi/accountadmin.py`, behind the design in [the accounts design](accounts-design.md) and the route contract in [the accounts routes](accounts-routes.md). The admin lists every user, every project, and every report. The view is read only: the three list calls write nothing but audit entries. A non admin is refused with the part 1 fixed line before anything is read. No email field appears in any result. A corrupt file fails closed with the part 1 fixed line for the whole call. `hand_off` is the part 8 function re-exported unchanged. Tests use example.test addresses. No page and no web app yet. Those are parts 10 and 11 of the design.

- `all_users` checks the uniform admin rule (stored role admin plus the email in the passed admin list), then comes from the part 1 `list_users` call, so one `list_users` audit entry per listed user is inherited and visible through `audit_for`. Each entry holds id, display name, role, created, and the project count; the email is dropped.
- `all_projects` returns one entry per project with uid, pid, name, and the part 3 derived state, in user id order with list order per user. Each project file is read directly, never through an audited read, and one `get_projects` audit entry per user is appended after that user's projects read cleanly, so a refused call logs nothing for users it never reached.
- The state rule stays in part 3: the shape is checked fail closed and `accountprojects._state_of` derives it, the way part 8 reuses the part 4 secret patterns. No accounts.py change was needed: the store already serves `list`, `get_projects`, `project_dir`, and `append_audit`.
- `all_reports` passes through to the part 8 `admin_reports` with its state filter; `now` is accepted for a uniform signature and unused, since part 8 audits with when None. A guard test snapshots every file under the temp root except the audit log and fails if any other file changes.

### 520. The Modal web app

Part 10 of the users and user accounts module is the deployed app on Modal, behind the design in [the accounts design](accounts-design.md). The routes are pure code in `umwayi/accountroutes.py`: `dispatch` serves every row of [the route contract](accounts-routes.md) and holds no account logic of its own. Each route calls its part 1 to 9 function and maps the fixed line to a status. The real wiring is pure of modal in `deploy/accountwire.py`: the whoami `prove`, the `queue_add` child process, the Google keys fetch, and the panel stub. The deploy file is `deploy/modal_web.py`, in the style of `deploy/modal_projects.py`. Tests pass fakes. No page yet. That is part 11 of the design.

- An `AuthRefused` is 401; an `AccountsError` with a content line (the part 4 secret line, the empty report line, the failed proof line, the failed handoff line) is 400; every other `AccountsError` is 403, because parts 1 to 9 reuse one fixed line for a bad id, another user's data, a path trick, a corrupt file, a full chat, a full project list, and a passed rate window alike. A not-your-project line is therefore 403, not 404. Route level faults (bad JSON, a missing field, a bad path or query value) are 400 with the part 1 line through a separate internal fault.
- No status 429 in this part: parts 4 and 8 refuse a passed rate window with the same fixed line as every other refusal, so the routes cannot tell rate from forbidden and map both to 403 until a part gives rate its own line.
- The session cookie is HttpOnly, SameSite Strict, Secure on set; the routes read the session only from the Cookie header. Sign in verifies the Google id token, finds or creates the user, makes the session, and sets the cookie. A body past 64 KiB is 413. Every path parameter is checked at the route.
- Part 9 arrives through `ctx.admin`: the routes call the four contract function names on the attribute and import the real module lazily only on admin routes, because part 9 was built in parallel. Tests inject a fake with the same names.
- The token env name is a fixed prefix plus the validated ref: `prove` reads `UMWAYI_TOOL_` plus the uppercased `secret_ref` with `-` and `.` turned to `_`, and answers `{"ok": False, "account": None}` on any failure without raising. `queue_add` runs one fixed list argv with a 20 second timeout and returns the first `Q-` number printed.

Owner steps: create the Modal app, attach the Volume that holds the store root with the owner's `admins.txt` (one lowercase email per line), set the `umwayi-accounts` Secrets (the Google client id and the session key), deploy with `modal deploy deploy/modal_web.py`. The panel reply uses the stub until the owner sets `UMWAYI_PANEL_AGENT` to an agent name; the user's chat text, project goal and outline then go to that helper, in data blocks, and nothing in them is redacted beyond the part 4 secret check, so every helper named there may see user text unless the project blocks it. A user blocks helpers per project through `PUT /api/projects/{pid}/agents` (owner only, 32 names at most); there is no page for it yet, and a block list that cannot be read blocks every helper. A block stops the panel from choosing that helper; it does not stop an operator who runs the helper by hand on the stored files. A helper can propose a goal only through a nonce tag line, and the goal then saves through part 3 like any change. Updating the repository deploy guard (which still names the two older Modal files) to three files are open.

### 521. Accounts pages are plain HTML and JS with one escaper and one fetch caller

Part 11 of the users and user accounts module is the folder `accounts-ui/`: plain HTML and JS with no build step, no outside library, and no framework. Six pages call parts 1 to 9 through the part 10 routes and hold no account logic of their own. All render output passes through one `esc()` function, and `api()` is the only caller of `fetch`. A page that gets 401 goes to `index.html`, and admin pages show a fixed refusal text on 403.

- The pages never see another user's data because they only show what the routes return, and every value they put in HTML is escaped by the one `esc()` function.
- The Google sign-in script URL is a constant. The client id comes from a `<meta name="client-id">` tag the server fills, and the repository file holds the word `CLIENT_ID_HERE`.
- The chat page polls `GET chat?after=N` every 5 seconds while visible and stops when hidden, so polling never runs in a background tab.
- No page holds a secret or a token. A guard test fails on a secret shape, on an `innerHTML` assignment that does not pass `esc(` or a render function, on an inline `on...` handler, on an inline script block, and on `eval`.
- Every path passed to `api(` exists in the route table of `docs/accounts-routes.md`, checked by parsing the markdown table with `{x}` as wildcards.

### 522. Accounts calls are checked for cross site use, rate and source

The accounts routes refuse a state changing call that is not JSON (415) and a call whose Origin host differs from its Host or whose Fetch Metadata says cross site (403). A caller that sends neither header is a non browser caller and is accepted: a browser always sends one of them on a cross site request, and the cookie is `SameSite=Strict` as a second defence.

- A passed rate window answers 429, not 403. Sign in attempts are limited to 10 per source in ten minutes, counted whether they succeed or not. The record keeps a hash of the source, never the address, and a record that cannot be read refuses.
- The source comes from the last `x-forwarded-for` entry the proxy in front appended, else the connection address, set by `deploy/modal_web.py` over any client value. If the proxy in front does not append, all callers share one address and the limit is shared. Check this on the first deploy.
- The audit log is moved aside at 48 KiB and a count is kept in `audit-count.json`. A read looks back through the newest eight rotated files and never refuses for size. Older files stay on the Volume and are not read.

### 523. A helper on a free route never sees a user's text

The panel path sends a user's chat, project name, goal and outline only to a helper that may see them. A helper is out when it is an OpenCode agent on a route in `agents.FREE_OPENCODE_ROUTES`, or when its platform has `cost_kind: free_credits` in `units.yaml` (Muse today), or when the agents file does not list it or does not load. Owner reversal 2026-12-26: the projects are open source, so the root's `public: true` mark lifts the rule and every known agent may be sent the text; a root that is not public keeps the rule exactly, and an unknown helper or an unreadable file stays out in every root.

- If every named helper is out, no helper runs and the user reads one fixed line. With `UMWAYI_PANEL_AGENT` unset the stub answers, which is the default.
- The rule reads the data that is on main. A route table of further free CLI routes (G-0304) must add its own flag to `reads_user_text` when it lands, or those routes would pass the rule.
- A caller of `make_panel_reply` that passes no rule gets no helper at all, so the rule cannot be forgotten.

### 524. Tool tokens, sign in replay and the owner decisions of the accounts app

A user's own tool token reaches the process today as the environment value `UMWAYI_TOOL_<REF>`, filled from a Modal Secret the owner creates. One secret per user tool does not scale, and the owner sees every token. The scale answer is to keep each token encrypted in the user's own folder with one key in one Modal Secret, and to use the tool's OAuth consent where it has one. The owner still holds that key. Until the owner decides, the tool link works only for tokens the owner has put in a Secret.

- Google sign in has no nonce. A stolen ID token can start a session only while its own `exp` has not passed (Google sets about one hour), only for the client id this app checks, and only through the sign in attempt limit. The session it starts lasts 24 hours. A nonce needs a server held single use value, which means a new route and a page change, so it is left out on purpose.
- Owner decision, admin list: today the file `admins.txt` in the store root, read at start. Recommended: keep it.
- Owner decision, admin view: today user id, name, role and project counts, no email, every read audited. Recommended: add no chat or goal text, and set a keep period for audit lines.

## Free CLI routes

### 525. What the route table and the probe command do not cover

- The table in `umwayi/routetable.py` is a claim, not a fact. None of the eleven routes is marked verified: the non-interactive flags, the limit messages, the reset rules and the data use of each CLI were written from the guide's plan. The model and effort flags of nine routes were read from each CLI's own `--help` on the owner's machine. The reset rules, the limit messages and the data use were not. A probe on a real install is the check, and a wrong flag shows up there.
- A route is disabled until two things exist: a recorded probe in `.umwayi/probes.json` and the owner's line `accept NAME` in `.umwayi/routes-accepted.txt`. A probe never enables a route. Nothing in this change starts a route for real work: there is no switch, no `routes.json` and no hand-over of notes yet.
- The probe sends one fixed read-only prompt in an empty scratch folder with a 60 second limit and a 64 KiB output cap. There is no step cap flag that every CLI shares, so the time limit and the output cap are the step cap. The child gets only PATH, HOME, LANG, TERM and TMPDIR, so a key in this process does not reach it. A CLI that keeps its own key in HOME is a sign-in the owner typed, and the probe uses it as the CLI does.
- The probe stores the output's shape and length, never its text. The sign-in and terminal verdicts come from word patterns over the output, so a CLI that words its message in a way the patterns miss reads as "yes" or "no terminal" wrongly. The record is evidence for the owner's yes, not proof.
- Route data use is `unverified` for ten routes and `local` for the laptop Ollama. A route with an `unverified` data use must not touch a private root. That refusal is built with the switch in a later change.
- Ollama on Modal is in the table and is not probed. It waits for the Modal step, which waits for the owner's word to deploy.
- A route name is not an agent platform. `agents.yaml` with `platform: codex` is refused with the same line as any unknown platform, which names the four real platforms. Existing tests use `codex` as their unknown platform, so no new line was added for it.
- `umwayi agent probe NAME --sweep` tries a route's candidate models in order, cheapest first, at medium effort, up to 4 tiny prompts of 60 seconds each, and stops at the first that exits 0 with a one line answer. That model is recorded as `working_model` in `.umwayi/probes.json`, with every attempt (model, effort, exit code, output shape, limit signal, seconds) and no output text. Candidate model ids exist only for Gemini, Antigravity and Amp, from each CLI's own model list. Every other route has only the CLI default, with no invented name. A model that is gone from a CLI is a failed attempt, not an error.
- `free` is always `unknown`. A probe cannot know a price or a plan. The owner confirms from the plan which routes are free, and the switch must prefer the routes the owner marked free. Until then "cheapest first" is a guess from the model names. A sweep spends a little quota on each failed try. The Antigravity model name carries its effort, so no effort flag is sent with it. Codex, Droid and Hermes take their effort flag only; their model list was not read, so the sweep tries the default model.

## Agent routes

### 526. What the helper seats and the swap do not cover

- `umwayi/routeswitch.py` is pure data and file code. Nothing calls it yet: the goal supervisor and the driver do not seat helpers through it, so no run is swapped today. Wiring it in is a later pull request and an owner stop.
- Three helpers sit at once: Claude Code in seat 0 and two rotating seats. Claude Code is never swapped out, even when its own limit is reached; then the run simply fails as it does today.
- The pool is OpenCode, Muse, and any route that has the owner's `accept NAME` line and a recorded probe that ran. The order is fixed: OpenCode, Muse, then the routes in sorted order. Nothing weighs quality, speed or price.
- A non zero exit of a rotating helper with no limit message is recorded as `unknown`, shown to the owner and not swapped the first time. A second one in a row swaps it (G-0309, limits part 529). A message that names a known limit swaps at once.
- A helper stays out for one hour after a limit (`DEFAULT_RESET_S`). The real reset rule of each CLI is unverified, so this is a guess, not a fact.
- A routes file that cannot be read, has the wrong shape, or is over 64 KiB leaves only Claude Code, and the file is not overwritten.
- Only the last 50 switches are kept. The user and the project admin each give one answer per switch; the answer changes nothing by itself, the caller decides what an answer means.
- The hand-over passes the previous helper's notes file (`.umwayi/handover/<task>.md`, at most 8 KiB, refused whole when it holds a key shaped string) and the code map slice of the task's files. A key shape is found by a fixed list of shapes and can miss a new kind of key. A start-over is a fresh path name; nothing creates or deletes that folder here.

## Modal deploy and logins

### 529. the owner key, the agy login folder and the route probe inside the container

These are facts of the code of this change. The first real run is `modal run deploy/modal_projects.py::probe_routes`.

- The `self` project has an `owner` key since 2026-12-18. A slice installs the logins in that user's folder of the login Volume, and the folder name is the user id. The id is a random label, not a secret, and it is in a public repository. Whether the accounts app can adopt this id as the admin's id is not built; until it does, the key is only the name of a folder.
- The login whitelist of `agy` is `.gemini`. A folder with that name is also the home of Gemini CLI, which the image has had since G-0689d. Anything else a CLI writes under it is copied with it, under the size and symlink limits, and a refreshed file is written back like any other.
- `probe_routes` runs the model sweep inside the container for each route CLI with a login in the owner's folder. It prints names and ok or failed only. The result is not stored and the route table stays disabled until the owner adds the `accept` line. A route whose CLI refuses a login copied to another user shows as `failed` and a probe of the route on the owner's Mac may still pass. The `umwayi-probe` user is made inside the container on first use and has no password.
- The sweep tries up to four models per route for up to 60 seconds each, seven routes, so one run can take up to 28 minutes and the function has a 60 minute limit. It uses the owner's subscriptions: each attempt is one short request.
- The login copies live on the container's disk for the length of the run and are deleted before it returns, also when the sweep raises. A killed container loses them with its disk.

## Helpers

### 530. The helper seats are tested with fake helpers only (G-0316)

`umwayi/seats.py` is the one place where a run asks for a helper and tells the switch how the run ended. `deploy/seatwire.py` gives it a real runner and the data rule. Both are tested with fake helpers only: no real CLI was started and no helper was swapped on a real limit message.

- The one caller of the seats is `shadow._agent_run` in `deploy/shadow.py` (G-0318, the owner's yes of 2026-12-18). Builder runs for goals start in `umwayi/goalrun.py` and are not seated yet: see the G-0318 part.
- The seats depend on the fixes of G-0307 to G-0309 in `umwayi/routeswitch.py` and `umwayi/routetable.py` (the data rule, the unknown stop that swaps only on a repeat, the routes lock, the checked probe record). Without them a task that carries a user's text seats no helper at all, which is safe but stops that task. Four of the 28 tests are skipped in a tree that lacks them.
- The limit message of each route is a guess. A run is read for the words of its route, then for generic words (rate limit, quota, 429), and only the first 64 KiB of its output is read. A real limit message that no pattern matches counts as an unknown stop: it swaps the helper on its second one in a row, and shows the first to the owner.
- The one hour rest after a limit is a guess. The real reset time of each plan is unverified.
- A switch is shown to the user and to the project admin through `seats.waiting`, and their answers are stored by `seats.answer`. The accounts pages list and answer them (G-0318); the answer never stops or starts a run.
- The hand over passes the previous helper's notes file and the code map slice. If the code map cannot be built the seat stays empty and the line says so. The empty seat is filled at the next run.

### 531. The seats work through one helper run, and a user answers the switches of their own projects (G-0318)

`shadow._agent_run` in `deploy/shadow.py` is the one helper run of the deploy side. It now asks `deploy/seatwire.py` which helper holds the seat of the named one, runs that helper and tells the switch how the run ended. The main goal questions, the amendment vote, the panel reply and the panel step all go through it.

- Builder runs are not seated. A goal's builder starts in `umwayi/goalrun.py`, which runs `umwayi agent run NAME` for the name it was given, so a builder that reaches its limit is not swapped by this change. A second change in `umwayi/goalrun.py` would be needed.
- A judge swapped out of its seat is replaced by whatever holds its home seat (OpenCode seat 1, Muse seat 2) or, when it sits in the other seat, by itself. A name that is no seat helper runs as named and is never reported. Claude Code is seat 0 and never moves.
- A routes file that cannot be read runs the named helper as it was, says so in one fixed line and records nothing. A run with a user's text then starts nothing.
- The panel reply carries a user's text, so no free route is seated for it. This needs the data rule of G-0309 in `umwayi/routeswitch.py`. Until that is in main, a run with a user's text starts nothing, and a first unknown stop swaps as a limit does.
- The accounts pages list the waiting switches of the user's own projects and take one word, agree or disagree. The admin sees every project and the self project when the wiring sets `ctx.self_root`; the Modal wiring does not set it yet, so the self list is empty until the owner adds that one line.
- The admin's read of another user's project is audited with the existing `get_project` entry, not a new one. The answer stores the party (user or admin), the word as a boolean and the time, nothing else.
- At most 20 answers a minute per user. The count lives in a file next to the user's chat count.

### 532. A slice copies only the known credential file of Codex, Muse and OpenCode, and the file names are partly unverified (G-0323)

`deploy/snapshot.py` has a list, `LOGIN_FILES`, of the one credential file of three CLIs. A slice copies, reads back and writes back only those files for those CLIs. It does not copy the folder around them.

- The names come from four places. Droid: the owner's own listing of `.factory` on 2026-12-18 showed `auth.v2.file` and `auth.v2.key`, and `droid doctor` passed its four Authentication checks with them there. Both files are copied, because the key opens the file. Codex: its docs say `.codex/auth.json`. Nobody has run it on the image, so this is unverified. Muse: the owner's own login output said "Credential saved to .../.config/muse/auth.json". OpenCode: its public docs said `.local/share/opencode/auth.json`, and the owner's listing of 2026-12-18 showed that is wrong: the login is inside `opencode.db`, which also holds session history and is never copied. OpenCode's file is an export the owner makes with `opencode auth export` (`.config/opencode/export.json`), loaded with `opencode auth import --standalone` as the project user and then deleted. That route is **unverified** on the image until a slice prints `opencode credentials imported (exit 0)`.
- A CLI that keeps a second file it needs to start, such as a config or a device id, will read as not signed in even with its credential file in place. The new `status_head` on the sign-in line shows the first line of what the status command said, so the next run tells which.
- A CLI that refreshes its token by writing a different file than the listed one keeps no refresh on the Volume. Only the listed file is written back.
- Every other CLI keeps the whole-folder rule: a symlink, a file over 8 MiB (the owner raised it from 1 MiB on 2026-12-18), files that add up to more than 64 MiB, a kind that is not a file or a folder, or more than 256 files (it was 64) refuses the folder whole. The refusal now carries one word, `symlink`, `too_big`, `too_many` or `kind`.
- The status head is a redacted first line, at most 120 characters. The scrub is by pattern: an email address, a `Bearer` value, a key shaped run of 20 or more characters, and the text after a colon that follows the word token, key or secret. A secret in another shape would not be removed. When the scrub removes more than half of the line, only the exit code is shown.
- The version of OpenCode and Amp was `unknown` for two reasons found in the code, not on the image: OpenCode makes a log folder under the home before it prints and the version call gave it a home that does not exist, and Amp's third number has ten digits, which the pattern did not accept. Both are fixed; whether they read right on the image is unverified until the next run.
- Claude Code reads as not signed in when `claude auth status` fails, even with the token variable set. The cause is not found: the code passes the variable to the `runuser` call, and whether `auth status` exits non zero with only that variable, or `runuser -u` drops it, is unverified. One fallback call (`claude -p "reply ok" --no-session-persistence`, 90 seconds) now counts exit 0 as signed in. It spends one short model call per failed status check. The names line shows the variables the status command was given, not what `claude` received.

### 533. The probe fixes are tested against fakes only, and Vibe's app server permission is unexplained (G-0324)

The probe user now has a real home, its scratch folder is mode 0711, the image has `libsecret-1-0`, Kimi runs with `-p` and Amp takes the model with `--model`. None of it ran on Modal. The owner's next probe is the only proof.

- Vibe failed with `failed to spawn /usr/local/bin/vibe-app-server: Permission denied`. The closed scratch folder is the likely cause, but it is a guess. The image installs Vibe with `pip`, and no test here can read the file modes of the built image.
- The flags were checked against the local `--help` text of Kimi 2.10.1 and Amp 0.0.1797508834-gd564a8, the versions the image pins. Copilot, Vibe, Droid and Antigravity (local 1.5.32, image 1.6.0) matched their routes by the same read; the run on Modal still decides.
- The probe user's home is emptied after the run, including the state a CLI wrote there. A probe runs in a fresh container, so nothing is kept either way.
- `libsecret-1-0` lets Amp, Droid and Vibe load their keyring module. There is no keyring service in the container, so each falls back to a file. Whether each does is unverified.
- Who can run in the container during a probe (G-0327). The code starts the Modal function as root and runs each CLI as the probe user through `runuser`, and nothing else. What I verified: `deploy/container.py` has no other process start in `probe_routes`. What I could not verify: the processes of Modal's own runtime in the container, which this repo does not start and cannot list from here.
- Mode 0711 on the scratch folder lets any user that knows a name inside it enter the folder, and does not let anyone list it. The login folders themselves stay mode 0700 and their files 0600 (`deploy/logins.py`), so another user cannot walk into them.
- The probe home is emptied only when it is the folder `/home/umwayi-probe`, is not a symlink and is not the home of another user in the passwd database; otherwise nothing is deleted (`_empty_folder`, G-0327) It also deletes nothing when the passwd database cannot be read (G-0328, a test with a fake that raises). It assumes the Linux layout: the parent is `/home`, and the passwd database is the one `pwd.getpwall` reads. The Modal runtime is Linux on a Debian slim image (`modal.Image.debian_slim` in `deploy/modal_projects.py`), so that holds there. What I verified: the code only reads the passwd entries and compares resolved paths. What I could not verify: how Modal's own runtime lays out users or homes inside the container, and whether it adds passwd entries that point at `/home/umwayi-probe`; the real run is the check.
- This part may need a new number when the open pull requests merge: the numbers must have no gap.

### 534. The raised login limits, the allowlist scrub and the once per slice fallback are tested on fakes only (G-0325)

The login folder rule is 8 MiB per file, 256 files and 64 MiB per folder, and the status head is cut by an allowlist. Neither ran on Modal. The owner's next slice shows whether a folder that was refused before now copies.

- The total cap of 64 MiB per folder is mine, not the owner's. It is a safety bound and can be raised by one number (`MAX_TOTAL` in `deploy/logins.py`).
- The allowlist scrub redacts any run of 20 or more letters, digits, `_` or `-`, so a long plain word is hidden too. That is a choice for safety: a hidden word costs a clue, a shown secret costs a key.
- The Claude fallback is counted once per slice. A slice that needs a second answer later gets the first one again.
- The test that pickles the project function with Modal's serializer is skipped where `modal` is not installed, and the tests workflow does not install it.

### 535. The platform probe and the probe fixes of G-0328 are tested against fakes only

`probe_routes` now also runs one turn of Claude Code, Muse and OpenCode as the throw away probe user, and four route faults of the first probe are changed. None of it ran on Modal. The owner's next `probe_routes` is the only proof.

- Codex gets `--skip-git-repo-check` (listed by `codex exec --help`: "Allow running Codex outside a Git repository"). That the missing check was the cause of the exit 1 is a reading of the help, not a fact: the first probe showed only its first line ("Reading additional input from stdin").
- Copilot sends no `--reasoning-effort` when no model is named. `copilot --help` says the levels depend on the model, and the default `auto` refused `medium`. Whether a named model accepts `medium` is unverified; the route table names none, so the sweep never sends one.
- Kimi is NOT changed. `kimi --help` lists `-p, --prompt <prompt>` as "Run one prompt non-interactively", which is what the route sends. Its cause is read from the three output lines of the next probe.
- A route run counts as answered when it exits 0 and the last non empty line, after a line that starts with `Reading API keys`, is at most 80 characters and holds `ready`. A route that answers with another word or with an error text that has the word `ready` in it and exit 0 is a false pass; the exit code is the only guard.
- A failed route or platform shows up to three masked lines (the allowlist of `scrub_head`). A line that was mostly secret is skipped, so a failing CLI can still print nothing.
- The platform probe is not the gate. umwayi starts OpenCode only as `opencode acp` and Claude Code with `--permission-mode default --settings ...`; the probe runs `opencode run --standalone -m opencode/big-pickle` and `claude -p ... --no-session-persistence`, so it proves the sign in and one answer, not the run path. OpenCode's model is the free one of `agents.example.yaml`, so it may answer without the owner's login being used.
- The probe function now has the Secret `umwayi-cli-signin`. The same Secret holds `UMWAYI_ADMIN_OWNER`. The code passes the one token variable to Claude Code alone and builds every other environment from nothing, and a test pins that, but a Secret in the container is a wider reach than the probe had before.
- This part may need a new number when the open pull requests merge: the numbers must have no gap.

### 536. The runuser lookup fix and the could not run words of G-0330 are tested against fakes only

A slice now names why a helper command could not be started (`could not run: KIND`, the error class and its number, never the message) and finds `runuser` by a path that includes /usr/sbin and /sbin. The cause was read from the owner's real slice log and from how Python's subprocess finds a program with the PATH of the `env` it is given; it was not seen on Modal. The tests plant a fake `runuser` and fake commands. What is not proven: that `runuser` on the Modal image really sits in one of the four folders searched (/usr/sbin, /sbin, /usr/bin, /bin), that this was the only reason Claude, Muse and Codex read as not signed in, and that a login copied to the project home works for them once the commands run. The probe code (`probe_routes`, `probe_platforms`, `route_help`, the proof probe) and `route_help`'s failure line use the same lookup (`runuser_argv`). The first real `route_help` on Modal (deploy of b8a503cf) answered nothing for all seven CLIs, which fits the same cause, but it is not proven until a run prints flag lines. `as_user` still builds the plain name because a guard test pins it.

### 538. The builder seats are tested against fakes only and swap at the next start, not during a pause (G-0332)

A builder is seated only when `UMWAYI_SEATS=1`, which the driver sets. The swap shows at the next builder start after a usage
limit: the run that stopped is paused and started again with the same helper, as before. The reset window of a used up helper is
the default of the switch, which is unverified. A swap needs another helper in the seat and a known builder of its platform (an
agent some approved goal of the root already names as a builder); without both the builder runs as named. The data rule keeps a
free route and a free credits provider from every swap, so on routes like the owner's own few swaps are made. No hand over of notes
is made for a builder. Nothing here has run on Modal.

### 539. The import path fix and the new probe pass rule of G-0331 are tested against fakes only

A probe run on Modal is the only proof. The OpenCode import now builds its `runuser` command with the found path, but it has not run on Modal, so it is not known that the import then exits 0, or that OpenCode then answers with the owner's login and not on its free tier. The pass rule accepts a line that is the word `ready` anywhere in the output, so a CLI that prints that word in some other meaning with exit 0 would count as answered. The `ok` line names the model asked for, which for Claude Code and Muse is `default`, not a model that was read from the answer. Kimi's failure after a sign in (`Prompt turn ended with reason: failed`) has no known cause.

### 541. The scribe is tested against fakes only and has not run beside a real builder (G-0334)

The scribe writes `.umwayi/handover/<goal>-<task>/notes.md` and `slice.json` every 15 seconds while a task builder runs, and once more
when it stops. It records names only: files, statuses, function and class names, the tests the code map names, the commit and the
last filtered lines the builder printed. A change to a file that is not under git status is not seen, and the symbol names are read
with simple patterns, so a language other than Python, JavaScript and TypeScript gets file names only. The code map is rebuilt at most
once a minute. A fault in the scribe is counted and one line is printed; the build goes on. Nothing here has run on Modal or beside a
real builder, and nothing reads the files yet until the hand over (G-0335) is built.

### 542. The builder hand over is tested with fixture files only; it has never run on Modal or with a real usage limit (G-0335)

These are facts of the code of this change. No slice ran with it on Modal.

The hand over text (`umwayi/handover.py`) reads the notes and the code map slice that the scribe writes under `.umwayi/handover/<goal>-<task>/`; until the scribe runs, a swapped builder gets `no notes were kept` and only the diff and the task. The diff is read from the builder's worktree since BASE. After a usage limit the loop goes on in the worktree the first helper left (G-0256, `kept_tree` in `umwayi/goalrun.py`), so the new helper's diff holds the first helper's files; the diff part says `no diff` only when no worktree was kept. This is read from the code, not shown by a real run (Q-0928). The usage limit line is read by `usagepause.seen`; a helper that stops without printing it is not swapped. The size of the text is capped at 64 KiB; a helper with a smaller context window may not use all of it.

### 543. The seat fault lines and the seed reason counts are tested against fakes only (G-0336)

A fault in the seat code gives the builder as named and a fixed line, never a stop. The slice summary counts seat lines by their text and keeps at most twenty different ones. The seed output names reason words and counts, never a file name. A state folder name that holds token, auth, secret, key, credential or password is left out of a `--with-state` seed by its name alone, so an ordinary file with such a word in its name is also left out and counted. Nothing here has run on Modal. The swap during a usage pause is not decided (Q-0905).

### 544. The helper orientation is tested against fakes only (G-0338)

The overall context and the code map go ahead of the first prompt of a new helper session, once. The text is at most 48 KiB, cut at a line, and a helper the data rule does not allow gets the public parts only. A start where umwayi holds no session (session false, OpenCode over ACP) repeats a short text of 12 KiB that reads the recorded code map and never builds one. Whether a session really remembers the text is shown only by a real run: nothing here has run on Modal or with a real helper. Kiro `--resume` resumes the most recent conversation of its directory, so a task worktree may not find it. A context update turn goes to every helper in use when the main goal is written by the panel talk; a main goal written by a project start or edited by hand does not trigger it. The manual command is a dry run unless `--go`.

### 545. A guarded file goes to the panel first, tested against fakes only, with no real judges wired (G-0339)

The gate in `umwayi/guardask.py` asks the panel before the owner when a plan lists a protected file, and tells the owner once when the panel says no. It is tested against fakes. No real judge is supplied yet: `_PlanRun.guard_judge` is `None`, because the panel's judges run in `deploy/panelstep.py`, which only the owner edits. Until a caller supplies them, every ask is undecided and the owner is told. The panel's never list stays as it was, so owner files, workflows, budgets and the panel's own files always go to the owner. A file that a guard test pins but no list names is stopped by CI, not by this gate.

### 546. Two owner functions mount every project's Volume, and session resume is unverified for every CLI (G-0341)

Two functions in `deploy/modal_projects.py` mount the Volume of every project: `set_flag`, which sets or clears the stop flag, and `shell_project`, the container for a person's terminal. That is safe only while there is one owner, who is allowed to see every project, and `python3 -m deploy.projects check` now fails with more than one owner (G-0330 point 4). With a second owner each project needs its own function or its own token. Session resume is assumed for every CLI and verified for none (`docs/helper-sessions.md`, table "Which resumes are verified"): a row flips only after a real run. The decision whether a swap also happens during a usage pause (Q-0905) is still open; swaps are triggered only by a model's usage limit being reached.

### 547. The first goal starts by itself, and its approval path is unverified on Modal (G-0343)

When a slice finds no approved goal, the driver now starts one planning goal itself (`deploy/boot.py`). It has run only against fakes. No real helper, no real `goal approve` and no Modal slice has run it.

- The driver asks `goal approve` for the plan of that one goal only when the plan lists no file for any task. The command still asks the owner's rules for `panel_approve`. If the rules answer No, or no agent pair of agents.yaml qualifies, the plan waits and the owner's line is printed.
- A claude-code agent needs both `model` and `effort` in agents.yaml to be a builder or tester here. The driver never invents them.
- A project whose panel approves leaves the plan to the panel. The panel's own limits apply to it.
- The driver starts the goal at most once a day, from a marker in the root's `.umwayi/`. A start that fails is not tried again the same day.
- The planning goal is bound to the cap of 300 UU in all. A day with 100 UU already spent starts nothing.

### 548. The UI workflow with design tools is a design page only; no real tool was called and every vendor number is unverified (G-0342)

The page `docs/ui-workflow.md` designs a goal of kind `ui` that uses the goal creation path and the shadow mode path with five free design tools as extra helpers. Nothing is built: there is no kind `ui`, no acceptance list parser, no helper wrapper and no check script. No real tool has been called.

The credit numbers and endpoints come from the owner's notes and were not checked against a vendor page. Four of the five tools use a browser sign in that a Modal worker cannot do, so the first lane is the owner's machine, and whether a copied login folder keeps a tool signed in on Modal is unverified. Whether each tool prints a usage limit line that `umwayi/usagepause.py` recognises is unknown, so a tool that runs out of credits may look like a failed run. A design tool makes screens and never judges them: the panel judges stay the existing CLI helpers.

### 549. The design tool code only builds text and checks it; no helper config is written, no goal uses a tool and no add command has been run (G-0342)

`umwayi/designtools.py` builds the argument list that adds a design tool to a helper, but nothing runs it and nothing writes a config file, so a helper has no tool until the owner says go and a later change does it. Every list comes from the helper's own help text, read once on 2026-12-19, and none has been run; a flag may differ in another version. Kimi has no way to add a server, so it gets no design tool. A UI goal is marked only by a `UI:` start of its text, and no planner or runner reads the mark yet. The acceptance list is parsed but nothing checks a screen against it. The vendor numbers and endpoints are the owner's notes, not checked against a vendor page.

### 550. The new CLI routes and the design record are data and fakes only; no real probe has run and no agents.yaml row exists (G-0345)

These are facts of the code of this change. No real CLI ran with it, and nothing ran on Modal.

- The routes `cursor`, `grok`, `auggie` and `qwen` use flags read from each CLI's own help on 2026-12-19. All are `verified=False`. Grok's `--output-format json` may not print the plain `ready` line the probe needs.
- A route takes a run only with an agent of that platform in `agents.yaml`, an owner file. None was added, so the new routes can enter the pool but no role can be redirected to them yet.
- The lock group `agent-host` keeps `cursor` and `grok` from running at once inside one root. Two roots on one machine do not share the lock file.
- The design record comes from `NAME mcp list` parsed in memory. Only Claude Code, Codex and OpenCode have a recognised format. Every other helper reads as no design tool. A Codex row with an env var name counts as signed in without a call to the tool.
- `umwayi agent caps` shows the last record. A tool signed out later still reads as signed in until the next `--probe-design`.

## Deploy

### 537. The seed step has never run on Modal, and the two way sync is a design only (G-0326)

These are facts of the code of this change. No slice ran with it on Modal.

- The seed step (`deploy/seed.py`, `docs/umwayi-seed.sh`) is tested with fake folders and a fake `modal` program. A real `modal volume put` into `/seed/`, a real first slice that stages it and the driver that places it are unproven.
- The seed copies a file only where none exists. A file the clone already made is skipped, and a file changed on your machine after the first seed does not reach Modal unless you seed again with `--again`.
- Only counts are printed. When a file is skipped you cannot see which one from the slice output. The dry run of the script names files on your own terminal only.
- The seed leaves locks, pids, sockets, tokens and a `backup/` folder out of `.umwayi/` and counts them. Whether anything else in `.umwayi/` is tied to the machine it was made on is not known.
- Nothing syncs back. A change made on Modal does not reach your machine, and a change made on your machine after the seed does not reach Modal. `docs/modal-seed-and-sync.md` is a design with three options and a recommendation, waiting for the owner's decision.
- The onboarding page (`docs/onboard-existing-project.md`) was read from the code and not run on a project that is not umwayi-os.

## Helper sessions (Q-0901), found while building it

### 540. a helper resumes one session per project, and only Claude Code is known to resume

These are facts of the code of this change. No real helper ran with it.

- Every helper is assumed to resume until a real run shows it cannot. Claude Code resumes with `--resume UUID`, Muse `exec` carries the same `--session-id UUID` and Kiro passes `--resume` (the most recent conversation of its directory); none of these has run on Modal. OpenCode (over ACP) has no session flag and starts as before. The platform list of `helpersession.NO_RESUME` is empty.
- A session shared by all roles of a helper means a judge or tester can remember the builder's reasoning. The opt out is `session: false` on the agent in `agents.yaml`, an owner file not edited here.
- A busy helper sends the role to the next free helper of the row (seats on), or waits up to 600 seconds, then the run is not started (exit 2). No second session is ever made, so a long build can make a judge or tester skip a run.
- No compaction and no new generation when a session is full are built.
- Kept session text is not scrubbed (G-0460). The session store (`deploy/sessionstore.py`) refuses a database only when a `credential`, `account` or `control_account` table has a row, and it never reads message text. A token that a user, a helper or a tool printed inside a message stays in the kept copy; `tests/test_g0460_session_text.py` plants one and shows it. This is the fifth kept store of text that no scrub touches. Files are 0600 and folders 0700, but anyone who can read the Volume can read that text. A later fix: scrub rows on the way in, or refuse a database whose text matches a key shape.

The busy helper redirect gets its row of helpers from the goal loop (`UMWAYI_ROW`, made by `seats.redirect_row`). A run started outside the goal loop has no row, so it lists no other helper: the role waits for the lock and is then skipped.

## Modal deploy

### 551. Cursor and Grok sign ins are login paths, unproven on Modal (G-0346)

The folders `.cursor` and `.grok` are in `snapshot.LOGIN_PATHS`, so a snapshot leaves them out and a slice copies them from the owner's folder on the logins Volume. Not proven: that either CLI keeps its sign in token in that folder, that a slice can use the copied files, or that `agent login` is the right Cursor command (Cursor's docs could not be read). The whole folder rule applies, so `.cursor/mcp.json` and `.grok/config.toml` also come from the Volume and not from the project home. The image does not install Cursor or Grok: that needs checksummed downloads, and the project home snapshot keeps the installs for now. Cursor and Grok share one program, so the lock group `agent-host` from G-0345 still keeps them from running together.

### 552. The boot fault line now shows a short redacted message; the cause of the Modal ConfigError is unproven (G-0347)

On Modal 2026-12-19 the first goal start printed only `Boot: it failed (ConfigError)`. The line now also shows the first line of the message (at most 120 characters, home paths and key shaped runs replaced). The cause is not proven: the likely one is that `agents.load` reads the root's `agents.yaml`, which came from the 2026-12-18 seed, and `seed.place` never overwrites a file that exists. Not proven on Modal: the deferred sign in check (the report waits when the project user is not in the passwd file yet), the `configured` word for Codex and agy, and the `old` mark after 24 hours. The qwen sign in field is `unknown`. A Grok JSON shaped answer does not pass the probe's `ready` check today, by design of that check.

Owner said yes 2026-12-19: a seed staged with `.again` now replaces `main-goal.md`, `agents.yaml` and `autonomy.yaml` in the root (deploy/seed.py). Other files are still never overwritten. Unverified on Modal: the first repeat seed there. `.cursor` and `.grok` stay whole folder login paths, so their tool settings come from the logins Volume.

Confirmed on Modal 2026-12-19: the seeded agents.yaml held the owner's own folder in every workdir, so `agent validate` listed nine problems and the boot failed. The seed (deploy/seed.py) now rewrites a missing absolute workdir to `<home>/agentwork` when it places or replaces agents.yaml. Unverified on Modal: the next seed and slice. A workdir on another machine that happens to exist here is kept as it is.

### 558. Why umwayi-os did not run properly on Modal, found 2026-12-19: personal rules and budget files, log lines, the GitHub token (G-0350)

The owner's live `rules.yaml` (1010 lines, hidden from git on the Mac) and `units.yaml` never reached Modal: the root there is a clone of the repo, which holds the generic copies, so the first planning run ended with `rules_said_ask`. The seed (deploy/seed.py) now carries both, replaces the staged copy on any seed, rewrites the three worktree prefix keys of `rules.yaml` by key, and hides each replaced tracked file from git through the driver's git seam so a fast forward is not refused. Anything edited in those two files directly on Modal is lost at the next seed. Only those three keys are rewritten: any other Mac path in a rule stays. The seed ships `units.yaml` as the Mac copy (open budget mode), which the owner must confirm. Unverified on Modal.

Log lines fixed (deploy/container.py, deploy/boot.py, umwayi/goalloop.py): `opencode unknown` came from a version pattern that did not match `v2.3.0`; the panel short line was printed before the project user existed and left OpenCode out, and is now held and printed again with real counts (OpenCode has no status command, so it is judged by its login files and by use); Boot no longer says a plan waits for approval when no plan was made; the loop says no goal is approved when none is. The queue id collision between Modal and the Mac (Q-0969 on both) is NOT fixed: rule B names no id range, so it is an owner decision (side letter, a high range, or no numbered row on Modal).

Pushes and fetches of a goal (umwayi/goalgit.py) passed no GitHub token to git, so every push would have failed on Modal. `spawn_env(home=True)` now passes `GH_TOKEN` and `GITHUB_TOKEN` when set, and only then. The Secret `umwayi-github` must hold a fine grained token for the project repo (contents and pull requests): unverified. The goal run path after the push step, and whether a goal made with no plan is planned again, were not traced.

### 559. Modal queue rows carry a side letter, and a seed that replaces a file keeps a dated copy (G-0351)

A queue row made on Modal is numbered `Q-M0001` onward from its own counter, set by the word `UMWAYI_QUEUE_SIDE=M` that the container and the driver pass (umwayi/taskqueue.py). The Mac keeps `Q-NNNN`, and each side counts only its own rows. Rows that came through the seed keep their ids. A Modal row made before this change and numbered `Q-NNNN`, such as Modal's `Q-0969`, stays as it is and can still match a Mac row of the same number: read it by its title. A Mac process started with that word in its environment would allocate M rows. A reopen made on Modal gets its new id from the queue file, not from the logbook reopen line. Unverified on Modal.

A seed that replaces a different file keeps one dated copy per replaced file per day in the home (`.seed-backup/DATE/`), and a second replace the same day overwrites that day's copy. Nothing prunes the folder. The seed prints one line naming the replaced files. It carries no `.umwayi/` state unless `--with-state` is given, and a file equal to the committed copy is not seeded: the audit of 2026-12-19 found nothing else the Modal run needs from the owner's root.

### 560. A goal is claimed on the remote before it starts; the encrypted claim note is not built (G-0352)

With `UMWAYI_CLAIM=1` (set by the Modal container and the driver) a goal is claimed by pushing `umwayi/claim/G-NNNN` before it starts (umwayi/goalclaim.py). A goal that another side holds ends its run with exit 2 and the cause `claim_held`, moves no state, and the loop may ask again on its next turn, which reads the remote each time. Unverified on Modal: nothing here ran against a real remote. A claim older than 6 hours with no newer task branch commit can be taken over by the other side. Claim branches and their messages (goal id, side, time, run id) are visible to anyone who can read the repo. A failed GitHub call, or a claim message that cannot be read, stops the goal: it is not started.

A goal made on Modal is numbered `G-M0001` onward (the word `UMWAYI_QUEUE_SIDE=M`, G-0353), so a Mac goal and a Modal goal never share a claim name, a branch or a folder. One goal already exists on Modal as `G-0001`, made before this change: its claim name `umwayi/claim/G-0001` stays valid because the Mac side never sets the claim word. If the Mac ever sets it, that one goal would meet a Mac `G-0001`. Branch names are lowercase (`umwayi/g-m0001-t-02`).

The encryption option (`UMWAYI_CLAIM_ENCRYPT=1`) only checks that git-crypt is set up in the repo and then refuses the claim: the encrypted note itself is not built, because git is started with no standard input here and a tree with one encrypted file cannot be made that way. Nothing is ever pushed in plain text when the option is on.

### 561. Boot says why it skipped, a try with no plan frees its day marker, and OpenCode counts as signed in (G-0354)

Boot (deploy/boot.py) now prints one `Boot: skipped, ...` line for each real reason it does nothing: a try already made today, a goal still in play (named, with whether it has no plan or waits for approval), no plannable queue row, or the daily cap. The owner's own switches (UMWAYI_BOOT=0, the kill flag, the stop flag) stay silent. When the try made a goal but the planning run did not start, the day marker is removed and the goal is named as left unplanned. Boot does not plan that goal again by itself: `goal stop` is the owner's command, so the owner stops the unplanned goal and the next slice starts a new first goal. A goal left unplanned and not stopped keeps blocking Boot, and now says so.

OpenCode has no status command. It is counted as signed in for the panel only when its login files are on the Volume and its credentials import returned 0 in the same slice, so the panel line reads 3 of 3 when Claude Code, Muse and OpenCode are all in. That is a judgement from files and the import, not a call to OpenCode: a real OpenCode call is still the route probe's job. Unverified on Modal.

### 562. The slice probes signed in route CLIs and counts the helpers in use (G-0355)

Inside a Modal container (`MODAL_IS_REMOTE=1`, or `UMWAYI_PROBE=1`) each slice probes the signed in route CLIs that have no fresh record: at most 3 per slice, none when under 300 seconds are left, together at most a third of the slice, each at most 4 model tries of 60 seconds (deploy/container.py `probe_slice`, umwayi/probecount.py). A probe uses the owner's subscription requests and the budget governor does not count it. A helper counts as in use from a probe only until its record is 7 days old, then the next slice probes it again. A probe can run past its third by one CLI, because the check is made between CLIs. The word `UMWAYI_PROBE=0` turns it off. A working helper joins the shuffle only after the owner gives it an agent row in agents.yaml and the line `accept NAME`; the slice says which helpers still lack one. Seat helpers (Claude Code, Muse, OpenCode) count as working when signed in, not from a probe. `MODAL_IS_REMOTE` is read from the environment of a Modal container and is not verified there. Unverified on Modal.

### 566. Claude Code's session history is kept between slices without its credentials; other CLIs still start a new session each slice

Only `.claude/projects` is kept (`snapshot.SESSION_PATHS`), because the repo names that store itself. The session folders of Muse, Codex and the other CLIs are not known from a source here, so their whole login folder stays out of a snapshot (unverified: Muse takes `--session-id`, but where it keeps the history is not known). A kept session holds conversation text, never a credential, and a file over 50 MiB or a link is left out. Not run on Modal: a real resume of a Claude session in the next slice is the proof. The `Session:` line of each start shows whether it resumed. A seed does not warm the helpers: the line says so and they get the update at their next start. Who can read the session files (G-0344 point 1): they sit unencrypted inside the snapshot tar on the project Volume (`/vol/PROJECT`, `deploy/snapshot.py`, no encryption step), so whoever can mount that Volume reads them: the owner's Modal workspace, the root shell `shell_project`, and the slice container; inside a slice the project user and its helpers read the restored `.claude/projects`. The login Volume is a different one and never holds them. A session file over 50 MiB is left out, and the slice prints `Session files over 50 MiB were left out of the snapshot: N.` before it saves. Text a person pasted into a conversation stays in the session file, so a secret pasted into a helper chat is kept as it was said; only the credential files beside the sessions are left out.

### 568. The self project seats a panel, which votes on plans

The `self` row of `deploy/projects.json` now names a panel (`u-guide`, `u-muse`, `u-opencode`, one judge per platform), `panel_approves: true`, `panel_after: 3` (the owner's number, 2026-12-20: three agreeing shadow rows before the panel acts alone), and rotating `guides`, `builders` and `testers` from `agents.yaml`. Before this, `driver.vote_waiting` returned at its first line, so every plan of a file changing goal waited for the owner. The never-panel list (security controls, the panel's own rules, money, public posting, destructive acts) still goes to the owner. Unverified on Modal: no panel vote has run there yet, and each vote costs helper allowance. This closes queue row Q-0941.

Tasks of one goal now build side by side when their plans share no file (G-0563). A plan that does not name every file the task changes is caught only after the build: the task is re-queued in series and its first build is kept under a kept branch name and built again. Two tasks that change different files can still break each other in meaning (a shared contract); the check after the merge into the goal branch is what catches that. The goal loop itself still calls `goal._run_one(ctx, goal)` with no task, so a second loop takes the first free startable task of the goal, not the one its budget check chose.

G-0564: the file guard compares the plan files, not what a task really writes; a task that writes a file it did not list is not caught before the merge (the post build check of the design is not built). Two goals that change different files can still break each other in meaning. Not proven on Modal: only fakes ran.

### 570. A seeded main goal goes through a grow pass, and the queue rows through goal next (G-0367, G-0368) and the guide points of G-0343 and G-0344 (G-0369)

- A changed `main-goal.md` written by the seed is marked and pushed by the next slice: the helpers are warmed (context and code map, one session each), then one grow pass makes the vetted tree. This is the grow step of main goal creation. The talk with the panel stays the owner's step on their machine, and its result is what the seed carries.
- It needs a guide and two judges seated for the project. `self` now has a `panel` in `deploy/projects.json` (PR 523, Q-0941). A project that seats none prints one line and keeps the marker.
- The grow pass costs helper allowance (the guide and two judges), not umwayi units. Unverified on Modal.

- After the main goal push, the next slice starts `goal next` up to ten times, oldest open task row first, each a planning goal made from one row. This is the one path that already turns a queue row into a goal. No tree grow runs for rows and no `agree` of the owner is waited on: the plans wait for the panel as every plan does. Rows that ask the owner to decide, rows of another module and rows already in work are passed over by `goal next` itself.
- `goal next` chooses the row. The record `.umwayi/queue-pushed.json` (row id and the sha256 of the title) counts what was pushed and decides what remains. A changed title counts as remaining again, but `goal next` may still pass the row over, because a goal of it is in work or was refused; the slice stops at the first row it already pushed.
- The starts are bounded by the day's cap (20 UU of plan budget each, none when the spent amount is unknown), by a third of the slice and by ten. The marker stays while rows remain. Each start spends helper allowance and plan budget. Unverified on Modal.
- The seed asks for the push when it placed `queue.md` or a changed main goal. A queue that was already on the project and a main goal that did not change ask for nothing.
- `self` now seats a panel in `deploy/projects.json` (PR 523, Q-0941), with `panel_after 3`, so these plans are voted on as shadow rows first.

- **Sign in lock (G-0343 point 1).** The command in the lock line (`python3 -c ... accountauth.main(sys.argv[1:])` with `clear-lock --store DIR`) removes the lock file (`DIR` holds `accounts/`, `/vol/accounts` on Modal), in a shell that mounts that Volume. The lock line names it. It clears the lock only, never the rate record, and anyone who can write the Volume can already do the same by hand. The 300 second expiry has a test.
- **Hooks (G-0343 point 2).** A test with real git and a hook that writes a marker shows the hook does not run with the token present, by the argument prefix and by the environment alone, and does run in the control. It runs only where `git` is installed.
- **Scrub (G-0343 point 3).** `scrub_message` now turns a newline or tab into a space before it looks for a Bearer word, and takes the word after Bearer with it, whatever its length (a token after `Bearer` and a newline used to join the word and slip by when under 20 characters). Tokens with the prefixes ghp_, github_pat_ and sk- and a three part JWT are replaced when they are a run of 20 or more token characters. Not covered: a short token (under 20 characters) with no Bearer or secret word before it, a token split by a space or a line break inside itself, a key with unusual characters, a secret in a form that is not a run of token characters, and any secret that is spelled in words. The filter is regex based and drops what it recognises; it is not a proof.
- **Q-m6 and Stitch (G-0343 point 4).** Checked: no doc says the owner approved either. `docs/modal-deploy.md` and `docs/ui-workflow.md` say `owner decision open`, and a test keeps those words. `Q-m6` is a label in the docs, not a row of `queue.md`.
- **Snapshot store (G-0344 point 1).** See the sessions part: who can read the session files, the over 50 MiB line, and a test that a restore carries no credential beside a session file. A secret that a person pasted into a conversation stays in the session text.
- **Context trim (G-0344 point 2).** A file the task's goal or a check names in its text is never dropped. A plan that fits only by dropping such a file is refused as before and the guide is asked once more. The test matches the path as text, so a path written in another form is not seen as named.
- **Panel votes (G-0344 point 4).** `Panel: N votes this slice` is printed after every vote step of a project with a seated panel, also when N is 0. The vote step can run twice in a slice, so the line can appear twice.
- **Never to the panel (G-0344 point 5).** `docs/modal-deploy.md` lists what always goes to the owner. The list is copied from `umwayi/panel.py` and `deploy/panelstep.py`, and a test fails when a word of those lists is missing from the doc.
- **Session probe (G-0370).** Not run on Modal yet. Only Claude Code and Muse have a session flag in this repo, so every other CLI is probed in a fresh turn and keeps no session. Each CLI's real behaviour with a session flag is unverified. The turns cost subscription requests the budget governor does not count. The step sends no notice.

- The session words were read from each CLI's own `--help` on 2026-12-20 and are in `umwayi/clisession.py`. Owner order, 2026-12-20: umwayi never invents a session id for a CLI; the first turn starts with none, the CLI makes its own id, the probe reads it from that turn's output (a JSON key or a `session id:` line, a UUID, `ses_` or `T-` UUID only) and passes it back with the CLI's resume words: copilot `--resume`, vibe `--resume`, grok `-r`, opencode `run -s`, cursor `--resume`, codex `exec resume`, droid `exec -s`, kimi `-S`, agy `--conversation`, amp `threads continue`. A CLI whose first turn prints no id says `session id not readable` and is probed in a fresh turn. Claude Code and Muse keep the ids their helper sessions already hold. Not confirmed: that copilot, vibe, grok and gemini print an id in the first turn. Muse resumes only in the workspace it was made in, so its turn runs in the agent's workdir. No run has used the new words on Modal.
- Not confirmed, and stated here instead of guessed: that opencode accepts a UUID as a session id, that grok takes our UUID and that its `--output-format json` turn holds the word `ready`, that `agent create-chat` prints a UUID (a chat id of another shape is reported as not readable) and that headless `agent -p` needs no `--trust` in the probe folder, where codex, droid and amp print the id of a new session (the probe looks for a JSON value named session_id, thread_id or conversation_id, a line `session id: UUID`, and for amp the `T-` id in the thread URL), and that `amp threads continue ID -x` takes a prompt. Kimi and Agy print no id the probe searches for, so their sessions are never resumed: the line says `session id not readable from its output`. Kiro is not a helper of the container. Cursor and Grok share one program and one lock (`agent-host`): the probe holds that lock, so the two are never probed at once.
- An id read from an output is kept only when the whole value is a UUID (amp: `T-` and a UUID). A stored id that is not one is ignored.
- On Modal only Claude's history folder is kept in the snapshot (Q-1016), so a CLI that keeps its sessions in its own folder may not find its session in the next slice. A resume that does not answer is created again and the line says `resume failed, created again`. A session word the CLI refuses is probed in a fresh turn, so a wrong flag never takes a working helper out of the shuffle.
- A turn whose output is JSON is accepted when the word `ready` is anywhere in it, a weaker test than the line alone that the plain turns need.
- Every probe and orientation turn uses the owner's subscription requests, which the budget governor does not count.
- G-0373, the CLI audit. Unconfirmed by any run: what each status command exits with when signed out (the text decides, never the code; droid, opencode and agy read JSON whose shape was not seen), that `agent -p` runs with `--mode ask`, `--trust` and `--output-format text` together, that Grok accepts `--permission-mode plan` with `-p`, that Gemini resumes by id (its help names only `latest` or an index, so a resume may fail and the session is created again), that Hermes prints its session id, and that `claude --max-turns` exists (it is not in `claude --help` and is left as it was). Copilot, Kimi and Vibe have no read only status command in their help: the session probe is their only check. Droid has about 45 models and is not probed model by model. Every model starts `unconfirmed` as free: the owner confirms one by setting its row in `umwayi/modelrows.py` `FREE_MARKS`, and the `-free` ending of an OpenCode id is a name, not a fact. A model row costs one subscription request outside the budget cap, at most 12 rows a slice and 2 tries a day per row. Sessions stay one per CLI, not one per model. Gemini and Hermes are not installed in the image, so they run only where installed.
- G-0374, from the first real run. Unconfirmed by any run: why Muse, Kimi and Amp gave no answer (the next log carries the reason line), that opencode prints `sessionID` in `run --format json` (the id is read, never guessed; when it is not found the line says so), why Copilot refused its session word (the retry drops its other flags), that the Droid and Agy status shapes on Modal are the ones read on the build machine, and that Vibe is signed in (it printed a sign-in word). The model rows share one cap of 12 probes a slice, so the 30 rows are reached over several days.
- G-0375, the spend switches. All four are off by default, so a slice spends nothing until the owner says go; the request counts are ceilings computed from the limits in the code, not measured. Unconfirmed by any run: that agy's plan mode is read only (its help lists the mode and says nothing more). The switch flag is read once at the start of a slice.
- G-0376, from the guide's review of pull request 526. The `Spent:` line is measured, but a request is one helper turn, one grow pass or one `goal next` start; the turns inside a started goal are the goal's own and only the budget governor counts them. The first slice with one switch on gives real numbers. Agy plan mode is still not proven read only and no doc says it is. The old default (`UMWAYI_SESSION_PROBE` unset meant on inside Modal) is gone: unset is off.
- G-0377, the second Modal run. A helper is tried twice a day at most, one try per run, in runs that are not only-this; the only-this run clears the day record itself and is never capped, until the probe works. Unconfirmed by any run: why seven codex models gave exit 1 (the old reason line showed only the stdin notice, the next run shows the real line), that a 600 second slice reaches about 14 model rows and a 1500 second slice all 30, and what the opencode, agy and amp status commands print (the line now names a fault or an empty answer).
Every reason line of a failed turn, a sign-in check and a model row is scrubbed before it is cut to 80 characters (scrubbed before it is cut, so a token that straddles the cut is replaced whole): the allowlist drops every other character, a name such as key, token, secret or password (also joined with an underscore or a dash, as in api_key) hides what follows a colon or an equals sign, and a run of 20 or more token characters becomes a placeholder. A secret shorter than 20 characters that follows no such name and no Bearer word is not recognised. The expected request count of an only-this run is a ceiling from the code limits, not a measure, and opencode counts its static list of ten models, so a longer live list adds rows.
 The history folders of droid, copilot, kimi and grok are kept in a snapshot from names seen on one Mac; whether a CLI resumes from them on Modal is not proven. Muse, vibe, agy, amp and opencode history is not kept. Codex thread state is kept as three files by name (`.codex/state_5.sqlite` and its `-wal` and `-shm`), never the folder, so its sign in file stays out; whether codex resumes from them on Modal is not proven until a run (Q-1091).
 Session text is not scrubbed: the snapshot keeps the history folders by name and never reads a file, so a token that a person pasted into a chat stays in the kept history of droid, copilot, kimi, grok and Claude (a test plants one and pins this). The codex state files are sqlite databases that are not scrubbed either: a pasted secret in a thread may sit in them (the same limit as session text). The session ids of copilot, vibe, agy and amp are read from the JSON shapes seen on one Mac with one prompt each; a Modal run may print another shape. Kimi fails on the owner's machine as well and its cause is unknown.
 The owner decided on 2026-12-20 that every helper CLI has exactly one session per project, whatever the agent names (Claude Code, Muse and Kiro agents), with one session for every role: each turn names the role and carries a fixed scribe duty, the scribe is no second agent, and a turn that finds the session locked waits for the lock and is then not started, with no second session and no one off turn. This is not proven on Modal: the four Claude agents and the three Muse agents shared no session before, an old per-agent record is ignored and kept, the roles queue behind one lock (a long builder turn holds every other role of that CLI), Muse and Claude find a session by its working folder so the agents of one project must share one workdir, and a long shared session grows its history. The other CLIs of the probe have one name each, so one session each already. The context and the code map are given again, not once (the owner, 2026-12-20): a refresh when a hash of the context, the code map or the main goal text changed, and a periodic one every 60 turns or 6 days, whichever comes first. Those two numbers are a stand-in, because a session's grasp cannot be measured; the main goal is judged by the hash of its file only, so a goal that changes in another place is not seen; the refresh is not proven on Modal.
 The codex fix of G-0383 is a hypothesis: `.codex/sessions` is kept because the help of `codex exec resume` says `--ephemeral` skips persisting session files, and the folder is absent on the owner's Mac; a failed resume prints the folder names so the next run shows the truth. The agy conversations (`.gemini/antigravity-cli/conversations`, one sqlite file each) are kept the same way and are unscrubbed text like every kept history. The name filter of those diagnostic lines drops a name with auth, token, credential, key, secret, oauth or password in it and shows the rest.
 The shadow rows still needed count only rows that matched the owner; an unsettled row does not count, and a disagreeing row gives no number, so the line is then not printed. The skip line is printed only when a plan waits or a task needs an answer.
 A route CLI that is not a platform is not a role of the loop: it takes a seat only when a helper reaches a usage limit and only with the owner line `accept NAME` and a recorded probe; whether the goal loop fills seats from `umwayi/routeswitch.py` on Modal is not proven by any run. Copilot, codex, droid, vibe and antigravity ARE platforms since G-0387 and G-0388 and can hold roles through agent rows.
 The once a day limit of Boot is off by the owner's word of 2026-12-20 until the loop works perfectly: Boot can start one planning goal in every slice (not two in one slice), and each goal uses helper requests. A goal in play, the stop and kill flags and the daily cap still block it. Set `boot.DAY_LIMIT` True to return the limit.
 Boot now follows open mode like the rest of the driver: in open mode its daily cap check is lifted, so a day's earlier spend no longer blocks the first goal. An unreadable spend still blocks it.
 A silent plan vote still counts in the shadow rows (found while building G-0385, Q-1130): its row has the result `owner`, so when the owner stops the plan the row matches and counts as an agreeing row, and when the owner approves it the row disagrees and keeps the panel from ever acting (`rows_still_needed` says none). The row carries the word `judge_silent`, but no counting code reads it. Counting is unchanged here; excluding silent rows is a separate change.
 The judge lines say why a judge was silent only as far as the run records: the exit code, whether a usage limit word stood in its output, and a fixed word of how the run ended. A helper that prints nothing and exits 0 shows as `reply 0 chars, exit 0`.
 Boot has a hard ceiling of 6 goal starts a UTC day (owner order 2026-12-21, G-0386, Q-1122, Q-1123, Q-1124, Q-1139): `boot.BOOT_STARTS_PER_DAY`, counted in a file `boot-count-DATE` of the root's `.umwayi/` that is raised at every start (a start whose plan fails counts, the removal of the day marker never lowers it) and fails closed when it cannot be read. Open mode, `DAY_LIMIT` and the daily cap cannot lift it. To change it edit that number in `deploy/boot.py`; the word `UMWAYI_BOOT_PER_DAY` can only lower it (0 stops Boot). At the ceiling Boot prints one line and sends one notify a day. To return the once a day limit set `boot.DAY_LIMIT` True. The line `Boot today: T of N starts, U UU planned` is the first line the driver prints, directly after the container's switch line, because the counter lives in the root, which is restored only after that line. The lease lines now say until when, and when that is more than 4 hours away that it comes from a slice (a shell opened during a slice reads the lease for hours; a fresh shell after the slice ends reads the Volume again).

**Route platforms are cooperative (G-0387).** No hook runs inside copilot or any other route CLI, so a builder's writes are not gated by umwayi's hook: only the CLI's own permission words (`--allow-tool`, `--deny-tool`) limit it, and the builder words were read from `copilot --help` and never run in a real build. A reader is started with deny words, but a CLI that ignores them is not stopped. Only copilot is built; the others are refused as `not built yet`. Copilot takes no model or effort word through umwayi (the CLI's own default). The panel (`umwayi/panel.py`, `PANEL_PLATFORMS`), `rules.yaml` and `agents.yaml` are owner files: until they name copilot, a panel judge of platform copilot is refused and its starts are asked. OpenCode is benched by the owner's order of 2026-12-21 only once `deploy/projects.json` stops naming `u-opencode`; to seat it back, name it again. The argument carries the whole prompt (a long prompt may meet the operating system's limit of one argument).

**Route platforms seated and built (G-0388, owner order of 2026-12-21: "yes edit them and append to 535 and the other CLIs as well").** `deploy/projects.json` project `self` now names `u-copilot` in `panel`, `guides` and `testers` and `u-copilot-build` in `builders`: OpenCode is benched (its agent rows, its adapter and its platform stay; to seat it back put `u-opencode` and `u-opencode-build` in those four lists in place of the copilot names). `umwayi/panel.py` `PANEL_PLATFORMS` also holds every built route platform. Five route CLIs are built as platforms, each after one real smoke on the Mac (a verdict line through its own reader): copilot, codex, droid, vibe and antigravity (the program `agy`). Their runs are cooperative: no hook runs inside them. A reader is started with the CLI's own deny or plan words (codex `-s read-only`, vibe `--approval-policy ask`, agy `--mode plan`, whose read only effect is not proven, droid read only by default, copilot `--deny-tool`); vibe's `ask` is not documented as a headless refusal, so a vibe reader relies on that policy and on its prompt. A codex run never resumes (`exec resume` has no sandbox word), so each codex turn is a fresh thread and the shared record holds the latest id only. The builder words (`--allow-tool`, `-s workspace-write`, `--auto medium`, `--auto-approve`, `--mode auto`) were not run against a real build. Refused with a fixed reason: amp and hermes (`no read only words`), kimi (`smoke failed: failed`), grok and cursor (`smoke failed: not_signed_in`, they were not signed in on the Mac), gemini (`smoke failed: no_answer`, exit 1 after 88 s), auggie and qwen (`no session shape`). The rows of `agents.yaml` and the names in the root's `rules.yaml` are the owner's to put in each root (`docs/helper-sessions.md`); the repo's own `rules.yaml` names no agent. No provider word is needed in `units.yaml` or `credits.yaml`: a platform that file does not declare is read at the unknown worst case, as OpenCode is.

**G-0389: the check of a route platform agent.** `agent check` of a copilot, codex, droid, vibe or antigravity agent ends in a `run would start` line and `Gated`, never a chat line (found by hand on 2026-12-21: after every check passed the check raised, so a goal run would have ended as `agent_cannot_be_gated` with no reason line). An unbuilt route platform ends in `Not gated` with its fixed word.

**Two session designs, per agent is the default (G-0390, Q-1146, the owner 2026-12-21: "lets have per agent mode as default").** PER AGENT (the default): every agent name has its own record, its own session id, its own context and code map, and its own refresh by the same rule per record (a change of the context or map, a goal change, 60 turns or 6 days, each counted on that record, so one agent's refresh never marks another's). SHARED (G-0382, PR 531): one session per helper CLI and project, shared by every agent name of that CLI (`shared-NAME` records), the role told in each turn. The owner turns shared on with `python3 -m deploy.container switch self shared_sessions on` (off: `... off`; read at the next slice), or `UMWAYI_SHARED_SESSIONS=1` on a local run (the word can only turn it on). The slice prints `Session mode: per_agent (own session per agent name; shared_sessions is off), N record(s) of this mode` or `Session mode: shared (one session per CLI; shared_sessions is on), N record(s) of this mode` once, and `shared_sessions on` ends the `Switches:` line only while it is on. Nothing is deleted or migrated on a switch. The `shared-*` records PR 531 made on Modal stay on disk untouched; per agent mode creates a new record per agent name on first use (one create each, context and code map given). What per agent mode costs: with 19 agents in the live root, up to 19 sessions, each with its own orientation and its own refresh, so the first slice after the change asks for one create turn per agent that runs, and every refresh costs once per agent instead of once per CLI. The probe ceiling line counts agent names, so by default it is also the count of sessions. The tester is never the builder: per agent the tester has its own session and does not remember the builder's work; shared, the tester shares the builder's session and only the role line differs. An agent name that cannot be a record name (not a letter or digit first, longer than 64, a slash or a space) starts nothing in per agent mode. OpenCode agents have their own session per agent name in both modes. Tests that pin the shared design (G-0382 and later) now run with shared_sessions on.
- A trial route CLI (amp, cursor, gemini, grok, hermes, kimi) may start, but its words come from its own help and are not proven on a run: its first failure is logged as a queue row and shuffles the seat. A reader of amp or hermes is refused (no read only word). The panel seats built CLIs only. G-0391.
- The panel has five names (u-guide, u-muse, u-opencode, u-copilot, u-droid). The live rules.yaml must name u-droid and u-droid-build wherever it names the other panel agents, or the gate refuses them. A silent judge row (a judge gave no verdict) is not counted as an agreeing shadow row. G-0394.
- **Prior art check (G-0395, Q-1147).** The check is code, the quality of a named system is not: it proves the line exists, NAME is not a placeholder, WHERE is a repo path that exists or an https address with a dot (never fetched, so a wrong address passes), WHAT TO COPY has 4 words and no two tasks repeat. A guide can still name a system it did not read. Docs only plans are included. It runs on a plan made after this change; an approved goal is never rechecked. Not run on Modal. Unproven: how often a real guide meets it first time.
- **limits_paused (G-0396, owner order 2026-12-21: pause all limits while testing).** The switch is ON by default (`python3 -m deploy.container switch self limits_paused off` returns the limits; the flag file keeps `off`, or `on` with the day it was set). It ends by itself: the first slice that sees it with no day keeps today, and the pause lasts 3 days (that day and the next two; `UMWAYI_LIMITS_PAUSED_UNTIL=YYYY-MM-DD` may name an earlier last day and never one more than 14 days after the day it was set). Every slice prints `LIMITS PAUSED until DATE` in its first line, and once `LIMITS PAUSE ENDED` when the days run out (the flag then reads `off`; `switch self limits_paused on` starts 3 more days). One hard stop the pause cannot lift: `BOOT_HARD_STOP_PER_DAY` = 12 Boot starts a UTC day, the same counter as the ceiling, with the line `Boot: hard stop of 12 starts a day reached; no start` and one notify a day on its own flag. G-0399 (Q-1148, guide G-0356 point 1). Paused: only the Boot daily ceiling `BOOT_STARTS_PER_DAY` is not enforced (it is still counted and the line says `N of M starts today`; the once a day marker and the daily cap in open mode were already off). Not paused: the kill switch, the stop flag, one Boot try per slice, a goal in play, the budget governor, the per run and plan caps in `units.yaml`, usage limit handling and an unreadable counter. The scheduled slices every 6 hours start a planning goal each slice with no daily count enforced, so at most 4 a day by the schedule, and each costs helper requests. Not run on Modal.
- **Plan failure lines (G-0397, Q-1137, Q-1138, Q-1140).** The guide outcome line holds the exit code, seconds, requests, usage limit words and a fixed class, never the helper's text; `usage limit words yes` means a usage limit line was seen in the run. Each of the five silent `agent_cannot_be_gated` paths now prints a `Gate:` line (units.yaml unreadable in three step budgets, the run lock cannot be used, the scope file cannot be written). Boot stops a goal of its own that got no plan through `goal stop`; the day marker is removed and the start still counts. If the stop fails the line says to run it. The causes of G-M0007 and G-M0008 stay unknown until a run prints these lines.

G-0398: a codex builder never resumes (the resume has no sandbox word), so a build turn starts a fresh thread. Hermes has no read only word, so it cannot sit in the panel. Linux tests that read the CLI session folders were not run on the Mac.
- **limits_paused (G-0396, owner order 2026-12-21: pause all limits while testing).** The switch is ON by default (`python3 -m deploy.container switch self limits_paused off` returns the limits; the flag file keeps the word on or off). Paused: only the Boot daily ceiling `BOOT_STARTS_PER_DAY` is not enforced (it is still counted and the line says `N of M starts today`; the once a day marker and the daily cap in open mode were already off). Not paused: the kill switch, the stop flag, one Boot try per slice, a goal in play, the budget governor, the per run and plan caps in `units.yaml`, usage limit handling and an unreadable counter. The scheduled slices every 6 hours start a planning goal each slice with no daily count enforced, so at most 4 a day by the schedule, and each costs helper requests. Not run on Modal.
- **Plan failure lines (G-0397, Q-1137, Q-1138, Q-1140).** The guide outcome line holds the exit code, seconds, requests, usage limit words and a fixed class, never the helper's text; `usage limit words yes` means a usage limit line was seen in the run. Each of the five silent `agent_cannot_be_gated` paths now prints a `Gate:` line (units.yaml unreadable in three step budgets, the run lock cannot be used, the scope file cannot be written). Boot stops a goal of its own that got no plan through `goal stop`; the day marker is removed and the start still counts. If the stop fails the line says to run it. The causes of G-M0007 and G-M0008 stay unknown until a run prints these lines. The failure context record (G-0400) holds the class and numbers of a failure, not why the CLI failed: a Claude gate that says not signed in is recorded as `gate_refused`, and the lines tell the guide and the judges that it happened, not what to change. A failure that prints no fixed line today (a run lock held, a test that fails inside a task) is not recorded. The record is per root and is not shared between a Mac clone and Modal. The re-vote of waiting plans (G-0401) is one more vote of the same two judges, not a new reading of the plan: a plan whose first vote was silent is voted again only the next day, and a slice with a panel of too few agents or a spent daily cap re-votes nothing. The age of a plan is the age of its plan file, so a plan that is edited counts as new. A plan that waits and is not refused stays for the owner or for the panel's later `approve_voted` try, as before.
- **Cooperative Claude token (G-0402, owner word 2026-12-21).** On a Modal slice for the admin's project a Claude Code agent with `token_env: CLAUDE_CODE_OAUTH_TOKEN` and no `confine` takes the token in its gate check and its real start. The Claude child runs without confinement and can read the token from its own environment and use the owner's subscription: the rule "the token is for a confined Seatbelt start" holds only on a Mac. Only that one name is passed; ANTHROPIC_* names and every other credential stay stripped. The path needs the marker `UMWAYI_COOPERATIVE_CONTAINER=1`, set by the container, never by agents.yaml. A `token_env` row without `confine` loads only while the marker is set on Linux, so a Modal agents file loaded by a process without the marker is refused whole.


A probe turn that hits its wall time is a failed turn even for a helper that is only slow (45 s for a route CLI). The model rows keep their own timeouts. UNVERIFIED: whether a slower route CLI needs a longer cap on Modal.

Hermes state is carried by a whitelist (G-0408). UNVERIFIED on Modal: whether `shared/nous_auth.json` is needed beside `auth.json`, whether `state.db` with its `-wal` copies consistently when copied at the end of a slice, and whether a state database over 6 MiB (left out, so those sessions would not resume) is reached. The one time owner copy in `docs/modal-deploy.md` must be done after `hermes model` or a slice has no provider.

Vibe sessions are kept from `.vibe/logs/session/unified` only (G-0409). UNVERIFIED on Modal: whether that folder holds everything `vibe --resume ID` needs (the `continue-pointers` folder beside it is not kept), and whether it holds a credential like file (the snapshot drops a name with auth, cred, token, secret, key, oauth or password in it under `.vibe`). The refused line names a CLI and a fixed word only from the rules of `write_back`: a refusal that happens only when the write itself fails is printed as `not named`.

Hermes sessions are kept by the project snapshot (G-0410): `state.db`, its `-wal` and `-shm` files and `sessions/`. UNVERIFIED on Modal: whether a copy of `state.db` taken at the end of a slice is consistent while Hermes may still hold it open, and whether `hermes --resume ID` finds the session after the restore. The `refused: N` of the login write back in round 5 (N was 2) was not named, because the write itself failed and the slice cannot see why; a leftover temporary file is now removed before a write, which may be the cause. Not confirmed. UNVERIFIED on Modal (G-0412): the real cause of `refused: 1`. The code now names it on the next run; until then a leftover temporary file, a file mode on the Volume and a Volume that will not rename are only candidates. A Hermes token that was redeemed in a slice whose write back failed is dead on the Volume, and the owner signs in again with `hermes model`. A pass that stops on its bound, a day cap or a silent judge keeps a checkpoint (G-0416) and the next pass resumes it: the there and gaps asks and the finished proven rows are not asked again, and the leaves that two judges kept are not voted again. What a stop in the split stage or in a repair ask loses is asked again, and a changed main goal or code map drops the checkpoint. The day cap of 60 helper calls counts only the new asks of a resumed pass. The counts line shows which stage used the asks. UNVERIFIED on Modal (G-0415): whether one more ask with the line shape makes a silent judge (u-copilot, 173 chars at 30 s, exit 0) answer in the format; the owner's judge test (`~/Documents/umwayi-judge-test-2026-12-21.sh`) shows, per helper, a verdict or the reason word. A judge that is silent twice is seated out by the revote as before. The judge probe (G-0417) asks each helper once on a fake plan: one good reply does not prove the helper answers every plan in the format, and a reply that is cut at the output cap (64 KiB) can look silent. Its turns are plain fresh turns, so a helper that resumes only inside its own session may differ from a real vote. UNVERIFIED on Modal: the first run of the probe. **G-0419:** the shadow rows merge keeps the project's own row when both sides have the same key, so a corrected row from the Mac does not replace a newer row on Modal. The merge never removes a row. The file holds the judges' own short lines, so it goes only to the private Volume. A slice that never staged the file (the marker `.applied` is set and `.again` is not) merges nothing. A plan of one side (`G-M...` on Modal, `G-0...` on the owner's machine) is never called old because of a goal the other side approved (G-0420). The approval template (G-0422) is a copy of the facts of one goal at one time: the panel on Modal takes the roles and budget it names until the root has an approved goal of its own. The template is placed again only when its stamp is newer. G-0425: the exit class of a judge run comes from fixed words in its output; an output with none of them is `other`, and the real cause of the OpenCode judge exit 2 (Q-1188) is still to be read from a Modal run. G-0427: the owner's CLI switches are read from the environment words the slice sets from the flag files, so a change is read at the next slice, not in a slice that runs. Switching kimi or amp on does not start them: the free rule still refuses both. G-0428: the ACP probe and the vote's ACP exit words are unproven on Modal until the next probe round; the judge probe may now spend up to twice its requests (a silent judge is asked once more). A reader agent of hermes or amp cannot start (no read only words): only a builder (writes: true) of them can; it is skipped at warm up with a fixed line, and it must stay out of the guide, tester and judge lists. The exit class words of a failed task come from the last lines the reader kept; a run whose error text never reaches them says `other`. The route error stream is read back up to 64 KB. The cause of the OpenCode agents' exit 2 on Modal (an error answer to session/new) is not proven: the new lines name the code and class, the folder of the agent is the first suspect, and nothing of it has run on Modal since G-0431.

G-0517: a codex builder runs in `workspace-write`, which cannot write the git folder of a task worktree (real run on the Mac, 2026-12-23: the file was written, `index.lock` was denied, exit 0, no commit). Umwayi commits the work of a codex builder that writes (`cannot_commit_itself`), and the builder prompt says so. A builder that ends in under 60 seconds with no commit gets one fixed line (name, seconds, exit code, exit class, usage limit words); if it also changed nothing it is out of the role draw for four hours. Not proven on Modal: the same run there, and whether `-s workspace-write` is the sandbox that applies in the container.

G-0524: a guide of a platform with no proven plan is a risk: on Modal (runs 15 and 16) a codex, a droid and a vibe guide each wasted a goal id and a round. Proven as guides are only claude-code, muse and opencode (`roleseats.GUIDE_PROVEN`); every other platform takes one guide seat a day and, when its plan is refused, is out as a guide for four hours (`Guide NAME is marked out for 4 hours: its plan was refused (reason WORD).`), and that refused plan is not a goal creation round (at most six per row). Real runs on the Mac, 2026-12-23, one each with the code's own prompt and argv: vibe gave a plan that passed the parser (the Modal `field` refusal was not reproduced: the top object of its answer had a key set other than `tasks`; the log now says how many keys and whether `tasks` is one); codex gave a plan line with one closing brace too many (parse word `json`, refused as unclear; the line now names the parse word); droid ended at once with exit 1 and `usage_limit` (`402 no_active_subscription`, 0 turns): no argv or sandbox cause, an account fact (Modal showed exit 2 and 0 requests, the same shape). Not proven on Modal: any of the three as a guide, and whether the droid sign in there has a plan. If the owner wants droid to plan, a free model pin in agents.yaml may be needed; this was not tried.

## Agent aliases (G-0321), found while building it

### 553. an alias finds an agent by an old name, and only the readers listed here resolve it

These are facts of the code of this change. No real goal run used an alias.

- `agents.find`, `agents.canonical`, the goal run and plan run (`agent_of`), the fix builder rotation, the guide rotation of `goalloop` and `enforce set --agent` resolve an alias. Other readers of a name from an old file (for example a script, `UMWAYI_GUIDES`, `UMWAYI_PANEL_AGENT` or a `projects.json` list) are read through `find` only where the code already calls it. A name read as plain text is not resolved.
- A rule list is matched on the exact name of the run. A run started under an old name is recorded and ruled on under the new name, so a rules file must list the new name. While the old name is also listed, either works.
- Logbook rows, queue rows and goal files are never rewritten. They keep the old name for good.
- The old budget and mode records kept under an old name are not moved. A new record starts under the new name.
- An agents file that holds `aliases` is refused by code from before this change (the key is unknown), so the live file is edited only after this code is deployed.

## Accounts and routes

### 554. What the G-0307, G-0308 and G-0301 fixes do not cover

- The audit log keeps rotated files on disk without end, and a read looks back through the newest eight only. Lines older than that are still on disk and are not returned by `read_audit` or `audit_for`. The rotation count is now the larger of the stored count and the highest rotated file on disk, and a rotation never lands on a file that exists.
- The sign in limiter fails closed (G-0338 point 1, G-0362): a record that cannot be read or has a bad shape is replaced by an empty one, every sign in is refused for five minutes (`SIGNIN_LOCK_S`), and one fixed line goes to the web entry's log (stderr on Modal). Callers with no known source share one bucket of 30 attempts in ten minutes, three times a known source, so one anonymous caller cannot lock out the rest by itself and can still lock out other anonymous callers.
- The last `x-forwarded-for` entry is client controlled when no proxy sits in front of the app. Behind Modal's proxy it is the entry the proxy appended. The first deploy must send one request with a forged header and one without and confirm which value the app reads as the source. That is an owner step, and its result goes in the channel.
- The data rule fails closed for a platform that `units.yaml` does not describe: only claude-code, kiro and opencode (decided before the file listed providers) and platforms with a `providers` entry are let through, and a `free_credits` provider is out. The eleven free routes have no entry. `units.yaml` is the owner's file, so the entries are a proposal in `tests/test_g0307_fixes.py` (`PROPOSED_UNITS`, proved to load). Until the owner adds them, no free route sees a user's text on a root that is not public (a `public: true` root lifts this, owner 2026-12-26), and the allow list `STILL_WITHOUT_UNITS_ENTRY` in that test names them. When an entry is added, its name comes off the list.
- The owner's decision of 2026-12-17 is that every helper signs in to its own command line tool on a free tier subscription, and no API key is used for any helper. The keyed group of free keys in G-0304 is not used and not built.
- The probe child keeps HOME so that a command line tool can read its own sign in. A tool can send what it is given to its provider, and a free route may use it. Free routes stay on public work only, which the data rule above enforces for a user's text on a non public root (a public, open source root lifts it, owner 2026-12-26) and which nothing else enforces.
- The probe reads at most 64 KiB and kills the child's process group at that size or at the time limit. A program that ignores the kill signal is not covered, and a child that moved itself to another process group would survive.
- A probe record carries a hash of its route's table entry and a sum of its own fields, and it counts for 30 days. A hand edit, a record of an older table entry and an old record do not enable a route. The sum is not a signature: there is no secret, so anyone who can write `.umwayi` can recompute it. Cooperative, like the rest.
- Only the owner may write `.umwayi/routes-accepted.txt`. Anyone who can write the `.umwayi` folder can enable a route by writing it, and nothing in the program stops that. The refusal for a wrong platform in `agents.yaml` now names the free routes too.
- The values in `tools/ci_shards.json` for the files added since the last rebalance were measured on one Mac with Python 3.15, one file at a time. CI runners are slower and run the files in shards, so the next rebalance should use the shard reports, not these.

### 555. What the admin self project view does not cover

- The self project page shows private items (every queue row with its notes, the chat with the panel, the goal text) to whoever holds the admin session. They travel over HTTPS and are not written to any public file, but a stolen admin cookie shows them all. The page is admin only and the admin check runs before anything else; the guard is cooperative, not enforced.
- Live means about 10 seconds old. A thread in the self project's slice writes `selfstate.json` every 10 seconds; a file older than 60 seconds reads as "the self build is not running" with its age, and a slice that is stopped shows exactly that. A Volume shows a new file to the web app only after a reload, and shows the web app's inbox line to the slice only after a commit and a reload: the wiring calls them, and none of it has run on Modal.
- The page cannot approve, merge, stop or run anything. It can add a queue task (`queue add --kind task --if-not-open`, title up to 200 characters, no `|`) and talk with the panel; the panel's goal reply is ignored, because the self project's goal is `main-goal.md`, which only the owner changes. Approving, marking merged, stopping, running, answering a queue row, sealing the logbook and merging stay in the command line.
- On Modal the web app cannot run the queue command in the container. It appends a line to an inbox file and the publisher runs the queue's own add command within about 10 seconds; the page shows the result in the state. A full or unreadable inbox is refused with the fixed line.
- The publisher starts only when the variable `UMWAYI_SELF_STATE_DIR` is set on the self project's slice, and the Volume `umwayi-self-state` must be mounted in both the web app and that slice. The web app mounts it; the mount and the variable on the slice function in `deploy/modal_projects.py` are an owner step, because that file is being changed by the Modal deploy pull request.
- The chat of the self project follows the panel's data rule: a helper on a free route never receives the text on a non public root (a public root lifts this, owner 2026-12-26). The page sends only the chat text and the goal text to the panel, never queue rows.
- The pull request list on the page comes from the extras file or a provider the wiring passes, never from a program the publisher starts: a guard allows only ten files to start programs and the owner's token names three. Until the wiring passes a provider, the field reads `gh not available` on Modal.

## Goal runs on Modal (G-0361)

### 563. a refused agent gate names the failed check in one Gate line, and the exit and the cause stay the same

These are facts of the code of this change. No real helper ran with it.

- The start of a goal step that is refused with `agent_cannot_be_gated` now prints one line first: `Gate: agent NAME refused at check "CHECK": DETAIL`. CHECK and DETAIL are the first failed line of `umwayi agent check NAME`.
- The detail is the first line of the check text, passed through the feedback filter (secrets, emails and home paths replaced) and cut at 200 characters. A check that carries a long or private value shows a shortened, scrubbed text.
- A gate that cannot run at all (an agents file that cannot be read, a name that is not in it) prints `Gate: ... could not be checked: REASON` or `Gate: agent NAME is not in agents.yaml ...`.
- A result with no failed line gives the code and says to run `umwayi agent check NAME`.
- The exit code, the cause word and the records are unchanged. Only the printed text is new.

## Security

### 564. Sign in fails closed, tokens carry no git hooks, self view tests

- A corrupt sign in rate record now refuses every sign in for five minutes (`SIGNIN_LOCK_S`, chosen over refusing for as long as the file stays corrupt, because the file is replaced at once and the lock is the only cost). The lock is one small file `signin-lock` next to the record. An unreadable lock file counts as locked. The shared bucket of callers with no known source is 30 attempts in ten minutes, three times a known source, down from 100: one anonymous caller can still lock out the other anonymous callers, and a known source is never touched by it. Behind Modal's proxy every caller has a source, so the bucket is a fallback.
- Git calls that carry `GH_TOKEN` or `GITHUB_TOKEN` also carry `GIT_CONFIG_COUNT=1` with `core.hooksPath=/dev/null` in the environment. The same setting was already in the argument list of every call (`-c core.hooksPath=/dev/null`); the environment copy holds for a caller that builds its own list. Unverified on Modal.
- The self view tests now prove a missing cookie is a 401 and a non admin a 403 on all six routes, each admin read is exactly one audit entry, and a panel helper with no data rule (unset, false or not exactly true) never receives the goal or the chat. The functions of `accountboard` and `accountchat` that `selfview` calls are public (`read_chat`, `check_text` and the rest), so a refactor of either module fails an import, not a silent call.

## Modal deploy security (G-0363)

### 565. the workdir rewrite and the boot failure line say what happened without private values; two owner claims in the docs are marked open

These are facts of the code and docs of this change. Nothing ran on Modal with it.

- The seed prints one line per rewritten `workdir:` of `agents.yaml`: `agents.yaml key workdir was rewritten for agent NAME`. It names the key and the agent, never the path value. An entry with no `name:` line above it shows `(unnamed)`.
- The Boot failure line now scrubs through `umwayi.scribe.scrub_message`, which uses the same patterns as the builder's lines (`clean_line`): key shaped runs, Bearer words, emails, secret-like names with the word after them, and absolute paths. A foreign absolute path (any path, not only `/home`, `/root`, `/Users`) now shows as `<path>`. `clean_line` still drops a line whole; `scrub_message` keeps the rest of the message so the cause stays readable.
- Already built before this change: a dated copy of each replaced seed file under `<home>/.seed-backup/YYYY-MM-DD/` with one line naming the files (PR 518), and the command that undoes the hiding of a replaced file (`git update-index --no-skip-worktree`) in `docs/modal-seed-and-sync.md`. This change adds a test that both stay.
- The docs no longer show a vendor install script piped into a shell. The owner downloads the script, reads it, then runs the vendor's documented command. The Cursor and Grok install lines stay unverified.
- `docs/modal-deploy.md` and `docs/ui-workflow.md` no longer call the Boot first plan self approval (Q-m6) or the Stitch first lane an owner decision. No queue row records the owner's yes, so both read `recommended by the guide, owner decision open`. The queue row Q-0940 records the owner's yes to starting the first goal by itself with approval by the panel, not to the driver approving the plan.
- The owner check test in `tests/test_g0344_guide_points_510.py` builds its rows from the smallest valid row and asserts the line names `2 different owners` and no id.

## Goal run

### 567. A plan context over the size limit is trimmed once before the guide is asked again

- The 200 KB limit is on the files the guide names in a task's context, and it is checked after the plan is read. It was never an assembled prompt of umwayi. The `defines:` lines and the note "a file the task does not list" that `goal show` prints are facts for the judges. They do not count toward the limit, and the note never sends a plan back by itself.
- A context over the limit now loses the entries that the task also lists in its own files, largest first, only while it is over, and never down to nothing. The line `Context: task N was cut from A KB to B KB before the guide was asked (K files left out, the task lists them itself).` says so. A total that still does not fit is refused as before and the guide is asked once more. The limit does not move and no refusal is weakened.
- Unverified: that a builder always reads the files it lists to change, which is the reason a listed file can leave the context. Not run on Modal. A plan that names large files nobody lists to change is still refused and asked again.

### 569. A plan refused for one task's shape names the task and the rule

A plan that is refused because one task broke a shape rule (`type`, `field`, `goal`, `checks` or `files` of `goalpacket.SHAPE_RULES`) now keeps `{"task": N, "rule": WORD}` in the goal file, and `goal show`, `goal status` and the refusal line print `WORD: task N, rule WORD (the rule in plain words)`. The plan's text is never stored. A refusal from a plan with no task number (the whole plan: count, total minutes, depth) still shows only its word, and so does a wrong task `size`, whose plain word `refused (size)` is pinned by `tests/goal/test_goal_words.py`. The rule text says "one sentence" for a goal or check, which is the second sentence test of the packet reader and not a grammar check. This task was planned by umwayi itself on Modal (goal G-M0004) and built by a fork at the owner's word; unverified on Modal.

The merge commit finder (pull request 541) reads the local `main` history only and looks for exactly one commit whose subject ends literally with `(#N)`. It returns nothing when two commits match, when the subject merely contains `(#N)` earlier, when the commit is only on another branch, or when it has not reached the local repository. It does not fetch, verify a squash merge or read GitHub, and every git read is capped by the module output limit.

Review G-0363 of pull request 541 (G-0474 answers it). Where the 624 of 772 UU went is not shown by any file on the Mac: the goal run was on Modal, and the Mac copy of the goal files stops at G-0330. What the code keeps is the spend of each task in `spent_uu` (all roles together), the measured spend of the builder, the tester and the check in `measured_uu` (now printed by `goal report` as `Spent per role`), the planning run in `plan_spent_uu`, and the cap of each run in the `started` event. The spend of one run, of the guide's judging, of a retry and of a panel vote is not kept, so a table of planning, build, test, guide, retries and votes cannot be made from the record; the first run on Modal that has `measured_uu` for G-M0011 is the first real split. The builder's own commit of 541 touched no file under `tools/`; the three lists `tools/ci_shards.json`, `tools/ci_map.json` and `tools/ci_map_table.md` were written by the supervisor in the commit "regenerate generated files after merging main", with `python -m tools.ci_shards assign-missing` and the map regenerate commands named in `tools/generated_files.json` (`goalrun.regenerate_tests` runs them after a tests_missing fix, `tools/merge_main` after a merge of main), not by hand. Those three lists are not on the owner stop list: `panel.CI_LISTS` skips them in `never_delegated` and `panel.classify` counts them as tests, so a goal made pull request that only adds a test file and its assign-missing entry is a tests pull request that may merge on green; 541 was an owner stop only because it changed `umwayi/goalgit.py`, and every goal made body says `Owner stop: yes`. A check of the pull request body is now its last line: a stored check that holds a line break had its lines joined by one sentence, and the body of 541 as it stands now shows check 2 whole, so the splice could not be reproduced from the code; the plan reader refuses a check with a line break or a second sentence, so the rules line must have come in the guide's own check text or a body since edited. The story prompt and the code agree since 2026-12-25: the owner chose analogies back, so the prompt asks for one analogy sentence and a marker is no longer refused (`docs/stories-in-the-gui.md` also asks for an analogy). `merge_commit` in `umwayi/goalgit.py` has no caller yet; the `merge_commit` name in `umwayi/goalcombine.py` is a git command template key, and `panelstep.merge_commit` in `deploy/panelstep.py` is another function that `deploy/driver.py` calls.

## The CI shard remeasure test

### 571. What the remeasure test does not cover

`python -m tools.ci_shards balance --times FILE` gives a file missing from FILE 1.0 seconds; it does not read the old assignment. When `times` omits a file that no report measured, a caller must carry that file's old seconds into FILE before `balance` to keep them, as `tests/test_ci_shards_remeasure.py` does. The new test does not run real shard reports or measure real times; its reports and numbers are synthetic. It also does not change the shard runner, the verify command, or the real assignment file.

## Goal shadow scenario helper (G-M0090)

### 572. The scenario helper reads test-world files by simple text patterns

- `person_needed` reads `queue.md` with a line pattern for a row id, the word decision, and no closed or answered word. It does not use the queue parser.
- It reads `rules.yaml` by splitting rule blocks on `- id:` and looking for an ask verdict and a matcher type containing publish or merge. It does not ask the real rules engine or evaluate other matcher fields.
- It inspects the scripted builder, tester and check steps in `scripts.json` rather than the output or exit code of a real goal run. It is a test-world helper, not a live monitor.

## Gap rows

### 574. The wait cycle check reads only the wait record, so a goal whose waits were never recorded keeps its row

A held gap row is closed with `gap_wait_cycle` only when the gap cap is full and every kept task of the goal the row names has a recorded wait for a free gap row (`gap-waits.json`) and is failed or needs the owner. A task that waits but was never taken by the panel has no record, so its row stays open until the older rules (rounds used, no progress, stopped goals) close it. A row whose goal is gone is also left to those rules.

## Goal orchestration (W9), the logbook entries of umwayi goal

### 575. A plan refusal word that is new and outside the shape-rule table still cannot be written to its record

The word pattern of a plan refusal entry (`_WORD_RX` in umwayi/goalstate.py) is the plain shape of three to twelve
lowercase letters plus the fixed words of goalpacket.SHAPE_RULES. That covers every word the plan checker and the
planning run hand over today, including the underscore words no_research, prior_art_missing and check_module_missing.
But a refusal word introduced later outside that table, for example a new underscore word named only in
umwayi/goalrun.py, would again fail the entry write with the same error as before this change. The fix then is to put
the word in the table it belongs to, not to widen the pattern again. As before, any invented plain word of three to
twelve letters is still accepted, because that open shape was kept so old entries and tests keep reading.

## Shadow mode

### 576. The one read-only retry covers only No blocks of action type tool_bash or tool_shell

The one fix try with the allowed form (the Read and Grep tools) applies when a No rule refused a read-only shell call of action type tool_bash or tool_shell, not a chain rule. A No block of another shell type, such as Kiro's tool_execute_bash, still parks the task as needs owner (ask) exactly as before, because the allowed form of goalfix.block_form names the Read and Grep tools only for tool_bash and tool_shell. A second refusal parks the task only when it is the same call, the same fixed words; a different refused call keeps the ordinary counted fix-try path.

### 578. The generated docs and the CI map stay stale until a separate regenerate commit runs

This task adds tests/test_enforce_audit_planned.py and two docs-parts files, and none of the generated files. Until a separate regenerate commit runs, tests/test_ci_map.py fails because the new test file has no entry in tools/ci_map.json and is in no shard of tools/ci_shards.json, and the generated-docs check of tests/test_docs.py fails because docs/status-log.md and docs/KNOWN-LIMITS.md do not yet hold the new parts and the limits part has no number yet. The rebuild runs python -m tools.ci_map update, python -m tools.ci_shards assign-missing and the goal docs build, which also writes the number into the limits part. The builder may not change those files: tools/ is watched and the generated docs are protected in this task. The goal run's own merge step makes the regenerate commit, as it did for G-M0196.

### 579. A queue row alone cannot reach a merged task in one unattended loop run

While the unattended scenario test ran, the loop took the seeded queue row in its goal creation lane and planned a goal from it. That plan then waits for an approval, and the loop never approves a plan by itself: `umwayi goal approve` needs a terminal on standard input and output, or the panel's own yes through the rules. So in a fully unattended run a queue row cannot reach a merged task by itself; the goal it makes stops at the waiting plan. The test therefore creates the goal and its one queued task through the goal commands and keeps the seeded row as the scene of the unattended run, where the loop does take the row and plan from it.

## auditor-row-title

### 577. Audit rows show one cause or reason for each failed task

The audit row shows one value per failed task: its cause when one is recorded, otherwise its recorded reason. It does not print both values when both are present, and it lists at most four failed tasks per goal before the rest are left out of the title.
