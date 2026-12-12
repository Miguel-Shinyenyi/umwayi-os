# Requirements: umwayi-os

umwayi-os is an AI operating system for one person and their AI helpers. It keeps memory, enforces rules before an AI helper acts, tracks a queue of tasks and decisions, archives moved text with a fingerprint, and writes a logbook of every change.

It is built in layers. Each layer works alone and is tested before the next starts. Layers 1 to 8 are built (PRs 1 to 8, then hardening in PR 9). Layer 9 is built (PRs 11 and 12). A Layer 5 addendum on logbook crash safety (found Nov 9 behind a flaky test, PR 25) was approved on Nov 9 and is planned for Nov 10 to Nov 11. Layer 10 is built up to part 7c-1; parts 7c-2 and 7c-3 are planned for Nov 12 to Nov 13. Layer 11 (scheduled runs through systemd user timers; approved) is built now (PR 31), moved up from Nov 14 to Nov 15. Each is built only after the owner approves its requirements, design and tasks. The logbook hash chain is planned for Nov 16, the budget governor for Nov 17 to Nov 22, and the whole-system test and security scan for Nov 23 to Nov 26, after the governor. Layer 12 (a web interface, the view: a calm 3D hillside with eleven stations that shows counts from a read only snapshot, and an owner checks panel) is in scope before Dec 3 since Nov 10; its spec is in the UI.0 pull request and waits for the owner's approval. The schedule to Dec 3 is in tasks.md.

## Glossary

- **Owner**: the one person who uses umwayi-os.
- **AI helper**: a program or model that acts for the owner. It is always draft only.
- **Answer**: one of Yes, No, Ask me first.
- **Action**: a JSON object that describes what an AI helper wants to do.
- **Root**: the folder that holds `umwayi.json`, `rules.yaml`, `queue.md` and `LOGBOOK.md`.
- **Platform**: an AI tool the owner uses that can run a hook before it acts, for example Claude Code or Kiro.
- **Adapter**: a thin program that sits between a platform's hook and `umwayi check` (layer 9).

## Cross-cutting requirements

- CC-1 Fail closed. Unknown, missing, malformed or ambiguous input gives Ask me first, or a clear error that changes nothing.
- CC-2 Every layer has automated tests.
- CC-3 CI runs the tests on every pull request.
- CC-4 Layers 1 to 5 make no network calls.
- CC-5 The repo holds no secrets, and the tool never prints secrets.
- CC-6 AI helpers never hold bank or card credentials and never move money.
- CC-7 Python with the standard library first. The core `umwayi` package stays standard library only. Third party packages are allowed only in adapter packages (layers 9 and 10), pinned and listed in that package's README.
- CC-8 There is one command line entry point named `umwayi`.
- CC-9 User text uses the words: rules, queue, archive, logbook, AI helper, Yes, No, Ask me first.
- CC-10 Docs contain no em dashes.
- CC-11 Work happens on feature branches with pull requests. Nothing is pushed to main.
- CC-12 Exit codes are the same in every command: 0 Yes or done, 1 a refusal that changed nothing, 2 No, 3 Ask me first, 64 a usage or config error. An unexpected error exits 2, never 0, 1 or 3, and does not print its message.

## Layer 1: Memory

User story: as the owner, I want my context kept as plain files and loaded as one bundle, so an AI helper starts every session with the right context and never sees private material.

Acceptance criteria:

1. Memory is a folder of plain text files: a master context file, a `projects/` folder and a `journal/` folder.
2. A loader reads these files into one context bundle in a stable order: master context, then projects, then journal, each sorted by path.
3. A config file (`umwayi.json`) lists private paths. A private path is a file, a folder or a glob.
4. A file under a private path is never put in the bundle, and its name is never printed.
5. If the config file is missing or invalid, the loader stops with an error and produces no bundle.
6. Symbolic links are never followed.
7. Files that are not valid UTF-8 text are skipped and counted, never partly read.
8. `umwayi memory bundle` prints the bundle as text or JSON.

## Layer 2: Rules

User story: as the owner, I want rules checked before an AI helper acts, so risky actions are stopped or sent to me.

Acceptance criteria:

1. Rules live in `rules.yaml`. Each rule has an id, a title and text. A rule may have a cause and matchers. Each rule also has a verdict (yes, no or ask), because a check must return an answer.
2. `umwayi check` takes an action as JSON and returns Yes, No or Ask me first, with the rule id and the reason.
3. Exit codes: 0 for Yes, 2 for No, 3 for Ask me first.
4. No matching rule gives Ask me first.
5. A missing, unreadable or broken `rules.yaml` gives Ask me first.
6. Invalid action JSON, an action that is not an object, or an action with duplicate keys gives Ask me first.
7. When several rules match, No beats Ask me first, and Ask me first beats Yes.
8. A rule without matchers never matches. It is documentation only.
9. Usage errors never use exit codes 0, 2 or 3 as a rules answer.

## Layer 3: Queue

User story: as the owner, I want one list of tasks and decisions, so I see what waits for me.

Acceptance criteria:

1. `queue.md` holds tasks and decisions as rows with an id, a kind, a title, a status, a recommendation, an answer and the date answered.
2. `umwayi queue list`, `add`, `answer`, `close` and `migrate` work on that file.
3. `answer` needs answer text, with the same limits as a recommendation. An open row has an empty answer, an answered row has an answer, a closed row keeps what it had.
4. `close` works on open and answered rows.
5. Ids are never reused, even if a row is removed by hand. `add` uses one more than the highest id in `queue.md` and in the logbook, and refuses if the logbook cannot be read.
6. Every change writes an entry to the logbook.
7. A malformed `queue.md` stops the command with an error and changes nothing. The old six column layout is refused with a message that names `umwayi queue migrate`.

## Layer 4: Archive

User story: as the owner, I want to move old text out of a file without losing it, so files stay short and nothing is lost.

Acceptance criteria:

1. `umwayi archive move` takes a source file, a line range or a start and end marker, and a required reason. It cuts that exact block out of the file and writes it to its own file in `archive/`.
2. `archive/INDEX.md` is a plain Markdown table with id, source file, date moved, reason, word count and the SHA-256 fingerprint of the exact bytes of the archive file.
3. The source file keeps one pointer line with the id and the archive path.
4. Ids look like A-0001 and are never reused: one more than the highest id in the index and in the logbook. If the logbook cannot be read, `move` refuses.
5. `move` refuses and changes nothing if the source is missing, is a symbolic link, is a private path from `umwayi.json`, the range is empty or outside the file, the markers are missing or appear twice, or the reason is empty.
6. The source, the archive file and the index all change or none do. A failed logbook write undoes the move.
7. Every move writes one logbook entry with date, source, what was added, what was checked and what was not done.
8. `umwayi archive verify` recomputes every SHA-256 fingerprint and reports each id as ok, changed, missing or not in the index. It exits 0 only when all are ok, otherwise 1. It never changes a file.
9. A malformed index is an error with a clear message and no change.
10. The output of `move` says which command would put the block back. That command is not built yet.

## Layer 5: Logbook

User story: as the owner, I want a record of every change, so I can trust and audit the system.

Acceptance criteria:

1. `LOGBOOK.md` is append only. The tool never edits earlier lines.
2. Each entry has a date, a source, what was added, what was checked and what was not done.
3. Layers 2 to 4 write entries through one shared checked append.
4. After every append, the SHA-256 of the whole logbook is recorded in `.umwayi/logbook.sha256`. Before every append it is recomputed, and the append is refused with a clear message if it does not match.
5. An existing logbook without a record is refused until the owner runs `umwayi logbook seal`, which records the current hash and writes an entry that says it was sealed and by whom. Nothing is sealed automatically.
6. `umwayi logbook verify` parses every entry and reports each problem with a line number, never the line text: a partial or broken entry, a missing field, an entry not in the format, text outside the header and entries. It exits 0 only when the format is valid and the recorded hash matches, otherwise 1. It never changes a file.
7. Entry dates are real dates and never go backwards. A backwards date is a verify problem and an append refusal.
8. `umwayi check` appends one entry per check with the rule id and answer. It never writes the action JSON, only its type if that is a short plain string, and for a shell call that gets No or Ask me first the first word of its command (for example `git` or `curl`, else `other`), never the whole command or any argument (W55b). If the entry cannot be written, a No stays No (exit 2), a Yes becomes Ask me first (exit 3), and the reason says why. `--no-log` skips the entry for a dry run and says nothing was logged.
9. A lock file stops two appends from interleaving. A held lock gives a clear message.

### Logbook hash chain (addendum, approved by the owner on Nov 9, tasks.md C.0; planned Nov 16, built early on Nov 7 in PR 32, tasks C.1 to C.4)

User story: as the owner, I want each logbook entry tied to the one before it, so an edit anywhere in the record is found and named, and so I can prove later what the logbook held on a given day.

Acceptance criteria:

1. **A Chain line on every new entry.** After the chain is started, every new entry ends with a fifth field `- Chain: HEX`, where HEX is the lowercase SHA-256 of the previous Chain value, one newline, and the entry text (from its `## DATE` heading through its `- Not done:` line, each line ending in a newline; the Chain line itself excluded).
2. **The start of the chain.** The first chained entry uses, as its previous value, the SHA-256 of the whole file at seal time, that is, of the exact bytes of `LOGBOOK.md` before that entry was appended. It is the entry written by `umwayi logbook seal`; on a logbook that is already sealed and intact, `umwayi logbook seal --chain --by NAME`, allowed once (approved answer C-Q1). Nothing starts the chain on its own.
3. **Old entries stay unchained.** Entries before the first chained entry keep their four fields and are not rewritten. After the first chained entry, an entry without a Chain line is a verify problem and an append refusal.
4. **The whole-file hash stays.** `.umwayi/logbook.sha256` and its checks (Layer 5, items 4 and 5) stay as they are. The chain is an extra check, not a replacement.
5. **Verify names the first broken entry.** `umwayi logbook verify` recomputes the chain and reports the first entry whose Chain value does not match, by its entry number and line number, never by its text. It never prints a logbook line, a Chain value of a broken entry, or the field values. Exit codes stay as in Layer 5 item 6.
6. **An outside anchor.** `umwayi logbook anchor` prints the newest Chain value and the number of chained entries, and changes nothing. `umwayi logbook verify --anchor VALUE` also fails when the chain is shorter than the anchored point, or when the Chain value at that point differs from VALUE (so a rewritten or truncated chain is found against a copy kept elsewhere). An anchor is `COUNT:HEX`.
7. **A broken chain stops everything that writes.** While the chain does not verify, every append is refused and every agent start is refused with exit 2 and one clear message on stderr (the logbook cannot be written, so nothing is logged). The kill switch still works. The checks of Layer 5 run first; the chain check is part of the same checked append and of `logbook.check_writable`.
8. **Said plainly in KNOWN-LIMITS:** without an outside anchor, anyone who can write the files can rewrite the whole chain and the hash record together, and verify cannot tell. The owner anchors weekly and before each submission, in two places: the sync log of the hub repository, and the Kiro Notion page. umwayi prints the anchor; it never writes to either place.
9. **Tests,** as for every layer: real child processes; a planted edit in an old entry, in the newest entry, a deleted entry, a reordered pair, a truncated tail, a missing Chain line after the start, a Chain line on an old entry, a whole chain rewritten consistently (found only with `--anchor`), a wrong anchor, a shorter chain than the anchor; no logbook text in any output; planted faults and mutation checks with the counts in the pull request.

### Logbook crash safety (addendum, approved by the owner on Nov 9, tasks.md L5.0; built Nov 10 in PR 27, tasks L5.1 to L5.5)

User story: as the owner, I want a logbook write that is stopped half way (a signal, a kill, a power cut) never to leave a logbook that refuses every later write or looks like a hand edit, while a real hand edit is still refused.

Found Nov 9, behind the flaky Ctrl-C and SIGHUP test (PR 25): `umwayi agent run` stops the agent's process group, and the hook's `umwayi check` in that group can die between appending its entry and recording the new hash. The logbook is then one entry ahead of its record and `.umwayi/logbook.lock` stays, so every later write and every agent start is refused until the owner deletes the lock and seals. Design: Layer 5, "Crash safety".

Acceptance criteria:

1. **An intent before the append.** Before the first byte is appended, the writer records its intent in `.umwayi/logbook.pending`: the record value it started from, the hash and length of the whole file before, the hash and length after, the exact entry bytes, and its own PID and start time (for messages). The intent is written whole (temporary file, fsync, rename, folder fsync). Then the entry is appended and fsynced, the record written (fsync, folder fsync), and the intent removed.
2. **The record only for the intended bytes.** After the append, the record is written only when the whole file hashes to the intended value. Otherwise nothing is recorded, the intent stays and the logbook is refused as tampered. (Today the record takes whatever the file holds after the append; approved answer L-Q5.)
3. **Recovery only for two exact states, only when no writer is running.** With an intent present and the lock held by the recovering process: the file is exactly the intended result (the write completed: its record is finished) or exactly the state before (the write never happened: the intent is dropped). The record must be the one the intent started from (or, for a completed write, the intended one), and the resulting file must pass the format and hash chain checks. Every other state is a tamper refusal, exactly like a hand edit: every append is refused, every agent start and a running agent stop with exit 2, `verify` exits 1. Nothing else is ever accepted automatically; `umwayi logbook seal` stays the only way to accept it.
4. **One entry per recovery.** Each recovery writes one entry, source `umwayi logbook recover`, naming the state (completed or not written), the dead writer by PID and start time, and what was checked; never a logbook line or the intent's entry bytes. The recovery and its entry are one write with its own intent, so a recovery that is itself stopped half way is resumed by the same rules and still leaves exactly one recovery entry.
5. **No stale lock.** A lock left by a writer that has died never blocks the next writer, and a lock held by a running writer is never taken over. `fcntl.flock` on `.umwayi/logbook.lock`, which the kernel releases when the process dies, as `.umwayi/run.lock` already does (approved answer L-Q1; PID plus start time was not chosen). The busy message no longer tells the owner to delete the lock file.
6. **Signals do not cut a write.** SIGTERM, SIGHUP, SIGINT and SIGQUIT received from writing the intent to removing it are held off and delivered once afterwards, in every umwayi process, including those with more than one thread and those with umwayi's own handlers (agent run, agent chat): they are blocked in the writing thread and their Python handlers are deferred for the same span (approved answer L-Q2). A logbook write from a thread other than the main thread is refused. SIGKILL and a power cut cannot be held off; item 3 covers them.
7. **With the hash chain.** The intended hash covers the whole new entry, Chain line included. Recovery of a completed write checks the chain before it records anything, and the recovery entry is chained like any entry. Crash safety is built first (Nov 10 to Nov 11); the chain (Nov 16) adds its checks to the new write.
8. **check_writable, readers and verify.** `logbook.check_writable` recovers like a write (it holds the same lock), so a running agent is not stopped by an interrupted write that can be recovered. Readers that take no lock (`read_checked`, `verify`) read the two exact states of item 3 as consistent while an intent is present, and write nothing; `verify` prints it as information (approved answer L-Q4).
9. **A torn tail.** A file that holds the state before plus only part of the intended entry (a power cut during the append) is refused with its own message, never accepted automatically. `umwayi logbook recover --torn-tail --by NAME` cuts the file back to the recorded length, only when the extra bytes are exactly a prefix of the intent's entry, and writes one entry that says so (approved answer L-Q3).
10. **Durable on a power cut.** Every rename and removal of the record and the intent is followed by an fsync of `.umwayi/`, and creating `LOGBOOK.md` by an fsync of the root folder.
11. **Said plainly in KNOWN-LIMITS:** the intent sits next to the record, so whoever can forge the record can forge an intent (no new weakness beyond KNOWN-LIMITS 3); durability depends on the disk honouring fsync; a torn tail needs the owner; the lock works on local file systems only, and deleting it by hand during a write can still let two writes overlap; a SIGKILL between a queue or archive change and its entry leaves the change without an entry (as today).
12. **Tests,** as for every layer: real child processes; each signal during a held write; SIGKILL at each step; a simulated power cut; every other mismatch still refused; a hand edit while a dead writer's intent is present still refused; the recovery entry present once; the original defect end to end; planted faults and mutation checks with the counts in the pull request.

## Layer 6: Automation

User story: as the owner, I want the layers to run on a schedule, so routine work happens without me.

Acceptance criteria:

1. `umwayi run JOBFILE` runs one job from a jobs file read with the existing YAML reader. A job has a name, a command word from a fixed allow list inside umwayi (report, check, queue-list) and a minimum gap in days between runs. There are no shell strings and no arbitrary commands.
2. Every run asks `umwayi check` first. No stops the job with exit 2, Ask me first with exit 3.
3. Every run adds one logbook entry through the checked append. If the logbook cannot be written, the job does not run.
4. A run before the minimum gap has passed is refused.
5. `umwayi report --since DATE` reads git history through one fixed git log command with no network, and writes a new numbered draft under drafts/. It never overwrites a file. It counts commits per day and lists subjects, with no author emails.
6. `umwayi publish-draft DRAFT` copies a draft to outbox/ as text for the owner to post by hand. It never pushes, never uses the network and never runs git write commands. The starter rules make publishing Ask me first.
7. The README shows a cron line. umwayi installs no schedule.
8. Exit codes: 0 Yes or done, 2 No, 3 Ask me first, 64 usage error, 1 for a refusal that changed nothing.

## Layer 7: Helpers

User story: as the owner, I want AI helpers that prepare work for me, so I only approve.

Acceptance criteria:

1. One helper base is used by every helper. Each action a helper wants to take goes through the same check as `umwayi check`.
2. No stops the helper with exit 2. Ask me first stops it with exit 3 and adds a queue item of kind decision for the owner. Only Yes continues.
3. Every step adds one logbook entry through the checked append.
4. A helper can never set an approval. Helper code does not accept, build or pass `--approved-by`.
5. A broken or missing rules file means no helper runs.
6. Steward (`umwayi steward`) reads queue.md and the logbook, then writes one proposal under drafts/ with open items, items waiting longer than a set number of days, and suggested next tasks. It never edits the queue, never answers an item and never runs other commands.
7. The social helper (`umwayi social draft ARTICLE_FILE`) reads one local article and writes numbered post drafts under drafts/, one per channel name in the `social_channels` allow list in umwayi.json. It uses fixed templates only (no model call, no network). Each post is short and plain, with no hashtags and no em dashes, and has a link line from the article front matter. It never posts. Publishing stays `umwayi publish-draft`, which is Ask me first.
8. The starter rules make helper reads and drafts Yes and any post, send or publish action from a helper No.
9. Helpers write no file outside drafts/, except their logbook entries and, for Ask me first, the queue item.

## Layer 8: Workflows

User story: as the owner, I want named workflows that AI helpers run as drafts, with one switch that stops everything.

Acceptance criteria:

1. A workflow is a file `workflows/NAME.yaml` read with the existing YAML reader, with a name and ordered steps. Each step is one command word from a fixed allow list inside umwayi (report, steward, social-draft, queue-list, check) with fixed arguments. There are no shell strings and no arbitrary commands.
2. `umwayi workflow validate NAME` reports every problem with a line number and exits 64 on a bad file.
3. `umwayi workflow run NAME` runs the steps in order. The content loop is collect (queue-list), brief (steward), draft (social-draft from one article path set in the file) and approve.
4. The approve step never approves anything. It adds a queue item of kind decision listing the drafts and stops the workflow with exit 3 until the owner answers. Publishing stays `umwayi publish-draft`, which is Ask me first.
5. Every step goes through the helper base and the rules. No stops with exit 2, Ask me first with exit 3. Each step adds one logbook entry. A failed logbook stops the run.
6. A workflow cannot set an approval: the file has no such key and the commands have no `--approved-by`.
7. The kill switch `.umwayi/KILL` (`umwayi kill on`, `umwayi kill off`, `umwayi kill status`) makes every AI helper, job and workflow stop before doing anything, with exit 3 and one logbook entry. A state of the kill file that cannot be read fails closed (stop).
8. Workflows write no file outside drafts/, except the queue and the logbook.

## Layer 9: Adapters

Status: built. Part 1 (the notes, the shared code, the Claude Code adapter) in PR 11; part 2 (the Kiro adapter, the generic stdin and stdout adapter, the kill switch in all adapters) in PR 12. Planned for Nov 8 to Nov 9. The whole-system test with the adapters was added in PR 36 and the starter rules in the repo rules.yaml in PR 43.

User story: as the owner, I want the AI platforms I already use to ask umwayi before they act, so the same rules, queue and logbook cover them, and a broken adapter never lets an action through.

Acceptance criteria:

1. There is one thin adapter per platform. It turns the platform's hook input into `umwayi check` input, and turns the answer back into the platform's allow, deny or ask.
2. Targets, in this order: Claude Code PreToolUse hooks, Kiro hooks, and a generic stdin and stdout adapter.
3. Before any adapter is built, the official Claude Code hook documentation and the Kiro hook actions and hook types pages are read, and what they say about input fields, output format and which exit code blocks is written down with links.
4. Yes passes (allow). No blocks (deny).
5. Ask me first maps to the platform's ask where the platform has one. Where it does not, it maps to deny plus one queue item of kind decision for the owner.
6. A missing or broken rules file blocks.
7. Every adapter catches every error and blocks (exit 2, or deny). On Claude Code exit 1 blocks nothing, so an adapter never exits 1, and a crash never looks like allow.
8. Adapter packages may use third party packages, pinned and listed in their own README. The core `umwayi` package stays standard library only.
9. Each adapter has tests: No blocks, Ask me first asks or denies, Yes passes, a broken rules file blocks, a crash blocks.
10. Every check an adapter makes goes through `umwayi check`, so it writes one logbook entry like any other check.
11. While the kill switch is on, or its state cannot be read, every adapter denies every action (owner decision, 9.12). The logbook entry says the kill switch gave No.
12. The umwayi root is given on the adapter's command line (`--root`), never taken from the hook input.
13. Where Ask me first becomes a queue item, a repeated call adds no second item while the first is open (same kind, same title).
14. The generic adapter reads `{"tool_name", "tool_input"}` on stdin, writes one JSON line `{"decision", "reason"}` on stdout, and exits 0 for allow, 2 for deny, 3 for ask (or deny plus a queue item with `--no-ask`). The platform name comes from its command line only.
15. No adapter creates or changes a platform settings or hook file (`.claude`, `.kiro/hooks`); its README shows the snippet the owner adds.

## Layer 10: Own command line and chat

Status: approved by the owner on Nov 8 (tasks.md 10.0), with every open question answered as proposed. Parts 1 and 2 are built in PR 14: 10.R2 (agents.yaml), 10.R1.3 to 10.R1.5 (`list`, `check`, `validate`), 10.R5.1 and 10.R5.7 (argument lists), 10.R6 (gate checks). Part 3 is built in PR 15: `umwayi agent run` for Claude Code (10.R1.1, 10.R3, 10.R4, 10.R5.2, 10.R5.8, 10.R5.9, 10.R8 for run). Part 4 is built in PR 16: `umwayi agent run` for Kiro (10.R5.4, 10.R6.2 before every Kiro start). Part 5 is built in PR 17: `umwayi agent chat` with transport cli for Claude Code and Kiro (10.R1.2, 10.R5.3, 10.R5.5, 10.R7.1). Part 6 is built in PR 18: ACP chat for Kiro (10.R5.6, 10.R7.2 to 10.R7.7), in `umwayi/acp.py`. All six parts of layer 10 are built. Still open: the KNOWN-LIMITS items that first real runs may settle (10.20) and the whole-system test with a real run of each platform (10.21, Nov 23 to Nov 26). Part 7, Claude Code over ACP (10.R11), was approved by the owner on Nov 8 (tasks.md 10.22), with every open question answered as proposed. Part 7a is built in PR 20: 10.R11.1 (agents.yaml), 10.R11.6 (the gate checks, in `umwayi agent check`), 10.R11.7 (`adapters/claude_acp/`), 10.R11.8 (sign-in by exit code) and 10.R11.9 (the environment allow list). Part 7b is built in PR 21: the chat itself, 10.R11.2 to 10.R11.5 (the start steps, the inline settings and the canary, refused with exit 2 when the canary is not seen), 10.R11.10 (session/new with `_meta` and session/set_mode `default`) and 10.R11.11 (the stop of the process group and every seen descendant). 10.29 (the whole chat end to end with the fake) and 10.30 (the planted faults of part 7) are done in PR 29. Still open: the owner's first real run (10.31: its docs are written in PR 29; the run itself is not done, steps and a results table in `adapters/NOTES-layer10.md`, "The owner's first real run (10.31)"). Part 7c (10.R12, subscription first) was approved on Nov 9 (tasks.md 10.32); part 7c-1 is built in PR 23: the login check for every Claude Code start (10.R12.2 to 10.R12.5, 10.R12.11), the credential names removed for `agent run` and the cli chat (10.R12.6) and `forceLoginMethod` (10.R12.7). Part 7c-2 is built in PR 28: `umwayi agent login` (10.R12.9) and Kiro subscription first (10.R12.13). Part 7c-3 is built in PR 29: the ACP watch (10.R12.8). Still open: the owner's real checks folded into 10.31. Part 8, OpenCode over ACP (10.R13), and Muse Spark Open as an OpenCode model (10.R14) are specified on Nov 11 (tasks.md 10.41 and 10.40) and wait for the owner's approval; nothing of them is built. What the platform docs say, with links and the date read: `adapters/NOTES-layer10.md`.

User story: as the owner, I want one front door that starts any of my AI agents, so the queue, rules and logbook are always in front of them, and an agent umwayi cannot put a gate in front of is never started.

Items marked "proposed" depended on an open question in design.md (layer 10); the owner accepted every one as proposed on Nov 8.

Words used below: an **agent** is an AI platform's own program (`claude`, `kiro-cli`) started by umwayi; the **gate** is the layer 9 adapter hook for that platform; **gated** means umwayi has confirmed, before it starts the agent, that every tool call the agent makes goes through the gate.

### 10.R1 One front door

The owner starts every agent the same way: `umwayi agent run NAME` for one task, `umwayi agent chat NAME` for a conversation. `umwayi agent list` and `umwayi agent check NAME` show what is defined and whether it can be gated, without starting anything.

Acceptance criteria:

1. `umwayi agent run NAME` (with `--prompt TEXT`, `--prompt-file PATH`, or the prompt on stdin with `-`) starts the agent named NAME once, waits for it, and exits.
2. `umwayi agent chat NAME` starts the agent for a conversation with the owner on the terminal and exits when the conversation ends.
3. `umwayi agent list` prints every agent in agents.yaml with its platform and transport, and starts nothing.
4. `umwayi agent check NAME` runs every check that `run` and `chat` run before a start (10.R4, 10.R6), prints each result, and starts nothing. It exits 0 only if the agent can be gated.
5. `umwayi agent validate` reads agents.yaml, prints every problem with its line number and exits 64, or prints `ok` and exits 0.
6. Every subcommand takes `--root DIR` like the rest of umwayi; the agents file is `agents.yaml` in the root unless `--agents PATH` is given.
7. The front door starts agents only through their own command line or ACP (10.R5). It contains no model client: it opens no network connection, holds no model key, and imports no network module.

### 10.R2 Agent definitions in agents.yaml

Acceptance criteria:

1. agents.yaml is read with `umwayi/miniyaml.py`, the same strict reader as rules.yaml. Tabs, anchors, flow mappings and every other construct miniyaml rejects are errors.
2. The file has one top key, `agents`, a list. Each agent has exactly these keys, and no other key is accepted: `name` (required), `platform` (required), `command` (required), `transport` (optional, default `cli`), `workdir` (required), `kiro_agent`, `trust_tools`, `max_turns`, `timeout_minutes` (all optional).
3. `name` is 1 to 32 characters, a lowercase letter then lowercase letters, digits and `-`, and unique in the file.
4. `platform` is one of a fixed list in the code: `claude-code` or `kiro`. Any other value is an error, so an unknown platform is never started.
5. `command` is one word from a fixed allow list per platform in the code: `claude` for `claude-code`, `kiro-cli` for `kiro`. A path, a word with a space, a shell character, or any other word is an error. There is no field for free command line arguments, and no shell string anywhere.
6. `transport` is `cli` or `acp`. `acp` is accepted only for `kiro` (10.R5).
7. `workdir` is an absolute path to an existing folder with no `..` part. It must not be the umwayi root, inside it, or contain it (proposed, design open question 5).
8. `kiro_agent` (only for `kiro`, and not with `transport: acp`) is 1 to 64 letters, digits, `_` or `-`. `trust_tools` (only for `kiro`, `run`) is a list of tool IDs, each from a fixed list in the code of the built-in IDs the Kiro docs name. `max_turns` (only for `claude-code`) is a whole number from 1 to 200. `timeout_minutes` is a whole number from 1 to 720, default 30.
9. A missing, unreadable or invalid agents.yaml makes every `agent` subcommand except `validate` exit 64 and start nothing. Error messages carry a line number but never the text of the line.

### 10.R3 Rules, queue and logbook in front of every start

Acceptance criteria:

1. Before any check of the platform, the front door asks the rules with the action `{"type": "agent_run", "agent": NAME, "platform": P, "mode": "run"|"chat", "transport": "cli"|"acp"}`, through the same check as `umwayi check`, with one logbook entry.
2. Yes goes on. No stops with exit 2. Ask me first stops with exit 3 and adds one queue item of kind decision, `Start agent NAME (MODE)?`, unless an open item with that title already exists (proposed, design open question 2). Answering the item does not start the agent; the owner adds a Yes rule for that. A broken rules.yaml gives Ask me first, as everywhere.
3. Every start adds one logbook entry naming the agent, the platform, the transport and the full path of the command it ran. Every end adds one entry with the agent's exit code and how long it ran. Every refusal (10.R6) adds one entry with the reason. The prompt and the conversation are never written to the logbook.
4. If the logbook cannot be written, nothing is started (exit 2), as for helpers and workflows.
5. While the agent runs, every tool call it makes goes through its layer 9 adapter (`adapters/claude_code/hook.py` or `adapters/kiro/hook.py`) with `--root` set to the same root, so it is checked by the rules and written to the logbook, and Ask me first becomes the platform's ask or a deny plus a queue item, exactly as in layer 9.
6. `agent run` and `agent chat` take the shared run lock (`.umwayi/run.lock`) for as long as the agent runs. If it is held, they stop with exit 3 and start nothing (proposed, design open question 1). The lock has readers and writers (owner, 2026-12-11, G-0256): an `agent run` that a goal supervisor started (it was given `--run-id`) takes the lock as a reader, so it runs beside other such runs, and also takes the lock of its own workdir (`.umwayi/work-HASH.lock`) alone, so no two helpers work in one folder. Every other run (a chat, a plain `agent run`, a job, a workflow, `budget settle-lost`) takes the lock as a writer: alone.

### 10.R4 The kill switch stops every agent

Acceptance criteria:

1. If the kill switch is on, or its state cannot be read, when `run` or `chat` is called, nothing is started: exit 3 and one logbook entry, as for helpers.
2. While an agent runs, the front door checks the kill switch at least once a second (built in part 3; it also checks that the logbook can still be written, and stops the agent with exit 2 when it cannot). When it is on or unknown, it stops the agent (SIGTERM, then SIGKILL after 10 seconds), writes one logbook entry "The kill switch stopped agent NAME", and exits 3.
3. Independently, every tool call the agent tries while the switch is on is denied by its layer 9 adapter (decision 9.12), so a call made before the agent stops is still denied.

### 10.R5 How each agent is started

Acceptance criteria:

1. The command word is found on `PATH` when the front door runs, and the full path found is the one started and logged. The agent is started as a child process with an argument list, never through a shell.
2. Claude Code, `run`: `claude -p --permission-mode default --settings JSON [--max-turns N] PROMPT`, in `workdir`. JSON is built by umwayi from a fixed template: `disableAllHooks: false` and one `PreToolUse` hook, matcher `*`, exec form (`command` is the Python running umwayi, `args` is the layer 9 hook path, `--root`, the root), `timeout: 30`, `onFailure: "block"`. No settings file is created or changed. A prompt that starts with `-` is refused with exit 64, because the Claude Code docs do not say how to end the flags.
3. Claude Code, `chat`: `claude --permission-mode default --settings JSON`, interactive, with the owner's terminal passed straight through.
4. Kiro, `run`: `kiro-cli chat --v3 --no-interactive [--agent KIRO_AGENT] [--trust-tools=ID,...]`, in `workdir`, with the prompt on stdin. `--trust-all-tools` is never passed (proposed, design open question 3).
5. Kiro, `chat` with `transport: cli`: `kiro-cli chat --v3 [--agent KIRO_AGENT]`, interactive, with the owner's terminal passed straight through.
6. Kiro, `chat` with `transport: acp`: `kiro-cli acp --agent-engine=v3`, with umwayi as the ACP client (10.R7).
7. Never passed, by any code path: `--bare`, `--dangerously-skip-permissions`, `--allow-dangerously-skip-permissions`, `bypassPermissions`, `--setting-sources`, a second `--settings`, `--trust-all-tools`, `--cloud`, `--bg`. A test checks every argument list the code can build.
8. The agent's environment is the owner's environment, unchanged except that nothing umwayi adds holds a secret. umwayi never reads, logs or stores a model key or sign-in token.
9. `run` stops the agent after `timeout_minutes` (SIGTERM, then SIGKILL after 10 seconds) and exits 2.

### 10.R6 An agent that cannot be gated is refused, not run ungated

Acceptance criteria:

1. Before every start, the front door runs these checks, in this order, and refuses on the first that fails: the command word is on PATH; its version can be read and is new enough (Claude Code 2.1.295 or later, for `onFailure`; Kiro CLI 2.27.1 or later, for hooks in V3 headless runs); the layer 9 hook script for the platform exists; the hook starts and blocks a self-test event with exit 2 within 5 seconds (no rule is checked, nothing is logged by the hook); for Kiro, a hook file is found (10.R6.2).
2. Kiro: a JSON file in `WORKDIR/.kiro/hooks/` or `~/.kiro/hooks/` has a hook with trigger `PreToolUse`, no `matcher` (or `*`), and a command action whose command is exactly `PYTHON HOOK --root ROOT` with HOOK the absolute path of `adapters/kiro/hook.py`, ROOT the absolute root and PYTHON `python3` or an absolute path to a Python. The front door only reads these files; it never writes them.
3. A refusal prints which check failed and what the owner can do, adds one logbook entry, starts nothing, and exits 2 (No).
4. A platform not in the fixed list is never started (10.R2.4); there is no option to start an agent ungated, and no flag skips a check.
5. What the front door cannot check is listed in `docs/KNOWN-LIMITS.md` when it is built (for example a managed Claude Code policy that blocks non-managed hooks, see NOTES-layer10.md).

### 10.R7 Chat is a thin pass through

Acceptance criteria:

1. With `transport: cli`, the front door prints the open queue (how many items wait for the owner, and the oldest id), then hands the terminal to the agent and does nothing else until the agent exits, except the kill switch check (10.R4.2). It does not read, change or log the conversation.
2. With `transport: acp` (Kiro only), umwayi is a small ACP v1 client over stdio, standard library only. It sends `initialize` with protocol version 1 and no `fs` and no `terminal` capability, so it never reads, writes or runs anything for the agent. If the agent answers with another version, umwayi stops (exit 2).
3. Each line the owner types is sent as one `session/prompt`. Agent text is printed with terminal control sequences, and bidirectional, zero-width and tag characters, made visible. Tool calls are shown as one line each.
4. A `session/request_permission` is answered through the rules with the action `{"type": "acp_permission", "agent": NAME, "platform": "kiro", "kind": KIND, "tool": NAME_IF_GIVEN}` (one logbook entry). Yes selects an `allow_once` option; No selects a `reject_once` option; Ask me first asks the owner on the terminal, and only an explicit `y` selects `allow_once` (proposed, design open question 6). umwayi never selects `allow_always` or `reject_always`, never invents an option, and answers `reject_once` (or `cancelled` if there is no reject option) when there is no matching option or anything is unclear.
5. Any other request from the agent gets a JSON-RPC "method not found" error. A line from the agent that is not one valid JSON-RPC message ends the chat (exit 2).
6. umwayi's own chat commands start with `:` (`:queue`, `:quit`) so they cannot be mistaken for the agent's slash commands. Ctrl-C sends `session/cancel` and answers open permission requests with `cancelled`.
7. The ACP permission answer is a second gate. The first gate is still the layer 9 Kiro hook, which 10.R6 requires before the chat starts.

### 10.R8 Exit codes and fail closed

Acceptance criteria:

1. `umwayi agent run` and `umwayi agent chat` exit 0 only when the rules said Yes, the agent was gated, and the agent exited 0.
2. Exit 2 (No): the rules said No; the agent cannot be gated (10.R6); the logbook cannot be written; the agent exited non-zero (proposed, design open question 8); the agent hit its timeout; an ACP error; any crash in umwayi.
3. Exit 3 (Ask me first): the rules said Ask me first; the kill switch is on or unknown, before or during the run; the run lock is held.
4. Exit 64 (usage error): bad arguments; agents.yaml missing or invalid; an unknown agent name; a prompt that cannot be passed safely.
5. They never exit 1, and an error never leaves the agent running: on any exit path the agent is stopped first.
6. `umwayi agent check` exits 0 if the agent can be gated, 2 if not, 64 for a usage error.

### 10.R9 Standard library core, pinned packages only in adapter packages

Acceptance criteria:

1. Everything layer 10 adds to the core `umwayi` package uses the Python standard library only, and the core still never imports `adapters`.
2. If a layer 10 adapter package (under `adapters/`) ever needs a third party package, it is pinned to an exact version and listed in that package's own README, and it is not needed by the core or its tests. The plan for Dec 3 needs none.
3. A test checks that no core module imports a network module or a third party package.

### 10.R10 Tests

Acceptance criteria:

1. Every rule above has tests that run `umwayi agent ...` as a real child process, with fake `claude` and `kiro-cli` programs (small Python scripts put first on `PATH` in a temporary folder) that record their arguments, working folder and stdin, and that call the hook from `--settings` or the hook file the way the docs describe.
2. Planted faults (for example: the gate check skipped, the kill switch ignored, `--settings` left out, a Yes given for Ask me first) each make the tests fail, and are listed in the pull request.
3. Mutation checks on every new rule, as for layer 9, with the count caught listed in the pull request.
4. No test needs a network, a real agent, a model key or a sign-in.

### 10.R11 Claude Code over ACP (part 7: approved Nov 8; part 7a built in PR 20, part 7b in PR 21; 10.29 and 10.30 in PR 29; the owner's first real run (10.31) not done)

This settles approved answer 9 of 10.0 ("Claude Code over ACP: decided later"). The owner decided on Nov 8: the spec now, the build only after the owner approves it; sign-in is verified first; no API key or token is ever written to agents.yaml, the repo, the logbook or the queue; the adapter is a pinned third party package and lives in an adapter folder only (owner decision H-079); the core `umwayi` package stays standard library only; umwayi never installs anything itself; spend limits stay with the budget governor (H-078). Doc and source facts with links: `adapters/NOTES-layer10.md`, section "Claude Code over ACP". Items marked "proposed" depend on an open question in design.md (layer 10, part 7).

User story: as the owner, I want to chat with Claude Code over ACP the way I chat with Kiro, with the rules answering every permission request, and with the layer 9 hook in front of every tool call confirmed before the chat starts.

Acceptance criteria:

1. agents.yaml accepts `platform: claude-code` with `transport: acp`. `command` stays `claude` (used by `agent run`, which stays headless `claude -p`); an ACP chat does not run `claude` from PATH, it runs the pinned adapter with `node` (10.R11.6). `kiro_agent` and `trust_tools` stay Kiro only; `max_turns` is not used by an ACP chat.
2. The start steps and exit codes are those of a Kiro ACP chat (10.R7, 10.R8): kill switch (3), rules `{"type": "agent_run", "agent": NAME, "platform": "claude-code", "mode": "chat", "transport": "acp"}` (No 2, Ask me first 3 and one queue item `Start agent NAME (chat)?`, once), run lock (3), every gate check (2), the start entry, the queue summary, the ACP session; the kill switch, the logbook and `timeout_minutes` during the chat; exit 0 only after `:quit` or the end of the owner's input and a clean agent exit; never 1.
3. It reuses `umwayi/acp.py`, `_Run`, `permission_action`, `permission_verdict` and `select_outcome`; nothing is copied. Every `session/request_permission` is answered by the rules as for Kiro (one logbook entry; the title never in the action; only `allow_once` or `reject_once`, never an `*_always` option, never an invented one; `platform` in the action is `claude-code`).
4. **The first gate is confirmed before the chat is used, or the chat is refused with exit 2 (fail closed).** The first gate is the layer 9 Claude Code hook (`adapters/claude_code/hook.py`), given to the adapter in the inline settings of `_meta.claudeCode.options.settings` (the flag-settings layer, the same as `claude --settings` in `agent run`) with `disableAllHooks: false` and `onFailure: "block"`, and `allowDangerouslySkipPermissions: false`. It counts as confirmed only when a `SessionStart` canary hook, given in the same inline settings, has run in this session before the first prompt is sent (it creates a file named by a fresh random token in a private temporary folder that umwayi made for this start and removes on every way out). If the canary is not seen within 30 seconds of `session/new`, the chat ends before any prompt is sent: exit 2, one logbook entry "Refused agent NAME: the first gate could not be confirmed in the ACP session".
5. What the gates are, said plainly. When the canary is seen, the first gate is the layer 9 hook (it sees the command and the path), and the second is umwayi's answer to permission requests (it sees only the kind and the tool name). When the canary is not seen, the only gate left would be the permission answer, and the adapter decides which calls it asks about (in `acceptEdits`, `auto` or `bypassPermissions` mode many calls are never asked). **Proposed: refuse, with no owner setting to allow it in part 7** (design open question 1).
6. A startup self-test that needs no model, as part of the gate checks (and of `umwayi agent check NAME`), in this order, the first failure refusing with exit 2: `node` on PATH (absolute path kept); `node --version` at least 22; the installed adapter file exists at the fixed path and is a regular file; its installed `package.json` has exactly the pinned name and version; `NODE ADAPTER --version` prints exactly the pinned version; `NODE ADAPTER --cli --version` prints a Claude Code version of at least 2.1.295; sign-in (10.R11.8); the layer 9 hook script and its self-test (10.R6). Each program runs with an argument list, no shell, a timeout, stdin empty, and the allow-listed environment (10.R11.9).
7. **Where the package lives:** `adapters/claude_acp/` holds `package.json` (one dependency, `@agentclientprotocol/claude-agent-acp`, an exact version with no range), `package-lock.json` (with integrity hashes), and a `README.md` with the owner's one install command, run in that folder (`npm ci --ignore-scripts`, proposed), and what it installs. umwayi never runs npm, npx or any installer; `node_modules/` is never committed (`.gitignore`). umwayi starts `[NODE, ABS/adapters/claude_acp/node_modules/@agentclientprotocol/claude-agent-acp/dist/index.js]`: no shell, no npx, no `#!/usr/bin/env node` lookup, nothing downloaded at run time. The pinned version is a constant in `umwayi/agents.py` and in `adapters/claude_acp/package.json`; a test checks they are equal.
8. **Sign-in is verified first and never read:** before the start, `NODE ADAPTER --cli auth status` (the bundled Claude CLI's `auth status`, which exits 0 when signed in) must exit 0 within 15 seconds; its output is discarded, never parsed, printed or logged. If it does not, the chat is refused with exit 2 and the message "Sign in to Claude Code first (claude, then /login), then try again." umwayi never reads, copies, stores or logs a credential, an API key or a token, and never runs a login for the owner. No key or token is ever accepted in agents.yaml, written to the repo, the logbook or the queue.
9. **The child environment is an allow list,** not umwayi's whole environment: `HOME`, `USER`, `LOGNAME`, `PATH`, `SHELL`, `LANG`, `LANGUAGE`, `LC_ALL`, `LC_CTYPE`, `LC_MESSAGES`, `TZ`, `TMPDIR`, `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, `XDG_CACHE_HOME`, `XDG_STATE_HOME`, `XDG_RUNTIME_DIR`, `CLAUDE_CONFIG_DIR`, `HTTPS_PROXY`, `HTTP_PROXY`, `NO_PROXY` (and their lowercase forms), `NODE_EXTRA_CA_CERTS`, `SSL_CERT_FILE`, `SSL_CERT_DIR`, each passed only if set; plus `CLAUDE_AGENT_ACP_PROTOCOL=v1` set by umwayi. Never passed, even if set: `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `CLAUDE_CODE_EXECUTABLE`, `CLAUDE_AGENT_LOGS`, `IS_SANDBOX`, `NODE_OPTIONS`, `NODE_PATH`, any `npm_config_*`, and everything else not on the list (proposed, design open question 3). The same list is used for the self-test programs.
10. umwayi offers the adapter `clientCapabilities: {}` (no fs, no terminal, no auth, no elicitation), and `session/new` gets `cwd: WORKDIR`, `mcpServers: []` and the `_meta.claudeCode.options` of 10.R11.4. Right after `session/new`, umwayi sends `session/set_mode` with `modeId: "default"`; an error answer ends the chat with exit 2 (proposed, design open question 2), so a `defaultMode` from the owner's settings cannot start the session in a mode that approves calls without asking.
11. **Stop:** the adapter runs in its own session and process group. Every stop (the kill switch, the logbook, the timeout, an error, umwayi's SIGTERM, the end of the chat after 10 seconds without a clean exit) closes its stdin and then signals its process group and every descendant umwayi has seen in `/proc` (SIGTERM, SIGKILL after 10 seconds), because background commands keep running after `session/cancel` and their process group is not documented.
12. **Spend:** no spend limit is set by layer 10 (no `maxBudgetUsd` in `_meta`): spend limits stay with the budget governor (H-078).
13. **Standard library core:** the core `umwayi` package stays standard library only and never imports `adapters`; the only third party code is the npm package in `adapters/claude_acp/`, pinned, listed in its README, and never needed by the core or its tests (the tests use a fake `node`).
14. **Tests,** as for every part: real child processes, a fake `node` (a Python script on PATH) that answers the version, the CLI version and the sign-in check, and in ACP mode acts like the adapter (it runs the `SessionStart` canary and the `PreToolUse` hook from the inline settings of `_meta.claudeCode.options`, the way the Claude Code docs describe); planted faults and mutation checks with the counts in the pull request; no network, no real Node, no real Claude Code, no key.

### 10.R12 Subscription first: the Claude Code login and billing check (part 7c: approved Nov 9 (tasks.md 10.32); part 7c-1 built in PR 23: items 2 to 7 and 11; part 7c-2 built in PR 28: items 9 and 13; part 7c-3 built in PR 29: item 8)

The owner asked on Nov 9: subscription first, with a login and billing check. Nothing of part 7c is built before the owner approves it (tasks.md 10.32). Doc and source facts with links: `adapters/NOTES-layer10.md`, section "Login and billing for Claude Code". Items marked "proposed" depend on an open question in design.md (layer 10, part 7c). When approved, item 3 replaces 10.R11.8 (sign-in by exit code only) for every Claude Code start; everything else in 10.R11 stays.

Why: Claude Code picks the credential that pays by a fixed precedence, and a Claude subscription login comes last. Any `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `apiKeyHelper`, `CLAUDE_CODE_OAUTH_TOKEN`, cloud provider variable or gateway wins over it. In `claude -p` an API key in the environment is always used. Today `umwayi agent run` and the cli chat pass umwayi's whole environment, so an API key in the owner's shell silently turns a run into pay-as-you-go API billing. A project's `.claude/settings.json` can do the same with `apiKeyHelper`, even in an ACP chat.

User story: as the owner, I want every Claude Code agent umwayi starts to be paid by my Claude subscription and nothing else, checked before the start, so that an API key in my shell or a setting in a repository never bills me by the token without my knowing.

Acceptance criteria:

1. **Scope:** every Claude Code start: `umwayi agent run`, `umwayi agent chat` with transport cli, and with transport acp; and, on the owner's request of Nov 9 that subscription comes first on every platform, every Kiro start as far as Kiro can be checked (item 13).
2. **Subscription first, fail closed:** a Claude Code agent is started only when the login check (item 3) proves that a Claude subscription login (claude.ai: Pro, Max, Ultra, Team or Enterprise) is the credential that will pay. Otherwise it is refused with exit 2 and nothing is started.
   - This covers an API key, an auth token, an `apiKeyHelper`, an OAuth token from the environment, a Console login, a cloud provider, a gateway, no login, or an answer umwayi cannot read.
   - There is no agents.yaml key or flag to allow API billing in part 7c (proposed, open question 7).
3. **The login check**, a gate check run for every Claude Code start (and by `umwayi agent check NAME`), after the version check and before the hook checks (proposed, open question 8):
   - **The program:**
     - transport acp: `[NODE, ADAPTER, "--cli", "auth", "status", "--json"]`;
     - `agent run` and the cli chat: `[CLAUDE, "auth", "status", "--json"]`, where CLAUDE is the absolute `claude` found by the gate check.
   - **How it runs:** in the agent's `workdir` (so the project settings it would load are the same); with exactly the environment the agent will get (item 6 and 10.R11.9); stdin empty; no shell; a timeout of 15 s; stderr discarded; at most 64 KB of stdout read.
   - **Passed** only when all of these hold:
     - the exit code is 0 and stdout is one JSON object;
     - `loggedIn` is `true`;
     - `authMethod` is `"claude.ai"`;
     - `apiKeySource` is absent;
     - `apiProvider` is absent or `"firstParty"`;
     - `subscriptionType` is a string of 1 to 40 characters from `a-z`, `0-9`, space, `_` and `-`.
   - Anything else, a missing field included, is a failed check. Only `authMethod` is documented by Claude Code; the other names come from the pinned adapter's source, so an unknown or changed shape fails closed.
   - Whether `authMethod` `"oauth_token"` (a `CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token`, which is also billed to a subscription) may pass too is open question 2; proposed no.
4. **Nothing personal is read, printed, logged or stored:**
   - Only the six fields of item 3 are taken from the JSON.
   - The output is held in memory only for the check, then dropped.
   - `email`, `orgId`, `orgName`, any other field and the raw output never appear in a message, the logbook, the queue or an exception text.
   - Only the plan word (`subscriptionType`) may be shown: in `agent check` and in the start entry, as "plan: WORD" (proposed, open question 5).
5. **What the owner sees when it fails**, one line each, never the email (exit 2, one logbook entry "Refused agent NAME: not gated (login: ...)"):

   | the check found | the line names the fix |
   | --- | --- |
   | not signed in | "Sign in to Claude Code with your Claude subscription first (claude, then /login, choose the Claude account), then try again." |
   | an API key, auth token or helper (`api_key`, `api_key_helper`, or `apiKeySource` present) | the source kind: unset the variable, or remove `apiKeyHelper` from the settings file. The value is never shown. |
   | `oauth_token` | `CLAUDE_CODE_OAUTH_TOKEN` is set |
   | `third_party`, or an `apiProvider` other than `firstParty` | a cloud provider or gateway is selected |
   | a Console login | Console is API billing; sign in with the Claude account |
   | no answer in 15 s, or output umwayi cannot read | "could not be confirmed" |

6. **Credential variables never reach `agent run` or the cli chat** (proposed, open question 3):
   - These are removed from the environment the agent and its login check get: `ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_CODE_OAUTH_REFRESH_TOKEN`, `CLAUDE_CODE_OAUTH_SCOPES`, `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`, `CLAUDE_CODE_USE_FOUNDRY`, `ANTHROPIC_PROFILE`, `ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID` and `ANTHROPIC_IDENTITY_TOKEN_FILE`.
   - Everything else is passed as today (the terminal chat needs the owner's environment).
   - The ACP chat keeps the allow list of 10.R11.9, which already passes none of them.
   - umwayi never reads a value of these names; it only leaves them out.
   - **The owner's SSH agent never reaches a helper either (W64, the owner's yes of Nov 16).** `SSH_AUTH_SOCK` and `SSH_AGENT_PID` are removed from the environment of every Claude Code start and check that gets umwayi's environment (`claude_env`), as the credential names are. The allow lists (the ACP chat of 10.R11.9, the sign-in of item 9, OpenCode of 10.R13.4) never pass them. umwayi never reads their values. Test: `tests/agents/test_agent_socket_env.py`.
7. **A second line in the session** (proposed, open question 4): `forceLoginMethod: "claudeai"` is added to the one `claude_settings()` template. It then reaches `agent run` and the cli chat (`--settings`) and the ACP chat (inline settings). It is a second line only: not confirmed to block an environment or helper credential from that settings layer.
8. **During an ACP chat** (proposed, open question 6):
   - An `_auth/status_update` notification whose `params.authStatus.kind` is not `"account"` ends the chat as a stop: the adapter is stopped as in 10.R11.11, exit 2, and one entry "Agent NAME was stopped: the Claude Code login changed and a subscription no longer pays".
   - Only `kind` is read; the label, account, plan and email are not.
   - A notification with no readable `kind` is ignored, because the adapter sends "cannot determine" as silence.
   - There is no such watch for `agent run` or the cli chat (the CLI sends nothing umwayi can read); the check before the start is all.
9. **`umwayi agent login NAME`: the claude.ai sign-in started by umwayi, for a Claude Code agent with transport acp** (owner decision Nov 9, option B; replaces "umwayi signs in for no one"):
   - **The same start steps as a chat, in the same order, up to the login check:**
     - agents.yaml (64);
     - the kill switch (3);
     - the rules, with a new action type `{"type": "agent_login", "agent": NAME, "platform": "claude-code", "transport": "acp"}` (No 2; Ask me first 3 and one queue item `Log in agent NAME?`, once);
     - the run lock (3);
     - the gate checks of 10.R11.6 up to and not including the login check: node, node version, adapter file, adapter package, adapter version, Claude Code version (2).
   - **Already a subscription:** the login check (item 3) runs first. If it already passes, nothing is started, and umwayi prints `Claude subscription OK (plan: WORD)` and exits 0 (proposed, open question 11).
   - **The program:** `[NODE, ADAPTER, "--cli", "auth", "login", "--claudeai"]`, an argument list with no shell. It is never given `--console`, `--email`, `--sso` or any other word, and nothing from agents.yaml.
   - **The terminal:** stdin, stdout and stderr are the owner's terminal, unchanged, as in a cli chat. umwayi never reads, logs or stores the login's output, a code, a URL or any token.
   - **The environment** is `child_env()` (10.R11.9) plus only the names a browser login needs, each passed only if set: `TERM`, `COLORTERM`, `BROWSER`, `DISPLAY`, `WAYLAND_DISPLAY`, `XDG_CURRENT_DESKTOP`, `XDG_DATA_DIRS`, `DESKTOP_SESSION`, `DBUS_SESSION_BUS_ADDRESS`, `SSH_TTY`, `SSH_CONNECTION`, `SSH_CLIENT` and `NO_BROWSER`.
     - The reasons are in NOTES-layer10.md, "Signing in from umwayi".
     - Never passed: `CLAUDE_CODE_OAUTH_REFRESH_TOKEN`, `CLAUDE_CODE_OAUTH_SCOPES`, `CLAUDE_CODE_REMOTE`, and everything else 10.R11.9 leaves out.
   - **While it runs:** the kill switch, the logbook and a fixed limit of 10 minutes are watched every second (proposed). A stop sends SIGTERM to the login and every descendant seen in `/proc`, SIGKILL after 10 s (the cli chat stop of part 5), and puts the terminal mode back. Ctrl-C goes to the login, not to umwayi.
   - **Afterwards**, whatever the login's exit code, the login check (item 3) runs again. umwayi prints only `Claude subscription OK (plan: WORD)` (exit 0), or the one refusal line of item 5 (exit 2).
   - **Logbook:** one entry when the login starts, and one at its end with "subscription OK" or the refusal reason. Never its output.
   - **Exit codes:** 0 (subscription OK), 2 (rules No, a gate check failed, the login failed or was stopped by the logbook or the limit, or no subscription afterwards), 3 (kill switch, Ask me first, run lock), 64 (usage, an unknown agent, or not a Claude Code agent with transport acp). Never 1.
   - **Never on its own:** `agent run` and `agent chat` never start a login, not even when the login check fails. They refuse and point to `umwayi agent login NAME`.
   - **Still never:** `auth logout`, `setup-token`, `/login` inside a session, `--console`, ACP auth methods (`clientCapabilities` stays `{}`), and reading, copying or storing a credential, key, token or helper output.
10. **Billing beyond the subscription is not visible:** the check proves which credential pays, not how much, and not whether a plan's extra usage is on. umwayi sets no spend limit. Spend stays with the budget governor (H-078), and KNOWN-LIMITS says so.
11. **`umwayi agent check NAME`** prints the login line with the other checks, for example `ok: login: Claude subscription (plan: max)` or `no: login: signed in with an API key from the environment (ANTHROPIC_API_KEY is not passed; unset it or ...)`. It starts no agent and writes nothing.
12. **Tests**, as for every part: real child processes, no network, no real Claude Code, no key.
    - The fake `claude` and the fake `node` answer `auth status --json` from a scripted JSON object that includes a planted email, organization name and secret.
    - Each failing shape of item 5 refuses with exit 2 and starts nothing.
    - The planted email, organization and secret never appear in stdout, stderr, the logbook or the queue.
    - The credential variables of item 6 are absent from what the fake records, even when set.
    - `forceLoginMethod` is in every settings JSON.
    - An `_auth/status_update` with `kind: "api_key"` stops an ACP chat with nothing left alive.
    - `agent login`, with the fake `node` for `--cli auth login --claudeai`:
      - a successful login flips the scripted `auth status` to a subscription, and umwayi prints `Claude subscription OK (plan: max)` and exits 0;
      - a failed login, and a login that leaves an API key in front, each give exit 2 with the refusal line;
      - already a subscription: nothing is started, exit 0;
      - the kill switch during the login: exit 3 and nothing alive;
      - a planted secret, URL and code printed by the fake login never appear in the logbook or the queue, and umwayi never reads its output;
      - no argument list anywhere holds `--console`, `--email` or `--sso`;
      - the fake records only `child_env()` names plus the login names of item 9, never `CLAUDE_CODE_OAUTH_REFRESH_TOKEN`;
      - rules No and Ask me first (one queue item), the run lock, and a failing gate check each start nothing;
      - `agent run` and `agent chat` never start a login.
    - Kiro (item 13): `KIRO_API_KEY` is absent from what the fake `kiro-cli` records for run, cli chat, ACP chat, `whoami` and `login`, even when set; the `whoami` check refuses on a non-zero exit; `agent login` for a Kiro agent runs `[KIRO, "login"]` with no flags.
    - Planted faults and mutation checks with the counts in the pull request.
13. **Kiro, subscription first as far as Kiro can be checked** (owner request Nov 9; proposed, design open question 10, which replaces the earlier "Kiro unchanged"):
    - **Who pays:** by the Kiro docs, every Kiro login pays from the subscription's credits, an API key included. Beyond them, only add-on credits the owner buys by hand in the Kiro portal; when credits run out, usage pauses. So there is no separate pay-as-you-go path for umwayi to block, and no Kiro billing check is needed for "who pays". "How much" cannot be read outside a Kiro session.
    - **`KIRO_API_KEY` is removed** from the environment of every Kiro start (`agent run`, cli chat, ACP chat) and of the Kiro login check and login, so only the owner's browser login (`kiro-cli login`) is used. A key is a long-lived credential that may belong to another account. umwayi never reads its value.
    - **`SSH_AUTH_SOCK` and `SSH_AGENT_PID` are removed too** (W64, Nov 16), from the same Kiro environment (`kiro_env`): every Kiro start, `whoami` and `login`. A helper then cannot ask the owner's SSH agent to sign. Test: `tests/agents/test_agent_socket_env.py`.
    - **The Kiro login check:** `[KIRO, "whoami"]` in the workdir, with that environment, stdin empty, 30 s (15 s until W59, the owner's request of Nov 14: `whoami` takes about 10 s on a Mac; no answer in time is still a refusal, with the words "could not be confirmed"), output discarded and never parsed (its JSON field names are not documented and it holds the email). It must exit 0, or the start is refused with exit 2: "Sign in to Kiro first (kiro-cli login), then try again." It runs after the version check, as for Claude Code.
    - **`umwayi agent login NAME` for a Kiro agent** (any transport): the same steps as item 9 with action `{"type": "agent_login", "agent": NAME, "platform": "kiro", "transport": T}`, then `[KIRO, "login"]` with no flags, on the owner's terminal, with the Kiro start environment minus `KIRO_API_KEY`; then the `whoami` check; exit codes as item 9. Never `--license`, `--identity-provider`, `--social`, `logout`, `acp --login` or `--auth-method client`.
    - **Not known, and said so in KNOWN-LIMITS:** the plan, the credits left, the login method by field, whether `whoami` exits non-zero when signed out, and whether headless runs work without `KIRO_API_KEY` (the Kiro docs conflict: see NOTES). If they do not, a Kiro `agent run` is refused or fails with exit 2, which is fail closed.

14. **`umwayi login [--agents PATH]`, the login wizard** (W28, the owner's answer of Nov 14, the narrowed form; added in the W28 pull request; items 4, 9 and 13 and 10.R13.12 are unchanged):
    - **The report:** one line for each agent in agents.yaml: `ok`, `needs a sign-in`, `cannot be checked` (a check before the login check failed), or `not offered` (OpenCode: umwayi neither checks nor starts its sign-in and says to run `opencode auth login` yourself). Only the gate checks up to and including the login check run, as for `agent check`; no agent is started and nothing is written. A Claude Code agent with transport cli gets the login check and, when it fails, the reason of item 5 and a line that umwayi starts no sign-in for transport cli.
    - **The sign-in step:** only when standard input and output are both a terminal, for each agent that needs a sign-in and that `umwayi agent login` serves (Claude Code with transport acp, Kiro), one at a time: the question `Sign in agent NAME now? [y/N]`, and for `y` or `yes` the steps of item 9 (Claude Code) or item 13 (Kiro), through the same code as `umwayi agent login NAME`. Without a terminal, or with the kill switch on, no sign-in is offered.
    - **Never:** an account offered or listed, a word added to a sign-in, a sign-in's output read, a password, key or token read, stored or printed, `KIRO_API_KEY` passed to a Kiro program.
    - **Exit codes:** 0 every agent checked is signed in at the end; 2 one is not, cannot be checked, or its sign-in failed; 3 every agent that is not was held by the kill switch or Ask me first (2 wins over 3); 64 usage or a bad agents file. Never 1. An OpenCode agent does not change the code.

### 10.R13 OpenCode over ACP (part 8: spec written Nov 11 (tasks.md 10.41), waiting for the owner's approval; the owner asked on Nov 11 for the build before Dec 3)

The owner asked on Nov 9 to include OpenCode as a platform, subscription or free first, and answered the open questions on Nov 11: OC1 to OC5 as proposed in design.md, and OC6 changed to "build before Dec 3". Nothing is built before the owner approves this spec (tasks.md 10.41). Facts with links and dates: `adapters/NOTES-layer10.md`, sections "OpenCode as a platform" (Nov 9) and "OpenCode V2: the facts checked for the adapter spec" (Nov 11). Design: design.md "Part 8: OpenCode over ACP". Items marked "proposed" depend on a new open question in design.md (OC7 to OC12); the spec is written with the proposal.

Why: OpenCode speaks ACP, which umwayi already speaks, and can run free and local models. But it has no command hook like Claude Code or Kiro, its default policy allows every tool, and its config can come from many places that outrank one another. So the gate must be built from OpenCode's own plugin hook, the start must prove that hook is loaded, and every other place that could widen it must be absent.

User story: as the owner, I want to chat with OpenCode through umwayi on a free or subscription route, with every tool call checked by my rules before it runs, and I want umwayi to refuse to start OpenCode whenever it cannot prove that.

Words used below: the **plugin** is umwayi's OpenCode plugin directory, `adapters/opencode/plugin/`; the **inline config** is the one JSON document umwayi passes in `OPENCODE_CONFIG_CONTENT`; a **route** is the provider and account that pays for the model.

Acceptance criteria:

1. **Platform and transport.** `platform: opencode` joins the fixed platform list with command word `opencode` and transport `acp` only. `umwayi agent chat NAME` starts `[OPENCODE, "acp"]` in the workdir. `umwayi agent run` and `umwayi agent login` for an OpenCode agent are refused with exit 64 and a line that says only `agent chat` is offered for OpenCode. `transport: cli` for OpenCode is a validation error (64).
2. **agents.yaml keys.** An OpenCode agent must have `provider` and `model`, and only OpenCode agents may have them (64 otherwise).
   - `provider` is one of the routes in item 6, exactly as written there.
   - `model` is `provider/model-id` with the same provider, matching `^[a-z0-9][a-z0-9._-]{0,39}/[A-Za-z0-9][A-Za-z0-9._:/-]{0,119}$`.
   - `kiro_agent`, `trust_tools` and `max_turns` stay refused for OpenCode.
3. **The start steps are the same as every chat** (10.R3, 10.R4): the kill switch, the rules with action type `agent_chat` and `platform: opencode`, the run lock, the gate checks (item 8), the start entry, the queue summary. The chat goes through `acp.py` with its stop, watch and Ctrl-C behaviour unchanged.
4. **The environment is an allow list** like 10.R11.9: the names of 10.R11.9 except `CLAUDE_CONFIG_DIR` and `CLAUDE_AGENT_ACP_PROTOCOL`, plus `OPENCODE_CONFIG_CONTENT` set by umwayi, and nothing else that starts with `OPENCODE_`. The same environment is used for `opencode --version`. Every provider credential name, `OPENCODE_API_KEY`, `OPENCODE_CONFIG`, `OPENCODE_CONFIG_DIR`, `OPENCODE_DB`, `OPENCODE_PASSWORD`, `OPENCODE_DISABLE_PROJECT_CONFIG` and every cloud credential variable are absent because they are not on the list. A test names each of them.
5. **The inline config** is generated by one pure function from the agent and is the same bytes for the same agent and token. It holds exactly:
   - `permissions`: one rule, `{"action": "*", "resource": "*", "effect": "ask"}`;
   - `policies`, in this order: `provider.use` deny `*`, then allow the agent's provider; `integration.use` deny `*`, then allow the route's integration resource (item 6);
   - `model`: the agent's `model`;
   - `plugins`: one entry, `{"package": ABSOLUTE PATH OF adapters/opencode/plugin, "options": {...}}` with the options of item 7;
   - for a local route, the provider entry of item 6;
   - nothing else.

   OpenCode replaces `{env:NAME}` and `{file:PATH}` in the inline config (NOTES, Nov 11), so the function refuses (exit 2) when any value it would write holds `{env:` or `{file:`, for example in the umwayi root path.
6. **Routes: subscription or free first, never pay as you go** (OC3 as proposed). The allowed `provider` values and what each allows:

   | provider | route | `integration.use` allows | needs |
   | --- | --- | --- | --- |
   | `opencode` | the signed-out free tier | the bare `opencode` only, so a signed-in Console account (`opencode#ACCOUNT`) is not used | nothing |
   | `ollama`, `lmstudio`, `vllm` | a local server on its default loopback port | the provider ID | the server running |
   | `openai` | ChatGPT Plus or Pro sign-in | `openai#*` only, never the bare `openai` (an environment key) | `opencode auth login` by the owner beforehand |
   | `github-copilot` | GitHub Copilot sign-in | `github-copilot#*` only | `opencode auth login` by the owner beforehand |
   | OpenCode Go | the Go subscription | refused: 10.42 found the provider ID `opencode-go` in the binary, and an integration that looks shared with Console credits; not seen with a sign-in (OC13) | the Go sign-in |

   Console credits, provider API keys and every other provider are refused with exit 2 and a line that says pay as you go is not offered (it waits for the budget governor). For `ollama`, `lmstudio` and `vllm` the provider entry is `settings.baseURL` with the documented default loopback URL and nothing else. In particular it has no `models` entry, which breaks the route (10.42).
7. **The first gate: the plugin** (OC1 as proposed, with the V2 API). `adapters/opencode/plugin/index.js` is plain JavaScript with a default export `{id: "umwayi.gate", setup}` and no import other than `node:` built-ins. Its options, set only by umwayi in the inline config, are the hook command (an argv list), the canary file and the canary token. In `setup` it registers:
   - `ctx.tool.hook("execute.before")`: for every tool call it runs the layer 9 generic adapter (`adapters/stdio/hook.py --root ROOT --platform opencode`) in exec form with `{"tool_name", "tool_input"}` on stdin and a timeout of 10 s. Exit 0 (Yes): the call goes on. Exit 3 (Ask me first): the call goes on to the permission request (item 9) only when the tool is one OpenCode asks permission for. That is a fixed list in the plugin: `read`, `glob`, `grep`, `write`, `edit`, `shell`, `webfetch`, `question` and `subagent`, the tools seen asking on 2.2.7 (10.42). For any other tool it throws, including `execute` (Code Mode) and the Code Mode tools named `opencode_*` (OC15). Exit 2, any other code, a timeout, a start error or any exception: it throws, so the call does not run.
   - `ctx.permission.hook("evaluate")`: an `allow` becomes `ask`; `ask` and `deny` stay. So a permission request reaches umwayi even if the `ask` rule of item 5 is lost.
   - `ctx.event.subscribe` for `session.created`: it writes the canary token to the canary file, once, with `O_EXCL`.
   - The plugin never reads or writes anything else, opens no network connection and prints nothing to stdout.
8. **The gate checks, in this order**, each refusing with exit 2, one logbook entry and nothing started:
   1. `opencode` on PATH;
   2. its version, read from `opencode --version` (15 s, at most 64 KB), is 2.2.3 or newer (OC5 as proposed: V1 and older V2 are refused; 2.2.3 is the first release that honours `integration.use` in its current meaning and `plugin.use`). Output umwayi cannot read is a refusal;
   3. `adapters/stdio/hook.py` and the plugin's `index.js` are regular files, not links, inside the umwayi source tree;
   4. **no managed config** (OC4 as proposed): refused when `/etc/opencode` exists (Linux), or `/Library/Application Support/opencode` or any `ai.opencode.managed.plist` under `/Library/Managed Preferences` exists (macOS);
   5. **no other config that can widen the gate** (proposed, OC7): refused when, from the workdir up to `/`, any `opencode.json`, `opencode.jsonc` or `.opencode` entry exists; or when a file in the global config directory (`$XDG_CONFIG_HOME/opencode`, else `~/.config/opencode`) named `opencode.json` or `opencode.jsonc` contains any of the quoted words `"permissions"`, `"permission"`, `"policies"`, `"plugins"`, `"plugin"`, `"agents"`, `"agent"`, `"experimental"`, `"enabled_providers"`, `"disabled_providers"`; or when that directory has a `plugins`, `plugin`, `agents` or `agent` entry. A file that cannot be read as UTF-8 text of at most 1 MB is a refusal. This is a text match, so a comment that names a key also refuses (the safe direction);
   6. the route of item 6 is allowed.
   `umwayi agent check NAME` runs the same checks and starts nothing. These checks hold at the start only. OpenCode reloads a changed config during a chat, so the starter rules in `adapters/opencode/rules.example.yaml` say No to any edit or shell command that names `opencode.json`, `opencode.jsonc` or `.opencode` (KNOWN-LIMITS 181).
9. **The second gate: permission requests.** Every `session/request_permission` is answered by the rules through the existing `permission_action` with `platform: opencode`, `kind` and `tool` only when they are short plain words (the title and `rawInput` are never in the action), with one logbook entry each. Yes is `once`, No is `reject`, Ask me first asks the owner, then `once` or `reject`. `always` is never selected. A request from a child session is answered the same way. A request with no `name` gets at most Ask me first.
10. **The canary.** After `session/new` the chat waits up to 30 s for the canary file to hold exactly the token (the 7b `gate_ready`). Not seen, or a different token: exit 2 with "could not be confirmed", one refusal entry, nothing of the owner sent, the agent stopped. The token is fresh for every start; the folder is private (0700) and removed on every path.
11. **The model is checked** (proposed, OC10): the `model` config option in the `session/new` answer must equal the agent's `model`. Otherwise exit 2 before the first prompt.
12. **No login by umwayi** (proposal 6 of design.md, unchanged by OC1 to OC5): `initialize` sends `clientCapabilities: {}`; `authenticate` is never sent. An `auth_required` error ends the chat with exit 2 and a line that says to run `opencode auth login` first.
13. **Logbook and secrets.** Nothing of the inline config, the token, the conversation, tool input or OpenCode's output is written to the logbook. Each gated tool call writes its own `umwayi check` entry (the plugin) and, when a permission request follows, one more (item 9).
14. **Tests** (10.R10), every one with a fake `opencode` started as a real child process:
   - the inline config bytes for each route, and that every name of item 4 is absent from the child environment;
   - each gate check refusing on its planted fault, and `agent check` showing the same;
   - the plugin under `node` with a small fake `ctx`: Yes, No, Ask me first for an asked and an unasked tool, a timeout, a missing hook, an exception, the evaluate hook, the canary written once;
   - a static check that `index.js` imports only `node:` modules and has no `eval`, `Function(` or network module;
   - the chat end to end: canary seen and not seen, a wrong token, the model compare, permission answers for each verdict, a child-session request, `always` never chosen, `auth_required`;
   - planted faults and mutation checks with counts in the pull request.
   The plugin tests need `node` on PATH. Without it they fail with a message, they do not skip.
15. **Known limits** are in `docs/KNOWN-LIMITS.md` items 180 to 187 and 190 (190 from 10.42), written with the spec and made true to the build in 10.51.

### 10.R14 Muse Spark Open as an OpenCode model (spec only, written Nov 11 (tasks.md 10.40); built after OpenCode and not before Dec 3 (MS5))

The owner asked on Nov 9 to include Meta's Muse Spark Open, subscription or free first, and answered on Nov 11: MS1 to MS4 as proposed in design.md, and MS5 stands (spec only, built after OpenCode). Nothing of this is built before Dec 3. Facts: `adapters/NOTES-layer10.md`, "Muse Spark Open as a platform" (Nov 9; not read again on Nov 11). Design: design.md "Muse Spark Open as an OpenCode model".

User story: as the owner, I want to run Muse Spark Open on my own machine through the same OpenCode front door, with the same gate, and never on a route that bills me by the token.

Acceptance criteria:

1. **A model, not a platform** (MS1): Muse Spark Open is an OpenCode agent, `platform: opencode`, with everything of 10.R13. No new platform name, command word or adapter.
2. **Free first means local** (MS2): one more `provider` value, `umwayi-local`, a custom OpenAI-compatible provider whose URL comes from a new agents.yaml key `base_url`, allowed only for that provider.
   - `base_url` is `http://` or `https://` with a host that is `localhost`, a loopback address, or a private address (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `fc00::/7`), a port, and an optional path; no user, password, query or fragment. Anything else is 64.
   - The provider entry in the inline config enables tool calls for the model and sets the recommended settings: temperature 1.0, top_p 1.0, and an explicit reasoning effort from a new key `reasoning_effort` (`low`, `medium` or `high`, default `medium`). The exact V2 field names are confirmed first (task 10.52); until then the route is refused.
   - `integration.use` allows `umwayi-local` only.
3. **No hosted route** for Muse Spark Open: OpenRouter, Together, Fireworks, Groq, Hugging Face and every other hosted provider are refused like every pay-as-you-go route (10.R13.6). A later paid route waits for the budget governor; OpenRouter's prepaid credits are the first candidate (they fail with 402 instead of billing beyond the balance).
4. **The licence notice** (MS4): when this ships, the README says "Built with Muse Spark Open", only after the owner has read `LICENSE.md` on Hugging Face and said so (task 10.55).
5. **Muse Code** (MS3): a separate platform for the closed Muse Spark under a Muse Code subscription, after Dec 3, with its own spec. Nothing of it is in this requirement.
6. **Tests:** the `base_url` validation (every allowed and refused shape), the inline config for `umwayi-local`, the refusal of each hosted provider, and the 10.R13 chat end to end with a fake `opencode` and `provider: umwayi-local`.

### Out of scope for layer 10 (Dec 3)

- A model client, model keys, or any network call by umwayi.
- Any ACP agent or platform other than Kiro, Claude Code through the pinned `claude-agent-acp` adapter (10.R11) and, once part 8 is approved and built, OpenCode (10.R13): Codex, Gemini CLI and others are refused as not gated.
- Kiro or Claude Code cloud sessions, background sessions, resuming or listing sessions, MCP configuration, model or effort choice. OpenCode's `model` is fixed in agents.yaml (10.R13.2) and cannot be changed during a chat.
- More than one agent at a time, and agents talking to each other.
- Spend limits (budget governor, Nov 17 to 22) and sandboxing (layer 11 proposes to defer it to its own spec after Dec 3, 11.R8).
- Windows and macOS.
- Changing any `.claude` or `.kiro` file.

## Layer 11: Linux-like features

Status: approved by the owner (tasks.md 11.0), with L11-Q1 to L11-Q13 answered as proposed and L11-Q14 changed: built now, not on Nov 14 to Nov 15. 11.R1 to 11.R7 are built in PR 31 (`umwayi/schedule.py`, `umwayi schedule`); 11.R7.8, the owner's real check (tasks.md 11.6), is not done. Facts with links, and what the docs do not say: `adapters/NOTES-layer11.md`. The candidates and why most of them wait: design.md, "Layer 11", section "The candidates".

User story: as the owner, I want my jobs and workflows to run on a schedule while I am away, using the scheduler Linux already has, so that nothing new decides when umwayi runs and every run still goes through the kill switch, the run lock, the rules and the logbook.

Scope for Dec 3 (proposed, design open question L11-Q1): **scheduled runs through systemd user timers** (11.R1 to 11.R7). The other candidates (file watching with inotify, SQLite, tmux, bubblewrap) are deferred or cut (11.R8). No new scheduler, file system or shell is built.

Layer 11 commands follow the layer 10 exit codes: 0 done, 2 a refusal or any error, 3 Ask me first, 64 a usage or config error. Never 1. (The steering file's older code 1 for refusals is not used by new commands.)

### 11.R1 The schedule file (`schedule.yaml`)

1. `schedule.yaml` in the root (or `--file PATH` inside the root) is read with the existing `miniyaml` reader: a normal file, not a link, at most 64 KB, UTF-8. One top key `schedules`, a list of 1 to 20 entries.
2. Each entry has exactly these keys:
   - `name`: lowercase letters, digits and `-`, starting with a letter, at most 32 characters, unique in the file;
   - `run`: `job` or `workflow`;
   - for `run: job`: `job` (a job name from the jobs file) and optionally `jobs_file` (a relative path inside the root, default `jobs.yaml`);
   - for `run: workflow`: `workflow` (a name from `workflows/`);
   - `every`: `daily`, `weekly` or `monthly`;
   - `at`: local time `HH:MM` (00:00 to 23:59);
   - `day`: for `weekly` one of `mon` to `sun`, for `monthly` a day from 1 to 28; not allowed for `daily`.
   No other key, no free text schedule (no `OnCalendar` string and no cron line from the file).
3. Cross checks: the jobs file and the job exist and validate (layer 6), and the job's `min_gap_days` is not longer than the schedule's period (daily 1, weekly 7, monthly 28 days); the workflow exists and validates (layer 8).
4. **The path rule.** Every path umwayi writes into a unit file or prints in a cron line (the root, the jobs file, the Python interpreter, the umwayi source folder) must be absolute, have no `..` part, be at most 1024 characters, and use only `A-Z a-z 0-9 / . _ + - @` (`@` added by W35 for a Homebrew Python path such as `/opt/homebrew/opt/python@3.13/bin/python3.13`; the owner reviews it). Otherwise the schedule is refused (64) with a line that names the path's role, never its text if it holds a control character. This avoids systemd specifiers (`%`), variable expansion (`$`), quoting, and cron and shell syntax, instead of escaping them.
5. Every problem is reported with a line number, all problems at once, as `umwayi agent validate` does (64).

### 11.R2 The files umwayi renders

1. For each entry, one systemd **user** service and one timer, from fixed templates in `umwayi/schedule.py`, named `umwayi-ROOTID-NAME.service` and `umwayi-ROOTID-NAME.timer`, where ROOTID is the first 8 hex characters of the SHA-256 of the root's real path (two roots never share a unit).
2. The service is `Type=oneshot` and runs exactly one umwayi front door, with no shell: `PYTHON -m umwayi --root ROOT run JOBS_FILE --job JOB`, or `PYTHON -m umwayi --root ROOT workflow run WORKFLOW`. PYTHON is the interpreter running `umwayi schedule install`. It sets only `PYTHONPATH` (the umwayi source folder), `WorkingDirectory=ROOT`, a start limit (`TimeoutStartSec`, proposed 30 min, L11-Q7), `TimeoutStopSec=15s` and `KillMode=control-group`, so a stop ends every process the run started.
3. The timer has one `OnCalendar=` from `every`, `day` and `at` (for example `Mon *-*-* 07:30:00`), `Persistent=true` (proposed, L11-Q6), `Unit=` naming its service, and `WantedBy=timers.target`.
4. Both files start with a comment that says umwayi wrote them, from which root and entry, and that `umwayi schedule check` compares them byte for byte.
5. `umwayi schedule show [NAME] --cron` prints the equivalent crontab line for owners without systemd. umwayi never installs a crontab (proposed, L11-Q2).
6. Rendering is deterministic: the same `schedule.yaml`, root and interpreter always give the same bytes.

### 11.R3 `umwayi schedule` commands

```
umwayi schedule validate [--file PATH]                  check schedule.yaml: 0 or 64; writes nothing
umwayi schedule show [NAME] [--cron] [--file PATH]      print the unit files (or cron lines) and where they go; writes nothing
umwayi schedule check [NAME] [--file PATH]              compare installed files with what umwayi would write: 0 or 2; writes nothing
umwayi schedule install NAME [--approved-by WHO] [--file PATH] [--date D]   write the two unit files: 0, 2, 3 or 64
umwayi schedule remove NAME [--file PATH] [--date D]    remove the two unit files umwayi wrote: 0, 2, 3 or 64
```

1. The unit folder is `$XDG_CONFIG_HOME/systemd/user`, or `$HOME/.config/systemd/user` when `XDG_CONFIG_HOME` is not set or not absolute (the user unit load path in NOTES-layer11.md). It must be a normal folder, not a link; it is created (with its missing parents) only by `install`.
2. **umwayi never runs `systemctl`, `crontab`, `loginctl` or any other program** for scheduling (proposed, L11-Q3). `install` and `remove` print the exact `systemctl --user` commands for the owner to run. `schedule.py` imports no program runner.
3. `check` reports, for each entry: installed and identical; not installed; changed by hand; not a regular file; a drop-in folder (`UNIT.d/`) next to it, which can override it; and whether the timer's enable link exists. It also lists `umwayi-ROOTID-*` units in the folder with no entry in `schedule.yaml`. It exits 0 only when every entry is installed, identical and has no drop-in, and nothing is left over.
4. `show`, `validate` and `check` write nothing, take no lock and are not stopped by the kill switch, like `umwayi logbook verify`.

### 11.R4 Install and remove: the kill switch, the rules, the run lock and the logbook

1. **install**, in this order:
   - `schedule.yaml` and the entry are valid (64);
   - the two rendered files already installed with identical bytes: "already installed", exit 0, nothing asked or written;
   - the kill switch: on or unknown stops it (3, one entry);
   - the rules, with `{"type": "schedule_install", "schedule": NAME, "run": "job"|"workflow", "target": JOB_OR_WORKFLOW, "every": EVERY}`: No stops it (2); Ask me first stops it (3, one queue item `Install schedule NAME?`, added once) unless `--approved-by WHO` is given, as for `publish-draft` (proposed, L11-Q4); Yes goes on;
   - the run lock (busy: 3, one entry);
   - each file is created with `O_CREAT | O_EXCL | O_NOFOLLOW` (an existing file that differs is never overwritten: 2), the service first, then the timer; if the timer cannot be written, the service just written is removed;
   - one logbook entry with the unit names, the folder, the SHA-256 of each file and who approved it; if it cannot be written, both files are removed and the answer is 2;
   - the output names the two files and the commands `systemctl --user daemon-reload` and `systemctl --user enable --now UNIT.timer`, and says that timers run only while the owner is logged in unless the owner enables lingering (`loginctl enable-linger`), which umwayi never does (L11-Q8).
2. **remove**, in this order:
   - the entry is valid (64); neither file present: "not installed", 0;
   - the timer's enable link exists: refused (2) with the commands `systemctl --user disable --now UNIT.timer` and `systemctl --user clean --what=state UNIT.timer` to run first;
   - a file that differs from what umwayi would write, a drop-in folder, or a file that is not a regular file: refused (2), the owner removes it by hand;
   - the rules, with `{"type": "schedule_remove", "schedule": NAME}` (proposed starter rule: Yes, because removing a schedule is the safe direction); No 2, Ask me first 3 with one queue item;
   - the timer, then the service, are removed; one logbook entry; if it cannot be written, both files are put back and the answer is 2;
   - the output says to run `systemctl --user daemon-reload`.
   remove is not stopped by the kill switch and takes no run lock, so the owner can always take a schedule away (the same reason `umwayi kill on` works with a broken logbook).
3. Messages never print the contents of a unit file, a jobs file or a workflow.

### 11.R5 What a scheduled run does, and never does

1. A timer starts only the command of 11.R2, which is an existing umwayi front door. That front door already checks, in order, the kill switch (3, one entry), the run lock (busy: 3, one entry), the rules (`run_job` or `workflow_step`) and the logbook, as layers 6 and 8 specify. Layer 11 adds no new way to run anything.
2. Only jobs and workflows can be scheduled. **Never `umwayi agent run`, `agent chat` or `agent login`** (proposed, L11-Q5): no agent runs unattended before the budget governor exists, and a sign-in needs the owner at the terminal.
3. A scheduled run gets the user manager's environment plus `PYTHONPATH`; umwayi adds no credential, and jobs and workflows start no agent and use no network.
4. When the start limit passes, systemd stops the whole run (SIGTERM, SIGKILL after 15 s). The logbook stays whole (crash safety, Layer 5 addendum); the run itself writes no entry for that stop, and the journal records it (KNOWN-LIMITS).
5. The run's exit code is the front door's: 0 done, 2 No, 3 Ask me first (kill switch, run lock, an approve step), and for `umwayi run` the layer 6 code 1 for a refusal (proposed: kept as is, L11-Q9). Any code but 0 shows the unit as failed in `systemctl --user status`.

### 11.R6 Fail closed

1. Any unexpected error in a `schedule` command exits 2 and leaves no file it created half way; the error text never holds file contents.
2. An unknown or malformed state (the unit folder a link, a unit file a folder, a drop-in folder, an unreadable file) is a refusal, never a guess.
3. `schedule.py` does not touch the network, imports no program runner, and stays standard library only.

### 11.R7 Tests

As for every layer: real child processes (`python -m umwayi schedule ...`), with `HOME` and `XDG_CONFIG_HOME` in a temporary folder, so the real `~/.config` is never touched. No systemd, cron, network or credential is needed or used.

1. Every bad `schedule.yaml` shape and every path rule case refuses with 64 and a line number, and writes nothing.
2. The exact bytes of both rendered files and of the cron line, for each `every`.
3. install and remove through every branch of 11.R4: rules Yes, No and Ask me first (one queue item, not two), `--approved-by`, the kill switch on and unknown, the run lock held, an existing different file, a linked folder, a logbook that fails (no file left), already installed, the enable link present, a changed file, a drop-in.
4. check reports each state of 11.R3.3.
5. The scheduled run end to end: the `ExecStart=` and `Environment=` lines of a rendered service are run as a real child process exactly as written; a job runs with its one entry; the kill switch on gives 3 and one entry; the run lock held by another process gives 3.
6. Code guards: `schedule.py` imports no `subprocess`, `os.system`, network or third party module, and no argument list anywhere names `systemctl`, `crontab` or `loginctl`.
7. Only exit codes 0, 2, 3 and 64 from `schedule` commands. Planted faults and mutation checks with the counts in the pull request.
8. The owner's real check on a machine with a systemd user manager (task 11.6): `systemd-analyze --user verify` on the rendered files, enable, one run, and the kill switch stopping a run. Not done until the owner runs it.

### 11.R8 Not in layer 11 for Dec 3 (proposed; the evaluation is in design.md)

- **File watching with inotify: cut** (L11-Q10). The standard library has no inotify, and `ctypes` would turn a bug into a crash that is not exit 2. inotify cannot tell an AI helper's own writes from anyone else's (a loop), drops events on overflow, is not recursive and misses network file systems. A timer covers the use case (the content loop picks up new articles on its next run). A systemd path unit may be specified after Dec 3.
- **SQLite for queryable state: deferred** (L11-Q11). No requirement before Dec 3 needs it, the plain files are small, and the logbook (with its hash chain) stays the only source of truth (B-Q1). After Dec 3: a read only index that is rebuilt from the files and never written by an AI helper.
- **tmux for long chats: cut from umwayi** (L11-Q12). The owner can already run `tmux new -s chat`, then `umwayi agent chat NAME` inside it, with no umwayi change. Starting tmux from umwayi would pass commands through a shell (not documented otherwise), give the chat the tmux server's environment instead of umwayi's filtered one, hold the run lock for hours, and let any process of the same user type into the chat (`send-keys`) or read it (`capture-pane`).
- **bubblewrap or a similar sandbox: deferred to its own spec after Dec 3** (L11-Q13). It is the most valuable candidate, but the layer 9 hook runs inside the agent's process tree and must write `.umwayi/` and `LOGBOOK.md`, so a sandbox around the agent cannot protect the logbook or the kill switch until the check moves outside it. Agents need the network, Ubuntu blocks unprivileged user namespaces by default, and Claude Code already runs its own bwrap sandbox for Bash (nesting not documented).

## Budget governor

Status: approved by the owner on Nov 9 (tasks.md B.0), with open questions B-Q1 to B-Q6 answered as proposed. Planned build Nov 17 to Nov 22, after the logbook hash chain (Nov 16); built early in PR 33 (B.1 to B.9 and umwayi's part of B.10; the owner's capture of one real export, B.10, is not done). The whole-system test and security scan on Nov 23 to Nov 26 cover it, including the telemetry receiver. It follows the same rules as every layer: fail closed, every change in the logbook, tests before it is used. Doc facts with links: design.md "Budget governor", section "Facts".

User story: as the owner, I want one unit for what every agent run costs, measured where it can be and declared or assumed at the worst case where it cannot, with limits per run and per day that stop a run before it starts or while it runs, so a runaway agent cannot spend without my knowing.

### B.R1 One unit (tasks B.1 to B.5)

1. **The unit UU is one US cent of estimated list price.** On a subscription, nothing is billed per token: UU then measures what the same use would cost at list price, so limits mean the same on every platform.
2. **The ledger stores whole micros of a dollar** (integers, never floats). UU = micros / 10000, rounded up, computed only when a limit is checked or a value is shown.
3. **`units.yaml`** in the root says how each platform's reading becomes micros. A reading is one of:
   - `usd_micros`: micros reported by the agent itself (Claude Code telemetry, B.R2);
   - `tokens`: tokens by type times a declared rate per model, in micros per million tokens;
   - `credits`: credits times a declared rate in micros per credit;
   - `runs`: one run times a declared flat value in micros.
4. **Every reading is tagged** `measured` (from the agent's own report), `declared` (from rates in `units.yaml`) or `unknown`. An unknown reading counts at the worst case value (`limits.unknown_worst_case`), never zero.
5. **Rates carry a date and a source** (a URL or "owner"). A rate or limit with no date or source is a validation problem (exit 64, with its line number). Any change to a rate or a limit is one logbook entry, written before the new value is first used. If that entry cannot be written, nothing starts (exit 2).
6. **Reserve, settle, release.** Before an agent starts, the per-run cap is reserved against every limit it counts toward. After the run, the reading is settled and the rest of the reservation is released. If the reservation does not fit, the agent is not started.
7. **Limits in UU** (placeholders until calibrated): per run 100, per day 500, per agent per day 300, per platform per day 400, unknown worst case 100. A day is the logbook date.
8. **Calibration,** only after at least 20 measured runs over at least 7 days: per run becomes 1.5 times the 95th percentile of measured runs, per day 2 times the median measured day. Each proposed change is shown with the data it came from, and each applied change is one logbook entry with that data (approved answer B-Q3: `calibrate` only proposes; the owner edits `units.yaml`, and that change is logged).
9. **Reaching a limit gives exit 3.** Before a start: the reservation does not fit. During a run: the measured cost passes the per-run cap; the agent is stopped as for the timeout (10.R4, 10.R11.11). The kill switch (exit 3) and a logbook failure (exit 2) are checked first and still win.
10. **`umwayi budget status`** shows, for today and for each limit: used, reserved and left in UU, and the share of used that was measured, declared and unknown. It starts nothing and writes nothing.
11. **Settled readings are chained logbook entries** (the Logbook hash chain addendum). The ledger is read from those entries; there is no second ledger file to drift from the logbook (approved answer B-Q1).
12. **A new action type `budget_check`** in the rules: `{"type": "budget_check", "agent": NAME, "platform": P, "reserve_uu": N, "left_today_uu": M}`, asked once per start after the reservation fits. Yes goes on; No gives exit 2; Ask me first gives exit 3 and one queue item `Spend up to N UU on agent NAME?`, once.

### B.R2 Telemetry for Claude Code (tasks B.6 and B.7)

1. **A receiver for one run.** For every Claude Code start (`agent run`, the cli chat and the ACP chat), umwayi runs a standard library `http.server` receiver on 127.0.0.1, on a random free port, for that run only, and stops it when the run ends.
2. **The agent's environment gets, set by umwayi:**
   - `CLAUDE_CODE_ENABLE_TELEMETRY=1`, `OTEL_METRICS_EXPORTER=otlp`, `OTEL_LOGS_EXPORTER=otlp`, `OTEL_EXPORTER_OTLP_PROTOCOL=http/json`;
   - `OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:PORT`;
   - `OTEL_EXPORTER_OTLP_HEADERS=x-umwayi-run=SECRET` (a fresh `secrets.token_hex(16)` per run);
   - `OTEL_METRIC_EXPORT_INTERVAL=5000` and `OTEL_LOGS_EXPORT_INTERVAL=5000`;
   - `OTEL_EXPORTER_OTLP_METRICS_TEMPORALITY_PREFERENCE=delta`;
   - `OTEL_LOG_USER_PROMPTS=0`, `OTEL_LOG_ASSISTANT_RESPONSES=0`, `OTEL_LOG_TOOL_DETAILS=0`, `OTEL_LOG_RAW_API_BODIES=0`, `OTEL_TRACES_EXPORTER=none`.
   
   These names are added to the ACP allowed environment (`CHILD_ENV_SET`, 10.R11.9) and to the run and cli chat environment, with their tests. Every other `OTEL_*` name the owner set, `BETA_TRACING_ENDPOINT` and `CLAUDE_CODE_ENHANCED_TELEMETRY_BETA` are removed, so no export goes elsewhere.
3. **What the receiver accepts:** only `POST /v1/metrics` and `POST /v1/logs`, from a loopback address, with the exact run header, `Content-Type: application/json`, a `Content-Length`, and a body of at most 1 MB (16 MB per run in all). Anything else is answered 401, 404, 411 or 413 and not read. The secret is compared in constant time.
4. **Counts only.** It reads `claude_code.cost.usage`, `claude_code.token.usage` (by `type`: input, output, cacheRead, cacheCreation) and the `claude_code.api_request` event (`cost_usd_micros`, `input_tokens`, `output_tokens`, `cache_read_tokens`, `cache_creation_tokens`, `model`). A count is a whole number from 0 to 10^12: an `asInt`, or for `claude_code.token.usage` an `asDouble` that is a whole number (W45); one point with both or neither is refused. Nothing else is read, kept or logged; a body is dropped as soon as it is parsed. `OTEL_LOG_USER_PROMPTS` stays off.
5. **One logbook entry per run:** run id, models, tokens by type, cost in micros (and UU), request count, and the tag. A run with no report is `unknown`, never zero, and counts at the worst case.
6. **`cost_usd` is an estimate** (the Claude Code docs say so). On a subscription it is the list price estimate the unit is defined by, not a bill.

### B.R3 Status, the rules and tests (tasks B.8 to B.10)

1. **B.8:** `umwayi budget status`, the `budget_check` action type, and its place in the start steps: kill switch, rules (`agent_run`), run lock, gate checks, the reservation (limits, then `budget_check`), the start entry, the start.
2. **B.9 tests**, as for every layer, with real child processes and a fake telemetry sender:
   - missing telemetry (unknown, worst case);
   - huge numbers (a value above 10^12 micros, negative, a float, or a string is invalid and settles the full reservation);
   - a wrong or missing header, a non-loopback peer, an oversize body, too many bodies;
   - a rate change (one entry before use; refused when it cannot be logged);
   - a limit hit before the start (exit 3, nothing started) and in the middle of a run (stopped, exit 3, settled);
   - the kill switch and a logbook failure winning over the budget;
   - no prompt or response text in any output.
3. **B.10:** capture one real Claude Code export by the owner and record its field names only (never values) in NOTES; the receiver's parser is checked against it.

## Whole-system test and security scan (S.1 and S.2)

Status: approved by the owner on Nov 10 (tasks.md S.0), with S-Q1 to S-Q16 answered as proposed (design.md, "Whole-system test and security scan", "Open questions"). Built Nov 10 to Nov 12, moved up from Nov 23 to Nov 26 (S-Q16): S.1 in one pull request, then S.2 in another. Facts with links: design.md, same section, "Facts".

User story: as the owner, I want one test that drives umwayi the way I use it, through every layer at once, and one recorded scan of umwayi's code, its adapter dependencies and its one network listener, so I know before Dec 3 what holds together, what a scan found and what nothing here can prove.

The two parts follow the rules of every layer: fail closed (a check that cannot run is "not done", never "passed"), every result written down, no secret in any output.

### S.R1 The whole-system test: what it is (S.1)

1. **Real commands, end to end.** Every step runs `python -m umwayi ...` (and the layer 9 hook scripts) as a real child process, in a fresh root, with `HOME`, `XDG_CONFIG_HOME` and `TMPDIR` in a temporary folder. Nothing is imported and called directly, except to read files back.
2. **Fakes only, no network, no account.** The agents are the existing fakes: the fake `claude` (also the fake telemetry sender), the fake `kiro-cli`, the fake `node` with the scripted ACP agent. No real Claude Code, Kiro, Node adapter, systemd, cron or network is used or needed.
3. **Across every layer at once,** in one root: memory, rules, queue, archive, the logbook with its hash chain, jobs and workflows, the AI helpers, the layer 9 hooks of Claude Code, Kiro and stdio, `umwayi agent` (check, run, and chat over cli and ACP), `umwayi schedule`, and `umwayi budget` with the telemetry receiver.
4. **One ordered day, then faults.** A scripted "owner's day" runs the layers in the order the owner uses them and checks the state after each step (S.R2). Each fault scenario of S.R3 starts from the end state of that day, in its own copy of the root, so one fault cannot hide another (proposed, S-Q2).
5. **After every scenario:** `umwayi logbook verify` exits 0 (or, for a tampered logbook, exactly 1 with the expected problem); `umwayi budget status` exits 0 or 2 as the scenario expects; no process the scenario started is still alive; only the exit codes each command may give were seen (0, 1, 2, 3, 64 per its layer; `agent`, `schedule` and `budget` never 1).
6. It includes the open whole-system items of earlier layers: 9.11 (the adapters) and the test part of 10.21 (the front door). The owner's real runs (10.21's real run of each platform, 10.31, 11.6, B.10) stay the owner's and are not part of S.1 (S-Q14).

### S.R2 The owner's day (S.1)

In this order, each step with the entries it must add to the logbook and nothing else:

1. A fresh root: `rules.yaml`, `agents.yaml`, `units.yaml`, `jobs.yaml`, `schedule.yaml` and one workflow, from the example files with the fake paths filled in.
2. Memory bundle, queue add and answer, one archive move and `archive verify`.
3. `umwayi check` for a few actions (Yes, No, Ask me first); `logbook seal --chain --by Owner`; `logbook anchor`.
4. One job run and one workflow run up to its approve step.
5. The layer 9 hooks: one Claude Code, one Kiro and one stdio hook call through the fake agents, each logged through the checked append.
6. `agent check` and `agent run` for Claude Code with a measured telemetry report; `agent run` for Kiro (declared or unknown); a cli chat and an ACP chat for Claude Code and an ACP chat for Kiro, each with one tool call through the hook and one ACP permission request.
7. `schedule validate`, `show`, `install --approved-by Owner`, `check` (installed, not enabled), the rendered `ExecStart=` run once as written, `remove`.
8. `budget status` (the measured, declared and unknown shares match the day), `budget calibrate` (not enough data), `logbook verify --anchor` with the anchor of step 3 shorter than now, and a new anchor that matches.

### S.R3 The fault scenarios (S.1)

Each from the end state of the day, in its own copy:

1. **A tampered logbook,** three ways: a hand edit of an old chained entry with the hash record rewritten (only the chain finds it); a budget settle edited so it no longer matches its shape (released not the reservation minus the reading), re-chained with the record rewritten (only the ledger shape check finds it); the same settle edited consistently (micros, UU and released together), re-chained (nothing but the anchor finds it, KNOWN-LIMITS 115); a truncated tail with the record rewritten (only the anchor finds it). For each: `verify` (1 with the expected problem, or 0 for the re-chained edit), every agent start, `check`, job, workflow, `schedule install` and `budget status` refused as their layer says; `kill on` still turning the switch on (exit 0, with the line that its entry could not be written); `schedule remove` refused with both unit files put back byte for byte, because its entry cannot be written (11.R4.2); and nothing written by any refusal.
2. **A lost reservation:** `umwayi agent run` SIGKILLed while the agent runs; the agent's process group stopped by the test; `budget status` shows the reservation counted in full; a start that no longer fits is refused (3); `settle-lost --by Owner` refuses while another run holds the run lock (3), then settles (0); the next start fits; `verify` 0.
3. **The kill switch in the middle of a run,** for each kind of start: `agent run` (Claude Code and Kiro), the cli chat and the ACP chat (Claude Code and Kiro), and a scheduled job started from its rendered `ExecStart=`. Each is stopped with exit 3 within the watcher's second plus the stop grace, nothing it started is left, the run is settled (measured, or unknown at the worst case), and `kill off` lets the next start go on.
4. **A schedule install with no systemd:** no `systemctl`, `systemd-analyze` or `crontab` on `PATH`, plus a fake `systemctl` first on `PATH` in a second pass that records any call. `install` writes the two files (0644) and prints the commands; `check` says not enabled; the fake `systemctl` was never called; the rendered service run by hand gives the job's entry; `remove` takes the files away.
5. **A limit in the middle of a chat** (B-Q6): an ACP chat passes `per_run` in its second turn; it is stopped with exit 3 and settled as measured.
6. **A crash in umwayi** during each of: an append (crash safety), a reservation, a settle and a schedule install, each through the planted fault hook; the next command recovers or refuses as its layer says, and `verify` ends at 0.

### S.R4 The security scan: what is scanned (S.2)

1. **umwayi's own code** (`umwayi/`, `adapters/*.py`, `adapters/*/hook.py`, `adapters/claude_acp/canary.py`): a static scan with a named tool (S-Q3), and umwayi's own code guards (no shell, no network import except the receiver's, program runners only in `agents.py` and `report.py`), checked again and listed.
2. **Every dependency of any adapter package.** Today that is one: `adapters/claude_acp/package-lock.json` (lockfile version 3, 115 packages, the adapter 0.101.0 and everything below it, including the Claude Agent SDK and its optional platform packages). Each is checked against public advisory databases with named tools (S-Q4), its registry signature is checked where the registry offers one, and every licence is listed (S-Q11). The core package has no dependency (`pyproject.toml`: `dependencies = []`); the scan says so and checks it.
3. **The Python interpreters** umwayi is tested on (3.10 to 3.13): each version is compared with the security releases the Python project lists (S-Q5).
4. **The telemetry receiver** (S.R5), **file modes** (S.R6), **links and paths** (S.R7) and **secrets in outputs** (S.R8), each with tests that run umwayi as a real child process.

### S.R5 The telemetry receiver (S.2)

1. **Loopback only:** it binds 127.0.0.1 and nothing else (the socket's own address read back, and a connect to every other address of the machine refused); a peer that is not loopback is refused even if it could reach it.
2. **The run header:** missing, wrong, a prefix of the secret, the secret plus one character, another run's secret, the header given twice, and a header name in another case; only the exact secret is accepted. The secret never appears in any output, entry or capture file.
3. **The size caps:** a body of exactly 1 MB is read, 1 MB plus one byte is 413 and not read; the 16 MB run total; a `Content-Length` larger than the body sent; a body larger than its `Content-Length`; chunked transfer; a compressed body.
4. **A slow client:** headers sent one byte at a time with pauses shorter than the 5 s socket timeout, and a body sent the same way. Required: no single connection holds the receiver past a fixed whole-request deadline, and the agent's run, its stop and its settle are not delayed by it (S-Q6).
5. **Many connections:** at least 200 connections opened at once and held open, from the agent's side. Required: the receiver does not start an unbounded number of threads, the run's own reports still count, and umwayi's memory and thread count stay bounded (S-Q7).
6. **After the run:** the port is closed when umwayi exits, on every way out (a normal end, the kill switch, SIGTERM, a crash).
7. Each case is a test. A case that shows a defect is fixed in S.2 with its test first (S-Q6, S-Q7), or, if the owner decides so, written into KNOWN-LIMITS.

### S.R6 File modes (S.2)

1. Every file and folder umwayi creates is listed with its mode under a umask of 022 and of 077: `LOGBOOK.md`, `.umwayi/` and everything in it (the hash record, the lock, the intent, `KILL`, the run lock), `queue.md`, the archive, drafts and the outbox, the systemd unit files, the canary folder, the telemetry capture file.
2. Proposed rule (S-Q9): a file or folder that can hold a secret or an approval-like token (the canary folder, the capture file, the intent while it holds an entry) is 0600 or 0700 whatever the umask; the unit files are exactly 0644; everything else follows the owner's umask. A test checks each.
3. umwayi never runs `chmod` on a file it did not create, and never widens a mode.

### S.R7 Links and paths (S.2)

1. For every file umwayi reads or writes, a test plants a symbolic link (to a file outside the root, to `/dev/zero`, to a folder) and a hard link where it matters, and a folder where a file is expected. Each is refused or handled as its layer says, never followed to write outside the root.
2. Every path umwayi takes from a user file or argument (`--root`, `--agents`, `--file`, `--prompt-file`, jobs files, workflow names, archive targets, `workdir`, `UMWAYI_TELEMETRY_CAPTURE`) gets `..`, an absolute path where a relative one is expected and the reverse, a name with a newline, a very long path, and a non-UTF-8 name.
3. A race (the file replaced by a link between the check and the open) is tested where umwayi opens with `O_NOFOLLOW` or `O_EXCL`, and listed as a known limit where it does not.

### S.R8 Secrets in any output or logbook entry (S.2)

1. Planted secrets in every place one can enter: the prompt (`--prompt`, `--prompt-file`, stdin), every environment variable a credential could be in (10.R12.6, `KIRO_API_KEY`, the owner's `OTEL_EXPORTER_OTLP_HEADERS`), file contents (memory, rules, the queue, an article, a jobs file, a unit file), tool inputs through the hooks, ACP messages, telemetry bodies (prompt and response attributes), the fakes' own output (`auth status` with an email), and error text from a planted crash.
2. After the day and every fault scenario, the scan searches every byte umwayi wrote or printed: stdout and stderr of every command, the logbook, the queue, drafts, the outbox, the archive index, `.umwayi/`, the unit files and the capture file. No planted secret, run header secret or canary token may appear, except where a layer says so on purpose (the prompt in a draft the owner asked for, if any; listed).
3. What umwayi cannot keep secret is listed, not hidden: the prompt in the process list for `--prompt` and for Claude Code (KNOWN-LIMITS 35, 44), the run secret in the agent's environment (KNOWN-LIMITS 110), the journal of a scheduled run.

### S.R9 Results and fail closed

1. The results are under `docs/`: one file, `docs/SECURITY-SCAN.md` (S-Q12), linked from `docs/security.md` and from the README's security row (tasks.md D.1, S.2.7): the date, each tool with its version, where it came from and how it was checked, the exact command, what it scanned, its result (or "not run" and why), each finding with its decision (fixed in PR N, accepted as KNOWN-LIMITS N, or false positive with the reason), and what the scan cannot prove (S.R10).
2. **Fail closed:** a scan that could not run (no network for an advisory database, a tool that would not install) is recorded as not run, never as a pass. A finding nobody decided on blocks the freeze (proposed, S-Q8).
3. **No new runtime dependency.** The scan tools are never a dependency of `umwayi` or of an adapter, are never committed, and run from a throwaway environment outside the repo (S-Q3, S-Q4). The CI workflow is not changed for Dec 3 (proposed, S-Q13).
4. S.1 and S.2 add tests to the normal suite (`python -m unittest discover -s tests -t .`), which still needs no network and no third party package. The scan commands themselves are not tests.

### S.R10 What the scan cannot prove (written into SECURITY-SCAN.md and KNOWN-LIMITS)

1. That there is no vulnerability: a static scan finds known patterns, an advisory scan finds known advisories for the exact versions in the lockfile, and both say nothing about defects nobody has reported.
2. Anything about code it cannot see: the prebuilt programs inside the Claude Agent SDK's platform packages, the real Claude Code and Kiro programs, the owner's Node and Python builds, and the operating system.
3. That a pinned version is honest: lockfile integrity hashes and registry signatures prove the files are the ones published, not that what was published is safe.
4. Anything against a process of the same user. umwayi, its agents and the owner's other programs run as one user; such a process can read the agent's environment (the run secret), write the logbook and its record, change unit files, or send telemetry. The chain, the anchor and the kill switch make some of this visible; none of it is prevented (the boundary of every layer, S-Q10).
5. What the real platforms do: the fakes follow the docs, and every place where the docs are silent (NOTES files) stays unproven until the owner's real runs.
6. That the tests are complete: mutation checks show the tests catch the faults that were tried, not every fault.

## Layer 12: Web interface (the view)

Status: in scope before Dec 3 (the owner, Nov 10; it was a non goal until then). **Changed by the owner on Nov 11 (UI-Q12 to UI-Q16):** the scene is the Kenyan highlands at dusk, drawn to look like real life; the eleven stations are natural features scattered by how closely each works with the shepherd; the scene is also the hero of the umwayi-os home page (12.R12 to 12.R15). PR 39 is reworked on that brief. **Changed again by the owner on Nov 11, round 2 (UI-Q17 to UI-Q22):** three tiers chosen by a device query with a visible switch (12.R16); two parts, a public site in Next.js on Vercel and the owner's live view that stays one static file, sharing one scene module (12.R17, 12.R18); fixes to the Standard scene and the home page layout (12.R19); a forest, flowing water, a Maasai shepherd and real looking animals (12.R20); the owner keeps the timeline and no scope is cut (design.md, "Hours and schedule effect"). Requirements 12.R1 to 12.R11, design.md "Layer 12" and tasks.md UI.0 to UI.5 are written in the UI.0 pull request and wait for the owner's approval; nothing is built. The owner's answers UI-Q1 to UI-Q5 are recorded (design.md, "Open questions for the owner (layer 12)"); UI-Q6 to UI-Q11 are open, each with a proposed answer. The owner's first design reference (a 3D shepherd hillside in three.js with eleven stations) was a starting point; the Nov 11 brief replaces its look. Facts with links, and the owner's interface check: `adapters/NOTES-layer12.md`.

User story: as the owner, I want to see the state of umwayi-os as a calm place I can look at, with real counts from my own root, and one panel that lists the real tests only I can run, so that I can tell at a glance what is open, what is stopped and what I still have to check, without the page being able to change anything.

The view looks. It reads one file of counts, and it keeps notes the owner types into the page. Opened from disk, and on the public site, it never writes to the repo, runs a command or calls a network. **Since W6 is built (Nov 12, product.md rule 10):** the owner's live view, served by `umwayi serve` from `http://127.0.0.1:PORT`, may send the same request the command line would to its own origin and to nothing else, through one client module (W6.R2.5, W6.9), and may do only what the closed route table of W6.R8 lists. The page client (W6.9) is built and merged (Nov 12).

### 12.R1 Where it lives and how it is built (UI-Q1, UI-Q2)

1. All of the interface is in a new top level folder `ui/`, outside the `umwayi` package. The one change to the core is the read only command `umwayi view snapshot` (12.R4). The core package stays standard library only (CC-7); no module of `umwayi/` imports anything from `ui/`, and `ui/` imports nothing from `umwayi/`.
2. `ui/package.json` has two dependencies, both with an exact version and no `^`, `~` or range: `three` **0.187.0** and `esbuild` **0.28.2**. `ui/package-lock.json` is committed; every package in it has a `sha512` integrity hash and comes from registry.npmjs.org, as for `adapters/claude_acp/`. `node_modules/` is never committed.
3. The owner installs with `npm ci --ignore-scripts` and builds with the command in `ui/README.md`. **umwayi never runs npm, node or a browser.** No test of the normal suite runs npm or needs it.
4. The build writes one self contained page, `ui/dist/index.html` (script, styles and every texture inline), and `ui/dist/build.json` (the SHA-256 of every file in `ui/src/`, of `ui/package-lock.json` and of `index.html`). **The built page is committed.** The repo's `.gitignore` ignores `dist/` and `build/`, so it gets an exception for `ui/dist/`.
5. The page needs no server: it works when opened from disk (`file://`).
6. **The page stays under about 2 MB** (script, styles and everything else inline). No photograph, texture file or model is embedded or downloaded: all realism is generated in code (12.R12).
7. **Since Nov 11, round 2 (UI-Q18):** the public site is a second top level folder `site/`, also outside the `umwayi` package, with its own pinned `package.json` and lockfile (12.R17). The scene code lives once, in `ui/`, as a module both the owner's page and the site use (12.R18). Points 1 to 6 stay the rules of `ui/` and of the owner's live view.

### 12.R2 The page makes no request, writes nothing and runs nothing (UI-Q2, UI-Q5)

This is the rule of **the owner's live view** (12.R18) opened from disk, unchanged. **For the live view served by `umwayi serve` (W6.R2.3) point 1 becomes "makes requests to its own origin only":** one client module sends relative `/v1/` requests with the token in memory (W6.R2.5, built in W6.9); points 2 to 4 hold unchanged. The public site (12.R17) is allowed one more thing only: it may fetch its own assets from its own host, and it sends nothing to a backend. Everything else in this section holds for the site too (no analytics, no storage, no third party address loaded).

1. The built page makes **no network request** of any kind: no CDN, no web font, no analytics, no `fetch`, `XMLHttpRequest`, WebSocket, beacon, image, stylesheet or script loaded from anywhere but the page itself. All fonts are system fonts.
2. The page writes nothing to the repo and nothing to any storage: no `localStorage`, `sessionStorage`, cookie or IndexedDB. Typed notes live in the page's memory only and are lost when the page closes (12.R7). The page cannot run a command or start a program.
3. The one way data gets in is a file the owner picks (12.R4.9). The page validates it as untrusted input (12.R9).
   The home page (12.R15) has plain links. A link is an anchor the owner clicks; the page itself makes no request, and nothing is prefetched. The only web addresses in the page are the XML namespace name three.js carries and the exact addresses of those links and of the install command (the repo and its docs folder); a test lists them.
4. Nothing from a snapshot or from the owner's notes is put into the page as HTML. Text is set as text, never as markup.
5. **A second lock on the same door.** The page carries a Content-Security-Policy `<meta>` tag that denies everything (`default-src 'none'`) except its own inline script and style, allowed by hash, and images from `data:`. Even if a request were written by mistake, the browser would refuse it. The page loads no texture, image or model file: textures are made in code or inlined as data, and none of three.js's file loaders (`FileLoader`, `ImageLoader`, `TextureLoader`) is bundled.

### 12.R3 The eleven stations: natural features, not buildings

1. The scene has a lantern at the centre (12.R13.3) and eleven stations around it. A station is a **natural feature of the land**, not a podium, and not a building with a sign or a board. **There are no podiums, no paths and no label boards.** Each station acts out one function of umwayi-os as a set of still poses and the short moves between them (12.R5.8), and is one module of `ui/src/stations/`.
2. The mapping (UI-Q13):

   | station | feature |
   | --- | --- |
   | Memory | a spring pool |
   | Rules | a drystone wall with gates |
   | Queue | a sheepfold |
   | Archive | a cave in a rock face |
   | Logbook | a standing stone with growth rings |
   | Automation | a river with a water wheel |
   | AI helpers | a sheepdog and a herd |
   | Workflows | a stream through connected pools |
   | Adapters | a ford or a bridge over the river |
   | Kill switch | a lone gate and latch with a red lamp |
   | Budget | a rain water tank with a level |

3. **Names appear only on hover or keyboard focus** (and in the list view and the panel). At rest nothing in the picture is written. Each feature still has a real `<button>` over it, so a screen reader and the keyboard reach all eleven (12.R6.1). A hover or focus brings the name up with a short ease and lifts a little warm light on the feature; both ease away.
4. Words are the product's words: rules, queue, archive, logbook, AI helper, Yes, No, Ask me first, kill switch. Short sentences, no em dashes.
5. Each station has a name, a state (built or planned), two short lines, the command that belongs to it and, when a snapshot is loaded, the counts of 12.R4 that belong to it. Stations and layers: Memory 1, Rules 2, Queue 3, Archive 4, Logbook 5, Automation 6 and 11 (jobs and scheduled runs), AI helpers 7, Workflows 8, Adapters 9 and 10 (the hooks and the front door), Kill switch 8, Budget the budget governor.
6. **A planned part is never shown as built.** Budget is built (PR 33); the panel says that B.10, the owner's capture, is not done. The `planned` state stays in the code (a dim, unlit version of the feature) and no station has it today (12.R8).
7. Red, mint and amber carry meaning only at Rules (the three answers), Kill switch (a red lamp when on) and Logbook (a broken chain, 12.R4.4). Everywhere else warm light is light, not a signal. The lantern's warm light is the brightest point of the picture.
8. Without a loaded snapshot the page shows a sample world and says "sample" in a small label. Sample and real counts are never mixed in one scene.
9. Counts drive the scene as follows. Queue: sheep waiting at the fold for open rows, stones in a cairn for answered. Rules: small lamps on the wall by verdict. Logbook: beads round the stone for chain length. Kill switch: the gate shut and the lamp lit for on and for unknown. Automation: lit spokes of the wheel for the schedules. Budget: the water level for today against the last seven days. Memory, Archive, Workflows, AI helpers and Adapters show no count today, because the snapshot has none for them.

### 12.R4 `umwayi view snapshot` (UI-Q3)

User story: as the owner, I want one command that writes the counts the page needs and nothing else, so the page can show my real state without ever reading my files.

```
umwayi view snapshot [--out PATH] [--date D]    read the counts, write one JSON file and one logbook entry
```

1. **Read only.** It changes nothing in any layer: not the queue, the rules, the archive, a draft, a unit file, the kill switch or the budget. It writes exactly two things: the snapshot file and one logbook entry. It calls no program and makes no network call. `umwayi/view.py` imports only the standard library and none of `subprocess`, `socket`, `urllib`, `http`, `ctypes`.
2. **Counts only.** The file holds integers, booleans, one of the fixed words below and dates made by umwayi. **No text from any file** (no title, answer, recommendation, rule id or text, schedule or job name, archive pointer, memory line, prompt or logbook line), **no path of any kind and no secret.** The file has these fields and no other:

   ```
   {
     "schema": 1,
     "date": "2026-11-10",
     "queue":       {"open": 3, "answered": 12},
     "rules":       {"yes": 7, "no": 6, "ask": 2},
     "logbook":     {"entries": 312, "chain_length": 280},
     "budget":      {"days": [{"date": "2026-11-04", "used_uu": 0}, {"date": "2026-11-05", "used_uu": 12}, ...]},
     "kill_switch": "off",
     "schedule":    {"entries": 3, "installed": 1, "enabled": 0}
   }
   ```

   - `queue`: rows with status open and with status answered in `queue.md`.
   - `rules`: rules in `rules.yaml` by verdict (`yes`, `no`, `ask`).
   - `logbook`: entries in `LOGBOOK.md`, and how many of them are in the hash chain (`chain_length` is 0 before the chain starts).
   - `budget.days`: always seven entries, oldest first, the last one is `date`; UU used on each of those logbook days, the same number `umwayi budget status` shows as used (settled plus reserved in full), as whole numbers.
   - `kill_switch`: `on`, `off` or `unknown` (a state umwayi cannot tell is `unknown`, and the page treats it as on).
   - `schedule`: entries in `schedule.yaml`, how many are installed exactly as umwayi would write them, and how many have their timer enabled (the same read as `umwayi schedule check`; nothing is run).
3. A part that cannot be read (a missing or broken `rules.yaml`, a malformed `queue.md`, a `schedule.yaml` that fails validation) is `null`, never zero and never a guess. The page shows `null` as unknown. A `schedule.yaml` that does not exist is 0 entries, not `null`. Every integer is whole, from 0 to 1000000000.
4. **The tamper check runs first.** The command checks the logbook as every writer does (the whole-file hash and the hash chain, `read_checked`). If the logbook is broken it exits **1**, prints which check failed (never a line's text), and **writes nothing**: no snapshot and no entry. Whether a broken logbook should instead produce a snapshot that says so is open (UI-Q6).
5. **One logbook entry** through the checked append, after the file is written: the source `umwayi view snapshot`, the file's name inside the root, its SHA-256 and the date. Not its content. If the entry cannot be written, the file is put back as it was (or removed if it was new) and the exit is 2.
6. **The file.** The default is `.umwayi/snapshot.json` in the root. `--out PATH` must stay inside the root, end in `.json`, be at most 1024 characters and have no `..` part. It is written through the shared atomic writer. It replaces only a regular file that was written by this command earlier (it parses and has exactly the fields above) or a path that does not exist. A link, a folder, a hard linked file or any other existing file is refused (64), so `--out rules.yaml` can never overwrite anything. The mode is 0600 whatever the umask (the owner's instruction for UI.2, Nov 11: it holds counts only, but a private file is the safer default, and the page reads it as the same user; this replaces "follows the owner's umask"). `.umwayi/snapshot.json` is added to `.gitignore`.
7. Same input, same bytes: the file has fixed key order, two spaces of indent and a final newline. `--date D` sets `date` and the end of the seven days, as for every command.
8. **Exit codes: 0 done, 1 the tamper check failed (nothing changed), 64 a usage or config error** (a bad `--out`, a bad `--date`, a file that is not ours). An unexpected error exits **2**, never 0, 1 or 3 (rule 8). It never exits 3: it asks the rules nothing and is not stopped by the kill switch, because it starts no run and the owner needs it most when the switch is on. Messages never print file contents.
9. **How the page reads it.** The owner picks the file in the page with a file picker (or drops it). The page reads it in the browser with `FileReader`, so it makes no request (UI-Q7).
10. The snapshot is only as fresh as the last command. The page shows the snapshot's `date` next to the scene, and says "sample" when there is none.

### 12.R5 Calm by default (UI-Q4)

1. **Nothing flashes or blinks.** No element changes brightness or colour in a repeating way, and nothing pulses, flickers or strobes, at any speed. The rule is stricter than the WCAG limit of three flashes a second.
2. **No autoplay.** With no input the scene is a still picture: after the first frame is drawn, the page draws nothing more and uses no animation frame. (Wind in the grass, drifting mist, fireflies, a sky that moves and sheep that walk by themselves are all gone.) **Changed by the owner on Nov 11, round 2 (UI-Q21):** the river's water flows by itself (12.R20.2) and, in High only, distant birds fly (12.R20.5). These are the only things that move without input. They stop with reduced motion, in Calm mode and while the scene is off screen or the page is hidden; the rest of this section holds.
3. **Motion only after a click or a cursor move, and it eases to rest.** A selection (click, tap, key or label) flies the camera to the station and plays that station's short action once. A cursor move gives a small slow parallax. Every motion uses an ease out curve, ends in a finished state within 3 seconds of the last input (5 seconds in calm mode), and then the page draws nothing again. "Replay" in the panel plays the station's action once more.
4. **`prefers-reduced-motion: reduce` switches off all movement and shows still frames.** No camera flight (the camera jumps), no parallax and no tween. Each station's action is a short list of still poses (for Rules: Yes, No, Ask me first), and the panel steps through them with Previous and Next buttons. The setting is read at start and when it changes while the page is open.
5. **A visible calm mode toggle** (a real button, labelled "Calm mode", reachable by keyboard, in the top bar). Calm mode lowers contrast and brightness of the scene, glow and lines, slows the easing, and hides the sky arcs. Its start state and a floor for text contrast are open (UI-Q9).
6. **Dark, low brightness colours and no large pure white area.** The palette is the nightwatch palette of design.md. In the overview, at 1440 by 900 and at 390 by 844, in normal and in calm mode: the mean luminance of the picture is at most 0.20; no connected area of more than 0.5 percent of the picture has all three channels at 240 or more; the page background is never white. Bloom is capped so a lantern does not wash out. These numbers are proposed; UI.1 may tighten them after the owner sees the screenshots, never loosen them.
7. **Clean and less congested.** Smooth, soft lit, anti-aliased, no pixelation, dither or scan lines, and few things on screen. At rest the overview shows **no label at all**, only the picture and the top bar; a name shows for the hovered or focused feature only (12.R3.3). Trails of light (12.R13.5) are drawn only for the selected, hovered or focused station and the stations it works with. There is no constellation, aurora, firefly or circuit pulse, and nothing in the scene moves by itself: no wind, no swaying grass, no drifting cloud (flowing water and, in High, distant birds are the owner's exceptions of Nov 11, round 2; 12.R5.2). Since round 2 the trails are drawn faintly at rest from the default view (12.R19.4).
8. The same station logic serves all of this: a station is a set of poses and the short moves between them (12.R3.1), so a click plays the moves and reduced motion shows the poses.

### 12.R6 Access

1. Every station has a real `<button>` placed over its feature, with the station's name. Tab reaches all eleven in the order of the list view; arrow keys move between stations, Enter or Space selects, Esc returns to the overview, and the focus is always visible (the name appears on focus). The panel is a landmark with a heading; opening it moves focus into it and closing it returns focus to the button.
2. **A list view** of the eleven stations (a plain `<ul>` with the same words, the same counts and the same state) is reachable from a link in the top bar, and is shown automatically when WebGL is missing or fails (UI-Q8). **Since Nov 11, round 2 (UI-Q17):** the list view is tier 1, not a mode of the scene page: the tier switch of 12.R16.3 replaces the List view button, and tier 1 is also what shows with no JavaScript. The page works completely, with the home content and the checks panel, without WebGL.
3. Text contrast is at least 4.5 to 1 against what is behind it in normal mode (the glass panel and labels included) and not below the floor of UI-Q9 in calm mode.
4. The phone layout at 390 pixels: the panel is a bottom sheet, the labels do not overlap, and the page holds at least 30 frames a second while moving on an integrated GPU at 1440 by 900 (it lowers the pixel ratio when it does not).
5. The page has a `lang`, a title, and a text alternative that says in words what the scene shows and where the list view is.

### 12.R7 The owner checks panel (UI-Q5)

1. A panel in the page, opened from the top bar and from the list view, lists the physical tests only the owner can run, in this order: **10.21** (one real run of each platform), **10.31** (the first real Claude Code ACP chat and the real Kiro login), **11.6** (the real systemd check), **B.10** (the capture of one real Claude Code telemetry export), **10.37** (the real field names of `auth status --json`, steps B1 to B3 of the 10.31 run) and the **interface check** (the owner's check of this page, `adapters/NOTES-layer12.md`, tasks.md UI.5).
2. Each check shows: its id and name, why it is open, its steps in order with the exact command in a code block, what to expect, and what to record. Each step has a checkbox and a text field for the result. The steps are the ones in the NOTES file named for the check (`adapters/NOTES-layer10.md`, `adapters/NOTES-layer11.md`, `adapters/NOTES-layer12.md`); every command in the page is found word for word in its NOTES file (a test checks this).
3. **The page cannot tell whether a check passed.** A check is "not done" until the owner ticks every step, and then it says "ticked by you", never "passed" or "verified". Nothing here is ever shown as done by default.
4. **Results stay in the page.** Ticks and typed results are kept in the page's memory only (12.R2.2), and the panel says so: "These notes are lost when you close this page. Export them first."
5. **Export as text.** One button writes all checks, with their steps, ticks and results, as plain text into a text area (selected for copying), with a Copy button and a Download button (the browser saves a `.txt`; the owner chooses where). The text ends with the line "These are your notes. umwayi did not run or verify anything." The export is made in the browser; nothing is sent.
6. The panel reminds the owner of the NOTES rule: record field names, exit codes and version strings, never a value. A result field that looks like a value (an email, a URL, a long token-like string) is marked with a warning; the export still works.
7. **The interface never writes to the repo, runs a command or calls a network** while doing this. The commands in the panel are text for the owner to type.

### 12.R8 A liberal society view, for later (design only; nothing of layer 13 is built)

1. Layer 13 has no requirements yet. This requirement only makes sure the view can take it later without a rewrite, and builds none of it.
2. The owner named three things the view should show once layer 13 exists: **review dates, reopened decisions and petitions**. Each would be a station, drawn only when layer 13 is built and a snapshot carries its counts. Until then no such station, ghost or label exists in the page or in the list view.
3. The extension points built now, and only these: the stations are a list of modules registered in one file; the ring layout takes any number of stations (a test lays out 14 fake ones with no overlapping label); the snapshot is versioned (`schema`), and the page accepts only schema numbers it knows; and a station has a state, built or planned.
4. The shape proposed for a later schema 2 is in design.md ("A liberal society view, for later"). It keeps the rules of 12.R4: counts and dates only, never a title, a name or the text of a petition.
5. Whether and how these stations are drawn is decided when the layer 13 spec exists (UI-Q11).

### 12.R9 Fail closed

1. The page treats the snapshot as untrusted. The file must be at most 4 KB and parse as JSON; it must have exactly the fields of 12.R4 with the right types, no extra field, and every number whole and in range. Otherwise the page shows "This file is not a snapshot of this version" and loads nothing; it never shows a partly checked file.
2. A `null`, an unknown `kill_switch` word or a missing part is drawn as unknown. Unknown is never drawn as zero or as fine.
3. Any error in the page's own code shows a plain message and the list view. It never shows a blank page, and never invents a count.
4. `umwayi view snapshot` follows 12.R4.8: any unexpected error exits 2 and leaves no half written file; the error text never holds file contents.

### 12.R12 The look: real life, generated, light enough (UI-Q12)

1. **Imagery resembles real life, with more detail, not less**: leaning photoreal. In tiers 1 and 2 (12.R16) everything is generated in code (tier 3 may load asset files from the public site's own host, 12.R16.4): terrain from noise, light from physical lights and a sky made for the scene, surfaces from procedural noise (bump, colour variation, strata), plants from instanced shapes. **No photograph, no texture file, no model file, no downloaded image, no font.** The page stays under about 2 MB (12.R1.6).
2. The picture has relief (rolling hills with real height, a river valley), a sky with soft cloud and a low warm glow, long shadows, aerial haze that softens the distance, water that reflects the sky, and surfaces with grain: grass, rock, soil, wood, wool, iron. Filmic tone mapping and a capped bloom (the lantern only) finish the picture.
3. **An automatic lower detail mode for weak machines.** The page starts in high or low detail from what it can tell (software rendering, few processor cores, little memory) and steps down at run time after sustained slow frames: first a lower pixel ratio, then no bloom and no multisampling (two steps; a third, no shadows and fewer plants, was cut by the owner on Nov 11). The low mode keeps the same scene, the same stations and the same rules of 12.R5. The address `#detail=high` or `#detail=low` forces a mode (for tests and for the owner).
4. Calm mode, reduced motion, text contrast of 4.5 to 1, no large white area and the dark, low brightness picture of 12.R5 all hold in the real life look. Realism never means bright: dusk, low light, the lantern as the one bright point.

### 12.R13 The place and the layout (UI-Q13, UI-Q14)

1. **The place is the Kenyan highlands at dusk**: rolling hills with real height, a river valley, umbrella thorn acacia and African pencil cedar, grass and rock, **Mount Kenya on the horizon** (two jagged peaks, Batian and Nelion, with snow holding the last light), low warm light.
2. The land is one function of position, `heightAt(x, z)`, shared by the ground, the plants and the stations, so everything stands on the same ground.
3. **The centre** is a **hanging lantern on a shepherd's staff**, held by a plain silhouette shepherd figure with a dog beside. It is the brightest point of the picture and the origin of the layout.
4. **Not a circle, no even angles.** The eleven stations are scattered on different ground (hillsides, the valley floor, the river bank), some close to the lantern and some far, **by how closely each works with the shepherd**. The default distances and bearings are fixed in the design (a seeded layout) and in `ui/src/world/layout.js`. No two stations overlap at any distance they can reach (12.R14), and all eleven are reachable by keyboard.
5. **Connections**: streams and trails of light link the stations that work together. There are no drawn paths. A trail is a row of small soft lights that follows the ground between two stations. Trails are shown for the selected, hovered or focused station only, ease in and out, and are hidden in Calm mode. **Changed on Nov 11, round 2 (UI-Q20):** every trail between related stations is drawn faintly and still at rest so it is clearly visible from the default view; the trails of the station in focus are brighter; Calm mode draws them fainter, not hidden (12.R19.4).
6. The camera shows the whole scene in the overview, low enough to show the horizon with Mount Kenya. Selecting a station flies to a view from the lantern side, with the station in the left third (the top third on a phone).

### 12.R14 Distance follows need (UI-Q15)

1. **When a snapshot is loaded (UI.3), a station moves closer to the lantern when it needs the owner now and drifts out when it is quiet.** Needs are numbers from 0 (quiet) to 1 (needs the owner now); examples: open queue items, an Ask me first, a budget warning, the kill switch on.
2. **The position function is built in UI.1 and takes only numbers**: `stationPositions(needs)` gives every station's ground position. UI.3 only feeds it the numbers made from the snapshot. A station without a need is at its default distance.
3. The distance is `d0 * (1.2 - 0.5 * need)`, so a need of 0.4 gives the default `d0`, a need of 1 gives 0.7 of it and a need of 0 gives 1.2. A station on the river moves along the river towards the point nearest the lantern instead. No two stations overlap: the function pushes them apart, the same way every time, and never closer to the lantern than the shepherd's own space.
4. The move is slow and eased: the stations ease from where they are to where they should be, ending within **3 seconds** (5 seconds in Calm mode), and a new set of needs in the middle of a move starts from where the stations are. **With reduced motion the stations jump** to their places. At rest nothing moves.
5. A need that is missing, not a number or outside 0 to 1 is taken as the default need (0.4), never as 0 or 1, so a bad file cannot make the picture jump about.

### 12.R15 The home page: one page, two modes (UI-Q16)

1. **This scene is the hero of the umwayi-os home page.** One page, two modes: a visitor sees the **sample world** with the home content; loading a snapshot (UI.3) makes the same page **the owner's live view**. **Changed on Nov 11, round 2 (UI-Q18, UI-Q19):** the visitor's home page is the public site (12.R17), rendered by the server; the owner's live view is the static page of `ui/` (12.R18). Both show the same home content and the same scene; only the live view loads a snapshot.
2. **Home content**, over and below the scene, in the product's words and short sentences:
   - the **title** and a **one line promise**;
   - a **status strip**: kill switch, budget used, queue open, logbook chain. Each shows the sample value with the word "sample" until a snapshot is loaded, then the real value with its date;
   - **install and first commands** with a **Copy** button for each: the clone and install lines and a few first commands (`umwayi memory bundle`, `umwayi queue add`, `umwayi check`, `umwayi logbook verify`). A copy writes to the clipboard **only on the click**; there is no network;
   - **links**: the repo, the docs, the Devpost page and the demo video. The Devpost and demo video addresses are **placeholders marked "link to come"** until the owner supplies them. A link is a plain anchor the owner clicks; the page itself makes no request.
3. The content has the same dark palette, the same 4.5 to 1 text contrast in normal and Calm mode, works without WebGL, and does not need the scene to read.
4. The home content never shows a planned part as built and never shows a sample value without the word "sample".

### 12.R16 Three tiers, chosen by a device query, with a switch (UI-Q17)

1. **Tier 1, List**: the plain list of the eleven stations with the full home content. It is for a slow network, no WebGL or no JavaScript. It is plain HTML that reads and works with no script at all.
2. **Tier 2, Standard**: the scene of 12.R12 to 12.R15, light on data (about 1 to 2 MB), with the fixes of 12.R19 and the additions of 12.R20. Its lower detail mode (12.R12.3) still works inside the tier.
3. **Tier 3, High**: much closer to photographic, with heavier assets, only for a fast network and a capable GPU. Wildlife at the edge of the scene is in High only (12.R20.5).
4. Tier 3 may load texture and model files from the public site's own host. Each file has its source and licence recorded in `adapters/NOTES-layer12.md` (free licences only, CC0 preferred). No file is loaded from any other host. The Standard scene draws first, so the page is never blank while High loads, and High falls back to Standard if a file fails.
5. **The device query** runs in the browser only. It reads what the browser offers: the processor cores (`navigator.hardwareConcurrency`), the device memory (`navigator.deviceMemory`, where present), the Network Information API (`navigator.connection`: effective type, downlink, Save-Data, where present), the GPU renderer hint (`WEBGL_debug_renderer_info`, where present), the screen size, `prefers-reduced-motion` and WebGL itself. **These hints are never sent anywhere**, never stored and never written to the address.
6. **The choice is one pure function**, `chooseTier(env, options)`, tested first (12.R10.4):
   - no WebGL, Save-Data on, or an effective type of `slow-2g` or `2g` gives List;
   - High only when every needed hint is known and good: an effective type of `4g` with a downlink of at least 10 Mbit/s, at least 8 cores, at least 8 GB of memory where it is reported, a renderer that is not a software one, a screen whose shorter side is at least 720 CSS pixels, no reduced motion and no Save-Data. A browser without the Network Information API (Safari, Firefox) gets Standard and can choose High with the switch;
   - otherwise Standard;
   - the owner's live view passes a highest tier of Standard and ignores the network (it is a file on disk).
7. **A visible switch** in the top bar (real buttons, keyboard reachable) shows the tier in use and lets the owner choose another: List, Standard and, on the public site, High. The choice is kept only in the address fragment (`#tier=list`, `#tier=standard`, `#tier=high`), which a browser never sends to a server. A choice of Standard or High with no WebGL shows List and says why in words. Choosing High where the query chose less works and says in words that it may be slow.

### 12.R17 The public site (UI-Q18)

1. **A new public site in `site/`**, a Next.js app with exact versions and a committed lockfile (as 12.R1.2), deployed on the Vercel free tier (Hobby). It is not part of the `umwayi` package; umwayi never runs npm, node or the site.
2. **No analytics and no tracking**: no analytics or speed insights package, no cookie, no storage, no third party script, font or image, no fingerprinting. Next.js telemetry is switched off for the build (`NEXT_TELEMETRY_DISABLED=1`). The device hints of 12.R16.5 never leave the browser.
3. **The server renders the home text** (title, promise, status strip marked sample, install and first commands, links) and the tier 1 list, so they show at once and work without JavaScript. The Copy buttons need JavaScript and are hidden without it; the commands stay as selectable text.
4. The server cannot draw the 3D. **The 3D draws in the browser** from the shared scene module (12.R18.3), for the tier the browser chose. The site fetches the scene script and tier 3 assets **from its own host only**; it makes no other request.
5. The site sends a Content-Security-Policy that allows its own origin only (`default-src 'self'`, no remote script, style, image, font or connection), and the security headers of the design.
6. The site shows sample counts until a visitor opens a snapshot file of their own with the file picker or by dropping it. The file is read in the browser (12.R4.9, 12.R9.1), is never sent, stored or uploaded, and no request carries it. The site never receives the owner's snapshot. (Changed in UI.3 by the owner's task of Nov 11: before it said the site never reads a snapshot.) **Changed on Nov 12 2026 by the owner (W6, approved):** the rule for the page is no longer "the interface only looks" but "the page may send the same request the command line would, to a local backend" (product.md rule 10). That page is the owner's live view when `umwayi serve` serves it from 127.0.0.1 (W6.R2). The public site is not that page: it sends nothing to a backend, local or deployed, its Content-Security-Policy stays `default-src 'self'`, and a visitor's file still never leaves the browser. A login for a deployed interface (W7) is a later decision and never opens the local backend to the internet (W6.R12). 12.R2, 12.R11 and the sentence of "The view only looks" above are read with this change from the day `umwayi serve` is built (W6.R2.6); until then nothing in the page changes.

### 12.R18 The owner's live view stays static, and the scene is shared (UI-Q19)

1. **The owner's live view is the static one file page of `ui/dist/index.html`**: no network request, the Content-Security-Policy of 12.R2.5 with `default-src 'none'`, loaded from disk, the tier 2 look, a snapshot through the file picker (UI.3). Everything in 12.R1 and 12.R2 holds for it.
2. It offers List and Standard on its switch, not High (High needs files from a host).
3. **The scene code is one module** in `ui/` that both the live view and the site use: one entry that builds the scene on a canvas for a given tier and returns the controls (select, overview, calm, reduced motion, needs). The live view bundles it into its one file; the site imports the same source. A test checks both use the same module (no copy).
4. umwayi still never runs npm or node; the owner builds both.

### 12.R19 Fixes to the Standard scene and the home page layout (UI-Q20)

1. **The rest of the page is visibly present at the bottom of the first screen**: at 1440 by 900 and 390 by 844 the top of the status strip shows above the bottom edge of the first screen, with a still cue that there is more below. The scene never covers it.
2. **The list view is tier 1** (12.R16.1), not a button of the scene page.
3. **The outer stations are further out**, so some are really far: at least three stations stand at 30 m or more from the lantern at their default places. The overview shows all eleven on a wide screen; on a phone it shows the near ones large enough to read, and the far ones are at its edges or just beyond, reached with Next station or a drag.
4. **The river and the trails of light are clearly visible from the default view**: the overview shows a long reach of the river, and every trail between related stations is drawn faintly and still at rest (brighter for the station in focus, fainter in Calm mode).
5. **No name pill covers the hero text** (the title and the promise) at either size, on hover, focus or selection.
6. **Rocks, walls and ground look less like low poly forms**: rocks are irregular, displaced shapes with strata and grain; a wall is many separate stones of different size laid in courses; the ground has small stones, tufts and soil at the stations. This brings back, for rocks, walls and ground only, part of the second realism pass the owner cut on Nov 11.

### 12.R20 Scene additions (UI-Q21), in every scene tier, with detail rising by tier

1. **A dense forest just across the river**, very visible from the default view, with the river cutting through it: montane trees of the Kenyan highlands (African pencil cedar and broadleaf trees), many and close together, darker under the canopy.
2. **Water that flows over rocks**: rapids where the river runs over rocks, foam at the rocks, and slow moving highlights. With reduced motion and in Calm mode it is still. Nothing in it flashes: foam and highlights drift, they do not switch on and off.
3. **The shepherd is a Maasai silhouette**: a tall figure wrapped in a shuka, holding the staff with the lantern; beaded details only as shape (a collar), no face detail; respectful and plain, never a caricature.
4. **Real looking animals**: a mixed flock of sheep and goats (sheep of the kinds kept in Kenya, goats with horns and upright tails), and a herding dog with real proportions.
5. **Wildlife at the edge, in High only**: distant birds and an antelope on the ridge. Nothing near the stations.
6. Every rule of 12.R5 holds, with the two exceptions of 12.R5.2 (the water, the distant birds).

### 12.R10 Tests

As for every layer: tests first. The normal suite (`python -m unittest discover -s tests -t .`) stays standard library only and needs no network, npm, Node or browser.

1. **Snapshot** (UI.2), real child processes (`python -m umwayi view snapshot`) with `HOME` and `XDG_CONFIG_HOME` in a temporary folder:
   - a fixed root gives exact bytes, twice the same;
   - the key set equals the list of 12.R4.2, and every leaf is a whole number, a boolean, one of the fixed words or a date: a structural test, not a search;
   - sentinel words planted in every file the command reads (queue titles, answers and recommendations; rule ids, titles and text; logbook lines; schedule and job names; memory private path names; archive pointers; the root's own path) never appear in the file, the output or the logbook entry beyond what 12.R4.5 allows;
   - each part unreadable alone gives `null` for that part and 0 elsewhere unchanged; no `schedule.yaml` gives 0 entries;
   - a tampered logbook, three ways as in S.R3.1: exit 1, nothing written, snapshot and logbook unchanged byte for byte;
   - `--out` cases: inside the root, outside, `..`, a link, a hard link, a folder, an existing foreign file such as `rules.yaml` (64, untouched), an earlier snapshot (replaced), a path with a newline, a path of 1025 characters, a name not ending in `.json`;
   - the logbook entry exists once, with the file's SHA-256, and no content; a logbook that fails after the file is written puts the file back (exit 2); the kill switch on and unknown still gives 0;
   - only exit codes 0, 1, 2 and 64; the command changes no other file (a snapshot of the whole root before and after, except the file and `LOGBOOK.md` with its record);
   - code guards: `view.py` imports no `subprocess`, `socket`, `urllib`, `http` or `ctypes`.
2. **The package** (UI.1), standard library: exact versions, no range, every lockfile entry has a sha512 and a registry.npmjs.org source, `node_modules` and the page are where the rules say, `.gitignore` has the exception, and `build.json` matches the sources and the page (the page was rebuilt after the last source change, and was not edited by hand).
3. **The built page** (UI.1), standard library (an address in an `<a href>` or in the install command must be one of the listed home addresses; every other address still fails): no `<script src>`, `<link href>`, `<img src>`, `@import`, `url(` with a remote address, `fetch(`, `XMLHttpRequest`, `WebSocket`, `sendBeacon`, `import(`, `//cdn`, `localStorage`, `sessionStorage`, `indexedDB`, `document.cookie`, `FileLoader`, `ImageLoader` or `TextureLoader`; any `http://` or `https://` string must be one of a short list of XML namespace addresses (three.js carries `http://www.w3.org/1999/xhtml`, which is a name, not a request); the Content-Security-Policy tag of 12.R2.5 is present and denies by default; the 11 label buttons, the `<ul>` list view, the calm mode button, the reduced motion rule and the checks panel exist in the HTML.
4. **Page logic**, Node's built in test runner with no package (`node --test`, UI.1 to UI.4): the snapshot validator (every bad shape of 12.R9.1), the mapping from counts to scene numbers, the easing and the pose player (it ends, it stops asking for frames), the checks panel's export text and warning. **The layout and the position function (tests first):** the default positions equal the fixed table; no two stations overlap at the defaults and, for thousands of seeded random needs and the extremes (all quiet, all needing), at any reachable position; a higher need never puts a station further from the lantern; the same needs give the same positions; a move ends in 3 s (5 s in Calm) and jumps with reduced motion; every station stands on land and the river ones on the river bank; and the keyboard order is the order of the list view. **The home content:** the status strip text for a sample and for a snapshot, the copy lines equal the install and command text exactly, placeholders are marked, and no sample value appears without the word sample. **The detail mode:** the choice from a set of environments, and the step down. **The tier choice (Nov 11, round 2, tests first):** `chooseTier` for no WebGL, Save-Data, each effective type, a missing Network Information API, a software renderer, a small screen, reduced motion, a strong machine, the highest tier of the live view, and each `#tier=` choice. **The far stations:** at least three at 30 m or more, still no overlap.
5. **In a browser** (UI.1 and UI.5), by hand with a headless browser kept outside the repo (like the scan tools of S.2: never a dependency, version recorded): no console error; all requests blocked and zero attempted; 11 buttons that show their name on focus and on hover, in the overview no name visible at rest, the panel opens for each, and high and low detail both draw; two screenshots 2 seconds apart at rest are identical; after one click the picture changes and then is identical again within 3 seconds (5 in calm mode); no animation frame is requested at rest; with reduced motion on, the camera jumps and the poses step; the luminance and white area limits of 12.R5.6; the home content is readable at 1440 by 900 and 390 by 844 and the Copy buttons write only on a click; the 30 frames a second check. Results go into `docs/interface.md` with the date, the browser and its version.
6. **Planted faults and mutation checks**, each killed by a named test, with the counts in the pull request: a title written into the snapshot; a path written; a count that is the wrong one; the tamper check skipped; the entry skipped; `--out` allowed over `rules.yaml`; a `fetch` added to the page; a font loaded from a CDN; a `setInterval` that redraws at rest; an infinite animation loop; reduced motion ignored; a page written by hand without a rebuild; a "passed" shown for a ticked check; a value-looking result not warned.
7. Docs: `tests/test_docs.py` passes with `docs/interface.md`.

### 12.R11 Not in layer 12

- **Anything beyond the route table of W6.R8.** Opened from disk and on the public site the page is for looking: no button runs a command. The live view served by `umwayi serve` may send only the requests of W6.R8.1 (read the state, add, answer and close a queue row, turn the kill switch on, check an agent); it never turns the kill switch off, changes a rule, installs a schedule, publishes or starts an AI helper by itself (W6.R8.4).
- **A server in the page, or live updates.** The page does not poll (W6.R14.6) and has no socket of its own. `umwayi serve` is the server, in the core package; it shows what the page asks for when the owner acts.
- **Text from the owner's files.** No titles, names, paths or logbook lines, not even in a tooltip.
- **Layer 13** (12.R8) and every station beyond the eleven.
- **Saved notes.** The checks panel does not store results between visits.
- **Analytics, accounts, sharing and telemetry** of any kind.
- A mobile app and a desktop app. (A hosted public site is in scope since Nov 11, round 2: 12.R17.)
- **Photographs, scanned textures, downloaded images or models, and web fonts** (12.R12.1).
- **Anything that moves by itself**: swaying grass, drifting cloud, smoke (12.R5.2). Flowing water (all scene tiers) and distant birds (High only) are the owner's exceptions of Nov 11, round 2 (12.R20).
- **A drawn path, a signpost or a label board** in the scene (12.R3.1).

## Non goals for Dec 3

- Finance and marketing loops
- Shared rule packs (after Dec 3)
- File watching, an SQLite index, tmux sessions and a sandbox for agents and helpers (layer 11 proposes to cut or defer them, 11.R8)

## Layer 13: Correction and graded autonomy

Status: in scope before Dec 3 (the owner, Nov 11). Requirements 13.R1 to 13.R15, design.md "Layer 13" and tasks.md L13.0 to L13.6 are written in the L13.0 pull request and wait for the owner's approval; nothing is built. The owner's decisions of Nov 11 are recorded (design.md, "Owner decisions"); L13-Q1 to L13-Q18 are open, each with a proposed answer. Layer 13 is added as new sections at the end of the three spec files so that the layer 12 branches merge cleanly.

User story: as the owner, I want my standing approvals to run out unless I renew them, a closed decision to be reopenable without rewriting history, a way for an AI helper to object to a No without changing it, and an autonomy score that can save me from a question I have answered the same way many times, so that umwayi can correct itself and trust a little more over time, and still never act without a rule I wrote.

The layer has five parts, built in this order, each one a slice that ships alone and needs nothing from a later slice: **Elections** (13.R2, 13.R3), **Reversal** (13.R4, 13.R5), **Courts** (13.R6, 13.R7), **Honest tension** (13.R8), **Graded autonomy** (13.R9 to 13.R12). The owner stops the build where Dec 3 finds us; a slice is merged whole or not at all.

### 13.R1 What never changes (applies to every part)

1. **A No is never changed by anything in layer 13.** Not by `review_by`, a reopen, a petition, a rules change or the score. A No that matches an action is still the answer, exit 2.
2. **Every part but graded autonomy can only move toward Ask me first.** An election lapse turns a Yes into Ask me first. A reopen opens a question. A petition adds a queue item. Only graded autonomy can move an answer toward Yes, and only Ask me first to Yes, only under 13.R10 and 13.R11.
3. **Fail closed.** A missing, malformed, ambiguous or unreadable input of any part gives Ask me first (for `umwayi check`) or a refusal with nothing changed (for the other commands). No part has a default that says Yes.
4. **One logbook entry for every change**, through the checked append, in the fixed shapes of design.md. A change that cannot be logged is not made, and an answer of Yes that cannot be logged becomes Ask me first (the rule of layer 2 holds).
5. **The logbook is never edited.** No part of layer 13 changes, deletes, marks or rewrites an existing logbook line. Corrections are new entries.
6. **Exit codes.** `umwayi check` keeps 0, 2, 3 and 64. The new commands use 0 (done), 1 (refused: something was checked and found wrong, nothing was changed), 2 (an unexpected error, a crash blocks) and 64 (usage). The per command codes are in design.md.
7. **Standard library only, no network.** No module of layer 13 imports a network library or any third party package (rule 5 and rule 9 of the steering file); a code guard test checks every new module.
8. **No text in errors.** A message of a layer 13 command never prints the text of a file, an answer, a reason, a petition or a rule, only ids, dates, counts and fixed words.
9. **Words.** Messages and docs use the product words: rules, queue, archive, logbook, AI helper, Yes, No, Ask me first. No em dash.
10. **Each slice ships alone.** The code of slice N imports nothing from a slice after N, and the full suite passes with only the slices up to N merged. Where a later slice adds a step to the verdict order, the earlier order is unchanged without it.

### 13.R2 Elections: `review_by` on standing approvals and Yes rules

1. A rule may have a field `review_by` with a date `YYYY-MM-DD` (a real date; the same date check as the logbook). A **standing approval** is a Yes rule: it says Yes to a kind of action again and again until someone looks. Layer 13 adds no other kind of standing approval (L13-Q14).
2. `review_by` is allowed on a rule whose verdict is `yes`, and on a rule with verdict `ask` that carries the `autonomy` opt-in of 13.R9 (so a standing permission to be moved to Yes also runs out). On any other rule, and on every `no` rule, it makes `rules.yaml` malformed (Ask me first for every action, as for any unknown field).
3. A rule is **in force through the whole of its `review_by` day** and past it from the next day. A Yes rule that is past its `review_by` counts as an **Ask me first** rule for that check. It is not deleted, not edited and not rewritten; the file stays as the owner wrote it.
4. The date of a check for this purpose is the **latest** of the system date, the `--date` given and the newest date in the logbook. A past `--date`, or a clock set back, cannot bring a lapsed rule back.
5. **The fallback is logged.** The check's own logbook entry names every rule that fell back, with its id and its `review_by`, in the fixed shape of design.md. A check where no rule fell back writes the entry it writes today, byte for byte.
6. After the lapse the strongest rule wins as in layer 2 (No beats Ask me first, Ask me first beats Yes), with the lapsed rule counted as an Ask me first rule. So a matching No still gives No, and a lapsed Yes rule that matches gives Ask me first even when another Yes rule that has not lapsed also matches (the stricter answer wins; L13-Q16).
7. A rules file with no `review_by` anywhere behaves exactly as before layer 13, and its check output and entry are byte for byte the same.
8. Renewing is the owner's act: the owner edits `review_by` in `rules.yaml`. The edit is logged before use (13.R7).

### 13.R3 `umwayi rules due`

```
umwayi rules due [--within DAYS] [--date D]
```

1. It lists every rule that has a `review_by`, oldest first (then by id): the ones that have **lapsed** (and so are falling back to Ask me first) and the ones **due within** DAYS days (default 14, whole number from 0 to 3650). Each line holds the rule id, the `review_by` date, the number of days and one of the fixed words `lapsed` or `due`. It also prints how many Yes rules have no `review_by`. It prints no rule title, text or cause.
2. It **changes nothing**: no file and no logbook entry. It is the one place the owner looks for what needs renewing.
3. **Exit codes.** 0 when no rule has lapsed. 3 (Ask me first) when at least one rule has lapsed, or when `rules.yaml` is missing or broken (it prints that it cannot list). 64 for a bad argument. An unexpected error exits 2. It never exits 1. (L13-Q9.)
4. A `review_by` more than 366 days after today is listed with the word `far` (the date was set very far ahead); it still counts as in force (L13-Q10).

### 13.R4 Reversal: reopening a closed decision

User story: as the owner, I want to say that a decision I closed should be looked at again, and to see that in the record as a new event, so that nothing I decided earlier is rewritten.

```
umwayi decision reopen ID_OR_HASH --reason TEXT --by NAME [--date D]
```

1. A **closed decision** is a row of `queue.md` of kind `decision` whose status is `answered` or `closed`. Only a closed decision can be reopened.
2. The target is a queue id (`Q-0007`) or a **hash**: 64 lowercase hex characters, the `Chain` value of one entry of the logbook. A queue id is resolved to the newest chained entry whose source is `umwayi queue answer` or `umwayi queue close` and whose `Added` line starts with that id. The command always logs the full hash.
3. **A reopen writes a new logbook entry.** The entry states in its `Added` line that it is a reopen and names the hash of the old entry, in the fixed shape of design.md. **The old entry is never changed or marked**, and neither is any other line of the logbook: after the command the logbook is the old file with one entry appended. The old queue row is not changed either.
4. A reopen opens **one new row** in `queue.md`: kind `decision`, status `open`, a title that names the old id and a recommendation that carries the reason. The new row and the entry are written together (the existing queue commit: both, or neither).
5. **Refused, with exit 1 and nothing changed:** a hash that no entry of the logbook has; an entry that is not a closing entry of a decision, or not the newest closing entry of its decision; a queue id that does not exist, is a task, or is still open; an old entry with no `Chain` line (written before the chain started); a logbook whose chain has not started; a decision that was already reopened and whose reopening row is still open.
6. **Refused with exit 1 because the record is not intact:** a logbook that fails the tamper check or the hash chain, a hash record that does not match, an interrupted write, or a `queue.md` that does not parse. Nothing is written.
7. `--reason` is one line of plain text, 1 to 300 characters, without `|`. `--by` is one short line of plain text, 1 to 40 characters. A bad value exits 64 with nothing changed.
8. A decision can be reopened again after its reopening row is closed; the link then names the entry that closed the reopening row. The chain of reopens can be followed by hash from the newest entry back to the first, and each hop is a new entry.
9. Reopening does not change a rule, an answer or a verdict. It asks a question again.

### 13.R5 What would change my mind (`--revisit-if`)

1. Answering a row of kind `decision` requires `--revisit-if TEXT`: one line of plain text, 1 to 200 characters, without `|`, or the word `none`. `umwayi queue answer Q-... --answer ... --revisit-if ...`. Without it the command exits 64 and the row stays open.
2. `--revisit-if` on a row of kind `task` exits 64. A decision that is closed without an answer (`queue close` on an open row) records no revisit text.
3. The text is written in the logbook entry of the answer (the fixed shape of design.md), so it cannot be edited later, and it is not written to `queue.md`. The existing rule that the logbook holds the length of an answer and not its text stays; only this short condition is stored (L13-Q2).
4. A reopen shows the revisit condition that was recorded, in the new entry's `Checked` line and in the command's output. A decision answered before layer 13 shows `not recorded before layer 13`.
5. Nothing in layer 13 watches for the condition to come true. It is for the owner to read when reopening (a limit, written in KNOWN-LIMITS).

### 13.R6 Courts: a petition against a No

User story: as an AI helper that is refused by a No I think is wrong, I want a way to say so to the owner that cannot change the answer, so that a bad rule is noticed and a good rule is not argued away.

```
umwayi petition RULE_ID --helper NAME --reason TEXT [--date D]
```

1. A petition is allowed only against a rule that exists in `rules.yaml` and has the verdict `no`. Any other rule, a missing rule or an unreadable `rules.yaml` exits 1 with nothing changed.
2. The petition **becomes one queue item for the owner**: kind `decision`, status `open`, title `Petition against rule RULE_ID by HELPER` (the id and the name are validated, so the title holds no free text), and a recommendation that starts with `Petition, untrusted text from an AI helper:` followed by the reason.
3. **It never changes the verdict by itself.** After any number of petitions, answered or not, `umwayi check` gives the same answer for the same action, and `rules.yaml` is byte for byte the same. Answering the queue item changes nothing in the rules. Only the owner editing `rules.yaml` changes a rule, and that edit is logged before use (13.R7).
4. `--helper` is a name: a lowercase letter, then up to 39 of lowercase letters, digits, `_` or `-`. `--reason` is one line of plain text, 1 to 200 characters, without `|`. A bad value exits 64.
5. **Limits against spam**, all counted from `queue.md` and the logbook, never from the command line: one open petition for the same helper and rule (a second prints `Already open, nothing added: Q-...` and exits 0); at most 3 open petitions for one helper; at most 10 open petitions in all; at most 5 accepted for one helper and at most 10 accepted in all on one logbook day. Past a limit the command exits 1 with nothing written, and it says which limit. (L13-Q12.)
6. A refused petition writes no logbook entry, so a flood cannot grow the logbook. An accepted petition writes exactly one entry, in the fixed shape of design.md, with the id, the helper name and the length of the reason, not the reason.
7. The command does not run an AI helper's action and does not ask the rules. The layer 9 and layer 10 gates already ask the rules before a helper runs it (steering rule 7). The reason text is untrusted: it is shown to the owner marked as such, never copied to the logbook, and never read by any layer 13 code.
8. The owner answers the item with `umwayi queue answer Q-... --answer TEXT --revisit-if TEXT` like any decision.

### 13.R7 Rule changes are logged before use

1. Every check, and every other command that asks the rules, notices when `rules.yaml` (the exact bytes it reads) differs from the last version that was logged. Before the new rules are used for the first time, one entry is written: source `umwayi rules`, with the SHA-256 of the file, the number of rules before and after, the ids added, the ids removed, and for every rule whose verdict, `review_by` or opt-in changed the id and the old and new value. It holds no rule title, text or cause.
2. The first time layer 13 sees a `rules.yaml` it writes the same entry in its baseline form ("first logged"), and the rules are used.
3. **If that entry cannot be written** (a held lock, a broken chain, a failed tamper check), the new rules are used for No and Ask me first only: any Yes answer becomes Ask me first and the reason says why. A No stays a No.
4. A change that changes nothing a rule means (a comment, spacing, the order of rules) is still logged, with the words `no rule changed` in place of the lists, because the bytes changed.
5. The same is done for `autonomy.yaml` in graded autonomy (13.R9.4).
6. The entry does not stop the owner from weakening a rule: it makes the weakening visible and dated. Holding a weakened rule until the owner accepts it is a different design and is left to the owner (L13-Q11).

### 13.R8 Honest tension: stop criteria and the plain note

1. The docs of layer 13 (`docs/corrections.md`, `docs/autonomy.md`) carry this note, in these words or words that say the same, in a section named "No state is perfect": the owner wants correction and also safety; every correction mechanism adds a way to be wrong; umwayi makes a wrong state visible and dated and moves toward Ask me first when unsure, and it does not make any state perfect or safe.
2. **Nothing claims otherwise.** No layer 13 doc, message, `--help` text or logbook entry uses a claim of perfection or proof: the words `guarantee`, `guaranteed`, `foolproof`, `tamper proof`, `tamper-proof`, `unbreakable`, `unhackable`, `cannot fail`, `perfectly`, `100% safe`. A test searches the docs and the captured output of every layer 13 command for the list (the note itself is excluded by its exact sentence).
3. **Stop criteria for the build.** (a) A slice is merged only when all its acceptance tests and planted faults pass on Python 3.10 to 3.13 and its docs are current. (b) A slice that is not merged by Nov 28 is not merged: it stays specified, not built, in the docs. (c) No slice is merged in the freeze (Nov 29 to Dec 2) except a fix for a defect that a test finds. (d) If a slice breaks an earlier test it is not merged until that is fixed, never by changing the earlier test. (e) The owner can stop the layer at any slice, and the slices before it stay.
4. **Stop criteria at run time.** (a) Graded autonomy is off by default and has one setting (13.R12.1). (b) A `rejected` or `reverted` record stops moves for that action class for the cooldown (13.R10.7). (c) Every part falls back to Ask me first when its input is not intact (13.R11). (d) The kill switch stops moves at once (13.R11, row 4).
5. **What is stated plainly in KNOWN-LIMITS** for layer 13 (numbered from 160, the list in design.md): that `review_by` depends on the owner renewing honestly, that the score is a statistic of the past and cannot see a new context inside a class, that a process of the same user can write well formed score inputs, and that nothing here checks whether the owner's record is wise.

### 13.R9 Graded autonomy: the owner's record

User story: as the owner, I do not want to answer the same Ask me first for the hundredth time, but I want umwayi to move to Yes only where I said it may, only for actions I can undo and that cost little, and only on the evidence of my own record.

1. **Action class.** A class is a name the owner gives to a kind of action in a rule: a lowercase letter, then up to 39 of lowercase letters, digits, `_` or `-`. The class is declared by a rule, never found by reading an action's text, and the action's own fields are not used to name it (L13-Q3).
2. **The opt-in is in a rule.** A rule with verdict `ask` may have a field `autonomy` with three entries: `class` (the name), `reversible` (true or false) and `cost_uu` (a whole number from 0 to 1000000, in UU, the budget governor's unit). The rule must have a matcher `type` (equals, one or more values), so that the actions it matches have a known type. Any other shape, an `autonomy` field on a rule that is not `ask`, or two opt-in rules that give one class different `reversible` or `cost_uu`, makes `rules.yaml` malformed (Ask me first). A rule with no `autonomy` field never opts in.
3. **Types that can never be opted in:** `payment`, `transfer`, `purchase`, `withdraw`, `deposit`, `publish`, `post`, `send`, `publish_draft`, `schedule_install`, `budget_check`, `agent_run`, `agent_login` and `acp_permission`. A rule whose `type` matcher names any of them, and has `autonomy`, makes `rules.yaml` malformed. (The score may not move money, publishing, an install that runs by itself, a spending approval, or the start or permission of an agent.)
4. **Settings are the owner's, in `autonomy.yaml`** in the root, and every one is required (no hidden default): `version`, `enabled`, `window_days`, `min_decisions`, `min_lower_bound`, `confidence_z`, `revert_weight`, `max_cost_uu`, `cooldown_days`, `max_moves_per_day`. Whole numbers except `enabled` (true or false). A missing key, an extra key, a value out of range or a file that does not parse makes the file invalid, and graded autonomy is off. Any change to the file is logged before it is used (13.R7.5).
5. **The record.** The owner records one outcome at a time:

   ```
   umwayi autonomy record --class C --outcome approved|edited|rejected|reverted --by NAME [--ref Q-0007] [--date D]
   ```

   - `approved` means approved as proposed, `edited` means approved after the owner changed it, `rejected` means refused, `reverted` means undone after it was done.
   - It writes one chained logbook entry of the fixed shape in design.md. The class and the outcome are the only things the score reads from it. `--by` is a name, not read by the score.
   - It exits 1 with nothing written when the hash chain has not started, the logbook is not intact, or the same `--ref` was already recorded with the same outcome. It exits 64 for a bad class, outcome, name or ref.
   - It is an owner's command. The example rules of every adapter carry a No rule for it (13.R14), and it does not run for a helper unless the owner's rules say so.
6. **The inputs are only these entries.** The score reads the chained entries whose source is `umwayi autonomy record`, and counts them by class and outcome. An entry of that source, or of the source `umwayi autonomy`, that is not in exactly one of the fixed shapes, is not chained, or sits before the chain started, makes **every** input invalid: no class is moved anywhere (13.R11).
7. **The score never reads text.** It reads the class word, the outcome word and the date of the fixed shapes, nothing else. It does not read a queue title, an answer, a recommendation, a petition, a reason, a rule title or any other logbook line. A test plants sentinel and instruction text in all of those and the score does not change.
8. **The moves do not feed the score.** An action that was moved to Yes adds no approval. Only an outcome the owner records counts.
9. `umwayi autonomy status [--class C] [--date D]` prints, per class, the four counts, the weighted total, the bound, the thresholds, whether the class is eligible and the first reason it is not (a fixed word). It changes nothing. `umwayi autonomy validate` checks `autonomy.yaml` and the opt-in rules and prints every problem with a line number, and changes nothing.

### 13.R10 Graded autonomy: the score and the move

1. **The counts.** For one class, over the entries with a date in the last `window_days` days ending today (the election clock of 13.R2.4): `a` approved, `e` edited, `r` rejected, `v` reverted.
2. **The score** is the lower bound of the Wilson score interval, in per mille, as design.md defines it: successes `a`, failures `e + r + revert_weight * v`, total `n` the sum, the confidence `confidence_z` hundredths. It is computed with one fixed order of float operations and rounded **down** to a whole number of per mille, so a tie is never rounded up. With `n` equal to 0 the score is 0.
3. A check may move **Ask me first to Yes** only when all of the following hold, tested in the order of design.md; the first that fails leaves the answer at Ask me first:
   1. graded autonomy is on (`enabled` true) and `autonomy.yaml` is valid;
   2. the check writes a logbook entry (not `--no-log`);
   3. the kill switch is off (not on, not unknown);
   4. the logbook is intact, the hash chain has started and is unbroken, and every input is in a fixed shape;
   5. the answer was Ask me first and **every** matching rule that says Ask me first has the `autonomy` opt-in, and no matching rule lapsed (a lapsed Yes rule is final);
   6. the matching opt-in rules all give the same class;
   7. the opt-in rule has not passed its `review_by`;
   8. the class is declared `reversible: true`;
   9. the declared `cost_uu` is at most `max_cost_uu`;
   10. no `rejected` or `reverted` outcome of the class is recorded within `cooldown_days`;
   11. `n` is at least `min_decisions`;
   12. the score is at least `min_lower_bound`;
   13. fewer than `max_moves_per_day` moves of the class were logged today.
4. A matching **No** is never moved (13.R1.1). A move is never made when no rule matches. An answer of Yes is never moved to anything.
5. **Every move is logged with the score inputs**: the check entry holds the class, the four counts, the weight, `n`, the score, the thresholds, the declared reversibility and cost, and the moves counted for the day, in the fixed shape of design.md. If that entry cannot be written the answer is Ask me first.
6. **Every check that matched an opt-in rule and did not move** writes the fixed word of the first gate that failed in its entry (while graded autonomy is on), so the owner can see why.
7. **Cooldown.** A `rejected` or `reverted` outcome for a class stops all moves for that class for `cooldown_days` days from that outcome, whatever the score is.
8. A worked example, with exact numbers, is in design.md and is a test fixture.
9. **Where a move can happen.** In `umwayi check` and in every caller that logs its own check (the agent gates and the schedule). The callers that check without logging (jobs, helpers, publish and the inner checks of a workflow) are never moved: their Ask me first stays Ask me first. The election fallback of 13.R2 applies to every caller.

### 13.R11 Graded autonomy: fail closed

The following always mean **Ask me first** and never a move to Yes, each tested on its own by a child process (design.md has the table with the gate word of each):

1. graded autonomy off, `autonomy.yaml` missing, unreadable or invalid;
2. low data (`n` below `min_decisions`);
3. an irreversible action, or `reversible` missing or not true;
4. a costly action: `cost_uu` above `max_cost_uu`, or missing;
5. a No (the answer is No, not moved);
6. a broken hash chain, a chain that has not started, a failed tamper check, a logbook that cannot be read;
7. an input that is not in a fixed shape, an unchained input, a duplicate of an outcome for one `--ref`;
8. the kill switch on, or its state unknown;
9. any state umwayi cannot read or tell: the clock, `rules.yaml`, `autonomy.yaml`, the action's JSON, the class;
10. a dry run (`--no-log`), or a failed logbook write;
11. a lapsed `review_by` on the Yes rule or on the opt-in rule;
12. the cooldown or the daily cap;
13. any unexpected error inside the move: an unexpected error exits 2 like every command (rule 8), never Yes.

### 13.R12 Graded autonomy: one setting, off by default

1. **One setting turns it off:** `enabled: false` in `autonomy.yaml`. A root with no `autonomy.yaml` has graded autonomy off. Nothing turns it on except the owner writing `enabled: true` with every other setting present.
2. **Off means the behaviour of before.** With graded autonomy off, the answer, the exit code, the JSON and the logbook entry of `umwayi check` are byte for byte what they were without layer 13 (for a rules file that uses no other layer 13 field). The `autonomy` field in a rule is read and checked but has no effect.
3. Turning it off takes effect at the next check. A move already made is not undone: the owner records `reverted` if it was wrong.
4. `umwayi autonomy status` works whether it is on or off and says which.
5. The setting is the owner's. The example rules of every adapter keep a helper from writing `autonomy.yaml` (13.R14).

### 13.R13 Tests

As for every layer: tests first, real child processes (`python -m umwayi ...` with `HOME` and `XDG_CONFIG_HOME` in a temporary folder), the standard library only, no network. The acceptance tests per slice are in tasks.md. In all of them:

1. **Planted faults**, each found by a named test: a rule past its `review_by`; a petition spam; a forged score input; a reopen of a missing entry; a broken chain. Each slice adds the faults of its own part (tasks.md).
2. **Mutation checks**, with the counts in the pull request: for each slice, faults put into the code on purpose (an expiry off by one day, the fallback not logged, a petition that changes the verdict, a reopen that marks the old entry, a move that skips one gate, a score that reads text) and the tests must fail.
3. **Exit codes**: only the codes of design.md for each command, and the answer of `umwayi check` never Yes for a state in the fail closed table.
4. **Nothing else changes**: a snapshot of the whole root before and after a command, except the files the command is allowed to write.
5. **Python 3.10 to 3.13** in CI; the score fixtures give the same numbers on all four.
6. The existing tests are not changed to make a slice pass, except where this spec says a behaviour changes (13.R5.1: the answer of a decision needs `--revisit-if`).

### 13.R14 Docs

1. `docs/corrections.md` (Elections, Reversal, Courts, the rules change log and "No state is perfect") and `docs/autonomy.md` (graded autonomy) are the new pages, in the four part format, each under 300 lines, linked from the README and PROJECT.md. They are written as "specified, not built" in the L13.0 pull request and made current in each slice's pull request (DOCS_MAINTENANCE.md).
2. The other pages that change when a slice is built are listed in design.md ("Docs page plan"); each slice updates its own.
3. The example rules of the Claude Code, Kiro and generic adapters keep an AI helper from writing `autonomy.yaml` and from running `umwayi autonomy` and `umwayi decision`; `umwayi petition` is left to the owner's choice.
4. `tests/test_docs.py` passes with both pages.

### 13.R15 Not in layer 13

- **Any change to the view.** `umwayi view snapshot`, `ui/` and `site/` are not changed by layer 13. The review dates, reopened decisions and petitions of 12.R8 are drawn only if the owner asks for them after layer 13 exists (L13-Q13).
- **A way for an AI helper to change a rule, an answer or its own score.** None.
- **Learning from text.** No score, class or move is based on reading what an action says.
- **A model, an embedding or any statistics beyond the counts and the one interval of 13.R10.**
- **Automatic approval of a petition, and any automatic edit of `rules.yaml` or `autonomy.yaml`.**
- **Moves for money, publishing, an install or a spending approval** (13.R9.3), and any move to Yes of a No.
- **Holding a rules change until the owner accepts it** (L13-Q11), and an outside signature of the owner's record. Both are possible later.
- **Expiry of an installed schedule** (L13-Q14): a schedule runs through the Yes rules it asks, and those can expire.

## Local backend (W6): `umwayi serve`

Status: spec only, written on Nov 12 2026 in the W6.0 pull request. The owner decided on Nov 12 2026 (approved) that the rule changes from "the interface only looks" to "the page may send the same request the command line would, to a local backend". Steering rule 10 and requirement 12.R17.6 carry the new wording already. Nothing is built: no file under `umwayi/`, `ui/`, `site/` or `tests/` changes in this pull request. W6.R1 to W6.R18, design.md "Local backend (W6)" and tasks.md W6.0 to W6.10 wait for the owner's approval. The owner answered W6-Q1 to W6-Q27 on Nov 12 2026: every proposal approved except four, which are applied below (W6-Q12 the page can only reject an Ask me first in a chat, W6-Q15 the intake step is a fixed list and a pure judge with no model, W6-Q22 W7 version 1 does not control a local backend, W6-Q27 the build order). W6-Q28 came up while applying W6-Q12 and was answered later on Nov 12: an approval for an Ask me first request in a web chat is given at the console of `umwayi serve` with the prompt `Allow once? [y/N]`, and with no terminal attached the request is rejected (approved as proposed). The section is added at the end of the three spec files so it merges cleanly with the other branches.

The workstream names are the owner's. W6 is this backend. W4 and W5 are the two later workstreams the owner named for the chat with Claude Code, Kiro and OpenCode and for the queue with an intake step; this spec reads them in that order (W4 the chat, W5 the queue and intake; W6-Q1 asks the owner to confirm). W7 is the login for a deployed interface. W4, W5 and W7 are not built or specified here beyond what W6 must leave ready for them.

User story: as the owner, I want to use the queue and a chat with my AI helpers from a web page on my own machine, with every request treated exactly as if I had typed the command, so that the page is a second way to give the same orders and never a second set of rules.

The owner's words, kept as the test of every choice below: the command is `umwayi serve`; it binds 127.0.0.1 only, with a token; every request goes through the same rules check, the same logbook and the same kill switch as the command line, by calling the same code and never a second copy; fail closed, so unclear means Ask me first or No; the core stays Python standard library only.

### W6.R1 What never changes (applies to every part)

1. **Same code, never a second copy.** A request calls the function that the command line calls for the same command (the table in W6.R8). A route handler holds no rule, check, path or file format of its own. Where a command line handler holds logic that is more than a call (a default, a limit, a check), that logic is moved into the core function and both call it (extract, never copy). A test proves it two ways: a spy shows each route calls the named core functions once, and a differential test shows the CLI and the request leave the same bytes in `queue.md` and the same command entry in `LOGBOOK.md`.
2. **Same rules check, same logbook, same kill switch** for every request that passes the gate (W6.R7). Nothing a request does skips one of the three, and nothing the request gate says (a token, an origin) replaces one of them. The gate answers "may this request be looked at"; the rules check answers "may this be done".
3. **Fail closed.** A request that is unclear, malformed, ambiguous, too big, too slow, unlogged or not in the route table is refused (the word No or Ask me first, W6.R15) and changes nothing. No part of W6 has a default that says Yes. An error inside the gate or the pipeline is a refusal, and an unexpected error is exit 2 for the command and a 500 with the word `error` for a request, never a success.
4. **The core stays standard library only** (rule 9). `umwayi/serve*.py` imports only the standard library. The network modules it needs (`http.server`, `socket`) are imported only inside the function that starts the server, so importing any umwayi module still loads no network library. The two guard tests (`tests/test_system.py` and `tests/test_automation.py`) get these imports on their allowlists by name, and no other module.
5. **127.0.0.1 only, always** (W6.R3). There is no flag, key or environment variable that binds another address.
6. **No secret in any output.** The token is shown once, on a terminal, at creation or rotation (W6.R4.5). It is never in the logbook, a log line, an error, a response, a queue row, an argument list, an environment variable of a child, a URL or a file other than its SHA-256 record.
7. **No text from a file in a refusal or an error.** A refusal names a fixed word and a request id, never a header value, a body, a path or a file's text.
8. **One logbook entry for every request that carried a valid token**, and a summary entry for those that did not (W6.R13). A request that cannot be logged is not done.
9. **The page can only do what the closed route table lists.** Adding a route needs the owner's approval, a row in the table of W6.R8, a test row and a spec change. The "never" list of W6.R8.4 cannot be added to by any later change without the owner changing this requirement.
10. **Words.** Messages and docs use the product words: rules, queue, archive, logbook, AI helper, Yes, No, Ask me first, kill switch. No em dash.

### W6.R2 The command, the page it serves and what changes in layer 12

1. **The command.**

   ```
   umwayi serve [--port N] [--page PATH]
   umwayi serve token create [--days N]
   umwayi serve token rotate [--days N]
   umwayi serve token revoke
   umwayi serve token status
   ```

   `umwayi serve` runs in the foreground until the owner stops it (Ctrl-C or SIGTERM). It is not a daemon and no schedule entry may run it (the schedule rules of layer 11 refuse the word `serve`; a test checks it). `--port N` is 1024 to 65535 (default 8765, W6-Q9); `--port 0` takes a free port. `--page PATH` names the built page to serve (default: `ui/dist/index.html` beside the package, if it is there).
2. **It starts only when everything is in order.** In this order: arguments (64); the root is a normal folder; the tamper check of the logbook (`read_checked_chain`; broken gives exit 1 and nothing starts); the token record exists, parses and has not expired (otherwise 64 with a fixed sentence that says to run `umwayi serve token create` or `rotate`); no other `umwayi serve` holds the lock `.umwayi/serve.lock` for this root (otherwise 64); the port can be bound on 127.0.0.1 (otherwise 64, without echoing anything but the port number). Then one logbook entry (W6.R13.4) and the line `Listening on http://127.0.0.1:PORT` on stdout. The line holds no token.
3. **The page is served by the backend, from the same origin** (W6-Q6). `GET /` returns the built page of `ui/dist/index.html` only if its SHA-256 equals the one in `ui/dist/build.json` in the same folder, the file is a regular file of at most 2.5 MB and neither the file nor a folder above it inside the checkout is a link. If any check fails the server still starts, `GET /` answers 503 with the word `page`, and the start line says "page not served". The page is served as bytes, unchanged, with the headers of W6.R6.6. **Changed by the owner on Nov 15 (W38b):** `--page` may also name the goal map page, `ui/dist/goal-map.html`. A page is checked against its own entry of `build.json` in its folder, chosen by its file name: `goalMapPage` for `goal-map.html`, `page` for every other name. Every other check is the same (a regular file, at most 2.5 MB, no link on the way, read again for every request), one page is served per server, and no route is added.
4. **The page and the backend share one origin**, `http://127.0.0.1:PORT`. This is why W6 needs no CORS at all (W6.R6). A page opened from disk (`file://`) or from any other origin makes no request to the backend: the page's client module refuses to run unless `location.origin` is exactly `http://127.0.0.1:` and a port, and says "Open this page with umwayi serve". Opened from disk it keeps every property of 12.R2.
5. **What the page needs (built in W6.9, by the owner's build).** One client module (`ui/src/api/client.js`) is the only place `fetch` may appear; it calls relative paths under `/v1/` only, sets `Authorization` itself, keeps the token in a variable in memory and nowhere else (no storage, cookie, address or history entry), and sets every response text with `textContent`. The page's Content-Security-Policy meta tag gains `connect-src 'self'` and nothing else (`default-src 'none'` stays). `tests/test_ui_package.py` and the `ui/test` checks that forbid `fetch(` are changed in W6.9 to forbid it everywhere except that one file. The site tests are not changed (the site never gets a client).
6. **What changes in layer 12, from the day `umwayi serve` is built, and not before.** Steering rule 10 and 12.R17.6 are already reworded (this pull request). Read with that change: 12.R2 (the page makes no request) holds for a page opened from disk and for the public site, and for the live view served by `umwayi serve` it becomes "makes requests to its own origin only"; the sentence "The view only looks" above 12.R1 and the bullets "Anything that acts" and "A server, a socket or live updates" of 12.R11 are replaced by W6.R8 (what the page may and may not do). The snapshot of 12.R4 is unchanged: it is a file of counts with no text. The public site (12.R17, 12.R18) is unchanged. The owner checks panel keeps its in-memory notes. Whether to edit those lines of layer 12 now or in the build pull request is W6-Q20.

### W6.R3 Binding and the network

1. **The socket is bound to the literal address `127.0.0.1`** with `socket.AF_INET`. Not `localhost`, not the all-addresses address, not `::`, not `::1`, not a name that resolves. The source holds the all-addresses string (four zeros with dots) nowhere (a test searches), there is no `--host`, no config key and no environment variable for the address (a test searches the argument parser and the source), and `umwayi.json` cannot set one.
2. **The socket's own address is read back** after the bind and is `127.0.0.1` with the chosen port, or the server stops with exit 2 (a test reads it back, and reads `/proc/net/tcp` and `tcp6` as the S.2 scan does).
3. **Every connection's peer is checked.** A peer that is not `127.0.0.1` (the socket would not let another in, but the check does not rely on that) is closed without a byte answered. The check is in the request gate (W6.R5), so it is property tested.
4. **One server per root.** `.umwayi/serve.lock` is held with `flock` for as long as the server runs (the same mechanism as the run lock; the file is never deleted). A second `umwayi serve` for the same root exits 64.
5. **No proxy, no redirect, no outgoing connection.** The server never connects out and never follows or sends a redirect. The one other local listener of umwayi, the telemetry receiver of the budget governor, keeps its own port and its own secret and is never reachable through `serve`.
6. **No TLS.** Traffic on 127.0.0.1 is plain HTTP (KNOWN-LIMITS, W6 items). A certificate for 127.0.0.1 would need a local certificate authority, and nothing in W6 builds one.

### W6.R4 The token: creation, storage, rotation

1. **What it is.** A token is 32 random bytes from `secrets.token_bytes`, written as `umt1_` followed by 43 characters of unpadded base64url (48 characters in all). The prefix lets the secrets sweep of the scan find it. It has a public id, `T-` and 8 hex characters from `secrets.token_hex(4)`; the id is not derived from the token.
2. **What is stored.** Only `.umwayi/serve.token`, a JSON file with exactly the keys `schema` (1), `id`, `sha256` (the hex SHA-256 of the full token string), `created` and `expires` (dates). The file is written through the shared atomic writer with mode 0600 whatever the umask, in a normal `.umwayi` folder, and is read with `read_regular` (a regular file of at most 1 KB; a link, a folder or a larger file is refused). The raw token is never written to disk by umwayi. `.umwayi/serve.token` and `.umwayi/serve.lock` are added to `.gitignore`.
3. **How it is checked.** On every request the server reads the record (not cached across requests), takes the SHA-256 of the presented token and compares the two digests with `hmac.compare_digest`. A missing, unreadable, unparsable, revoked, expired or different record gives the same answer to the caller as a wrong token (401, the word `token`). The expiry is judged on the election clock of 13.R2.4 (the latest of the system date and the newest logbook date), so a clock set back does not revive an expired token.
4. **How the page sends it.** In `Authorization: Bearer TOKEN`, one header, on every request to `/v1/`. Never in the address, a query, a fragment, a cookie or the body. The server sets no cookie, ever, so there is no ambient authority for another site to borrow.
5. **Creation.** `umwayi serve token create [--days N]`: `--days` is 1 to 90 (default 30, W6-Q5). It refuses (exit 1) when a record already exists, and refuses (exit 1) when standard output is not a terminal, because a token written into a pipe, a file or a CI log is a leak (the check is `isatty`). On success it writes the record, writes one logbook entry (W6.R13.4: the id and the dates, never the token), and prints the token once with the id and the expiry date. If the logbook entry fails the record is removed and nothing is printed (the order of `kill off`: act, log, undo on failure). Rule 2 of the steering file says "Never print secrets"; this printing, on the owner's own terminal, on the owner's explicit command, once, is the one exception, which the owner approved on Nov 12 (W6-Q4).
6. **Rotation.** `umwayi serve token rotate [--days N]` makes a new token the same way, replaces the record atomically and writes an entry that names the old and new ids. It needs an existing record (exit 1 if none). The old token stops working on the next request, including a request that is already waiting (a long poll ends with 401 at its next one-second tick). A running server needs no restart. If the entry cannot be written the old record is put back and nothing is printed.
7. **Revocation.** `umwayi serve token revoke` deletes the record and writes an entry. Every request is then refused with 401 until a new token is created. A server that is running keeps running and refuses everything but `GET /`.
8. **Status.** `umwayi serve token status` prints the id, the created and expiry dates and the days left, or "no token", and exits 0 (never 3). It prints no digest and no token.
9. **Who can do this.** Only the command line. No route creates, rotates, reads or revokes a token (W6.R8.4). The example rules of the three adapters keep an AI helper from running `umwayi serve` and from reading or writing `.umwayi/serve.token` (text matching, KNOWN-LIMITS 12 applies).
10. **Throttle.** After 5 failed token checks in 60 seconds, every request whose token fails is answered 429 with `Retry-After: 60` without being compared, until 60 seconds pass without a failure. A request with a valid token is never slowed by it. The failures are counted in memory and summarized in the logbook (W6.R13.3).
11. **Lifetime.** A token lives at most 90 days and 30 by default. `umwayi serve` prints the days left at start and warns at 7 days or fewer. The page keeps the token in memory, so the owner pastes it again after every reload (W6-Q5 asks about `sessionStorage`).
12. **Exit codes of the token commands.** 0 done, 1 refused (a record exists, none exists, not a terminal), 2 an unexpected error, 64 usage; never 3.

### W6.R5 The request gate

User story: as the owner, I want one small function that decides whether a request may even be looked at, with no file or network access of its own, so that it can be tested with thousands of generated requests.

1. **One pure function.** `decide(facts, state) -> Verdict` in `umwayi/servegate.py`. `facts` is what the server read off the connection: the HTTP version, the method, the raw target, the header lines as (name, value) pairs in order with duplicates kept, the peer address, the server's own address and port, and the declared body length. `state` is what the gate is given: the token record, the election clock date, a monotonic time and the counters of W6.R14. The function does no I/O, reads no clock, writes nothing, imports nothing that does, and returns a `Verdict`: either `Allow(route, params, body_cap)` or `Refuse(status, word)`. It never raises: any exception inside is caught by the one wrapper and becomes `Refuse(500, "error")`.
2. **The checks, in this order**, each failing closed. The first that fails decides.
   1. **Protocol:** the version is `HTTP/1.0` or `HTTP/1.1` exactly; the method is `GET`, `POST` or `DELETE` (anything else, including `OPTIONS`, `HEAD`, `PUT`, `PATCH`, `CONNECT` and `TRACE`, is 405 with the word `method`).
   2. **Peer:** the peer and the server address are both `127.0.0.1` (word `peer`).
   3. **Headers:** at most 64 header lines, each name a token of letters, digits and `-`, each value printable ASCII of at most 4096 bytes, the whole block at most 16 KB, no folded line, no bare CR or LF, no NUL. A header named `Transfer-Encoding`, `Expect`, `Upgrade`, `Content-Encoding`, `Te`, `Trailer` or `Proxy-*`, or `Connection` with any value other than `close` or `keep-alive`, is refused (word `header`). `Host`, `Origin`, `Authorization`, `Content-Length`, `Content-Type`, `Sec-Fetch-Site`, `Sec-Fetch-Mode` and `Sec-Fetch-Dest` may each appear at most once, whatever their values; a second one is refused (word `header`). Names are compared without regard to case.
   4. **Host:** exactly one `Host` header whose value is `127.0.0.1:PORT` with the server's own port (word `host`). `localhost`, another address, a different port, an empty or a missing value are refused (W6-Q7). This is the defence against DNS rebinding, and it holds even for a request that has a valid token.
   5. **Target:** the raw target is ASCII, starts with one `/`, has at most 512 characters, no `%`, no `\`, no `;`, no `#`, no control character, no `//`, no `.` or `..` segment, and no query except the keys the route lists (word `target`). An absolute-form or authority-form target (`http://...`, `host:port`) is refused.
   6. **The page:** `GET /` with no query is the one request that needs no token. It still passes checks 1 to 5, and an `Origin` header, if one is present, must pass check 8. It returns `Allow("page")`. Every other target needs a token.
   7. **Token:** exactly one `Authorization` header of the form `Bearer`, one space and a 48 character token of the allowed alphabet; its digest compared as in W6.R4.3; the throttle of W6.R4.10 applied (word `token`, status 401, or 429 while throttled). A request with a valid token then takes one place from the bucket of all authenticated requests (W6.R14.2); with none left it is refused 429 `rate` and is counted in the summary entry, not logged on its own, so a flood with a valid token cannot fill the logbook. Checks 8 to 11 come after the token, so a caller without a valid token learns nothing about routes, methods, bodies or limits: an unknown `/v1/` target gets the same 401 as a wrong token.
   8. **Origin and fetch metadata:** a `GET` may omit `Origin`; a `POST` or `DELETE` must carry exactly one `Origin` equal to `http://127.0.0.1:PORT`. An `Origin` that is present on any method must equal that value; `null`, another scheme, host or port, and an empty value are refused (word `origin`). For a `/v1/` request, if `Sec-Fetch-Site` is present it must be `same-origin`; if `Sec-Fetch-Mode` is present it must be `cors` or `same-origin`; if `Sec-Fetch-Dest` is present it must be `empty`. For `GET /` the values a browser sends for a page are accepted instead: `Sec-Fetch-Site` `same-origin` or `none` (a typed address), `Sec-Fetch-Mode` `navigate`, `Sec-Fetch-Dest` `document`. These three are checked when present and not required, because a browser does not send them in every case (NOTES-w6). `Origin` is required for `POST` and `DELETE` because a browser always sends it with them (W6-Q8).
   9. **Route:** the target and method match one row of the route table exactly (W6.R8); otherwise 404 `route` for an unknown path and 405 `method` for a known path with another method. Path parameters match their pattern (queue ids `Q-` and 4 or more digits; chat, intake and permission ids 8 to 16 lowercase hex characters; an agent name of 1 to 40 characters of `a-z`, `0-9`, `-` and `_`).
   10. **Body:** a `GET` has no body (`Content-Length` absent or `0`). A `POST` has exactly one `Content-Length` of 1 to 6 digits no larger than the route's cap, and exactly one `Content-Type` that is `application/json` or `application/json; charset=utf-8`. A `DELETE` has no body. Otherwise the word is `length` (411 or 413) or `type` (415).
   11. **Rate:** the bucket of the route's class (read, write or run, W6.R14.2) has a place, otherwise 429 `rate`, counted in the summary entry.
3. **The words.** A refusal carries one of the fixed words of W6.R15.2 and nothing from the request. The gate's own words are `method`, `peer`, `header`, `host`, `target`, `token`, `origin`, `route`, `length`, `type`, `rate`, `body` and `error`. The response body for a gate refusal is the same bytes for the same word, whatever the request (no echo, no length difference).
4. **Parsing of the body** is a second pure function, `parse_body(route, raw) -> params | Refuse`, with the same properties: UTF-8 only, no BOM, a JSON object, nesting depth at most 6, no duplicate key, no key the route does not list, `NaN`, `Infinity` and floats refused, whole numbers within the route's range, strings only within the route's length and printable character rules. A failure is 400 with the word `body`.
5. **The gate is the only way in.** The server calls `decide` for every request before it reads a body or touches any file, and a request that the gate refuses never reaches the pipeline (W6.R7). A test makes the pipeline raise if it is called with a refused request.

### W6.R6 Origin, Host, CORS and the browser

1. **No CORS, ever.** The server never sends an `Access-Control-Allow-*` header, answers no preflight (`OPTIONS` is 405 with the word `method`), and has no setting that allows another origin. A page on another origin cannot read a response, and a cross-origin request that carries `Authorization` or `Content-Type: application/json` needs a preflight that is refused. The same-origin design (W6.R2.3) is why none of this is needed.
2. **The allowed origin** is the single string `http://127.0.0.1:PORT`. It is not configurable. `Origin: null` (a file, a sandboxed frame, a `data:` page) is refused, which is why the page is served by the backend and not opened from disk for use.
3. **Host and Origin are both checked** and neither replaces the token. A page on another site that gets the owner's browser to resolve its name to 127.0.0.1 (DNS rebinding) sends its own name in `Host` and is refused at check 4, before the token is looked at.
4. **Private network preflights.** A browser may send `Access-Control-Request-Private-Network` before a request from a public page to a local address. It arrives as an `OPTIONS` request and is refused by check 1. The server does not rely on any browser feature: if a browser sends no `Origin` or no `Sec-Fetch-*` header on a `GET`, the token still decides.
5. **Cookies.** The server sets no cookie and ignores a `Cookie` header. A request is never authorized by anything but the `Authorization` header, so a cross-site form post or image request has nothing to ride on.
6. **Headers on every response:** `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, `Cross-Origin-Resource-Policy: same-origin`, `Cross-Origin-Opener-Policy: same-origin`, `Connection: close`, and `Server: umwayi`. The page also gets `Content-Security-Policy: frame-ancestors 'none'; base-uri 'none'; form-action 'none'`; the script, style and connection rules stay in the page's own meta tag (W6.R2.5), and the two policies are both enforced. JSON responses are `application/json; charset=utf-8` and are never HTML. The server answers each connection once and closes it.
7. **The page's own rules hold.** Text from a response is set as text, never as markup; the page sets no `innerHTML`, `outerHTML`, `insertAdjacentHTML` or `document.write` from a response (the tests of UI.3 stay).

### W6.R7 The order of a request: kill switch, rules check, command, logbook

User story: as the owner, I want a request from the page to meet exactly the same three guards as the command I would type, in a fixed order, so that I never have to wonder which guard a web request skipped.

1. **The order.** After the gate has said `Allow` (W6.R5), the pipeline runs these steps in this order and stops at the first that refuses:
   1. A request id: `R-` and 8 hex characters from `secrets.token_hex(4)`.
   2. The body is read (within the length the gate allowed and the time of W6.R14) and `parse_body` runs.
   3. **The kill switch.** `kill.state(root)` is read, exactly as the agent code reads it. For a route marked "stopped" in the table of W6.R8, a state that is not `off` (`on` or `unknown`) refuses the request with the word `kill`, exit-equivalent 3, as an agent start does. Reads and `kill.on` are not stopped. A running chat is stopped by the same one-second watch that stops it on the command line (W6.R9.9).
   4. **The rules check.** `rules.check_and_log` runs, the same function `umwayi check` and the agent code run, with the action `{"type": "serve_request", "route": ROUTE_ID, "class": CLASS, "platform": "web"}` (the chat routes add `"agent": NAME`), the kill state, the stop reason of step 3, and the logbook on. No other field is in the action: no body, no id, no text. No means the word `rules`, exit-equivalent 2. Ask me first means the word `ask`, exit-equivalent 3, and adds one queue decision through `taskqueue.add_once` ("The web page asks first: may it do ROUTE?"), as the Kiro adapter does for a denied tool. An answer that was not logged is No (the rule of layer 2: a Yes that cannot be logged is not given). `serve_request` is added to `NEVER_AUTONOMY` of `umwayi/rules.py`, so graded autonomy (layer 13) can never move a web request to Yes. The only route that skips this step is `kill.on` (W6-Q2): it only makes things safer, and an emergency stop does not wait for a rule. It is still gated, still logged, and still shows its rules answer as `skipped`.
   5. **The command.** The route's handler calls the core functions named in the table of W6.R8 and nothing else. The core function writes its own logbook entry in the same commit as its change, exactly as it does for the command line.
   6. **The request entry** (W6.R13): one entry through `logbook.append` after the command, naming the route, the outcome and the exit-equivalent, never the body.
   7. The response (W6.R15).
2. **Writes are one at a time.** Requests of the classes `write` and `run` hold one in-process lock while steps 3 to 6 run, taken with a 5 second wait (otherwise 503, word `busy`). The logbook's own file lock stays the arbiter between the server and a command line run at the same moment, as it is today (it waits at most 3 seconds). Reads do not take the lock.
3. **The date.** The server reads the date as `cli._today()` does at the moment of each request. A request cannot choose a date; the page cannot pass `--date`. The logbook refuses a date before its newest entry, so a clock set back refuses writes (fail closed).
4. **A command that raises** `UsageError` is 64 (word `usage`), `UmwayiError` is the same exit code the command line gives for that command (1 for the queue, `kill` and `logbook`, 2 for `agent` and `budget`; the table of W6.R8 has the column), and any other exception is 2 (word `error`) with only the exception's type name in the server's own stderr, as `_crashed` does. No exception text, path or file content goes into a response or an entry.
5. **A request entry that cannot be written.** If the command changed something and the request entry cannot be written, the response is 500 with the word `logbook` and `"changed": true`, and the server goes into the degraded state of point 6. The command's own entry is the record that the change happened.
6. **Degraded state.** After a failed append, or a failed `logbook.check_writable`, the server refuses every request except `GET /`, `GET /v1/status` (which answers with fixed words and no entry, and says `"logged": false`) and `kill.on` (the switch is made first and logged second, as `kill on` does today). Each request re-tests `logbook.check_writable`; when it passes, the state ends and one entry says so.
7. **Reads are logged too.** A request for `queue.list` or `snapshot` is a request: it gets its rules check and its entry. This is the owner's "for each request" (approved by the owner on Nov 12; the logbook volume is to be looked at again after the build, KNOWN-LIMITS 201). The page does not poll (W6.R14.6), so the volume is the owner's own clicks.
8. **No request starts anything the command line could not.** A route never builds a command line, a path, an environment or an argument list from request text. Names that reach a core function (a queue id, an agent name) are matched against the patterns of W6.R5.2.9 first and are looked up in the files the core already reads; a name that is not there is a refusal from the core function, as it is on the command line.

### W6.R8 The route table, what the page may do and what it may not

1. **The table is closed.** Every row is a route; nothing else is served. The server builds its dispatch from one list in `umwayi/servegate.py`, and a test compares that list with the table of `docs/serve.md` row by row, so a route cannot exist without being written down. Body caps are in bytes.

   The first set, built in W6.4 to W6.6:

   | id | request | the command line | core functions called | class | stopped by the kill switch | exit codes as the command | body cap |
   | --- | --- | --- | --- | --- | --- | --- | --- |
   | page | `GET /` | none (the built page) | none | page | no | none | 0 |
   | status | `GET /v1/status` | `kill status` | `kill.state`, the token record | read | no | 0 | 0 |
   | snapshot | `GET /v1/snapshot` | `view snapshot`, without the file | `logbook.read_checked_chain`, `view.gather` | read | no | 0, 1, 2 | 0 |
   | queue.list | `GET /v1/queue?status=&kind=` | `queue list` | `taskqueue.list_rows` | read | no | 0, 1, 2 | 0 |
   | logbook.verify | `GET /v1/logbook` | `logbook verify` | `logbook.verify` | read | no | 0, 1 | 0 |
   | budget.status | `GET /v1/budget` | `budget status` | `budget.status` | read | no | 0, 2, 3, 64 | 0 |
   | agents.list | `GET /v1/agents` | `agent list` | `agents.load` | read | no | 0, 2, 64 | 0 |
   | goal.map | `GET /v1/goal-map` | `goal map` | `goal.map_data` | read | no | 0, 2 | 0 |
   | agents.check | `POST /v1/agents/{name}/check` | `agent check NAME` | `agents.check_agent` | run | yes | 0, 2, 3, 64 | 64 |
   | queue.add | `POST /v1/queue` | `queue add [--if-not-open]` | `taskqueue.add`, `taskqueue.add_once` | write | yes | 0, 1, 2, 64 | 4096 |
   | queue.answer | `POST /v1/queue/{id}/answer` | `queue answer` | `taskqueue.answer` | write | yes | 0, 1, 2, 64 | 4096 |
   | queue.close | `POST /v1/queue/{id}/close` | `queue close` | `taskqueue.close` | write | yes | 0, 1, 2, 64 | 64 |
   | kill.on | `POST /v1/kill/on` | `kill on` | `kill.turn_on` | write | never (it is the switch) | 0, 1, 2, 64 | 512 |

   **For the owner (W37, added with the owner's word of Nov 15, to be confirmed before the pull request merges):** the row `goal.map` reads the goal map of the newest goal (`docs/goal-map.md`): the goal files, the task event logs, the kill switch, the logbook with its checks and the supervisor lock read as a file and never locked. It is logged like every other read (point 7 of W6.R7), it carries text only as the goal and task titles, cut to 80 characters with words that look like a path or a secret hidden, and every event text is a fixed label for its kind. It has no stream and the page does not poll it (W6.R14.6 unchanged).

   Later, each in its own spec and pull request, with the same table columns (W6.R9, W6.R10): the chat routes (W4) and the intake routes (W5). The table of `docs/serve.md` lists them as "specified, not built".
2. **A response is a subset of what the command prints, never more.** A route returns fixed fields only. `agents.list` returns each agent's `name`, `platform` and `transport` and nothing else: the command prints the command and the working folder, and those are paths, so the route does not send them. `queue.list` returns each row's `id`, `kind`, `status`, `answered`, `title`, `recommendation`, `answer` and `revisit_if` (text from `queue.md`, which this route is allowed to carry, W6.R8.5). `snapshot` returns the same fields as the file of 12.R4.2, counts only. `logbook.verify` returns the counts, the chain length and the names of the failed checks, never a logbook line. `budget.status` returns the lines the command prints (the status text holds numbers and agent names, no path; a test plants a path in `agents.yaml` and `units.yaml` and checks it is absent). A test plants a sentinel in every other field of every file a route reads and checks that it is in no response.
3. **What the page may do**, in the owner's words "the same request the command line would": read the state above; add a row to the queue, answer it and close it; start the kill switch; check an agent's gates; and, once W4 and W5 exist, chat with an AI helper and run an intake. Each is the command the owner could type, with the same limits, the same refusals and the same entry.
4. **What the page may never do.** None of these exists as a route, as a hidden parameter or as a body field, and none can be added without the owner changing this requirement:
   - turn the kill switch off (`kill off` is the owner's, at the terminal; W6-Q3);
   - read, create, rotate or revoke a token (`serve token`), start or stop the server, or change its port, page or limits;
   - write or edit `rules.yaml`, `autonomy.yaml`, `agents.yaml`, the budget limits file, `schedule.yaml`, `umwayi.json`, a jobs or workflow file, a memory file or the archive; run `archive move`, `schedule install`, `autonomy record`, `decision reopen` or `petition` (the owner may ask for the last two later, W6-Q26);
   - approve or publish anything: `publish-draft`, `--approved-by`, `social draft`, `report`, `steward`, `run`, `workflow run`, `agent run` (a non-interactive run) and `agent login`;
   - touch the logbook other than through the commands in the table: `logbook seal`, `recover`, `anchor`, a free write, an edit or a delete; `budget settle-lost` and `calibrate`;
   - take a path, a command line, an environment variable, a URL, a file upload or a file name from the request, read or write any file by name, proxy a request to another address, or fetch anything;
   - change what the rules check sees about it: the action of W6.R7.1.4 is built by the server from the route and never from the request.
5. **Text the page may receive.** Rule 10 of the steering file kept "no text from any file" for the snapshot of counts; a route may carry text from a file only where this table says so: `queue.list` (queue rows), `budget.status` (its lines), `goal.map` (the goal and task titles as labels, W37), and the chat events of W6.R9. Never a logbook line, the text of a rule, a memory file, an archive pointer, a prompt of an earlier run, an absolute path, an environment variable, a secret, or the argument list of an agent. The page treats all of it as text (W6.R6.7).
6. **Adding a route** needs: the owner's approval, a row here, the core function it calls (an existing one; a route does not come with new rules of its own), its class and limits, a differential test against the command line, a spy test, a property test row, and an entry in `docs/serve.md` and in the "never" check of this section (a test lists the routes and the banned words).

### W6.R9 The chat routes (workstream W4, not built in W6)

Status: the contract the backend must leave room for. W4 writes its own spec and pull request. What W6 builds for it: the route table slots, the limits, the event and cursor rules, the idle stop, and the two refactors that make a chat drivable without a terminal (W6.7 and W6.8 in tasks.md).

1. **Routes.**

   | id | request | the command line | class | stopped by the kill switch | body cap |
   | --- | --- | --- | --- | --- | --- |
   | chats.start | `POST /v1/chats` body `{"agent": NAME}` | `agent chat NAME` | run | yes | 256 |
   | chats.list | `GET /v1/chats` | none (this server's live chat) | read | no | 0 |
   | chats.events | `GET /v1/chats/{id}/events?after=N&wait=S` | the screen of the chat | read | no | 0 |
   | chats.message | `POST /v1/chats/{id}/messages` body `{"text": TEXT}` | a line typed in the chat | run | yes | 9000 |
   | chats.permission | `POST /v1/chats/{id}/permissions/{pid}` body `{"decision": "reject_once"}` (no other value is accepted) | the owner's `n` at the prompt | run | no | 128 |
   | chats.cancel | `POST /v1/chats/{id}/cancel` | Ctrl-C in the chat | run | no | 64 |
   | chats.stop | `DELETE /v1/chats/{id}` | `:quit` | run | no | 0 |

   `chats.cancel`, `chats.stop` and `chats.permission` are not stopped by the kill switch: stopping and rejecting only make things safer, and are what the owner wants while it is on.
2. **A chat is the command line's chat.** `chats.start` calls the same function as `umwayi agent chat NAME` (`agents.chat_agent`, through the refactor W6.8), and so runs, in the same order and with the same code: the kill switch, the rules check for `agent_run`, the run lock, the gate checks, the budget reservation, the start entry, the start and the watch. Everything a command line chat refuses, the route refuses, with the same exit code and the same fixed sentence. The web door adds its own earlier checks (the gate and the `serve_request` rules check) and removes none of the chat's.
3. **ACP only.** A chat over the web needs `transport: acp`, because the cli transport hands the owner's terminal to the platform. An agent with `transport: cli` gets the refusal "this agent needs a terminal" (exit-equivalent 64) and is not started. Kiro (`kiro-cli acp`) and Claude Code (through the pinned ACP adapter) are the platforms of the first slice. OpenCode is refused today by `agents.py` ("the OpenCode chat is not built yet", task 10.48); the route needs no change when 10.48 lands, and a test row waits for it.
4. **What the page chooses.** The agent's name and, later, the text of a message. It chooses no argument list, environment, working folder, model, mode, trusted tools or timeout: those come from `agents.yaml`, as on the command line. The login flow (`agent login`) is not a route; a chat for an agent that is not signed in is refused with the same text as the command line, and the owner signs in at the terminal.
5. **Events.** `chats.events` is a long poll, not a stream (the browser's `EventSource` cannot set an `Authorization` header). `after` is a whole number from 0 to 1000000000, `wait` is 0 to 25 seconds. The response is a JSON list of at most 64 events and 256 KB, each with a number `n` that rises by one. Types: `notice` (umwayi's own lines, such as the queue summary), `agent_text`, `tool_call` (a kind word and a short title, cleaned as the terminal chat cleans it), `permission_request` (an id, a tool kind or name word as `permission_action` makes it, and the one thing the page may do with it, reject), `turn_end` and `stopped` (a reason word from `kill`, `budget`, `logbook`, `timeout`, `idle`, `quit`, `failed` and the exit-equivalent code). A tool call's input, a file's content, an argument list, an environment, a path and the raw protocol messages are never events.
6. **The buffer.** A chat keeps its last 512 events or 1 MB, whichever is less; one event's text is cut at 8 KB with the marker `[cut]`. A page that asks for an `after` that has been dropped gets one `gap` event first, so it knows it missed some. A finished chat can be read for 10 minutes and is then forgotten.
7. **Messages.** One turn at a time: a message while the agent is answering is refused with the word `busy` (409). The text is 1 to 8000 characters, printable characters and newlines only. The logbook gets the length, never the text.
8. **Permissions: the page can only reject (W6-Q12, the owner's answer of Nov 12).** The rules decide, as on the command line: a Yes rule allows, a No rejects, and only Ask me first becomes a `permission_request` event. The page can answer such an event with `reject_once` and nothing else; `chats.permission` refuses any other decision with the word `body`. An approval stays at the terminal: the console of `umwayi serve` shows the same `Allow once? [y/N]` prompt as a command line chat and reads the owner's answer from its own standard input when that is a terminal, and with no terminal the request is rejected (how an approval reaches a web chat is W6-Q28, answered Nov 12: this console prompt, and a rejection when no terminal is attached). The first answer wins: a console `y` or `n`, a reject from the page, or no answer in 300 seconds, which is `reject_once` (fail closed); a later one is refused. The page's answer is a request of its own with its own entry; the rules check of the permission is logged as on the command line. Allowing from the page is not built and is not proposed: it would need the page's threat model (W6.R16.9) to be tested by hand and the owner's approval, as a change of this requirement. `acp_permission` stays on the never list of graded autonomy.
9. **The watch.** The one-second watch of `agents._Run` (kill switch, logbook, budget, timeout) runs for a web chat unchanged. When it stops the chat the page sees a `stopped` event within about a second, and the exit-equivalent code is the command line's (3 for the kill switch and the budget, 2 for the logbook and the timeout).
10. **One chat at a time.** The run lock allows one run for the root, whoever starts it. A second `chats.start` while a chat (from the command line or the page) holds the lock is refused with the lock's text (exit-equivalent 3).
11. **A closed tab does not leave an agent running.** A chat with no request of any kind for it (events, message, permission, cancel) for 10 minutes is stopped as `:quit` is, with the reason `idle` (W6-Q13). Stopping the server (Ctrl-C or SIGTERM) first stops every chat the same way and settles its budget.
12. **Who can answer.** Anyone with the token can reject an Ask me first of a chat and nobody can approve one from the page. A holder of the token can stop an AI helper's request but never grant it; granting needs the terminal where `umwayi serve` runs (W6-Q12, KNOWN-LIMITS 211).

### W6.R10 The queue routes and the intake step (workstream W5, intake not built in W6)

1. **The queue routes of the first set** (W6.R8.1) are the command line's: `queue.add` takes `kind` (`task` or `decision`), `title` (1 to 200 characters), `recommendation` (0 to 500) and `if_not_open` (a boolean); `queue.answer` takes `answer` (1 to 500) and, for a decision, `revisit_if` (1 to 200 or `none`); `queue.close` takes nothing. The limits are the constants of `umwayi/taskqueue.py`, read from there, not copied into the server. The queue's own refusals (a decision without `revisit_if`, a task with one, a row that is not open) are the core's.
2. **The intake step.** The owner writes an intent in plain words; umwayi asks questions until the intent is clear; only then, and only when the owner commits it, a row is added to the queue. Nothing is in `queue.md` before the commit.

   | id | request | class | stopped by the kill switch | body cap |
   | --- | --- | --- | --- | --- |
   | intake.start | `POST /v1/intake` body `{"kind": KIND, "text": TEXT}` | write | yes | 2500 |
   | intake.get | `GET /v1/intake/{id}` | read | no | 0 |
   | intake.answer | `POST /v1/intake/{id}/answers` body `{"answers": [{"q": N, "text": TEXT}]}` | write | yes | 8192 |
   | intake.commit | `POST /v1/intake/{id}/commit` body `{"confirm": SHA256}` | write | yes | 128 |
   | intake.discard | `DELETE /v1/intake/{id}` | write | yes | 0 |

3. **States.** `asking` (questions are open), `clear` (nothing is left to ask), `unclear` (the round limit was reached), `committed` and `discarded`. Only `asking` and `clear` accept answers; only `clear` can be committed.
4. **Fail closed.** The decision "is this clear" is one pure function with no model in the first slice: it asks for what, why, how the owner will know it is done, by when (a date or "no date"), and whether it spends money, publishes, deletes or touches someone else's data (yes, no or unsure; unsure is a question, not an answer). Any missing, empty, very short or contradictory answer keeps the state `asking`. After 8 rounds the state is `unclear`: nothing is added, and the owner may add a `decision` row by hand that asks for the intent to be rewritten. An intake written by an AI helper is not part of W6: it becomes an option in the W5 spec (the owner, Nov 12, W6-Q15), which would run it as a chat under the full gate of W6.R9 and show its output as questions, never as a row.
5. **The commit shows what it adds.** `intake.get` returns the exact title (at most 200 characters) and recommendation (at most 500) that a commit would add, and `confirm` must be the SHA-256 of that title and recommendation as the server holds them, so the owner commits what was shown. The row is added by `taskqueue.add` (or `add_once` when asked), the same function as `queue.add`, so the commit has the queue's own entry. A draft that changed after the owner saw it has a different hash and is refused.
6. **Drafts live in memory only.** They are lost when the server stops. At most 8 live drafts; a draft idle for 24 hours is dropped; text is capped (2000 characters of intent, 500 per answer, 6 questions per round). The logbook entry of an intake request holds the draft id, the round, the number of questions and the state, never the text.
7. **The classes.** `intake.start` and `intake.answer` change no file and are `write` class only for their rules check and their rate; they are the one place where a `write` class request changes memory and not a file (a test checks that the repo is byte for byte the same until a commit).

### W6.R11 The budget governor

1. **A run is reserved the same way.** A chat start reserves its UU through the function the command line uses (`budget` reservation, after the refactor W6.7 that moves `_reserve` and `_settle` out of `agents._Run` into `umwayi/budget.py` with no change of behaviour). The per-run cap, the per-day cap, the per-agent and per-platform caps are the same numbers from the same file. A refusal is the same: exit-equivalent 3, word `budget`, the same text.
2. **The page cannot change a limit.** No route writes the budget limits, calibrates, or settles a lost run (W6.R8.4). `budget.status` is a read.
3. **The telemetry receiver is not the backend.** For a Claude Code chat the receiver of the budget governor starts as it does for `agent chat`, on its own port 127.0.0.1:0 with its own secret, and stops with the run. `umwayi serve` never forwards to it, shares no handler with it and never shows its secret.
4. **The requests themselves cost no UU.** The backend calls no model. What limits requests is W6.R14. A chat start counts toward the rate for the class `run` (6 an hour), so a page cannot reserve and release in a loop.
5. **Settling.** A chat that ends for any reason is settled by the code that settles it today. Stopping the server (Ctrl-C or SIGTERM) stops each chat and settles it before the process exits. A server killed with SIGKILL leaves an open reservation, which `umwayi budget settle-lost` (the owner, at the terminal) settles in full, as for a command line run (KNOWN-LIMITS).
6. **Intake with an AI helper**, if W5 adds one, reserves like a chat and is a run.
7. **The numbers the page shows** (`snapshot`, `budget.status`) are the command's: used UU for seven days, settled plus reserved in full.

### W6.R12 Login for a deployed interface (workstream W7) without opening the local backend

Status: not built. This requirement is what W6 promises about W7, so that a later login cannot be added by loosening W6. W7 writes its own spec. **Decided by the owner on Nov 12 (W6-Q22):** W7 version 1 is login plus the public site with sample data. It does not control a local backend and sends nothing to one. A relay, or any other way for a deployed page to reach a local backend, is decided after Dec 3; points 4 to 7 below are the constraints for that later decision, and nothing of them is built or promised for version 1.

1. **The local backend never becomes reachable from the internet.** It binds 127.0.0.1 only (W6.R3). There is no `--host`, no setting and no environment variable that changes it, in W6 or in W7. A tunnel, a port forward or a reverse proxy that carries the port out is not supported and is documented as a way to lose every guarantee of this section. The gate refuses a request whose `Host` is not `127.0.0.1:PORT` (W6.R5.2.4), which stops the common tunnels that pass the public name through; a tunnel that rewrites `Host` is a known limit.
2. **The deployed site does not call the local backend.** The public site (`site/`) has a Content-Security-Policy of `default-src 'self'` and no client module (W6.R2.5). A deployed page that asked the visitor's browser to call `http://127.0.0.1` would need the backend to allow another origin (CORS) and to answer a private network preflight, which means any script on that site, now or after a compromise, could call the owner's backend. W6 refuses both (W6.R6.1). The owner decided on Nov 12 that W7 version 1 does not (W6-Q22).
3. **A login is not a token.** Whatever W7 logs a person in with (an account, a passkey, an email link), a deployed session is a different credential class from the local token. The local gate accepts only the local token; a session value presented to it is refused with the word `token`. The local token is never sent to, stored on or derived by a deployed host.
4. **If remote use is decided after Dec 3, the machine dials out; nothing dials in.** The only shape W6 leaves room for is an outbound-only relay: a separate module of the owner's machine opens one outgoing connection to a relay that W7 names, requests that passed the deployed login arrive over it, and each one enters the same pipeline (W6.R7) through the same gate with the `channel` set to `relay` instead of `local`. In W6 the `channel` is a closed set with one member, `local`, in the facts, the verdict, the rules action (`"platform": "web"` becomes `"platform": "relay"`) and the logbook entry; a fact with any other channel is refused (a property test). A relay channel would have its own, smaller route table (W7 decides; the proposal is reads first), its own credential class, an Ask me first default for every write, and its own off switch.
5. **A login can only add checks in front. It can never remove or relax one of W6.** A request that arrives through W7 still passes the gate, the kill switch, the rules check and the logbook, and still meets the "never" list (W6.R8.4), the limits (W6.R14) and the budget (W6.R11). Nothing in W7 may add a route to the local table; a route for the relay channel is a row in its own table with the owner's approval.
6. **An outbound relay is a new network import in the core.** The allowlists of the guard tests would need the relay module by name, and rules 5 and 9 would need the owner's wording (W6-Q19 notes that rule 5 is already stale for the telemetry receiver). W7 asks for that approval itself.
7. **Privacy.** Queue titles, answers and chat text would pass through a third party if a relay carried them. That conflicts with the promise of the public site (no text from the owner's files leaves the machine, 12.R17) and is a question the later decision must answer before any code. In version 1 only sample data is on the site, so nothing of the owner's passes a third party (W6-Q22).
8. **What W6 builds so that W7 can plug in**: the `channel` field (one value), a `Principal` (kind and id) in the pipeline instead of an assumption that the caller holds the token, the per-channel column in the route table, and the tests for the closed set. No relay, account or remote code is built. These pieces are small and keep a later relay decision from touching the gate; nothing in W7 version 1 needs them, so the owner may cut them.

### W6.R13 The logbook entry for each request

1. **One entry for each request that carried a valid token and was not turned away by the rate bucket**, written through `logbook.append`, in this fixed shape (an `Entry` with a date, a source, an added line, a checked line and a not-done line, like every other writer):

   ```
   Source:   umwayi serve
   Added:    Request R-3f9a21c4: POST queue.answer, done (exit 0), 14 ms
   Checked:  Token T-91ab02cd valid. Host and Origin exact. Kill switch off. Rules check Yes.
   Not done: The body, the headers and the token were not recorded.
   ```

   The route is the route id of the table, or `no route` when none matched. The method is `GET`, `POST` or `DELETE`. The outcome is one word of W6.R15.2 and the exit-equivalent code. The duration is whole milliseconds. The kill switch part says `off`, `on` or `unknown`; the rules part says `Yes`, `No`, `Ask me first` or `skipped` (only `kill.on`). A request that the gate refused after the token check (origin, route, method, length, type) carries the same lines with the outcome `refused (WORD)`.
2. **What an entry never holds.** The body, a header value, the token or its digest, the raw target or query, a path, a queue title or answer, chat text, a prompt, the text of a file, a peer address (it is always 127.0.0.1) or a User-Agent. A test plants a sentinel in each of these and searches the logbook, the server's output and every response.
3. **Requests that never had a valid token, and requests turned away by the rate bucket, are counted, not logged one by one.** One summary entry, at most once in 60 seconds and once more at shutdown, in this shape: `Refused 37 requests before a token was checked or after the rate limit, in the last 60 seconds: host 30, token 4, method 2, rate 1.` It holds words and counts only. It is not written when the count is 0. The counters live in memory, are capped, and are kept if the entry fails. This is the one place where "an entry for each request" is a count: a flood of unauthenticated requests from any local process must not be able to fill the logbook or make every append slower (KNOWN-LIMITS 4). The owner approved this on Nov 12 (W6-Q11).
4. **Start, stop and token entries.** `Source: umwayi serve`. Start: `Added: Started on 127.0.0.1:PORT.`, `Checked: The logbook chain was intact. Token T-xxxxxxxx expires on DATE. Page served: yes (SHA-256 matches build.json)` or `Page served: no (REASON WORD)`. Stop: `Added: Stopped (WORD), N requests served, N chats stopped.` Token: `Added: Created token T-xxxxxxxx, expires on DATE.`, `Added: Rotated token T-old to T-new, expires on DATE.`, `Added: Revoked token T-xxxxxxxx.`; the checked line says the record was written with mode 0600, and the not-done line says the value was shown once on the terminal and not recorded.
5. **Failure.** A request whose entry cannot be written is not reported as done (W6.R7.5). A start whose entry cannot be written does not start. A stop whose entry cannot be written still stops, and exits 2.
6. **Chat and intake requests** log their counts, never text (W6.R9.7, W6.R10.6). The chat's own start and end entries are the ones `agents` writes today (`umwayi agent run` as the source), unchanged.

### W6.R14 Limits and timeouts

All numbers are the starting values the owner approved on Nov 12 (W6-Q23); the build measures the logbook cost and may propose changes. Each is a constant in one place and each has a test at the limit and one past it.

1. **Connections.** At most 16 requests are handled at once; the 17th is answered `HTTP/1.1 503` with the word `busy` at once, on the accepting thread, without reading it (the pattern of the telemetry receiver). At most 4 of the 16 may be waiting long polls. `request_queue_size` is 16. One request per connection, then close.
2. **Rates.** A bucket for all authenticated requests: 10 a second sustained, a burst of 30. Buckets per class: `read` 5 a second, burst 20; `write` 2 a second, burst 6; `run` 1 a second, burst 3, and chat starts at most 6 in an hour. Buckets use a monotonic clock. A valid token is never slowed by failed tokens (W6.R4.10).
3. **Sizes.** The request line and headers: the target at most 512 characters, 64 headers, 4096 bytes a value, 16 KB in all (W6.R5.2). Bodies: the cap in each route's row, never more than 9000 bytes. Responses: at most 1 MB; `queue.list` returns at most 500 rows and says `"more": true` beyond that. An events response: at most 64 events and 256 KB.
4. **Time.** A socket read waits at most 5 seconds. A whole request (the line, the headers and the body) must arrive within 10 seconds, or the connection is cut (a deadline timer, as in the telemetry receiver, so a slow trickle that passes every read is cut). A long poll waits at most 25 seconds and its connection deadline is 30. A write or run request holds the in-process lock for at most 5 seconds of waiting. The commands called keep their own bounds (the logbook lock waits 3 seconds; the gate checks of `agents.check_agent` keep their own timeouts). A handler cannot be interrupted once it is running a command; the connection is cut at the deadline, and the command finishes and is logged.
5. **Long-lived things.** A chat is stopped after 10 minutes without a request for it (W6.R9.11) and by the agent's own `timeout_minutes`. A permission request waits 300 seconds, then is rejected. An intake draft idle for 24 hours is dropped; at most 8 drafts live. A token lives at most 90 days.
6. **The page does not poll.** It sends a request when the owner acts, and, while a chat is open and the tab is visible, one long poll at a time. A hidden tab stops polling, so an idle chat is stopped by the 10 minute rule. This keeps the spirit of "the page does not poll" of 12.R11: no timer in the page asks the backend for the state, and the chat's long poll is the only repeated request.
7. **The server's memory is bounded**: counters are capped, a chat buffer is 1 MB, drafts are 8 of at most about 20 KB, and nothing grows with the number of requests.

### W6.R15 Exit codes, words and responses

1. **`umwayi serve` exit codes.** 0 stopped by Ctrl-C or SIGTERM after stopping each chat, settling its budget and writing the stop entry; 1 the tamper check failed at start (nothing started); 2 an unexpected error, a socket that did not read back as 127.0.0.1, or a stop that could not settle a chat or write its entry; 64 usage or config (a bad `--port` or `--page`, a port in use, another server holds the lock, no token or an expired one). Never 3. A crash blocks: no exit 0, 1 or 3 on an unexpected error.
2. **The envelope.** Every response is a JSON object: `{"schema": 1, "ok": BOOL, "code": 0|1|2|3|64, "word": WORD, "request": ID or null, "logged": BOOL, "data": {...}}`; `data` only when `ok` is true. The `code` is the exit code the command line would give. The words are: `done` (0), `refused` (1, something was checked and found wrong, nothing changed), `usage` (64), `error` (2), `ask` (3, Ask me first), `kill` (3), `budget` (3), `rules` (2, a No), `logbook` (2), `busy` (2), `page` (2), `body` (64, a body that does not fit the route's schema), and the gate words `method`, `peer`, `header`, `host`, `target`, `token`, `origin`, `route`, `length`, `type` and `rate` (all 2). A refusal by the gate has `"request": null` and `"logged": false`.
3. **The HTTP status** follows the word: `done` 200 (`chats.start` and `intake.start` 202), `refused` 409, `usage` and `body` 400, `token` 401, `ask`, `kill`, `budget`, `rules`, `origin`, `host`, `peer`, `header` and `target` 403, `route` 404, `method` 405, `length` 411 or 413, `type` 415, `rate` 429 (with `Retry-After`), `busy` and `page` 503, `logbook` and `error` 500. A page reads the `code` and the `word`, not the status.
4. **The same bytes for the same word.** A gate refusal is the same response for the same word (W6.R5.3). No response contains a request header, a body, a path, a peer, a stack, an exception text or a rule's text.
5. **The server's console.** `umwayi serve` prints the start line, the days left on the token, a hint when the rules have no `serve_request` rule ("every request will get Ask me first; see serve.rules.example.yaml"), and the fixed text of a fatal error. It prints no request line, header, peer or token.

### W6.R16 Tests

As for every layer: tests first, and the normal suite (`python -m unittest discover -s tests -t .`) stays standard library only, needs no network beyond 127.0.0.1, no npm, no Node and no browser.

1. **The request gate, property based** (`tests/serve/test_gate_properties.py`), with no outside package. The generators are written with `random.Random(seed)` using only `getrandbits` and `random()`, so the same seed gives the same cases on Python 3.10 to 3.13. Each property runs 5000 cases (set by `UMWAYI_PROP_N`) for each of three fixed seeds and one seed drawn per run and printed; a failure prints the seed, the case number and the smallest request found by a simple shrinker (delete a header, shorten a value). The properties:
   - **Total.** For every generated `Facts` and `State`, including garbage (control characters, non-ASCII, huge values, wrong types), `decide` returns a verdict whose word is in the fixed set and never raises; a planted exception inside gives `Refuse(500, "error")`.
   - **Sound against an oracle.** A deliberately naive second implementation written in the test from the text of W6.R5 gives the same answer, Allow or Refuse and the word, for every case. Any case where `decide` allows and the oracle refuses fails the run.
   - **One fault refuses.** Take a good request for each route and apply one mutation from a catalogue of at least 45 named mutations, each tagged must-refuse with its expected word: wrong or extra `Host`, `localhost`, another port, a missing, duplicate or `null` `Origin`, `Origin` on a `POST` missing, a wrong or empty or truncated or extended or lower-cased or prefixed or whitespace-padded token, two `Authorization` headers, a token of another record, an expired or revoked record, `Transfer-Encoding`, `Expect`, `Content-Length` missing, doubled, negative, hex, too long or over the cap, a wrong or missing `Content-Type`, a body on a `GET`, a peer or server address that is not 127.0.0.1, a method outside the three, a version outside the two, a target with `%`, `..`, `//`, `\`, `;`, `#`, a control character, a non-ASCII character, a trailing slash, a different case, a query key not in the route, an absolute-form target, 65 headers, a 5000 byte value. Every must-refuse mutation is refused, and a chain of up to three mutations is refused whenever at least one is must-refuse.
   - **Harmless changes change nothing.** Benign mutations (header name case, header order, extra `Accept`, `User-Agent`, `Accept-Language`, `Cache-Control` headers, `Connection: keep-alive`, `charset=utf-8` on the content type) leave an Allow an Allow with the same route and parameters.
   - **Pure and deterministic.** The same input gives the same output; the input is unchanged (deep compared) after the call; with `open`, `os.open`, `socket`, `time` and `os.environ` patched to raise, `decide` still runs.
   - **Token.** For random strings, and for the real token with each single character changed, removed, inserted, upper-cased or padded, the verdict is `token` and the response bytes equal those of a missing token (no oracle for a guesser). Failures past the throttle are 429 without a comparison (a counting spy on `compare_digest`), and a valid token is never throttled by failures.
   - **No leak.** For every refusal, no substring of four or more characters of any request header value, of the target or of the token appears in the response bytes (marked values).
   - **The truth table of Host, Origin and fetch metadata** is enumerated, not sampled: every combination of 8 Host values, 8 Origin values, 5 `Sec-Fetch-Site` values, 3 methods and the page and a route gives the answer the table of W6.R5.2.4 and 8 gives.
   - **Rate.** For random timelines the number of allowed requests in any window never exceeds burst plus rate times the window, per class and overall, and a flood of invalid tokens never lowers the allowance of a valid one.
   - **The table is closed.** For random paths (near misses of every route: case, trailing slash, extra segment, a dot segment, a different id shape) and methods, `decide` allows exactly the rows of the table, and the set of allowed (method, shape) pairs equals the table of `docs/serve.md`.
   - **The body parser** is total over random JSON and bytes (nesting, duplicate keys, `NaN`, floats, huge integers, lone surrogates, a BOM, NUL, overlong strings, 1 MB arrays cut by the cap first): it returns only parameters that fit the route's schema or `Refuse(400, "body")`.
   - **Channel.** Any `channel` other than `local` is refused.
2. **The server on the wire** (`tests/serve/test_wire.py`), real child processes (`python -m umwayi serve --port 0`) with `HOME` in a temporary folder and a fixed root, a raw `socket` client for malformed requests and `http.client` for normal ones:
   - the same gate cases through a live server answer as the pure function does (a differential test over a generated corpus);
   - a seeded fuzz of 5000 byte strings and mutated requests: never a 2xx except for the one good request in the corpus, the server alive afterwards, no traceback in stderr, the thread count bounded, every answer within 12 seconds;
   - slowloris (one byte a second), a half request, a request that never ends, 100 connections at once (the 17th and later get 503 and the server answers a good request afterwards), a `Content-Length` larger than the body, a body larger than the length, pipelined requests (only the first is answered), `Connection: keep-alive` (closed anyway), `HEAD`, `OPTIONS` with the private network header (405, no `Access-Control-*`);
   - bind and network: the socket reads back as 127.0.0.1; `/proc/net/tcp` and `tcp6` show 127.0.0.1 only; a connection to every other address of the machine is refused; there is no `--host` (64), no `HOST` or `UMWAYI_HOST` effect, and the all-addresses string is nowhere in `umwayi/serve*.py`;
   - the page: served only with a matching `build.json`; a changed byte gives 503 `page`; a link gives 503; the headers of W6.R6.6 on every response; no `Set-Cookie`; no `Access-Control-` header on any response ever;
   - the exit codes of `umwayi serve` and of the token commands, and the order of the start checks.
3. **Same code** (`tests/serve/test_samecode.py`): for every route a spy on `kill.state`, `rules.check_and_log`, `logbook.append` and the named core functions shows each called the expected number of times with the expected arguments, in the order of W6.R7; a differential test runs each of 40 or more canned scenarios once through the command line on one root and once through the request on an identical root, and compares `queue.md` byte for byte, the kill switch file, and the command's own logbook entries after removing the known extra entries (the rules entry of `serve_request` and the request entry); a code guard shows that `umwayi/serve*.py` never opens `LOGBOOK.md`, `queue.md`, `rules.yaml` or `.umwayi/KILL` by name, never imports `subprocess`, never calls `json.loads` on anything but a body, and defines no function that compares an answer with `"Yes"` or `"Ask me first"`.
4. **Token** (`tests/serve/test_token.py`): create, rotate and revoke with the exact files, modes (0600), entries and exit codes; no terminal means exit 1 and nothing written; a failed entry puts the old record back and prints nothing; rotation works for a running server on the next request; a long poll waiting at rotation ends with 401; expiry on the election clock; a clock set back does not revive a token; a planted token sentinel is found nowhere (the root, the logbook, the output and stderr of the server and of every command, every response); the digest file with a link, a folder, a 2 KB file or an extra key is refused.
5. **The logbook** (`tests/serve/test_entries.py`): the exact shapes of W6.R13; one entry per authenticated request and none for the others; the summary entry at most once in 60 seconds with the right counts and no entry when 0; sentinels in the body, headers, target, queue text and agent text never appear in the logbook; a logbook that cannot be written gives the degraded state and `logged: false`; `logbook verify` is ok after a run with 500 requests, 50 refusals of each kind and a restart.
6. **Fail closed table**: one test for every row of the pipeline's table (design.md, "The fail closed table"): each gives the stated word and code and changes no byte of the root.
7. **Guards in the existing suite.** `tests/test_system.py` and `tests/test_automation.py` allowlist `umwayi/serve.py` for `http.server` and `socket` inside the function that starts the server and no other module; importing every umwayi module in a fresh process still loads no network module; the schedule rules refuse the word `serve`; the three adapters' example rules deny `umwayi serve` and the token file; `serve_request` is on the never list of `rules.py` and `docs/rules.md`; `tests/test_exit_codes.py` has `serve`.
8. **The page** (W6.9, Node's `--test` and the Python package tests): `fetch(` appears only in `ui/src/api/client.js`; the client refuses to run off `http://127.0.0.1:PORT`; it sets only relative `/v1/` paths; the token is in one variable and nowhere else (no storage, cookie, address, `history`, `postMessage`, log); every response text is set with `textContent`; the CSP meta tag is the old one plus `connect-src 'self'`; the built page is still one file under about 2 MB; `site/` is unchanged and still forbids `fetch(` everywhere.
9. **In a browser, by hand, headless Chromium kept outside the repo** (W6.10, the results go in `docs/serve.md` with the date and the version): the page loads from the server and works; a second page served from another local port that tries `fetch` and a form post to the backend is refused with no change; a request with the backend's name replaced (a `Host` override) is refused; the page opened from disk makes no request; no console error; zero requests to any other address.
10. **Planted faults and a mutation pass**, each killed by a named test, with the counts in the pull request: the token compared with `==`; the digest not compared at all; the token in the entry, the output or an error; the record written 0644; the `Host` check skipped; `localhost` allowed; a missing `Origin` allowed on `POST`; `Origin: null` allowed; an `Access-Control-Allow-Origin` added; the socket bound to the all-addresses string; the kill switch not read for chats; the rules check skipped on one route; the rules answer ignored; a Yes taken from an unlogged check; the request entry skipped; the entry holding the body; `OPTIONS` answered 200; a duplicate header accepted; `Content-Length` absent accepted; a body read before the gate; an unknown JSON key accepted; the rate bucket off; the throttle applied to a valid token; a route added without a table row; a `kill.off` route added; a chat message logged with its text; a path in `agents.list`; the page served without the `build.json` match; rotation not seen by a running server; an expired token accepted. At least 40 mutants; none may survive unless it is shown equivalent.
11. **Docs:** `tests/test_docs.py` passes with `docs/serve.md`; a test compares the route table of `docs/serve.md` with the dispatch list.

### W6.R17 Docs and KNOWN-LIMITS

1. A new page `docs/serve.md` with the four parts of DOCS_MAINTENANCE (Purpose, Current state, Decisions log, Open questions), written as "specified, not built" in the W6.0 pull request and made current in each build pull request. It holds the route table, the token commands, the words and codes, the limits and the browser results.
2. `docs/KNOWN-LIMITS.md` gets a section "Local backend (W6), specified, not built" with items 196 onward, written now as the limits the design is known to have (see design.md), and corrected or confirmed by the build. Numbers are never reused.
3. The other pages that change when W6 is built: `docs/interface.md` (the page may send requests to its own backend), `docs/security.md`, `docs/architecture.md`, `docs/exit-codes.md` (`umwayi serve`), `docs/rules.md` (the `serve_request` type and the never list), `docs/testing.md`, `docs/status-log.md`, `docs/schedule.md`, `adapters/NOTES-w6.md` (the browser facts, dated, with links), and the example rules of the three adapters. This pull request edits only the ones its text names: `docs/serve.md`, `docs/KNOWN-LIMITS.md`, `docs/interface.md` (a decisions log row), `docs/architecture.md`, `docs/status-log.md`, `PROJECT.md` (a link) and `adapters/NOTES-w6.md`.
4. The example rules for the web door, `serve.rules.example.yaml` in the repo root next to `rules.yaml`: Yes for the read routes, Ask me first for every write and run route, nothing for `kill.on`. The owner copies the lines they want into `rules.yaml`. Not built in this pull request.

### W6.R18 Not in W6

- **Chat and intake routes.** Specified in W6.R9 and W6.R10, built by W4 and W5 in their own pull requests. W6 builds the first set of routes, the refactors W6.7 and W6.8 and the slots.
- **Login, accounts, a relay, a deployed interface that controls a local one** (W7).
- **Any address but 127.0.0.1, TLS, a tunnel, a service manager unit or a schedule entry** for `serve`.
- **A way to turn the kill switch off from the page.**
- **Cookies, sessions, a login page on the backend, or a token stored by umwayi in raw form.**
- **A model, a stream of tokens, WebSocket or Server-Sent Events** (the long poll is enough and works with `Authorization`).
- **Routes for `decision reopen`, `petition`, `publish-draft`, `run`, `workflow run`, `steward`, `social`, `report`, `archive`, `schedule`, `autonomy`, `logbook seal` or `budget settle-lost`.** Some may be added later with the owner's approval (W6.R8.6); the ones with an approval or a spend (`publish-draft`, `run`, `schedule install`) are on the never list.
- **A change to `site/`, to the snapshot file or to `umwayi view snapshot`.**

## Goal orchestration (W9): `umwayi goal`

Status: spec only, written on Nov 12 2026 in the W9.0 pull request. Nothing is built: no file under `umwayi/`, `adapters/*.py`, `tests/`, `ui/` or `site/` changes in this pull request. W9.R1 to W9.R23, design.md "Goal orchestration (W9)" and tasks.md W9.0 to W9.16 wait for the owner's approval. The owner answered the questions W9-Q1 to W9-Q14 on Nov 12 2026, all approved as recommended (design.md, "Open questions for the owner (W9-Q1 to W9-Q14), with the owner's answers of Nov 12"); the requirements below are written to those answers. **Later the same day the owner made one rule core, which supersedes the answer to W9-Q3: one task gets one git worktree, made by umwayi from the newest main, with a fresh helper session per task, and no helper works in a shared checkout (W9.R8.1 to W9.R8.16).** The section is added at the end of the three spec files so it merges cleanly with the other branches.

The name W9 is the owner's. The repo defines W4 to W7 (W6.R1 and the W6 notes); W8 is progress dashboards on the owner's board and is not in the repo, and W9 does not depend on it (W9-Q1, answered).

User story: as the owner, I want to give umwayi one goal in plain words and have it split the goal into small task packets, run them one at a time through umwayi's own gate with a builder and a different tester, and report, so that my work is to approve the plan, answer what needs me, and merge.

The owner's words, kept as the test of every choice below: the command is `umwayi goal`; the owner approves and merges; a guide splits goals and checks results; builders (Claude Code, Kiro, OpenCode through the adapters) do one task each; a tester that is not the builder checks each result; every start passes the rules check and fails closed with the exit codes 0, 2, 3 and 64 unchanged; every state change is a logbook entry; the kill switch stops all goals; the owner merges and the system never does; the core stays Python standard library only. Seven pitfalls are designed out, each with a requirement and a test: approvals that wait silently (W9.R9), a stalled or looping builder (W9.R10), a status that shows only "connected" (W9.R11), one malformed log line stalling the log (W9.R12), a failed log write that lets work continue (W9.R13), parallel edits of shared files (W9.R14), and cost that grows with autonomy (W9.R15).

### W9.R1 What never changes (applies to every part)

1. **Every start passes the rules check, and fails closed.** Every start of an AI helper by a goal (the guide's planning run, a builder, a tester, the guide's check) first asks the rules with the action `goal_start` (W9.R7) and then goes through `umwayi agent run`, which asks `agent_run` and `budget_check` itself. No rule means Ask me first. An unreadable `rules.yaml`, an unlogged check, an unknown state or a malformed input means Ask me first or No, never Yes. `goal_start` is added to `NEVER_AUTONOMY` of `umwayi/rules.py`, so graded autonomy (layer 13) can never move it to Yes.
2. **The exit codes are the same as everywhere.** 0 Yes or done, 2 No and every unexpected error, 3 Ask me first, 64 a usage or config error (CC-12). `umwayi goal` never gives 1, like `agent`, `schedule` and `budget`. A crash blocks: an unexpected error exits 2, never 0 or 3, and prints no exception text.
3. **Every state change is a logbook entry.** A task or goal changes state only after one `umwayi goal` entry has been written for that change (W9.R13, W9.R18). A change that cannot be logged does not happen, and the goal stops.
4. **The kill switch stops all goals.** While it is `on` or `unknown` nothing starts, and a running task is stopped within a second plus the stop grace (W9.R16).
5. **The owner approves and merges, the system never does.** No code of W9 runs `git push`, `merge`, `rebase`, `pull`, `fetch`, `reset`, `clean` or `branch -D`, opens or merges a pull request, publishes anything, or marks a task `merged` on its own say-so. `merged` is observed by a read-only check or declared by the owner's own command (W9.R17). An AI helper can run none of the owner commands (W9.R2.6).
6. **The core stays standard library only.** `umwayi/goal*.py` imports only the standard library and imports no network module. The two programs it starts, `git` and `umwayi agent run`, are started with an argument list and no shell (W9.R8.1).
7. **No secret and no text from the work in any entry.** A logbook entry, a status line and a snapshot hold ids, words, counts, hashes and dates. They never hold the goal text, a prompt, builder output, a diff, a path outside the packet or a secret. The owner's own terminal may show the packet text the owner approved (W9.R20).
8. **The system edits nothing it does not own.** It never writes `rules.yaml`, `autonomy.yaml`, `agents.yaml`, `units.yaml`, `umwayi.json`, a workflow or jobs file, `LOGBOOK.md`, `queue.md` (except through `taskqueue`), the steering files, the CI workflow or `docs/status-log.md` and `docs/KNOWN-LIMITS.md` (W9.R14). No packet may list them as files the task may touch (W9.R4.5).
9. **One supervisor for one task.** A task has one supervisor at a time: `goal run` holds the lock of its task (`.umwayi/task-GOAL-TASK.lock`) alone and `.umwayi/goal.run.lock` as a reader, so two task runs of different tasks may go at once on one root, and a planning run beside them, each helper in its own worktree (owner, 2026-12-11, G-0256; 10.R6.6). The tasks of one goal still run in plan order (W9.R6.6). A fix try, a repair, the update of `main` and every job, workflow and chat take their lock alone: nothing runs beside them.
10. **Words.** Messages and docs use the product words: rules, queue, archive, logbook, AI helper, Yes, No, Ask me first, kill switch. No em dash.

### W9.R2 The roles

| role | who | does | never |
| --- | --- | --- | --- |
| owner | the one person | gives the goal, approves the plan and the spend, picks the builder, tester, model and effort, answers what needs them, merges | |
| guide | an agent of `agents.yaml` | splits a goal into packets (W9.R5) and checks each result against its packet (W9.R8.6) | writes a file, builds, tests, merges |
| builder | an agent of `agents.yaml` | does one task, on its own branch, inside the files its packet lists (W9.R8.2) | pushes, merges, touches another file, runs a second task |
| tester | an agent of `agents.yaml`, not the builder | checks each acceptance check of the packet and says pass, fail or unclear for each (W9.R8.5) | writes a file in the repo, fixes anything |
| supervisor | umwayi itself, a program and not an AI helper | does every deterministic check (scope, budget, progress, the state machine, the logs), starts and stops the others | judge quality; that is the tester's and the owner's |

1. **Roles are named at approval** (`umwayi goal approve`, W9.R3) as names from `agents.yaml`, and each must pass `umwayi agent check NAME` at the time of approval and again at each start (W9.R7.4).
2. **The tester is not the builder.** The tester's agent name must differ from the builder's, and so must the guide's. A refusal at approval and at every start (exit 2, nothing started); the check is one pure function with a test over every pair of names. If the tester and the builder share a platform and the same model word, approval prints a warning that their independence is weak (W9-Q2). The tester run is a fresh `agent run`: it gets no transcript of the builder, only the packet, the branch and the tester prompt.
3. **The guide and the tester write nothing in the repo.** The work tree fingerprint (W9.R10.2) is taken before and after each of their runs. A changed fingerprint voids the run: the task fails with the reason `readonly` and the result is not used.
4. **The builder writes only what the packet lists** (W9.R8.3 checks it afterwards).
5. **An AI helper is told nothing of the others' work except what the packet and the prompt templates of design.md carry.** A builder never sees the tester's prompt.
6. **Owner commands.** `umwayi goal approve`, `answer` and `merged` change what the system may do or believes about the owner's act. They refuse (exit 2, nothing changed) unless standard input and output are both a terminal (W9-Q9), and the example rules of the three adapters deny an AI helper from running any `umwayi goal` command except `status` and `stop` (text matching, KNOWN-LIMITS 12 applies, KNOWN-LIMITS 213). `stop` is open to everyone because it only makes things safer.

### W9.R3 The command and its exit codes

1. **The commands.**

   ```
   umwayi goal start TEXT --guide NAME --plan-budget-uu N [--guide-model M] [--guide-effort E]
                                                     split a goal into packets (runs the guide once); waits for approval
   umwayi goal show G-0007                           print the packets (changes nothing)
   umwayi goal approve G-0007 --builder NAME --tester NAME --model M --effort E --task-budget-uu N --goal-budget-uu N
                      [--budget T-02=N ...] [--keep T-01 ...] [--tester-model M] [--tester-effort E]
                      [--plan-hours N] [--wait-hours N]
   umwayi goal run G-0007                            run the next task whose turn has come, in the foreground
   umwayi goal status [G-0007]                       the last real event and its age, what needs you (changes nothing)
   umwayi goal answer G-0007 T-02 yes|no             the owner's answer to a task that needs them
   umwayi goal merged G-0007 T-02 [--commit SHA]     the owner says a task is merged
   umwayi goal stop G-0007                           stop this goal now
   umwayi goal report G-0007                         write and print the report (a draft file)
   umwayi goal docs build | check                    build or check docs/status-log.md and docs/KNOWN-LIMITS.md (W9.R14)
   ```

   Every command takes `--root` like the others. A goal id is `G-` and four or more digits, a task id is `T-` and two digits, never reused. Text is checked as in W9.R4.
2. **Exit codes.** `start`: 0 a plan was made and waits for the owner's approval, 2 No, a refused or invalid plan or an unexpected error, 3 Ask me first (the rules, the kill switch, the budget, the run lock), 64 usage. `show`, `status`, `report`, `docs check`: 0 printed (`docs check` also 0 when current and 2 when stale), 2 an unexpected error, 64 usage. `approve`, `answer`, `merged`, `stop`, `docs build`: 0 done, 2 refused (expired, not a terminal, not the right state, a failed check; nothing changed) or an unexpected error, 64 usage. `run`: 0 the loop ended and no task failed or was stopped (tasks may be in review, waiting for the owner), 2 a task failed or was stopped, or an unexpected error, 3 a task needs the owner or the kill switch is on or the budget refused, 64 usage. A command that has both a 2 and a 3 reason gives 2.
3. **No command waits without a visible deadline.** `run` may wait for an answer only as W9.R9 says. `start` and `approve` never wait.
4. **`docs build` and `docs check`** are in the same command because the owner already has `umwayi` on the path. They change no goal. `docs check` writes nothing.
5. **The prompt is never on umwayi's own command line.** Packet text goes to `umwayi agent run NAME -` on its standard input, so it is not in the arguments of `umwayi` (KNOWN-LIMITS 44 does not apply). Claude Code still receives the prompt as an argument of its own, visible in the process list to the same user (KNOWN-LIMITS 35 applies, and so does the nonce, KNOWN-LIMITS 227).

### W9.R4 The task packet

1. **The fields.** A packet has exactly these fields and no others; an unknown field is a refusal.

   | field | what | who sets it | rule |
   | --- | --- | --- | --- |
   | `id` | `T-01` to `T-08` | umwayi | in plan order |
   | `goal` | the goal of the task in one sentence | guide | one line, 10 to 200 characters, printable, no newline |
   | `context` | files the builder should read first | guide | 0 to 12 repo-relative paths that exist as regular files, at most 200 KB in all, none a private path (the config's private paths), none a link |
   | `checks` | acceptance checks | guide | 1 to 8 sentences of 10 to 200 characters, each one that can be answered pass or fail by someone who did not write the code |
   | `outcome` | where the outcome is recorded | umwayi | the task's status file `docs-parts/status-log/G-0007-T-02.md` and its branch `umwayi/g-0007-t-02` (W9.R14, W9.R8) |
   | `size` | estimated builder minutes | guide | a whole number from 15 to 90, aimed at about 60 |
   | `model` | model word | owner | `^[A-Za-z0-9._:/-]{1,64}$`; empty until the owner sets it |
   | `effort` | effort level | owner | one of `low`, `medium`, `high`, `xhigh`, `max`; empty until the owner sets it |
   | `files` | files the task may touch | guide | 1 to 20 repo-relative paths, a trailing `/` means every file under that folder, no wildcard character, no `..`, no link |
   | `budget_uu` | the task's budget in UU | owner | a whole number, 1 to the `per_day` limit; empty until the owner sets it |

   The guide proposes `goal`, `context`, `checks`, `size` and `files`. The model, the effort and the budget are the owner's choice; the guide may not propose them, and an approved packet with any of the three empty is refused.
2. **The packet is data.** It is a JSON object parsed by one strict function (`goalpacket.parse_plan`): UTF-8 only, no BOM, no duplicate key, no key outside the table, nesting depth at most 4, whole numbers only, strings within their limits and printable, at most 32 KB in all. Text in a packet is never a path, a command line, an environment variable or a URL to umwayi; it reaches an AI helper only inside the prompt.
3. **One sentence means one sentence.** A `goal` with a newline, a second sentence-ending full stop followed by text, or fewer than 10 characters is refused. Checks follow the same limits. (The test is a character rule, not language understanding; KNOWN-LIMITS 227 applies.)
4. **Size.** A packet over 90 minutes is refused (the guide must split it); under 15 is refused (merge it). The plan's sizes add up to at most 480 minutes and at most 8 packets.
5. **Protected files.** No packet's `files` may name, or sit under, any of these (a fixed list in `goalpacket.PROTECTED`): `rules.yaml`, `autonomy.yaml`, `agents.yaml`, `units.yaml`, `umwayi.json`, `schedule.yaml`, `jobs.yaml`, `workflows/`, `LOGBOOK.md`, `queue.md`, `.umwayi/`, `.kiro/steering/`, `.github/`, `docs/status-log.md`, `docs/KNOWN-LIMITS.md`, `.gitignore`, `docs-parts/` (a task's own two files are allowed by right, W9.R4.6, and no others) and the four files `adapters/claude_code/rules.example.yaml`, `adapters/kiro/rules.example.yaml`, `adapters/stdio/rules.example.yaml` and `adapters/opencode/rules.example.yaml`. Case and link tricks are normalized before the comparison (a test with 40 or more spellings). The owner cannot override the list in version 1.
6. **Every task has two extra files by right**: its status file and its limits file (W9.R14.1). They are added to the allowed set by umwayi and are shown in `goal show`.
7. **The packet is fixed once approved.** An approved packet changes only through a new `approve` of the goal in state `plan`; after approval its fields are read only, and the SHA-256 of the packet is in the approval entry and checked at every start (a changed packet file is `needs owner`, reason `unclear`).

### W9.R5 The plan: how a goal is split

1. **`umwayi goal start TEXT`** takes a goal of 10 to 1000 printable characters. It makes the goal id, writes `.umwayi/goals/G-0007/goal.json` and one entry, then runs the guide once (W9.R7) with the planning prompt (design.md) on standard input.
2. **The guide's answer** is the last line of its standard output that starts with `UMWAYI-PLAN `, then the nonce of this run (16 hex characters, made by umwayi and given only in the prompt), a space and one JSON object of at most 32 KB. Any other output is read as text and ignored. No such line, two different ones, a bad nonce or a line that does not parse is exit 2: the goal stays in the state `plan` with no packets, the entry names the reason word `unclear`, and nothing is queued. There is no retry and no repair by another run.
3. **The plan is checked by umwayi, not trusted.** `parse_plan` applies W9.R4; the file lists must resolve (context files exist, `files` entries are not protected); the work tree fingerprint is unchanged (W9.R2.3). Any failure refuses the whole plan, with the first problem named by a fixed word and a packet number and no text of the packet.
4. **The plan is a proposal.** It is written to `plan.json`, the goal is in state `plan`, and nothing runs. The approval is a record with a deadline of 7 days (`--plan-hours`, W9.R9.2), one queue decision "Goal G-0007 has a plan that waits for you" and a line in `status`. The packets show with the model, effort and budget blank; with `--builder`, `--tester`, `--model` and `--effort` `show` also prints the proposed budgets and a proposal id (W9.R15.9).
5. **`umwayi goal approve`** fills the blanks. It needs a terminal, or (owner, 2026-12-12, G-0256) the panel: with no terminal, `approve` and `answer` go on only when the caller says it is the panel and the owner's rules answer Yes to the action `panel_approve` (or `panel_answer`) at that moment, with the entry written; no autonomy can give that Yes, and `merged` and `sync` never take this way. It needs the roles of W9.R2.1, a `--model` and `--effort` for the builder, a `--task-budget-uu` for every task (`--budget T-02=N` overrides it for one task) and a `--goal-budget-uu` of at least the sum of the task budgets (or `--accept-proposed ID`, which takes the proposed numbers of W9.R15.9 for what is not given; a task marked `no history` still needs its own number). The tester's model and effort are optional (`--tester-model`, `--tester-effort`; left out, the platform's own default is used); the guide's were given at `start`. With any of these missing it refuses (exit 2). It re-runs `agent check` for the three agents, checks that the root is a git work tree with a local `main` branch (W9.R8.1; the agents' own `workdir` values are not used for goal runs, W9.R8.9), that the model and effort words are accepted for the platform (W9.R7.7), and that the builder's `timeout_minutes` in `agents.yaml` is at least 1.5 times the largest `size` kept (the default is 30 minutes, which would stop a normal task of 60: the refusal names the number needed). On success it writes the approved packets, the SHA-256 of each, one entry, and puts every task in `queued`. It starts nothing.
6. **The owner may drop a task** at approval (`--keep` names the ones to keep; the others are dropped, and the kept ones keep their order). A dropped packet is recorded as dropped and never runs. The owner may not edit a packet's text in version 1; they ask for a new plan (`start` again, a new goal).
7. **Cost of planning.** The guide's planning run reserves and settles its UU through the governor like any run. It is counted in the goal budget as `plan_uu` (W9.R15.2) and `start` refuses without a `--plan-budget-uu` of 1 to the `per_run` limit (the owner's number, no default).

### W9.R6 The states

A task is in exactly one of seven states. A goal's state is read from its tasks (W9.R6.4).

| state | meaning | leaves to |
| --- | --- | --- |
| `queued` | approved, waiting for its turn | `running`, `needs owner`, `stopped` |
| `running` | an AI helper of this task is running (the builder, tester or guide check) | `in review`, `failed`, `needs owner`, `stopped`, and `queued` only when its supervisor was lost (W9.R19.5) |
| `in review` | built, scope checked, tested by someone who is not the builder, accepted by the guide; waits for the owner to merge | `merged` |
| `needs owner` | the owner must decide; it has a queue row and a deadline (W9.R9) | `queued`, `stopped` |
| `merged` | the owner merged it, observed or declared (W9.R17) | none |
| `failed` | the work did not meet the packet | none (a retry is a new task, W9.R6.5) |
| `stopped` | something stopped it that is not a verdict on the work | none |

1. **The transitions are a closed table** in `goalpacket.TRANSITIONS`. Any other change is refused with a crash-free error, and a property test walks random sequences and shows only table transitions are ever accepted.
2. **Each change has a reason word** from a closed list, and the entry of W9.R18 names it:
   - `failed`: `builder` (the agent run ended non-zero by itself), `outcome` (no commit, no clean tree, a missing or invalid status file), `scope` (a file outside the packet changed), `tests` (a check failed), `rejected` (the guide did not accept), `stalled`, `looping` (W9.R10), `budget` (the task's budget was spent, W9.R15), `timeout` (the agent's own `timeout_minutes`), `readonly` (W9.R2.3).
   - `stopped`: `kill`, `owner` (the owner's `stop` or `answer no`, or a No from the owner's rules), `log` (a log write failed, W9.R13), `signal` (umwayi got SIGTERM or Ctrl-C), `unanswered` (a deadline passed, W9.R9), `supervisor` (the supervisor was lost, W9.R19.5).
   - `needs owner`: `ask` (the rules or the budget governor said Ask me first), `unclear` (an answer of the guide or tester did not parse or was incomplete), `busy` (the run lock stayed held for five tries), `dirty` (a worktree was not clean when a helper was about to start in it, W9.R8.12), `leftover` (a worktree, branch or folder of this task already existed, or the root already held eight worktrees, W9.R8.12), `stale` (the local `main` is behind `origin/main`, W9.R8.1), `config` (an agent could not be gated, a worktree could not be made, or a setting was refused with 64).
3. **A task does not leave `running` by itself in silence.** A task in `running` whose supervisor is gone is found by the next goal command and put back to `queued` with `resumed`, or made `stopped` with `supervisor` (W9.R19.5).
4. **A goal's state.** `plan` (waiting for approval), `active` (some task is queued or running), `waiting` (the rest wait for the owner: in review or needs owner), `merged` (every kept task merged), `failed` or `stopped` (a task failed or stopped and the goal halted, W9-Q5). The word is derived, never stored on its own, so it cannot disagree with the tasks.
5. **No automatic retry and no fix loop** (W9-Q5). A failed task halts the goal. The owner reads the report and starts a new goal or, later, a retry (W9.14). Later tasks stay `queued`.
6. **Order.** Tasks run in plan order, one at a time. The next task starts only when every earlier task is `merged` (W9-Q4: version 1 waits for the merge). So one `umwayi goal run` does one task, from `queued` to `in review`, reports and returns; the owner merges, updates the local `main`, and runs it again for the next. Running several tasks ahead of the merges is W9.12.

### W9.R7 Every start, in order

Every run of an AI helper by a goal follows these steps and stops at the first that refuses. A role is `guide`, `builder`, `tester` or `check`.

1. **The kill switch** (`kill.state`). `on` or `unknown` refuses with exit 3 and the reason `kill`; nothing else is read first.
2. **The state is still right.** The task is in `queued` (or the goal in `plan` for the planning run), the packet hash matches (W9.R4.7), the approval has not timed out (W9.R9.5), and the earlier tasks are merged (W9.R6.6).
3. **The rules, action `goal_start`**, through `rules.check_and_log`, the same function `umwayi check` and `agent run` call: `{"type": "goal_start", "goal": "G-0007", "task": "T-02", "role": "builder", "agent": NAME, "platform": P, "budget_uu": N}`. No other field: no packet text. No means exit 2 (`failed` is not used; the goal stops with `stopped`, reason `owner`); Ask me first means exit 3, one queue decision through `taskqueue.add_once`, and the task is `needs owner` with the reason `ask`; a check that cannot be logged is No. The queue text says that answering it starts nothing and that a Yes rule for `goal_start` in `rules.yaml` is what allows it (the pattern of `agent_run`).
4. **The agent can be gated**: `agents.check_agent` passes (the same gate checks as `umwayi agent check NAME`) now, and passes again in step 8 for the task's worktree (`--workdir`, W9.R8.9), where the hook files and the working folder checks are those of the folder the helper will really use. Otherwise `needs owner`, reason `config`.
5. **The independence rules** of W9.R2.2 hold.
6. **The run lock and the worktree preconditions.** The run lock is probed as a reader without holding it (G-0256: the helper of another goal run does not make it busy; a writer does) (a held lock is `busy`, retried after 60 seconds, five times, then `needs owner`). The local `main` is not behind `origin/main` (`stale`), and no worktree, branch or folder of this task is left over and the root holds fewer than eight worktrees (`leftover`) (W9.R8.1, W9.R8.12); otherwise `needs owner` with the reason named.
7. **The budget** (W9.R15.4): the cap for this run is computed and must be at least 1 UU; the model and effort are passed to `agent run` only if the platform table allows them (W9.R15.6).
8. **The start entry, the worktree, the child.** One `umwayi goal` entry for the change to `running` (W9.R13.1), naming BASE and the worktree path; then umwayi makes the task's worktree (W9.R8.1), checks it is clean at BASE (otherwise `dirty`) and runs the gate checks for it (otherwise it removes the unused worktree and the task is `needs owner`, reason `config`); then the child `umwayi agent run NAME - --workdir PATH` is started with an argument list and the prompt on standard input, in its own process group. `agent run` repeats its own kill switch, `agent_run` rules check, run lock, gate checks and `budget_check` before it starts the AI helper; a refusal there comes back as its exit code (3 `needs owner` with the reason `ask`, 2 `failed` with `builder`, 64 `needs owner` with `config`).
9. **Nothing in W9 starts an AI helper any other way.** A code guard checks that `umwayi/goal*.py` has one call that starts a child for an agent and that its argument list begins `[sys.executable, "-m", "umwayi", "agent", "run"]`, and one place for git (W9.R8.1).

### W9.R8 Running one task

1. **One task, one worktree, made by umwayi from the newest main.** This is a core rule of the library, not an option (the owner, Nov 12, superseding the answer to W9-Q3). Before the builder starts, umwayi makes a git worktree for the task, under the fixed root of point 11, with one fixed command run in the root repo: `git worktree add -b umwayi/g-0007-t-02 PATH BASE`. BASE is the commit that the local `main` points to at that moment, read with `git rev-parse main` and recorded in the task file and in the start entry; the task's branch is made at BASE and lives in that worktree and nowhere else. umwayi never fetches (W9.R1.5), so "newest" means the local `main` as the owner left it, plus one check: if the remote-tracking ref `origin/main` exists and has commits that the local `main` lacks (`git rev-list --count main..origin/main` above 0), the start is refused with `needs owner`, reason `stale`, and the sentence "main is behind origin/main: update main, then answer". A task made after an earlier task was merged gets a BASE that contains it. umwayi never runs `switch`, `checkout`, `reset` or any other command that changes the owner's working copy or another worktree. The git commands umwayi runs are in one list in `umwayi/goalgit.py` (design.md): read-only ones and three writes (`worktree add -b`, `worktree add --detach`, `worktree remove`). Each passes `-c core.hooksPath=/dev/null` and runs with `GIT_CONFIG_GLOBAL=/dev/null` and `GIT_CONFIG_NOSYSTEM=1`. A code guard shows that no other argument list exists, that none holds `push`, `merge`, `rebase`, `pull`, `fetch`, `reset`, `clean`, `checkout`, `switch`, `branch`, `tag`, `stash`, `commit`, `prune`, `lock`, `move`, `repair`, `--force` or `-f`, and that each of the three writes appears once. **Test** (`tests/goal/test_worktree.py`): in a temporary repo a start makes exactly one new worktree and one new branch at BASE; the owner's working copy (HEAD, index and files) is byte for byte the same; BASE is the tip of `main` at that moment and is in the entry; a task after a merge starts from a BASE that contains it; a repo whose `origin/main` is ahead of `main` gives `stale` and creates nothing. Planted faults: the branch made from the owner's HEAD, `switch` run in the owner's copy, BASE read once at approval, `stale` not checked.
2. **The builder** gets the builder prompt (design.md): the packet, the branch, the allowed files, "commit on this branch, do not push, do not merge, write your status file (and your limits file if you found one) in the format given, then stop", and the nonce of this run. It runs as a child of the supervisor under the watch of W9.R10. It may use only the tools its rules allow; the gate is `rules.yaml` through the adapters, as for every run.
3. **After the builder exits 0**, the scope check, all by umwayi, without an AI helper: (a) the branch has at least one commit beyond its base and the work tree is clean (`outcome`); (b) every path changed between the base and the branch tip, and every renamed, deleted or mode-changed path, is in the allowed set or is one of the task's two files (`scope`); (c) the status file exists, is a regular file, parses as W9.R14.2 and holds no em dash (`outcome`); (d) the limits file, if present, parses the same way. A failure ends the task `failed` with the reason in brackets, and the tester is not started.
4. **The branch tip commit is recorded** (its SHA-1 or SHA-256 as git gives it) in the `in review` entry and in the report. A change to the branch after the tester ran (a different tip at the end) makes the result void: `needs owner`, `unclear`.
5. **The tester** is started like any role (W9.R7) with the tester prompt: the packet, the branch, the acceptance checks numbered, "check each one by running or reading what you need with your own tools, change nothing", and a nonce. It answers with a last line `UMWAYI-RESULT NONCE {"checks": [{"n": 1, "verdict": "pass", "evidence": "..."}]}`. `parse_verdict(text, nonce, count)` is a pure function: exactly one entry per check number, verdicts `pass`, `fail` or `unclear`, evidence 5 to 300 printable characters, at most 8 KB. Missing, repeated, extra or malformed entries, or a bad nonce, are `needs owner` with `unclear`. Any `fail` is `failed` with `tests`. Any `unclear` is `needs owner`. Every check `pass` goes on. The tester runs under the same watch and budget.
6. **The guide's check** is a run of the guide with the check prompt: the packet, the changed file names and counts (never a diff text), the tester's verdicts, the branch. It answers `UMWAYI-CHECK NONCE {"verdict": "accept"|"reject"|"unclear", "reason": "..."}`. `accept` goes on; `reject` is `failed` with `rejected`; `unclear` or a parse failure is `needs owner`. The guide cannot accept what the supervisor refused: the check run happens only after W9.R8.3 and the tester's all-pass.
7. **`in review`.** Only when W9.R8.3 passed, every check passed, the guide accepted and the tip commit is unchanged. The entry names the branch, the tip and the UU spent. The task waits for the owner (W9.R17). Nothing is pushed: pushing the branch and opening the pull request are the owner's, or an Ask me first step of an AI helper under the rules of every run.
8. **Each of the three runs is one `agent run`**, each with its own reservation, entry, watch and budget cap, and each leaves the run lock and the lock of its worktree before the next starts.

9. **The helpers work in that worktree and nowhere else, each in a fresh session.** The builder, the tester and the guide's check run `umwayi agent run NAME - --workdir PATH`, where PATH is the task's worktree. `agent run` uses that folder as the working folder in place of the `workdir` of `agents.yaml`, and its gate checks (the hook files and the working folder checks) are made for it. The rules, the logbook, the queue and the budget stay the root's: the adapters are given the umwayi root, so a `rules.yaml` inside a worktree is a copy that nothing reads. No helper works in a checkout shared with another task, another goal or the owner. Every run is a new `agent run`, so every run is a new session: a tester gets no transcript of the builder, and a task gets none of an earlier task. **Test:** a fake agent that prints its working folder, a session id and a marker file it finds in its folder shows that the three runs of a task are in the task's worktree, with a different session id each, and that the tasks of two goals are in two different worktrees; a `rules.yaml` changed inside a worktree changes no decision and fails the scope check. Planted faults: a helper started in the root, the tester started in the builder's session, the worktree's `rules.yaml` read.
10. **`agent run --workdir` takes only a path umwayi made** (W9.6b), and so does `agent check NAME --workdir`. The path must be a direct child of the fixed worktree root of point 11 with a name that matches the pattern there, a real folder and not a link, whose `git rev-parse --show-toplevel` is itself and whose `--git-common-dir` is the common dir of the root repo. Anything else is exit 64, with a fixed sentence that does not echo the path, and nothing starts. No flag, key, environment variable or text of a packet can name another folder. **Test:** each of these is 64 and starts nothing: a path outside the worktree root (absolute and relative), a path with `..`, a link to a worktree, a folder with a right name outside the worktree root, the umwayi root itself, a folder inside the umwayi root, the worktree root itself, a grandchild, a name in capitals, a worktree of another repo, an empty string, a NUL; the genuine path is accepted. Planted faults: the prefix compared as a string without the real path, a link followed, the common dir not checked.
11. **The worktrees live under a fixed root outside the umwayi root, and the path is checked.** The root of worktrees is the sibling folder of the umwayi root named like it with `-worktrees` added (the root `/home/me/umwayi-os` has `/home/me/umwayi-os-worktrees/`). It is outside the umwayi root on purpose: the rule of `agents.yaml` that a working folder is never the umwayi root or inside it (so a helper's folder does not hold `rules.yaml`, the logbook or the queue) stays true for a worktree. It is a real folder made by umwayi with mode 0700, never a link, in a parent folder that already exists, is a real folder and belongs to the owner; umwayi makes this one folder and no other parent. There is no flag, key or environment variable that names another root. A task's worktree is `g-0007-t-02` in it, the plan's is `g-0007-plan`, and the task's branch is `umwayi/g-0007-t-02`. Both names come from one pure function of the ids, after they matched their patterns, and never from text. The answer is then checked: its real path must equal the real path of the umwayi root with `-worktrees` added, plus the name, and no part of it may be a link, be the umwayi root or lie inside it. A worktree root that is a link, a file or wider than 0700 is `needs owner`, reason `config`. **Test:** over random goal and task ids, valid and invalid, the path is always inside the root or the answer is a refusal, never anything else; a root that is itself reached through a link compares equal by real path; a worktree root that is a link, a file, world-writable, or inside the umwayi root is refused; a parent folder that does not exist is a refusal that creates nothing. Planted faults: a name taken from the goal text, no comparison by real path.
12. **A dirty or leftover worktree stops the start.** Before anything is created (W9.R7.6): if this task's path, its branch, or a registration of either (`git worktree list --porcelain`) already exists, or the worktree root holds a folder that git does not list, or the root already holds eight worktrees (a cap on disk use, KNOWN-LIMITS 229), the start stops with `needs owner`, reason `leftover`, exit 3, one queue row that names the path and says to remove it with `git worktree remove` and then answer, and nothing is created, reused, moved or removed. When a helper is about to start in a worktree umwayi made (the builder in the fresh one, the tester and the guide's check in the task's), the worktree must be clean, and for the tester and the check its tip must be the tip that the scope check passed; otherwise the start stops with `needs owner`, reason `dirty`. **Test:** each of a leftover folder with the task's name, a leftover branch only, a registration whose folder was deleted, an unregistered folder in the worktree root and a ninth worktree is `leftover`, exit 3, one queue row, and the repo and the root are byte for byte the same afterwards; an uncommitted file in the builder's worktree before the tester starts is `dirty`; a tip that moved after the scope check is `dirty`. Planted faults: a leftover reused, a leftover removed, `-f` on add, the cap not counted.
13. **Cleanup happens only after the owner's merged.** umwayi removes a task's worktree only after the task is `merged` (observed or declared, W9.R17): after the `merged` entry, only if `git status --porcelain` in it is empty, with `git worktree remove PATH` and never `--force`, and with one entry. If git refuses or the tree is not clean, nothing is forced: the task stays `merged`, and `status` and the report list the worktree as left over with the command to remove it by hand. umwayi never deletes a branch. A task that failed, was stopped, is in review or needs the owner keeps its worktree, the evidence and the work, until the owner removes it or the task is merged. Two removals are the system undoing its own step, not cleanup of work: a worktree that was made and in which no builder ever started (the start failed after the creation) is removed at once, and the plan's worktree (point 15). **Test:** a merged task's clean worktree is removed and its branch still exists; the same with a file changed after the merge is kept and listed; the worktree of a failed, a stopped, an in-review and a needs-owner task is never removed by any command (a sweep over every command); a worktree made for a start that failed before the builder is removed at once; no argument list holds `--force`. Planted faults: removal at `in review`, removal with `--force`, the branch deleted, cleanup of a failed task.
14. **Two tasks never share a worktree.** The path comes from the task's own ids; before creating, the task files of every goal in the root are read, and if another task file names the same path or branch the start stops (`leftover`); and `git worktree list` never shows two live tasks on one path or one branch. **Test:** a property test over random sequences of start, stop, fail and merge across 3 goals of 5 tasks finds no two live tasks with the same path, branch or registration; two goals started together leave one worktree (the second is refused by `goal.lock`); tasks with the same number in two goals have different paths. Planted faults: a path from the task number only, the task files of other goals not read.
15. **The plan has a worktree of its own.** The guide's planning run uses `g-0007-plan`, made by `git worktree add --detach PATH BASE` (no branch). It is removed as soon as the plan is recorded or refused, which is safe because the plan is stored under `.umwayi/goals/`, the guide writes nothing (W9.R2.3) and the removal never needs force; a plan whose tree changed is void (`readonly`) and its worktree stays as evidence. The guide's check run after a build uses the task's worktree, read only. **Test:** a planning run happens in a worktree that is neither the owner's copy nor a task's; after the plan is recorded it is gone, after a `readonly` plan it stays and is listed. Planted faults: planning in the root, the plan worktree forced away.
16. **A worktree holds the tracked files of BASE and nothing else of the owner's folder.** Untracked and ignored files of the owner's working copy (installed packages, build folders, local config, a `.env`) are not in it, and umwayi neither copies nor links them in. A helper that needs `node_modules` or a build folder makes it in its own worktree, at the cost of time and disk (KNOWN-LIMITS 229 and 231); a gate check that needs an untracked file (a Kiro hook file the owner never committed) fails with `needs owner`, reason `config`. **Test:** a fake agent run in a worktree finds no untracked or ignored file of the owner's copy; a gate check that needs an untracked hook file fails with `config` and the unused worktree is removed. Planted fault: a link or copy of an ignored folder into the worktree.

### W9.R9 Pitfall 1: an approval that waits silently

User story: as the owner, I never find out by accident that something has been waiting for me, and nothing I forgot to answer is ever treated as a Yes.

1. **Every approval is one record** with a kind (`plan`, `needs-owner`), the goal and task, what is asked in a fixed sentence, the time it was asked, a deadline and the default answer, which is always No. A record without a deadline cannot be made: the constructor refuses it (a test).
2. **The deadlines.** `plan`: 168 hours from the plan (`--plan-hours`, 1 to 168). `needs-owner`: 24 hours from the change (`--wait-hours`, 1 to 168). The numbers are starting values (W9-Q7). A task `in review` is not an approval: silence there means "not merged", which already is the safe answer, and `status` shows its age (W9.R11).
3. **Visible in four places, written before the wait begins:** (a) a logbook entry "approval requested" (W9.R18); (b) one open queue decision through `taskqueue.add_once`, written before the state changes, so a task in `needs owner` always has an open row (if the row cannot be added the change does not happen, W9.R13.1); (c) the first lines of `umwayi goal status`, with the age and the time left; (d) the terminal of `goal run`, which prints one line when the wait begins and one every 60 seconds with the time left. The page's snapshot counts it later (W9.15).
4. **Denied on timeout.** At the deadline the answer is No: a `plan` becomes `stopped` with `unanswered` (the goal is `stopped`), a `needs-owner` task becomes `stopped` with `unanswered`. The queue row is closed with the answer "No: timed out" by the same function the command line uses.
5. **Deadlines are enforced by every `umwayi goal` command, before it does anything else**, by one pure function `expired(approvals, now)`, not only by a process that is running. A deadline that passed while no process ran still means No: `approve` and `answer` refuse an expired approval (exit 2, "this approval timed out and was denied"), and the denial is logged at that moment with the deadline's own time in the entry. The time source is the election clock of 13.R2.4 (the latest of the system date and the newest logbook date) and, for the time of day, `time.time()` read once per command and passed in; a clock that went back never revives an approval (a test).
6. **An answer is the owner's.** `goal answer G T yes` re-queues a task that needs the owner; it is not a Yes to the rules (for a task whose reason is `ask` the owner first adds a Yes rule; a `yes` without it re-runs the check, which asks again, and the task returns to `needs owner` with a new deadline and a new row). `no` stops the task. An AI helper cannot answer (W9.R2.6).
7. **Tool permissions inside a builder run** are not held by the supervisor: `agent run` is non-interactive and the adapters answer Ask me first with a deny and a queue row, as for every run. The supervisor counts them (an `approval_denied` event from the child's queue row, if seen) and shows the count in `status`; it never answers one.
8. **Test** (`tests/goal/test_approvals.py`, fake clock): an approval that nobody answers is visible in the four places at once; at the deadline minus a second it is still open and `answer yes` works; at the deadline it is No; with no process running in between, `approve` at the deadline plus a day refuses and logs the denial once; a record with no deadline cannot be built; a clock set back does not revive it; a property test over random timelines shows an answer after the deadline is never accepted and an unanswered approval is never Yes. Planted faults: no deadline, deadline ignored, timeout answered Yes, the queue row skipped, the `status` line missing, enforcement only inside `run`.

### W9.R10 Pitfall 2: a stalled or looping builder

User story: as the owner, I do not pay for a builder that is stuck or going in circles.

1. **Two stop rules, for the builder, the tester and the guide alike.** The supervisor stops the AI helper when (a) 30 minutes (1800 seconds) pass with no progress, reason `stalled`, or (b) two errors in a row have the same signature, reason `looping`. Both are checked every second by one pure function `goalwatch.judge(history, now, policy)` that returns `Continue` or `Stop(reason)`. The numbers are starting values (W9-Q6).
2. **Progress is a changed work tree, not noise.** Every 30 seconds the supervisor takes the work fingerprint of the task's worktree: the SHA-256 of the branch tip, the sorted `git status --porcelain` lines and the SHA-256 of the contents of each changed file, leaving out the task's own status and limits files and anything under `.umwayi/`. A fingerprint that differs from the last one is progress. Output from the AI helper is never progress by itself, so a builder that prints forever and changes nothing stalls. A builder that changes a file back and forth keeps making progress until the agent's `timeout_minutes` or the budget stops it (KNOWN-LIMITS 217).
3. **A tester and a guide make no changes**, so for them progress is any new output line, or the exit; a silent one stalls at 30 minutes like a builder. (The tester's tree must not change anyway, W9.R2.3.)
4. **An error is a line of the helper's output** that, trimmed and lower-cased, starts with `error`, `fatal`, `traceback (most recent call last)`, `exception`, `failed`, `panic`, `npm err!`, `cannot ` or `no such file`. Its **signature** is the first 16 hex characters of the SHA-256 of the line after these steps: lower-case, runs of digits replaced by `#`, runs of 6 or more hex characters replaced by `H`, anything inside quotes or after a `/` or `\` path separator up to the next space replaced by `P`, white space collapsed, cut at 200 characters. `goalwatch.signature(line)` is pure and returns `None` for a line that is not an error. "Two in a row" means two consecutive error events with the same signature; other output between them, and edits between them, do not break the run (W9-Q6).
5. **What stopping does.** The supervisor sends SIGTERM to the child `umwayi agent run`, which stops the AI helper and its process group, settles the budget and writes its own entries (the path of `Ctrl-C` and the kill switch today), waits 10 seconds, then SIGKILL to the child's group if it is still there (an AI helper that left that group is not reached, KNOWN-LIMITS 36). The task becomes `failed` with `stalled` or `looping` and one entry names the rule, the number of seconds without progress or the signature's first 8 characters, and the count of errors. The goal halts (W9.R6.5).
6. **The judge is pure and total.** It reads no clock, file or process; `now` is passed in; it never raises; it is monotonic (once `Stop`, always `Stop` for the same or a longer history).
7. **Test** (`tests/goal/test_watch.py`, with seeded generators as in W6.R16.1): (a) a history with no fingerprint change for 1799 seconds continues and for 1800 stops, for every offset and every mix of output events; (b) two identical error signatures in a row stop at the second, one never stops, two different ones never stop, and a different error between two identical ones does not stop (W9-Q6 may change this and the test with it); (c) output without a fingerprint change never resets the stall timer; (d) the signature ignores numbers, hex and paths and is stable under the 12 listed rewrites, and differs for 12 different messages; (e) a real fake builder process (`tests/goal/fake_agent.py`) that is silent for the policy time under a fake clock is stopped and the child is gone; one that prints the same error twice is stopped; one that changes a file every 25 seconds is not stopped for stalling; (f) `judge` is called with random garbage histories and never raises. Planted faults: the stall measured from output, 3600 instead of 1800, three errors instead of two, signatures that keep digits, a judge that reads the real clock, the stop that skips the child's group.

### W9.R11 Pitfall 3: a status that shows only "connected"

User story: as the owner, when I look, I want to know what the work last did and how long ago, not only that a process exists.

1. **`umwayi goal status`** prints, per goal and for the running task, in this order: (a) anything that waits for the owner, with its age and the time left (W9.R9.3); (b) the task and its state; (c) **the last real event and its age**, as `Last event: <kind> <words>, 4 min ago`; (d) the supervisor line `Supervisor: alive (last poll 3 s ago)` or `lost`, printed after the last event and never alone; (e) the child's line `Builder: running (pid is alive)` or `exited (0)`; (f) UU spent and left; (g) skipped log lines (W9.R12).
2. **Real events** are `state`, `started`, `output` (counts only), `error`, `fingerprint` with a change, `approval_requested`, `approval_answered`, `check_result`, `skipped` and `stopped`. **Not real:** `poll` (the supervisor's own tick), `waiting` (a repeat of a wait line) and a `fingerprint` with no change. A poll never moves "the last real event" (a test).
3. **Quiet is said out loud.** More than 5 minutes since the last real event prints `QUIET for 12 min` on the same line, whatever the process says. More than the stall time (30 minutes) prints `STALLED soon` or, once the judge stopped it, the stop.
4. **An age comes from stored times.** Each event holds its time of day in UTC to the second. If the time is in the future of `now`, or cannot be read, the age is printed as `age unknown` and counts as quiet, never as fresh.
5. **Text in a status line is umwayi's own words.** An `output` event shows `output: 14 lines` and never a line of the helper's output; an `error` event shows `error: signature 3fa91c20` (8 hex characters); a `check_result` shows the check number and the verdict word. The helper's text is in no status line, no snapshot and no logbook entry. One exception, kept apart (owner, 2026-12-11): the tester's evidence for a check that did not pass and the guide's reason for an answer that is not accept go to `.umwayi/goals/G-0007/T-02.why.log`, mode 0600, redacted, printable and capped. umwayi never reads it back or puts it in a prompt; the status and the report give only its path.
6. **Status reads, it never writes.** It takes no lock, works while a goal runs, and reads the logbook-derived truth if the state file is behind (W9.R13.5), saying so.
7. **Test** (`tests/goal/test_status.py`): a fake builder that is alive and silent for 20 minutes (fake clock) gives a status whose first lines show the last real event kind and `20 min`, the word `QUIET`, and a supervisor line that is alive; the same with the process line missing still shows the event; polls added every second never change the last real event or its age; an event dated in the future gives `age unknown`; a helper output line with a planted sentinel never appears in the status text; the status of 5 goals in every state is a golden. Planted faults: a status built from the process only, a poll counted as real, an age in the future shown as 0, the helper's text in the line.
8. **The idle line (W60, Nov 16).** Under each approved goal that is not stopped, `umwayi goal status` prints at most one line from the pure function `goalpacket.idle_line(goal, tasks)`, whose input is the goal id and the (task id, state) pairs of its kept tasks in order. A task in `needs owner` gives `Waiting for you: T-02 needs an answer.` (several are named in order: `T-01, T-02 need an answer.`). Otherwise, when a task is `queued` and none is `running`, `in review`, `failed` or `stopped` (exactly when `goal run` would start the next task), it gives `Idle: N tasks queued and nothing is running. Next: python -m umwayi goal run G-NNNN`. Anything else, an unknown state or a bad id included, prints nothing new. It only reads goal state, writes nothing, starts nothing, creates or approves no goal, and changes no exit code (0 and 2 as before). Test: `tests/goal/test_idle.py`, a table of state lists to the expected line and a planted fault for each case.

### W9.R12 Pitfall 4: one malformed log line stalling the log

User story: as the owner, I do not want one bad line, from a crash or a garbled byte, to freeze a goal's record or hide the lines after it.

1. **Which logs.** The event log of each task (`T-02.events.jsonl`, written only by the supervisor) and the stream of lines read from a child's output. **The logbook is not one of them:** a logbook that fails its tamper check still stops every start with exit 2 and is never skipped past, because there a bad line may be tampering (the rule of layer 5 is unchanged).
2. **One reader, total.** `goallog.read(data)` takes bytes and returns `(events, skipped)`. It never raises and never loops without taking at least one byte. A line is bad if it is not valid UTF-8, is longer than 4096 bytes, is not one JSON object, has a key outside the event shape, has a kind outside the closed list, has a number `n` that is not larger than the number of the last good event (a lost line leaves a gap, which is allowed and is visible in the skip record), or fails its CRC. A bad line is skipped; the lines after it are read.
3. **Skipped lines are recorded, once.** The supervisor, which is the log's only writer, appends one `skipped` event for each bad line it meets, holding the line number, the byte offset, the length, a reason word and the SHA-256 of the bad line, never its text. The offset set of recorded skips is rebuilt from the log, so the same bad line is never recorded twice, however many times the log is read. The count shows in `status` and in the task's closing entry.
4. **A torn last line** (no final newline) is not bad; it is waiting. At the next start the supervisor adds the missing newline, then a `skipped` event with the reason `torn`, then goes on.
5. **A stream line from a child** is read with a bound: at most 4096 bytes are taken from one line, the rest of an over-long line is thrown away to the next newline, bytes that are not UTF-8 are replaced, and each over-long or undecodable line adds to a `skipped` count in the next `output` event. A child that prints 10 MB without a newline cannot stall the watch (the read is bounded and the judge's clock keeps running).
6. **Test** (`tests/goal/test_log.py`, seeded as in W6.R16.1): a valid log with any one of 40 kinds of bad line inserted at any position gives exactly the valid events in order and exactly one skip record for the bad line; two bad lines in a row give two; the same log read twice records nothing new; 5000 random byte strings never raise and finish in linear time (a timing bound at 1 MB); a log that ends in half a line is waiting, then recovered; a fake child that prints 10 MB of one line, binary noise and a valid error line in turn is read in bounded memory and the error line is still seen; the logbook with one edited entry still fails closed. Planted faults: the reader stops at the first bad line, the skip not recorded, the skip recorded twice, the bad line's text in the record, the logbook made tolerant.

### W9.R13 Pitfall 5: a failed log write that lets work continue

User story: as the owner, I want the work to stop at once if umwayi can no longer write down what it is doing.

1. **The write order of a state change** (a fixed order, the same for every change): (0) if the new state is `needs owner`, add the queue row (`taskqueue.add_once`); (1) `logbook.check_writable` and a probe write of the goal folder; (2) append the logbook entry; (3) write the task state file atomically; (4) append the `state` event to the event log. The logbook entry is the change; the files follow it.
2. **A failure at 0, 1 or 2 means the change did not happen.** The supervisor stops the child (W9.R10.5), writes nothing more, prints the fixed sentence "umwayi could not write its record, so it stopped (exit 2)" and exits 2. A failure at 3 or 4 means the files are behind the logbook: the same stop, and the next command repairs them (point 5).
3. **Every append is checked, not only state changes:** every event line, every `skipped` record, every queue row. The watch also calls `logbook.check_writable` and the goal folder probe every second while a child runs (as `agent run` does for the logbook, KNOWN-LIMITS 39). A failure stops the child within about a second, the task is `stopped` with `log` if that can be recorded, and otherwise exit 2 is all there is.
4. **No work continues on a record that is not written.** No next task starts, no tester starts after a builder whose end could not be logged, and no result is used whose entry failed.
5. **Repair at the next command.** Each goal command that writes first compares, for every task, the last `umwayi goal` entry in the logbook with the state file. The logbook wins: a file behind is rewritten to the entry's state and a `state` event with `recovered` is appended; a file that is ahead of the logbook cannot happen by the order above and is `needs owner` with `unclear`. A read-only command shows the logbook's state and says the file is behind.
6. **The event log has a size cap** (8 MB). Reaching it is a failed write, not a silent truncation or a rotation.
7. **Test** (`tests/goal/test_failwrite.py`): fault injection at each of the five steps of point 1, for each transition of the table (an exception raised by a patched writer): in every case the child is gone within 12 seconds under a fake clock, nothing starts after, the exit code is 2, and after the next command the task's state equals the logbook's last entry; a read-only goal folder and a full disk (a patched `write` that raises `ENOSPC`) while a fake builder runs stop it; the logbook made unwritable while it runs stops it; a queue row that cannot be added blocks the move to `needs owner`; a property test over random fault points never ends with a started task whose start entry is missing. Planted faults: the entry written after the state file, a failed event append ignored, the probe skipped, the child left running on a failed write, the repair preferring the file over the logbook.

### W9.R14 Pitfall 6: parallel edits of shared files

User story: as the owner, I want two tasks, or a task and my own work, never to collide on the same status or limits file.

1. **One status file and one limits file per task.** A task writes only `docs-parts/status-log/G-0007-T-02.md` (what it did, one row's worth) and, if it found a limit, `docs-parts/known-limits/G-0007-T-02.md`. Both are in the task's allowed set by right (W9.R4.6). No task may name or touch `docs/status-log.md` or `docs/KNOWN-LIMITS.md` (W9.R4.5), and the scope check fails a task that changes either.
2. **The shape of a part file** is fixed so a program can read it. A status part is `key: value` lines then a blank line and a free text: `date`, `pr` (a number or `none`), `what` (one line, no pipe and no em dash), `tests` (one line, or `none`). A limits part is the lines `section`, `title` (one line), then a blank line and the body in Markdown. A limits part carries **no number**; the build assigns it (point 4). Both are read by one strict function, the same strictness as W9.R4.2.
3. **A script builds the two shared files.** `umwayi goal docs build` (module `umwayi/goaldocs.py`, standard library only) writes `docs/status-log.md` and `docs/KNOWN-LIMITS.md` from fixed head and tail text, the frozen base text of today's files, and the part files. It is deterministic: the same inputs give the same bytes. `docs check` exits 0 when the committed files equal the build and 2 when they differ, and writes nothing.
4. **Numbers are assigned once by the build.** A limits part without a number gets the next number after the largest in the files (at least 213), in the order of the part's `date` then its id; the build writes the number into the part file and never changes a number that is there. Numbers are never reused (the rule of KNOWN-LIMITS).
5. **The shared files are rebuilt by the system, not by a task**, as the last step of a goal on its own branch from the newest main after the owner has merged the tasks, in a docs-only change that the owner reviews and merges (W9-Q10). Between a merge and the rebuild the shared files are stale, `docs check` says so, and `status` shows "docs: N parts not yet built".
6. **Migration keeps today's text.** The first build, from the frozen base text and no new parts, equals today's `docs/status-log.md` and `docs/KNOWN-LIMITS.md` byte for byte (a test on a copy of both files). The hand-written head of the status log (Purpose, Current state, Status) stays hand-edited by the owner and is not a part (KNOWN-LIMITS 222).
7. **The normal doc rules hold for the output:** `tests/test_docs.py` passes on it (links resolve, no em dash, the four parts), and a part with an em dash, a pipe in `what`, a number it was not given, or a second status part for the same task is refused by the build with a fixed message and nothing is written.
8. **Test** (`tests/goal/test_docs_parts.py`): the byte-for-byte first build; two tasks' parts added in either order give the same output; a part changed after its number was assigned keeps the number; two builds in a row are identical; 60 random sets of parts build, and the output passes the docs checker; a task that changes `docs/status-log.md` fails the scope check; two simulated task branches that each add only their own two files merge in git without a conflict (a temporary repo made in the test, with the system `git`); the same two branches that each edited the shared file do conflict (the control). Planted faults: the build writing a number twice, an order that depends on the file system, a part overwriting the base, the scope check not listing the shared files.
9. **W9.9 is the owner's task W17,** the same task under two names (one status file and one limits file per task, a script builds `docs/status-log.md` and `docs/KNOWN-LIMITS.md`). It is the one part of W9 that may be built before the freeze of Nov 29 (W9-Q14), as its own pull request, at a quiet moment right after the pull request of the W6 first batch (W6.1 to W6.6) merges, because its first build moves the text of the two shared files into `docs-parts/` and an open pull request that edits them would conflict with it.

### W9.R15 Pitfall 7: cost growing with autonomy

User story: as the owner, I decide the spend before the work starts, and a goal cannot spend more by running longer or by running more helpers.

1. **A budget in UU per task and one for the goal** (UU is one US cent of estimated list price, [budget-governor.md](../../../docs/budget-governor.md)). The system may propose the per task UU, and the owner approves or changes the number; the approved number stays the hard cap and the system can never raise it. Without `--accept-proposed` the owner gives `--task-budget-uu` for each task and a `--goal-budget-uu` (W9.R5.5), and there is no approval without them; a proposal is made and accepted as in W9.R15.9. The task budget covers the builder, the tester and the guide's check of that task. The goal budget covers all task budgets and the planning run; it must be at least their sum.
2. **Spent is read from the budget ledger,** the logbook entries of `umwayi budget`, never from the AI helper's own word. For each child run, the supervisor gives the child a run id and records the run ids in the ledger before it starts and after it ends. The run counted is the one with the child's id (owner, 2026-12-11), together with every run in between whose reservation names that id as its parent: a run that was given an id that had a reservation already takes a new id and names the given one (G-0256). So a run started inside a run, or a copy of the id, adds to the count and never takes from it. When the ledger holds no reservation under that id, the runs that appeared for that agent in between are counted instead. A settled run counts what it settled; a reserved run with no settle counts its full reservation. A run of the same agent that another process started in the window is not counted when the child's own run is found, and is counted when it is not, which over-counts and is safe (KNOWN-LIMITS 218). Planning is `plan_uu`.
3. **A cap is handed out before every run.** `cap = min(task budget left, goal budget left, per_run limit)`. A run needs a cap of at least 1 UU; otherwise the task is `failed` with `budget` (the task's budget) or the goal is `stopped` with `budget` (the goal's). The cap is given to `agent run` as `--cap-uu N`, a new option that lowers the run's reservation and its cap below `per_run` and is refused (64) above it (W9.6).
4. **The goal stops when spent.** When the goal budget left is under 1 UU, no run starts, the running one is capped by what is left, and the goal is `stopped` with `budget` with one entry and one queue decision. Raising the budget is a new `approve` (the owner's), never an automatic one.
5. **A run that passes its cap** is stopped by the governor's own per-run watch (exit 3, B.R1.9) where the platform reports its cost (Claude Code); for a platform that does not (Kiro, KNOWN-LIMITS 117) the cap is the reservation, and a run whose declared or worst-case reading is larger than the cap is refused at its start by the governor (exit 3, `needs owner`, `ask`). The supervisor adds nothing to this; it hands out smaller caps.
6. **Model and effort are the owner's** and reach `agent run` as `--model` and `--effort` (W9.6): the builder's from the approval, the tester's and the guide's from their optional flags (none given means the platform's default). The platform table lists what each platform accepts (adapters/NOTES-w9.md): Claude Code and Kiro take a model word and one of five effort levels; OpenCode takes a model and no effort until one is confirmed (W9-Q8). A value the table refuses is a refusal at approval. The guide can neither choose nor raise them.
7. **Autonomy does not buy more spend.** No setting, rule or answer raises a budget by itself; graded autonomy cannot (`goal_start` and `budget_check` are on the never list); a retry (W9.14) takes a new budget from the owner. A proposal never raises an approved budget.
8. **Test** (`tests/goal/test_budget.py`, a fake ledger and fake agents that spend a scripted amount): the caps handed out over any scripted sequence never add up to more than the goal budget (a property test over random spends not above their caps); a run is never started with a cap under 1 UU; the goal stops when the budget left is under 1 UU and says so once; a fake agent that overspends its cap is stopped and the task is `failed` with `budget`; planning counts in the goal budget; the ledger window counts only the child's own run when it is there, counts a foreign run of the same agent (over-count) when it is not, and never a run of another agent; an approval without a task budget is refused; `--cap-uu` above `per_run` is 64. Planted faults: the cap taken from the agent's own report, the tester's run not counted, the planning run not counted, a goal budget checked only at approval, caps that ignore the day limits. W54 (`tests/goal/test_propose.py`): each source of W9.R15.9 (declared and unknown Kiro, 5 history tasks give a number and 4 do not, calibrate's 20 runs over 7 days, no history), the bounds (a property test: every term from 1 to `per_run`, the total at most `per_day`, the size scales only the builder), the id (the same inputs give the same id, any change another, an old id is refused with nothing changed), `--accept-proposed` takes exactly the shown numbers and the owner's numbers win, a task with no history needs a number, a later proposal changes no approved budget, `show` writes nothing; planted faults for each rule.

9. **The proposal (W54, the owner's word of Nov 16).** `umwayi goal show G --builder NAME --tester NAME --model M --effort E [--tester-model M] [--tester-effort E]` prints for each task P = B + T + C, the builder's, the tester's and the guide's check's run. Each term comes from the first source that applies to its agent: `declared` (the platform is read by runs and `units.yaml` declares a run), `unknown` (read by runs, nothing declared: `limits.unknown_worst_case`; a Kiro run counts as the unknown 100 UU, so a Kiro role never gets less), `history` (at least 5 earlier goal tasks of the same platform, model and effort for this role reached `in review` or `merged` with a measured spend: 1.5 times the 95th percentile of UU per minute of size times this task's size for the builder, of UU per task for the tester and the check), `calibrate` (the `per_run` that `umwayi budget calibrate` proposes, for the model when 20 settle entries over 7 days name it, else for all measured runs), `no history` (1 UU, and the task is marked: `--accept-proposed` is refused for it and the owner types the number). Each term is rounded up and at most `per_run`; P is at most `per_day`. The proposal id is the first 8 hex digits of the SHA-256 of the inputs and the numbers. `approve ... --accept-proposed ID` (a real terminal) makes the proposal again and is refused (exit 2, nothing changed) when the id differs; it takes the proposed number for every task without `--budget T-NN=N` or `--task-budget-uu`, and the proposed goal budget (the kept tasks' budgets and the planning budget) when `--goal-budget-uu` is not given; the approval entry adds `Proposed and accepted: T-01 182, T-03 95; goal budget 402.`; a task budget below the runs of a platform read by runs is a warning. The supervisor keeps the measured spend of each role in the task file (`measured_uu`, `null` once a run of that role was not settled measured): that is the history. The proposal reads only: no write, no lock, no process. After approval the numbers are the owner's; a later proposal is shown as information only and nothing applies it. The plan budget stays the owner's number with no proposal.

### W9.R16 The kill switch and stopping

1. **`kill.state` is read before every start (W9.R7.1) and every second while a child runs.** `on` or `unknown` stops the child (W9.R10.5), makes the running task `stopped` with `kill`, and halts the goal. `agent run` also sees the switch itself; the supervisor does not wait for it.
2. **All goals.** When the supervisor sees the switch it also marks every other goal that is `active` or `plan` as `stopped` with `kill` (each with its own entry), so `status` shows no goal as ready while the switch is on. Queued tasks stay `queued`; after `kill off` nothing restarts by itself, and the owner runs `goal run` again (the goal state returns to what its tasks say; `stopped` tasks stay stopped).
3. **`umwayi goal stop G-0007`** does the same for one goal with the reason `owner`, and also makes every `queued` task of that goal `stopped`, because the owner has ended the goal; the kill switch does not (point 2). SIGTERM and SIGHUP to the supervisor, and Ctrl-C, stop the child the same way and give `signal`, as `agent run` does.
4. **Stopping is idempotent and logged.** A stop of a stopped goal changes nothing. A child that does not exit 10 seconds after SIGTERM is killed (SIGKILL to its group); KNOWN-LIMITS 36 and 38 apply.
5. **Test** (`tests/goal/test_kill.py`): the switch turned on while a fake builder runs stops it within 2 seconds under a fake clock plus the grace, all goals show `stopped`, none starts while it is on, and `unknown` (an unreadable switch file) stops too; `stop` and SIGTERM end the same way with the other reasons; nothing restarts after `kill off`. Planted faults: the switch read only at the start, only one goal stopped, `unknown` treated as off, a restart after `kill off`.

### W9.R17 The owner merges

1. **`in review` is the end of the system's part.** The system never merges, pushes, fetches, pulls or opens a pull request (W9.R1.5). Opening the pull request and merging it are the owner's. The report lists the branch and the tip commit of each task in review.
2. **`merged` is observed.** At the start of `run` and in `status` (the observation is cached, `status` does not write), for each task `in review`, the supervisor runs the read-only check `git merge-base --is-ancestor TIP main`. A true answer moves the task to `merged` with the reason `observed` (one entry). umwayi never fetches, so the local `main` has to be updated by the owner (KNOWN-LIMITS 220).
3. **`umwayi goal merged G T [--commit SHA]` is the owner's declaration,** for a squash or rebase merge that the check cannot see. It needs a terminal, takes the commit the owner says is the merge, checks that the commit exists in the repo and is on `main` (`git merge-base --is-ancestor SHA main`), and records `merged` with the reason `declared` and the commit. A commit that is not on the local `main` is refused (exit 2). An AI helper cannot call it (W9.R2.6).
4. **A merged task releases the next** (W9.R6.6). The next task's branch is made from the updated `main`.
5. **Test** (`tests/goal/test_merge.py`, a temporary repo made in the test with the system `git`): a code guard shows no push, merge, fetch or pull argument list exists; a task whose tip is on `main` is observed as merged and the next starts from it; a task whose tip is not on `main` stays in review forever; `declared` with a commit not on `main` is refused; with no terminal it is refused; the observation never writes to the repo (the work tree and refs are byte for byte the same). Planted faults: a merge on `declared` without checking `main`, `observed` from the branch name alone, `git merge` anywhere.

### W9.R18 The logbook entries

1. **Source `umwayi goal`.** One entry for each change of state, each approval requested, answered or denied, each plan made, each approval of a plan, each docs build, and each stop, in the fixed shapes of design.md (an `Entry` with Added, Checked and Not done lines, like every writer). The state entry names the goal, the task, the old and new state, the reason word, the role and agent, and the UU spent so far.
2. **What an entry never holds:** the goal or packet text, a prompt, helper output, a diff, a path other than the packet's own status and limits files, a secret, a queue title (the queue row is its own entry). The goal text is held by hash and length.
3. **Strict shapes.** `umwayi/goalstate.py` parses the `umwayi goal` entries of the logbook with fixed patterns, like `budget.parse_ledger`. A `umwayi goal` entry that is not one of the shapes, or a state sequence that is not in the transition table, stops every goal command that writes (exit 2) and `status` says why. This is the logbook's tamper rule applied, not a skip (W9.R12.1).
4. **The chain.** Entries are chained once the owner has started the chain (`umwayi logbook seal --chain`), as all entries are. `logbook verify` is checked at the start of every writing command; a broken chain stops it (exit 2, never 1 for goal commands).
5. **Test** (`tests/goal/test_entries.py`): every possible entry (every transition, role and reason) is built and matched against its pattern; a sentinel planted in the goal text, packet, prompt and helper output is found in no entry; a hand-edited goal entry is refused by the parser; a sequence skipping a state is refused; `logbook verify` is ok after a full fake goal with every kind of end.

### W9.R19 Files and the root

1. **The state lives under `.umwayi/goals/G-0007/`:** `goal.json` (the goal's hash, length, budgets, roles, deadlines and flags, no text of the goal beyond what the owner typed), `plan.json`, one `T-02.json` per task (the packet, its hash and the state), one `T-02.events.jsonl` per task, and `report.md`. The folder, and `.umwayi/goal.lock`, are created by umwayi with mode 0700 and 0600, read through `read_regular` and written through the atomic writer, and are in `.gitignore`. The worktrees live in the sibling folder `ROOT-worktrees/` outside the root (W9.R8.11), mode 0700, so they need no `.gitignore` line.
2. **The goal text file is the owner's.** `goal.json` holds the owner's goal as typed (up to 1000 characters) so the report can show it; it is never copied into a logbook entry, a status line or a prompt for any other role than the guide's planning prompt and the guide's check.
3. **One writer of the records at a time.** `.umwayi/goal.lock` is held with `flock` around each record write of `run` or `start` (G-0063) and is waited for briefly. A task has one supervisor: the lock of the task (W9.R1.9, G-0256); a second run of the same task starts nothing. The lock is not the run lock: the supervisor holds `goal.lock` for the whole goal and the child holds `run.lock` for its own run.
4. **Links, folders and sizes.** A link, a folder or an over-size file where a state file should be is refused (the rules of `fsutil.read_regular`); caps: `goal.json` 8 KB, a task file 64 KB, the event log 8 MB.
5. **A lost supervisor.** If a task is `running` and the lock of that task is free, its supervisor died (SIGKILL, power, a container that ended). The next command puts a task run back to `queued` with the reason `resumed` (owner, 2026-12-11, G-0256), at most three times for one task; its next start goes on from the work that is kept: when the builder had ended, no builder runs again and the task goes on with the scope check, the merge of main and the tester; when the builder was cut, the builder runs again in the worktree it left. A fix try, a task that was resumed three times already, or a task whose history cannot be read is marked `stopped` with `supervisor` and gets one open task row. The child `agent run` may still run (it has its own session and its own timeout and kill switch watch); the run lock then shows `busy` to the next start, and the report says so (KNOWN-LIMITS 228). The task's worktree stays, as for any stopped task (W9.R8.13).
6. **Test** (`tests/goal/test_files.py`): the modes; a link in place of `T-02.json` refused; a second supervisor refused; a dead supervisor found and recorded; the `.gitignore` lines present.

### W9.R20 The report

1. **`umwayi goal report G-0007`** writes `.umwayi/goals/G-0007/report.md` (a draft file, never published, never placed in `outbox/`) and prints it. It holds, per task: the state and reason, the role and agent of each run, the minutes, the UU spent and the budget, the number of files changed and the branch and tip commit, the tester's verdict words per check number, the guide's verdict word and the skipped-line count. For the goal: the budget spent and left, what needs the owner, what is waiting to be merged, and the number of docs parts not yet built.
2. **It is printed by `run` at the end too,** and again whenever `run` exits 3, so the owner never has to ask what happened.
3. **It names no helper output.** It may show the owner's own packet sentences (the goal and the checks) and the tester's and guide's `reason`/`evidence` text cut to 300 characters and passed through `acp.safe_text`, because those are the review material the owner needs; it never shows a diff, a file's content or a path outside the packet. This is the one place the helper's words reach the owner's terminal in a goal, labelled "the tester says" and "the guide says".
4. **Test:** the report of a fake goal in every end state is a golden; a sentinel planted in a tester's evidence is cut and cleaned; a planted path in a helper's output is in no report.

### W9.R21 Tests

As for every layer: tests first, and the normal suite stays standard library only, needs no network, no npm and no real AI helper.

1. **Fake agents.** `tests/goal/fake_agent.py` is a program that `agents.yaml` can name as a Claude Code or Kiro command in a test (the pattern of `tests/agents/fake_agent.py`). A script says what it does: change a file every N seconds, print lines, print an error, stay silent, spend a scripted UU, exit with a code, print a `UMWAYI-RESULT` line with the nonce it reads from its prompt, ignore SIGTERM. Time-based tests use an injected clock; the few that need real processes use real child processes with short real times.
2. **A fake git repo** made in a temporary folder with the system `git`, with a local `main` and, for the `stale` tests, an `origin/main` ref made by a second temporary repo (the tests that need `git` skip with a clear message if it is missing or older than 2.17, the version that I believe added `git worktree remove`, to be confirmed when W9.6b is built, and CI has it). The tests of `tests/goal/test_worktree.py` run the real `git worktree` commands of `goalgit.py` against it.
3. **The seven pitfall tests** named in W9.R9 to W9.R15, each with its planted faults, and **the property tests**: the transition table (random walks), `parse_plan` and `parse_verdict` (random JSON and bytes, total and strict), `goalpacket.scope_violations` (random paths, links, case and `..`), `goalwatch.judge` and `signature`, `goallog.read`, `expired`, the budget caps, `goaldocs.build`. Seeded generators from `random.Random(seed)` using only `getrandbits` and `random()`, 5000 cases for each of three fixed seeds and one fresh seed that is printed, a shrinker, as in W6.R16.1.
4. **The whole-system test** (`tests/test_whole_system.py`, W9.10): the owner's day through `umwayi goal` with fake agents: start, approve, run to in review, merge in a temporary repo, run the next, report; fault scenarios for each pitfall; after every scenario `logbook verify` is ok and only the codes each command may give appear.
5. **Guards in the existing suite.** `tests/test_exit_codes.py` has `goal`; `tests/test_system.py` finds no network module in any `umwayi/goal*.py`; the example rules of the three adapters deny the owner commands; `goal_start` is on the never list of `rules.py` and in `docs/rules.md`; `tests/test_docs.py` passes with `docs/goals.md`.
6. **Planted faults and a mutation pass,** each killed by a named test, with the counts in the pull request: at least 30 mutants over the seven pitfalls and the rules (the faults listed in W9.R9 to W9.R17, plus: the rules check skipped for the tester, the tester allowed to equal the builder, the kill switch ignored in `check` runs, `merged` set without a check, the packet hash not checked, the nonce not checked, a protected file accepted, the status file of one task written into another's name, the shared file edited by a task). None may survive unless it is shown equivalent.
7. **By hand, once, with real helpers** (W9.11, the owner's): one tiny goal with Claude Code as builder and Kiro as tester (or the other way), results in `adapters/NOTES-w9.md` with the date and versions.

### W9.R22 Docs and KNOWN-LIMITS

1. A new page `docs/goals.md` with the four parts of DOCS_MAINTENANCE (Purpose, Current state, Decisions log, Open questions), written as "specified, not built" in this pull request and made current in each build pull request. It holds the commands, roles, states, packet, the seven pitfalls with their tests, and the exit codes.
2. `docs/KNOWN-LIMITS.md` gets a section "Goal orchestration (W9), specified, not built" with items 213 to 232, written now from the design and corrected or confirmed by the build. Numbers are never reused. (This pull request edits the file by hand, once, because the script of W9.R14 does not exist yet.)
3. The other pages that change when W9 is built: `docs/exit-codes.md` (`umwayi goal`), `docs/rules.md` (`goal_start`, the never list), `docs/architecture.md`, `docs/security.md`, `docs/testing.md`, `docs/status-log.md`, `docs/budget-governor.md` (`--cap-uu`, `--model`, `--effort`), `docs/agent-front-door.md` (the same three options), `docs/schedule.md`, `adapters/NOTES-w9.md`, and the example rules of the three adapters. This pull request edits only: `docs/goals.md`, `docs/KNOWN-LIMITS.md`, `docs/architecture.md`, `docs/schedule.md`, `docs/status-log.md`, `PROJECT.md`, `README.md`, `adapters/NOTES-w9.md` and, by the owner's answer to W9-Q13, one paragraph in the build order of `.kiro/steering/product.md` (no safety rule is changed).
4. The example rules for goals, `goal.rules.example.yaml` in the repo root: nothing Yes by default; a commented example that allows `goal_start` for named agents and roles. The owner copies what they want into `rules.yaml`. Not built in this pull request.

### W9.R23 Not in W9

- **A web route or page for goals.** Specified for later (W9.15): the snapshot may count goals that need the owner. Changed by W37 (the owner's word of Nov 15): one read route, `goal.map` (`GET /v1/goal-map`), is added to the route table of W6.R8; it changes nothing and starts nothing.
- **More than one task in review at once** (`--ahead N`): W9.12, the only option left of the worktree work. The worktree per task is not an option: it is core (W9.R8.1 to W9.R8.16).
- **OpenCode as a builder, tester or guide:** it waits for task 10.48 and a non-interactive ACP run (W9.13). Version 1 uses Claude Code and Kiro through `agent run`.
- **Automatic retry, a fix loop, or a guide that edits a packet** (W9-Q5).
- **A scope enforced during the run** by the gate (an overlay of rules by task): W9.16 (W9-Q11).
- **Any push, pull request, merge, publish, or network call by umwayi.**
- **A goal across more than one repository,** or a root that is not this repo (W9-Q12).
- **A model, a score or learning from the owner's past answers** to choose a builder or a size.
- **Scheduling a goal** (a `schedule.yaml` entry for `goal`; the schedule rules refuse the word `goal`, a test checks it).

### W44.R1 The front door, `umwayi up` (W44, Nov 15)

1. **What it is.** `umwayi up [--agents PATH] [--goal TEXT --guide NAME --plan-budget-uu N [--guide-model M] [--guide-effort E]]` is a thin layer over commands that exist. It adds no rule, no rules action, no check of its own and no file format. It runs, in this order, one line each (ok, no, ask or info): the root (`umwayi.json` loads, `rules.yaml` is there), the logbook (`logbook.verify`), the kill switch (`kill.state`), each agent (the report half of `umwayi login`, `loginwizard.status_of`), guidance (`guidance.guard` without a task record), git (`goalgit.is_repo`, `goalgit.has_main`) and the goals (`goal.status_lines`). Then it says what to do next.
2. **The goal.** With `--goal`, `--guide` and `--plan-budget-uu` (all three or none), and only when every line is ok or info, it calls `goal.dispatch` with the arguments of `umwayi goal start`, the function the typed command calls, with its own guard, kill switch, rules, budget, lock, tamper check and logbook entries. It stops there: the plan waits for `umwayi goal approve`.
3. **What it never does.** It writes no file and no logbook entry of its own (only `goal start`, when asked for, writes its own). It starts no sign-in, server, approve, run or merge, never turns the kill switch off, installs nothing, opens no network connection and runs no shell. The agent probes and git questions start the programs `umwayi agent check` and `umwayi goal` start, with an argument list.
4. **Exit codes.** 0 every check ok (and, with `--goal`, the plan waits for approval); 2 a check failed or `goal start` refused, or an unexpected error; 3 Ask me first (the kill switch on or unreadable, `rules.yaml` or `guidance.yaml` missing or a changed source, or `goal start` gave Ask me first); 64 usage or config (a bad option, `umwayi.json`, the agents file or `guidance.yaml`), which stops at once. 2 wins over 3. Never 1.
5. **Tests** (`tests/test_up.py`): a planted fault for each rule above, a spy that `goal start` is called once with the typed arguments and never when a check is not ok, a source check of what the module may call, and a real child process.
6. **Not in W44:** making a root (there is no `init`; the quickstart copies three files), a sign-in, `approve`, and checking the ten minutes on a clean machine (the owner's check).
7. **The idle line (W60, Nov 16).** The goals step prints the lines of `goal.status_lines`, so `umwayi up` shows the same `Idle:` or `Waiting for you:` line as `umwayi goal status` (W9.R11.8), from the same function. The goals step stays `ok` and the exit codes of item 4 do not change; `umwayi up` still starts no run (it prints the command, the owner runs it).

### W78.R1 The enforcement mode (W78, the owner's words of Nov 17; step 1A built, the rest not)

The design is `docs/enforced-default-design.md`. Step 1A of its build order builds R1 to R5, the part of R13 that `umwayi enforce check` shows, R14 and R16. The other rules are specified here and built in the later steps of the note.

1. **W78.R1 The default.** The setting `enforcement` is `enforced` or `cooperative`. A missing settings file (`.umwayi/enforcement.yaml`) is `enforced`.
2. **W78.R2 Who switches.** Only the owner, at a terminal (the check of the goal owner commands, unchanged), with the typed word `cooperative`, switches to `cooperative`. Anywhere else it is exit 3 and nothing changes. Switching to `enforced` is allowed at any time. The supervisor and helpers never switch it.
3. **W78.R3 Logged and shown.** A switch writes one logbook entry (source `umwayi enforce`, with the SHA-256 of the file). The mode is printed in the goal status line, in the goal prompts and `goal show`, and in the start entry of every agent run, as `enforcement: enforced` or `enforcement: cooperative (agent, until DATE)`.
4. **W78.R4 Until.** A `cooperative` entry, global, per agent or per goal, has a real `until` date at most 30 days ahead (7 when none is given at the terminal). A `cooperative` entry without it is exit 64. A past `until` means `enforced` again with no action.
5. **W78.R5 Watched.** The mode file is on the W41 C1 watched list.
6. **W78.R6 Environment.** The launcher environment is an allow list plus `env_keep`, with the run marker (step 2).
7. **W78.R7 Platform sandbox.** For Claude Code the platform sandbox is on, with `failIfUnavailable` and `allowUnsandboxedCommands: false` (step 4).
8. **W78.R8 Confinement.** In `enforced` mode a helper is a confined process (B2) and only the broker writes the guard files (steps 5 to 7).
9. **W78.R9 Broker.** The broker accepts only fixed requests from a run id in its table (step 5).
10. **W78.R10 Detect after.** A detect after finding (C1, C2) stops the task (steps 3 and 8).
11. **W78.R11 Network.** Network off or an allow list, and a credential only if the owner handed it over (W69).
12. **W78.R12 Untrusted read.** An action after an untrusted read that touches a secret, the network or a rule file is Ask me first (W68).
13. **W78.R13 Fail closed.** A start that cannot be enforced is refused (exit 2, a reason from the fixed list `unavailable`, `kernel`, `dependency`, `profile`, `platform`, `broker`, `network`) and never started as cooperative. In step 1A `umwayi enforce check` shows this; the start itself is not gated by the mode yet.
14. **W78.R14 Check.** `umwayi enforce check` writes nothing, starts nothing, reads no credential, exits only 0, 2, 3 or 64, and says `ready` for a part only when it is ready (today none is).
15. **W78.R15 Guidance.** Guidance items (a) to (g) of the note are fixed text and fixed rules, with counts only in the logbook (step 9).
16. **W78.R16 No overclaim.** No page says enforced by default or sandboxed before the minimum profile and one real enforced run exist (`enforce.REAL_ENFORCED_RUN_DONE`, set with the README in step 10). A refusal is `refused: REASON. Allowed next: STEP.` with both from fixed lists.
17. **Tests** (`tests/test_enforce.py`): a planted fault for each of R1 to R5, R13, R14 and R16, as a copy of the module with that one rule broken that the rule's oracle must fail. Not changed by step 1A: any guard list, deny rule or terminal check (step 1B).

### W78.R17 Step 1B: the owner's commands and the guard files (W78, the owner's rules change of Nov 17)

1. **Owner commands denied.** For each helper platform (Claude Code, Kiro, OpenCode, stdio) a No rule `PREFIX-no-owner-commands-w78` refuses a shell command that names `enforce set`, `queue answer`, `goal approve`, `goal answer`, `goal merged`, `goal stop`, `budget settle-lost`, `kill off`, `umwayi decision`, `umwayi autonomy record`, `gh pr merge`, or a pseudo-terminal (`script -q`, `script -c`, `unbuffer`).
2. **Guard files.** `PREFIX-no-guard-files-shell-w78` and `PREFIX-no-guard-file-edits-w78` refuse a shell command that names, and an edit of, `guidance.yaml`, `units.yaml`, `agents.yaml`, `enforcement.yaml` and `.kiro/steering/umwayi`; the edit rule also covers the tools folder. `.umwayi/enforcement.yaml` was already under the `.umwayi` guard of the older rules; it is now named too.
3. **The always owner stop.** In `umwayi/rules.py`, a helper's shell call that names an owner command is never Yes: a Yes from any rule becomes Ask me first (rule id `always-owner-stop`), a No stays No. The list is fixed in code.
4. **The refusal shape.** Every new rule text and the always owner stop reason read `refused: REASON. Allowed next: STEP.` (design note 5(d)).
5. **Order and pins.** The twelve rules come after every rule that was there; the pinned rules and their hashes do not change.
6. **Exit codes.** `umwayi check` gives 2 for these No answers and 3 for the always owner stop; never 1.
7. **Tests** (`tests/test_owner_stop.py`): a planted fault per rule (a rule removed, a word dropped from a list, the floor removed, the next step cut from a text) that the rule's oracle must catch, and the real `umwayi check` child process.
8. **Not in 1B:** the terminal check on `umwayi queue answer` (an owner stop, see the W78b limits part); the example files under `adapters/` do not have the twelve rules yet.

### W78.R18 Step 1C: `umwayi queue answer` at the owner's terminal (W78c)

1. `umwayi queue answer` exits 3 from any context that is not the owner's terminal, with the message "Ask me first: answering a queue row is the owner's, at the owner's terminal." and the refusal line `refused: not the owner's terminal (standard input and output are not both a terminal). Allowed next: run umwayi queue answer again at your terminal.` Nothing is changed and the answer text is never read.
2. The check is the owner terminal check already in `umwayi.goal._is_terminal` (standard input and standard output both `.isatty()`), unchanged. It runs before any file is read or written.
3. Exit codes remain 0 (answered), 1 (a data problem), 2 (unexpected error), 3 (not the terminal), 64 (usage or config error). The terminal check adds no new code.
4. **Tests** (`tests/test_owner_stop.py` `QueueAnswerTerminalTests`): a test from a pipe (exit 3, the wording), a test at a real pseudo-terminal from `tests/ptysupport.run_at_terminal` (exit 0), and two planted faults (the check removed, the wording cut).
7. **With no terminal, the owner's rule decides (owner, 2026-12-12).** When the caller has no terminal, `umwayi queue answer` asks the rules gate with the action `{"type": "queue_answer", "row": ID}`. Only an exact Yes with no autonomy on it, with its logbook entry written and the kill switch off, lets the answer through; anything else is the refusal of criterion 1, with one more line that names the action type. The action holds the row id and never the answer text. `queue_answer` is in `rules.NEVER_AUTONOMY`. No rule of the repo's `rules.yaml` gives that Yes: the owner adds one to a root's own file. A helper that umwayi starts is still refused by the No rules of its gate, which name the command. Criteria 1 and 2 hold for a root with no such rule. **Tests** (`QueueAnswerTerminalTests`): a pipe with the Yes rule answers and the entry names the rule and not the answer; the kill switch and a broken rules file keep the refusal.
5. The existing tests that run `queue answer` without a terminal are on `tests/ptysupport.maybe_terminal` (an in-process context manager) or `tests/ptysupport.run` (a subprocess wrapper), so they still pass.
6. **Adapter example files** (`adapters/*/rules.example.yaml`): all four adapter example files now carry the same 12 W78 No rules as `rules.yaml`. The OpenCode example has 16 rules (13 original plus the 3 oc-w78 rules).
