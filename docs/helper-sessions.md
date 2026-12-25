# Helper sessions: one session per helper and per project

## Purpose

Record how a helper keeps one session across tasks and roles, so it remembers earlier work, and what that costs.

## Current state

Status: built, tested with fakes, NOT run on Modal (Q-0901, owner 2026-12-18). The first real slice will show whether a resumed session behaves as the help text says.

### The rule

A helper does not start a new session on every task. It keeps one session per helper (the agent name) and per project, and resumes it. This holds for every role the helper takes: builder, tester, panel judge, guide. Every role starts through `umwayi agent run NAME`, so one place carries it (`once` in `agents.run_agent`, using `umwayi/helpersession.py`).

The session id is a UUID from a SHA-256 of the project key, the agent name and a generation number. The project key is the deploy's `UMWAYI_PROJECT` word, else a hash of the real path of the root. No path, user name or secret goes into the id. A session is never shared across projects or users.

### What resumes, per platform

Every helper is ASSUMED to resume until a real run shows it cannot (owner, 2026-12-18). The flags come from each CLI's own local `--help`, read on 2026-12-18 (help text only). `helpersession.NO_RESUME` lists a platform only after a recorded fact shows it cannot resume. It is empty.

| CLI | Run path here | Flag in its help | What umwayi does |
| --- | --- | --- | --- |
| Claude Code | yes (`claude -p`) | `--session-id`, `--resume` | the first start names no id: the CLI makes it. umwayi finds the one new `UUID.jsonl` under `~/.claude/projects/*/` (names only) and keeps that id (G-0398); later starts pass `--resume UUID`. Before a resume umwayi looks for that file again |
| Muse | yes (`muse exec`) | `exec --session-id <UUID>` "Use a specific session id"; `muse resume --last` and `muse resume <session-ref>` (interactive) | the first start names no id: Muse makes it and prints it in the event stream (`stream` with kind `session`), and umwayi keeps it (G-0398). Later starts pass `exec --session-id UUID`, only in the folder the session was made in (the agent's own workdir; a session made in the probe folder is never resumed by an agent run). It takes part unless the agent says `session: false` |
| Kiro | yes (`kiro-cli chat --no-interactive`) | `--resume`, `--resume-id <SESSION_ID>`, `--list-sessions` | Kiro makes its own id, so the first start has no flag and later starts pass `--resume` (the most recent conversation of the directory). A task worktree is another directory: open question below |
| OpenCode | yes, as `opencode acp` | `opencode run`: `--continue`, `--session ID` (not used here); `opencode acp --help` shows none | unchanged: no flag. A resume over ACP: `acp.Chat` and `acp.Run` take a saved id (`load_id`) and use `session/load` when the agent advertises `loadSession`; a refused load makes a new session and prints `Session: opencode load failed (WORD), a new session was made`; the replayed turns are never shown. Agents are not given a saved id yet: that waits for the ACP probe line `ACP probe: opencode loaded (works)` (G-0423) |
| Codex | yes (`codex exec`, G-0388) | `codex resume [SESSION_ID]`, `codex exec resume`, `--last` | a reader resumes with `codex exec resume --skip-git-repo-check --json THREAD_ID` (no sandbox word, which is right for a read only turn); a builder starts a fresh thread each turn with `-s workspace-write` (G-0398) |
| Copilot | yes (`copilot -p`, G-0387) | `--resume`, `--continue` | the first turn has no id; the id it prints is passed back as `--resume ID` |
| Kimi | refused: `--plan` does not run with `-p`, so there is no read only turn (G-0398) | `-S, --session [id]`, `-c, --continue` | same |
| Amp | refused: needs paid credits, so it is off the free rule (G-0398) | `amp threads continue`, `amp last` | same |
| Droid | yes (`droid exec`, G-0388) | `exec -s, --session-id <id>`, `-r, --resume [sessionId]`, `--last` | the id of the first turn is passed back as `-s ID` |
| Vibe | yes (`vibe -p`, G-0388) | `--session-id <UUID>`, `--resume [<RESUME>]`, `-c` | the id of the first turn is passed back as `--resume ID` |
| Agy | yes (`agy -p`, platform word `antigravity`, G-0388) | `--conversation`, `--resume`, `-c, --continue` | the `conversation_id` of the first turn is passed back as `--conversation ID` |

### The orientation

A new session also gets the overall context and the code map once, ahead of its first prompt. See [helper orientation](helper-orientation.md).

### The record

`.umwayi/sessions/NAME.json` holds names only: agent, platform, project, generation, started date and a start count. It is a local file and stays out of git. A corrupt or unreadable record reads as no record. A record that cannot be written is ignored. Neither stops a task.

### A lost session

If the record says the session exists but the store has no file for it, the helper starts a new session and the result carries this line: `Session: not found, started a new one.` The record is updated.

### Two roles, one helper: a busy helper

There is exactly ONE session per helper and project. Never a second one, and no fresh unrecorded session for a busy helper. Two processes must not resume one session at once, and a panel judge or a tester may run while that helper builds. Each start takes a lock for the helper's session (`.umwayi/sessions/NAME.lock`, flock). The lock is freed when the run ends, on an error, and when its holder dies.

What a role sees when its helper is busy, in order:

1. It tries the lock without waiting. Free: it runs, as before.
2. Busy, and seats are on (`UMWAYI_SEATS=1`, set by the container): the role goes to ANOTHER helper of the row. The row is Claude Code, then the pool of `routeswitch`, in the fixed order. A helper is taken only if it is not limited (`routeswitch.is_fresh`), has an agent in agents.yaml of the same kind (a writer for a writer), is not busy itself, and the data rule (`umwayi/datarule.py`, `reads_user_text`) allows it. The data rule decides first, for every candidate. The packet's model and effort belong to the first helper, so the other one runs with its own. The result then starts with one line: `Session: helper NAME is busy with another role, so helper OTHER took this run.`
3. No other helper is free (or seats are off): the role waits for the lock, at most 600 seconds, polling once a second through an injectable sleep (never a busy loop). If the lock frees, it runs.
4. Still busy: nothing is started. The result is exit 2 with the line `Session: helper busy and no other helper free, the run was not started. (exit 2)`. That is the shape of a helper that could not start (as `Refused: ... Nothing was started (exit 2)`), so the caller handles it as it handles that. No new state is invented.

This is a busy helper redirect. It is NOT a usage limit swap. Swaps for usage limits are still triggered only by a model's usage limit, and nothing here changes that. Units, budgets and caps play no part. Only the lock holder writes the record.

### Independent review

A judge or a tester that shares the builder's session can remember the builder's reasoning. Its review is then less independent than one made in a fresh session. This was the owner's decision on 2026-12-18. To opt out per agent, set `session: false` on that agent in `agents.yaml`. That agent then keeps `--no-session-persistence` and starts fresh every time. `agents.yaml` is an owner file: this change does not edit it.

### Long sessions

The CLIs compact their own context. umwayi does not compact. No help text read here names a context-full message, so a new generation (a new id suffix when a session is too full) is NOT built. That is an open limit.

## Limit swap carries the work

Owner, 2026-12-23: the point of several CLIs is that when one reaches its usage limit the others go on with the work from the saved code map and the scribe's notes, and nothing is lost (G-0531). With `UMWAYI_SEATS=1`, a builder or a tester whose helper stops at its usage limit is replaced at once, in the same worktree, with no wait, no counted try and no round (`_Run.limit_swap` in `umwayi/goalrun.py`); the old pause and restart of the same helper (`umwayi/usagepause.py`) remains only when no other helper is free. The limited helper is written into `.umwayi/judges-at-limit.json` until the return time its message named (`usage limit reached|EPOCH`, else a time the text names, else its window in `umwayi/limitwindows.py`), so every role draw skips it until then. The next helper is the one of another platform that fits the role, is on, is not at its limit, is not the goal's guide or tester or a judge, may see the text (`umwayi/datarule.py`) and held a seat of that kind longest ago. What is carried: the worktree and branch as the first helper left them (committed work, and files it left uncommitted, which stay in the tree); the same brief, rebuilt for how the new helper commits (a Codex builder is committed for by umwayi); and one hand over text after the brief (`umwayi/handover.py`): the notes `.umwayi/handover/GOAL-TASK/notes.md` and the code map slice `.umwayi/handover/GOAL-TASK/slice.json`, both written every 15 seconds by the scribe while a builder runs (no model call, `umwayi/scribe.py`), the diff since BASE, and the names of the files that are not committed yet. The scribe lists committed files too, and the second helper's scribe keeps the first one's files and last printed lines under `## Earlier helper NAME` in the same notes file. G-0539: a FAILED try carries the same notes and map: the run keeps what each failed build or fix try did (helper, cause word, failed check and the end of the tester's output, files and names, last printed line) in `.umwayi/handover/GOAL-TASK/tries.json`, the next fix try's scribe keeps the earlier tries' files and lines under `## Earlier try K by NAME` (K 0 is the first build; 12 KiB, oldest dropped first), and the next fix try's prompt holds one block (`handover.fix_block`, 12 KiB at most, absent on a first build): each earlier try, the code map slice of the files they touched, where set aside or reverted work is (not in the tree) and the line `Do not repeat these approaches: ...`. Plain text, so every platform gets it. Test: `tests/goal/test_g0539_fix_carry.py`. Session data stays outside the slice: each helper keeps its own one session (`.umwayi/sessions/NAME.json`); nothing of the first helper's session is given to the second. A tester that takes over gets the same brief and nothing else, since a tester keeps no work. A judge that reaches its limit is not swapped inside the run: its seat is silent and the reserve sits in with the same vote text. G-0532: the planning guide and the guide's check run are swapped the same way (`_Run.limit_swap`, roles `guide` and `check`), and the same word `UMWAYI_SEATS=1` turns it on. The limited guide is written into `.umwayi/judges-at-limit.json` and, as a guide, into `.umwayi/guides-out.json` (`roleseats.mark_guide_limited`), both until the return time of its message. The next guide is drawn from the guide pool (`roleseats.eligible("guide")`: a proven guide first, an unproven one only once a day, never the limited one, never another role of the goal, only a helper of another platform that may see the text). It gets the SAME prompt (same nonce) and, after it, the hand over text: the notes and the code map slice (the scribe also runs beside a planning guide when seats are on, under the id `GOAL-plan`; a check run reads the builder's notes of the task) and what the first guide printed before its limit. No try and no goal creation round is used: a plan that ends at a limit with no other guide left is refused with the word `usagelimit`, which `roleseats.round_free` does not count. With no other guide the old pause stays. A Claude Code run that ends at its limit (`You've hit your limit`, `usage limit reached|EPOCH`) is now written into the same record (`agents.claude_limit`), and its helper into `.umwayi/helpers-at-limit.json`, since one login serves every Claude Code agent, so every role draw skips it until the return time. Accounts: `agents.yaml` and the role records know agents and platforms, not accounts, so a limited helper whose only free partner is the same platform on another account is not swapped (the pause stays); the rule is unchanged. Which CLIs name a return time: Claude Code (`resets 3pm`, and the old `usage limit reached|EPOCH`), Codex (`try again at TIME`, read when present, not yet seen on a real run) and Antigravity (`Resets in 69h19m14s`, cut to 24 hours). OpenCode, Droid, Muse, Vibe, Copilot, Cursor, Grok, Hermes and Amp name none in the texts seen: their return time is the window in `umwayi/limitwindows.py` (Copilot: the first of the month, the others one to five hours, probed again after it). Not proven on Modal: a real limit of a real CLI mid task, a real guide swap mid plan, and a real Claude Code limit text. Test: `tests/goal/test_limit_swap.py`, `tests/test_g0531_limit_parts.py`, `tests/goal/test_limit_swap_guide.py`, `tests/test_g0532_claude_limit.py`.

## Which resumes are verified (G-0328 point 8)

Every helper is assumed to resume until a real run shows it does not. Nothing below is verified yet. A row is flipped only by a real
run on a real helper, and the flip is an edit of this table (a test lists every platform of `helpersession.PLATFORMS` here).

| Platform word | CLI | Resume flag used | Verified |
| --- | --- | --- | --- |
| claude-code | Claude Code | the CLI makes the id, then `--resume` | verified on the Mac, 2026-12-21 (create and resume) |
| muse | Muse | the CLI makes the id, then `exec --session-id` | verified on the Mac, 2026-12-21 (create and resume in the same folder) |
| kiro | Kiro | `--resume` | unverified (assumed until a real run) |
| opencode | OpenCode | none used here (`opencode acp`) | unverified (assumed until a real run) |
| codex | Codex | `exec resume` for a reader | verified on the Mac, 2026-12-21 (create and resume) |
| copilot | Copilot | `--resume` | verified on the Mac, 2026-12-21 (create and resume) |
| kimi | Kimi | no run path yet | unverified (assumed until a real run) |
| amp | Amp | no run path yet | unverified (assumed until a real run) |
| droid | Droid | `-s` | verified on the Mac, 2026-12-21 (create and resume) |
| vibe | Vibe | `--resume` | verified on the Mac, 2026-12-21 (create and resume) |
| agy | Agy | no run path yet | unverified (assumed until a real run) |
| antigravity | Antigravity (the program `agy`) | `--conversation` | verified on the Mac, 2026-12-21 (create and resume) |
| cursor | Cursor agent | `--resume ID` | unverified (trial, assumed until a real run) |
| gemini | Gemini | `--resume ID` | unverified (trial, assumed until a real run) |
| grok | Grok | `-r ID` | unverified (trial, assumed until a real run) |
| hermes | Hermes | `--resume ID` (id `local-` and 64 hex, read from the `hermes --resume ID` line) | verified on the Mac, 2026-12-21 (create and resume) |
| bedrock | Amazon Bedrock | none: one Converse call per turn, nothing resumes | unverified (trial, no real call was made) |
| bedrock-aider | Aider on Amazon Bedrock | none: one `aider --message-file` run per turn, nothing resumes (history files are off or private) | unverified (file task passed on 8 models on Modal 2026-12-24, no resume tested) |

## Decisions log

- 2026-12-18, owner: one session per helper and per project, never shared across projects or users.
- 2026-12-18, owner: it holds for every role of the helper (builder, tester, panel judge, guide); `session: false` on an agent is the opt out.
- 2026-12-18, owner: never a second session for a busy helper; the role goes to another free helper, else waits, else is not started.

## Open questions

- Does the caller of a skipped run (a tester or a judge) retry later? It sees an exit 2 as for any helper that could not start. A real slice will show how often it happens.
- Does Muse `exec` resume an existing `--session-id`? Only a real run can say. If it cannot, name `muse` in `helpersession.NO_RESUME`.
- Kiro `--resume` resumes the most recent conversation of the directory. A task worktree is a new directory, so a later task there finds none. A real run shows what Kiro does then.
- Which roles should opt out for independence? The owner chooses per agent.

## Where the redirect row comes from

The busy helper redirect needs the helpers that are not at a usage limit. Only the seats module reads the routes file (a guard
pins that), so the goal loop makes the row with `seats.redirect_row(root, now)` at each helper start and gives it to the child
in the environment word `UMWAYI_ROW` (platform names, comma separated, Claude Code first), only with `UMWAYI_SEATS=1`
(`_Run.put_row` in `umwayi/goalrun.py`). `helpersession.redirect_names` reads that word, or a `row` argument. With no row
nobody is listed: the role waits for the lock and is then skipped, as before. A fault leaves the word unset.

## On Modal: the session survives the end of a slice (G-0364)

The one session of a helper is only one if its history is still there in the next slice. A snapshot of a project's home left
out every sign in folder whole, and `deploy/logins.py` deleted them at the end of a slice, so Claude Code's `.claude/projects`
went with its credentials and no session could be resumed. Now the paths in `snapshot.SESSION_PATHS` (today only
`.claude/projects`, the store that `claude_session_exists` already reads) are kept in the snapshot and are not deleted at the end
of a slice. The credentials stay out: `.claude/.credentials.json`, `.claude.json` and every other file of the folder. Links and
files over 50 MiB are left out, and a session never goes to the private sign in Volume.

The session store of every other CLI is not named by a source in this repo, so its whole folder is still left out and its
session starts again each slice. Add a path to `SESSION_PATHS` only with a source. Each start prints one line: `Session: NAME
new, orientation full (N KB)`, `Session: NAME resumed, no orientation needed`, `Session: NAME has no session here, short
orientation` or `Session: NAME new, orientation not given`. A seed that writes a changed `main-goal.md` leaves a marker; the next slice warms the helpers and pushes the main goal through
main goal creation (`deploy/seedgoal.py`, see `docs/modal-seed-and-sync.md`).

**Nothing stops a builder and a tester sharing one session (G-0383, guide G-0352 point 2).** By the owner's decision of 2026-12-20 one
session of a helper CLI serves every role of that CLI, one turn at a time, so a builder turn and a tester turn of Claude Code or Muse
use the same session and the same history. What keeps the roles apart is the `Role: AGENT_NAME` line of each turn, not a second
session. The role comes only from the agent name of `agents.yaml` (`helpersession.role_line` takes a clean name and nothing else), so
the task text and the seed cannot set it: a task that holds `Role: x` is put after the real role line (`tests/test_g0383_modal_test_7.py`).
An orientation refresh (after `REFRESH_TURNS` turns or `REFRESH_DAYS` days) rides in the turn's own prompt and adds no request, and
an only-this run prints `Orientation refresh: ...` after the ceiling line to say so.

**The seventh Modal run (G-0383).** The shared session worked on Modal inside one run: Claude created one session for `u-guide2`
and three agents resumed it, Muse created one for `u-muse` and `u-muse2` and `u-muse-build` resumed it; copilot resumed from the id
it printed. Three faults were left. (1) vibe and amp printed `fault NameError` because `failed` used `signincheck` without importing
it; that is fixed, and a fault of a NameError now adds the missing name (`fault NameError: name 'x'`, an identifier only, never other
text). (2) codex still said `no rollout found`. Its help says `--ephemeral` runs "without persisting session files to disk", so a
normal run persists them; the folder `.codex/sessions` is now kept as a whole path (`auth.json` sits beside it, not in it). This is a
hypothesis from the help text: after a failed codex or agy resume the log prints one line of folder NAMES only (`Codex folder names:`,
`Codex sessions folder names:`, `Agy folder names:`, `Agy conversations folder names:`; a name with auth, token, credential, key, secret,
oauth or password in it is left out and counted), so the next run shows what the container holds. (3) agy printed `status ERROR ...
conversation not found`: its own folder `.gemini/antigravity-cli/conversations` (one sqlite file per conversation on the owner's Mac,
names only) is now kept, and the sign in files of agy (`oauth_creds.json`, `google_accounts.json`) sit one level up in `.gemini`. The
reason line of a JSON turn now shows the text of the `error` field. Kimi is left alone.

## Copilot agent rows

**Route CLIs as platforms (G-0387, G-0388, owner orders of 2026-12-21).** Copilot and the other route CLIs are agent platforms like
OpenCode and Muse. Every CLI of the route table has a platform word; only the ones in `routeplatform.BUILT` can be started: `copilot`,
`codex`, `droid`, `vibe` and `antigravity` (the program `agy`). Each one passed one real smoke on the Mac on 2026-12-21: one trivial
read only judge prompt through its own argument list and reader answered with a verdict line, and the session id was read. A start of
another one is refused with the fixed reason of its smoke: amp and hermes `no read only words`, kimi `smoke failed: failed`, grok and
cursor `smoke failed: not_signed_in`, gemini `smoke failed: no_answer`; auggie and qwen `no session shape`. A CLI moves into `BUILT`
only when its smoke passes and its read only words are in its own help.

A route run is **cooperative**: no hook runs inside the CLI. The words of each role come from the CLI's own `--help`:

| Platform | Reader (judge, guide, tester) | Builder (agent row `writes: true`) | Resume |
| --- | --- | --- | --- |
| copilot | `--deny-tool=write --deny-tool=shell --no-ask-user` | `--allow-tool=write --allow-tool=shell --deny-tool=shell(git push)` | `--resume ID` |
| codex | `exec -s read-only`; a resume is `exec resume --skip-git-repo-check --json ID` (G-0398) | `exec -s workspace-write` | a reader resumes; a builder never does (the resume has no sandbox word) |
| droid | none needed: `exec` is read only by default | `--auto medium` | `-s ID` |
| vibe | `--approval-policy ask` (a headless run cannot approve) | `--auto-approve` | `--resume ID` |
| antigravity | `--mode plan` | `--mode auto` | `--conversation ID` |

The builder words were not run against a real build.

**One session.** The two agent names of one platform (`u-NAME` and `u-NAME-build`) are two permission modes, not two sessions: both
resolve to the one record `shared-NAME`, with the role told in each turn (`Role: NAME`, then the scribe duty). The first turn has no
id; the id the CLI prints is kept in the record and passed back with the resume word above. A busy turn waits on the record lock and is
never a second session. A read only turn and a writes turn differ only in the flags at the start. The platform `antigravity` has the
record `shared-antigravity`.

**The rows** (new, for the owner's `agents.yaml` of each root; `WORKDIR` is the agent work folder of that root, the same as the
`u-opencode` rows). OpenCode is benched by the owner's order of 2026-12-21: its rows and its adapter stay, and it is out of the role
lists of `deploy/projects.json`. To seat it back, put `u-opencode` and `u-opencode-build` in place of `u-copilot` and `u-copilot-build`.
Muse Code is benched by the owner's word of 2026-12-23 (its team spend limit, a 429, held every Muse run for minutes): `u-muse` and `u-muse-build` are out of the `panel`, `guides`, `builders` and `testers` lists of project `self` in `deploy/projects.json`, and its rows stay in `agents.yaml`. To seat it back, put the two names in those lists again. The owner's Muse billing page of 2026-12-23 shows the account as restricted with no payment method and no free credits line, so no Muse run starts on Modal until the owner has checked that page. The free credits tracker is the owner's `credits.yaml`: the owner updates it, umwayi does not.

```yaml
  - name: u-copilot
    platform: copilot
    command: copilot
    workdir: WORKDIR
    timeout_minutes: 10
  - name: u-copilot-build
    platform: copilot
    command: copilot
    workdir: WORKDIR
    timeout_minutes: 140
    writes: true
  - name: u-codex
    platform: codex
    command: codex
    workdir: WORKDIR
    timeout_minutes: 10
  - name: u-codex-build
    platform: codex
    command: codex
    workdir: WORKDIR
    timeout_minutes: 140
    writes: true
  - name: u-droid
    platform: droid
    command: droid
    workdir: WORKDIR
    timeout_minutes: 10
  - name: u-droid-build
    platform: droid
    command: droid
    workdir: WORKDIR
    timeout_minutes: 140
    writes: true
  - name: u-vibe
    platform: vibe
    command: vibe
    workdir: WORKDIR
    timeout_minutes: 10
  - name: u-vibe-build
    platform: vibe
    command: vibe
    workdir: WORKDIR
    timeout_minutes: 140
    writes: true
  - name: u-agy
    platform: antigravity
    command: agy
    workdir: WORKDIR
    timeout_minutes: 10
  - name: u-agy-build
    platform: antigravity
    command: agy
    workdir: WORKDIR
    timeout_minutes: 140
    writes: true
```

**What the owner still does outside this repo.** The root's `rules.yaml` names its agents (the rules `agent_run` and `goal-agents-start` list
`u-opencode` and `u-opencode-build`): add `u-copilot` and `u-copilot-build` (and any other row above that a project uses) to both lists,
or every start is asked. The repo's own `rules.yaml` names no agent. The root's `agents.yaml` and `rules.yaml` reach Modal only by
`modal volume put` into `seed/`. `umwayi/panel.py` and `deploy/projects.json` are done in this repository (G-0388).

**The budget needs nothing for a route platform.** `units.yaml` has no entry for OpenCode either: a run of a platform that units.yaml does
not declare is read at the unknown worst case (`units.reading`), the same for every route platform, and open mode lifts the day limits
(`tests/test_g0388_route_platforms_more.py`). No provider word is needed in `units.yaml` or `credits.yaml`.

## Two session designs and the owner's switch (G-0390, Q-1146)

The owner ordered on 2026-12-21 that both designs are built in, can be switched, and that PER AGENT is the default.

| | Per agent (default) | Shared (`shared_sessions` on) |
| --- | --- | --- |
| Records | one per agent name: `u-guide`, `u-builder`, `u-tester` are three | one per helper CLI and project: `shared-NAME` |
| Session id | one per agent | one |
| Context and code map | given to each agent's own session, again after a change, a goal change, 60 turns or 6 days, counted per record | the same rule, one count for the CLI |
| Role | `Role: NAME` and the scribe line every turn | the same lines every turn |
| Two agents of one CLI at once | yes, the lock is per record | no, the record lock serialises them |
| Tester and builder | separate sessions | the tester shares the builder's session |
| Cost | one create and one orientation per agent name | one create and one orientation per CLI |

Switch: `python3 -m deploy.container switch PROJECT shared_sessions on` (or `off`), read at the next slice. A local run takes
`UMWAYI_SHARED_SESSIONS=1`, which can only turn it on. One function, `helpersession.session_name`, gives the record name in both
modes; nothing else builds one. The slice prints `Session mode: ...` once with the number of records of the current mode. Records of
the other mode stay on disk and are never read by this mode, so switching back resumes them. The history folders the snapshot keeps are per CLI
and serve both modes.

## Trial route platforms and the failure shuffle (G-0391, Q-1142, Q-1143, Q-1144)

The owner asked on 2026-12-21: "you cannot create agents from amp, grok, cursor?" An agent row can be made for every route CLI. The
route platform table (`umwayi/routeplatform.py`) now has three states:

- `built`: copilot, codex, droid, vibe, antigravity. One real smoke on the Mac gave a verdict line.
- `trial`: cursor, grok, hermes, bedrock. The CLI has a session shape and the words of its own `--help`, and has not been
  proven. `agent check` says `trial (not proven yet; a failure is logged and shuffled)` and a start is allowed.
- `refused`: auggie, qwen have no session shape, so a start says `not built yet (no session shape)`. Amp, kimi and gemini are refused on the free rule (G-0398, Q-1163): `not usable on the free rule (needs paid credits)`, `(no read only turn)`, `(client retired for individuals)`. Their rows stay declared; a start says so and starts nothing.

Words of a trial run (each from the CLI's own help):

| CLI | reader | builder (`writes: true`) | resume |
|---|---|---|---|
| amp | none: refused as a reader (`no read only words`) | `-x PROMPT --stream-json` | `threads continue ID -x PROMPT --stream-json` |
| cursor (program `agent`) | `--trust --mode ask -p PROMPT --output-format json` | `--force` in place of `--mode ask` | `--resume ID` |
| gemini | `--skip-trust --approval-mode plan -p PROMPT` | `--approval-mode yolo` | `-r latest` |
| grok | `--output-format json --permission-mode plan -p PROMPT` | `--always-approve` in place of the permission mode | `-r ID` |
| hermes | none: refused as a reader | `chat --oneshot --yolo -q PROMPT` | `--resume ID` |
| kimi | `--plan -p PROMPT` | `--yolo` | `-S ID` |
| bedrock (program `aws`) | `bedrock-runtime converse --model-id ID --messages file://PATH ...` | refused: text only | none |

The first run of a trial CLI shows whether these words work. A run that fails is not hidden:

1. A builder run of a route CLI that ends with an error and no usage limit message queues one task row, `Goal G task T had a helper CLI
   fail, so the seat was shuffled and the task waits for another try`, with the platform word and fixed text only (no run output).
2. The seat shuffles at once (`seats.builder_failed`, swap at the first failure). The failed helper stays used up for one hour.
3. The next start of the task takes the next fresh helper. When no helper is free the line says `Ask me first`.
4. An accepted trial CLI takes a seat with no probe record (`routeswitch.trial_seat`). A built CLI still needs its probe.

A failure still counts the same way for a built CLI. The panel seats a trial CLI too: `PANEL_PLATFORMS` holds the built and the trial platforms. A platform of `NO_READ_ONLY` (amp, hermes, bedrock-aider) is never drawn as a judge.

## G-0450: holding sessions outside the slice (owner, 2026-12-22)

Facts measured on the Mac with opencode 2.3.0 in a temp HOME with no login (names only, no credential read): `opencode acp` answers `initialize` with `loadSession: true`; `session/load` of an id made by another `opencode acp` process on the same database works and keeps the context; an unknown id is the error -32602 `session not found`; `opencode run -s ID` resumes with a free model (`deepseek-v4.1-flash-free`) and needs no login; a fresh `OPENCODE_DB` answers with a free model with no login and holds no credential row; two `opencode acp` processes on two databases ran together without a lock, and two on one database ran together here too (the `database is locked` fault of issue 73011 is for 2.6.4 and was not seen). A fresh database is about 15 MB, so a database cap of 20 MB leaves room for sessions only just. `session/new` took 0.5 s cold and 0.6 s on a database with a catalog already, so the cold catalog is not the cost on the Mac; the CatalogNotReady fault on Modal is not reproduced here.

What is built. (1) OpenCode: each agent has its own database `<root>/.umwayi/opencode/NAME.db` (`OPENCODE_DB`, set by umwayi, never taken from the environment; `UMWAYI_OPENCODE_OWN_DB=0` turns it off) and a record `.umwayi/sessions/NAME.opencode.json` with its last session id and the folder it was made for. The next run loads that session with ACP `session/load` (`umwayi/opencodesession.py`, the client of G-0423) only for the same folder, and makes a new session when the load fails. A database of an agent holds no sign in, so such an agent runs only models that need none (the free models); a provider that needs a login keeps `UMWAYI_OPENCODE_OWN_DB=0`. (2) The session store (`deploy/sessionstore.py`): the OpenCode databases and id records, the ledgers, the CLI session folders and the state databases of `snapshot.SESSION_PATHS` and `STATE_FILES` are copied to `<Volume store>/sessions/` outside the numbered snapshots, by a temporary name, a flush and a rename (`VACUUM INTO` for a SQLite file). The parent copies out every minute what a helper run changed (the child driver has no Volume), at the end of a slice and with the half hour snapshot tick; the slice start restores it AFTER the snapshot restore, so an old snapshot never rolls a session back. The per agent databases are left out of snapshots. Caps: database 20 MB, folder 50 MB, store 400 MB (oldest first). G-0666c: one file of a folder unit over 20 MB is not saved (`FILE_CAP`; the pass names it), a pass that wrote 1 MB or more names its three largest units, G-0670j (Q-1352: one save wrote 81 MB with every file under 20 MB, the sum of several folders) one pass copies at most `PASS_CAP` 40 MB: a later unit waits for the next pass and the line `Session store: pass cap 40 MB reached, N unit(s) wait ...` names it (a slice end save never waits), copilot joins `FOLDER_PLATFORMS` (G-0670j, Q-1344: its resume works only in the folder the session was made in), the run says `Agent NAME: helper folder ..., PWD it was given ..., PWD it would have inherited ...` on stderr when it changed `PWD` (Q-1345), `restored N agents` counts units as the save does, and a save deletes only files inside `<store>/sessions/` that the source dropped (never when the source is empty or unreadable, never through a link). A database with a `credential`, `account` or `control_account` table that has a row is refused (table names and a count only). Lines: `Session store: restored N agents (X KB).`, `Session store: saved NAME (X KB).`. What is and is not kept before this: the snapshot left `.local/share/opencode` out as a login path, so OpenCode history was not kept; Claude, Droid, Copilot, Kimi, Grok, Antigravity, Codex, Vibe, Hermes, Muse and Cursor session paths were kept in the snapshot only. (3) The ledger (`umwayi/sessionledger.py`): `.umwayi/sessions/NAME.ledger.json`, 0600, 8 KB, role and the last 5 fixed facts (a verdict word, a run exit word) with a scrubbed gist of at most 120 characters. The orientation puts it in front of the prompt when the helper's own session is new. Tests: `tests/test_g0450_session_holding.py`. Not verified: a real slice on Modal, a non default model after `session/load` (issue 70825 says load drops the mode and model; the model check of the client would then name it), and `session/load` with a folder that is a task worktree.

## G-0546: headroom draw (owner, 2026-12-23)

Question: how do the helpers avoid reaching their usage limit together, so a helper is restored when its turn comes again. Answer: the role draw looks at headroom first. `umwayi/headroom.py` keeps `.umwayi/helper-runs.json` (mode 0600, written whole, at most 200 runs per helper): the start time of each real model run per helper (platform word), noted once per start in `agents.run_agent`. The draw orders eligible helpers by `runs in the window / window hours` (the window of `limitwindows.WINDOWS`, a month window counts 30 days), fewest first, so a 1 hour window and a 5 hour window compare fairly. A tie goes to the helper seated longest ago (the old least recently used rule). With three or more eligible helpers, the helper with the most runs goes last while another has less than 70 percent of its count (the reserve rule; a soft preference, it is drawn when it is the only one left). A usage limit still marks the helper out as before and clears its ledger as of the return time, so it sorts first when it is back. The same order serves builder, tester, guide, check, judge and the limit swap pick. The slice end says `Helper window use: ...` and, once per helper, `Draw: NAME kept in reserve (...)`. This is not a cap and not a swap trigger: a swap happens only on a model usage limit, and the estimate never refuses or ends a run. The ledger lives under the project root `.umwayi/`, so the slice snapshot saves and restores it with the other limit records (code read, not run); the seed script names no `.umwayi/` file. Not proven on Modal: a restored ledger read on the first slice, and the real spread of usage limits over several slices. Test: `tests/test_g0546_headroom.py`.

## G-0548: Bedrock (owner, 2026-12-23)

Amazon Bedrock is a TRIAL route with no session: one Converse call per turn, the prompt in a private file. See [bedrock.md](bedrock.md) for the argument list, the credentials, the credit rules and the owner text. Aider as a builder harness on the same credits (not wired into the agent runner yet) is in [bedrock-harnesses.md](bedrock-harnesses.md).
