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
| Claude Code | yes (`claude -p`) | `--session-id`, `--resume` | the first start passes `--session-id UUID`; later starts pass `--resume UUID`. Before a resume umwayi looks for `UUID.jsonl` under `~/.claude/projects/*/` (the name only) |
| Muse | yes (`muse exec`) | `exec --session-id <UUID>` "Use a specific session id"; `muse resume --last` and `muse resume <session-ref>` (interactive) | `exec` carries the same `--session-id UUID` at every start. It takes part unless the agent says `session: false`. Whether `exec` resumes an existing id is checked by the first real run |
| Kiro | yes (`kiro-cli chat --no-interactive`) | `--resume`, `--resume-id <SESSION_ID>`, `--list-sessions` | Kiro makes its own id, so the first start has no flag and later starts pass `--resume` (the most recent conversation of the directory). A task worktree is another directory: open question below |
| OpenCode | yes, as `opencode acp` | `opencode run`: `--continue`, `--session ID` (not used here); `opencode acp --help` shows none | unchanged: no flag. A resume over ACP (`session/load`) is not built |
| Codex | no run path | `codex resume [SESSION_ID]`, `codex exec resume`, `--last` | listed for when it gets a run path |
| Copilot | no run path | `--resume`, `--continue` | same |
| Kimi | no run path | `-S, --session [id]`, `-c, --continue` | same |
| Amp | no run path | `amp threads continue`, `amp last` | same |
| Droid | no run path | `exec -s, --session-id <id>`, `-r, --resume [sessionId]`, `--last` | same |
| Vibe | no run path | `--session-id <UUID>`, `--resume [<RESUME>]`, `-c` | same |
| Agy | no run path | `--conversation`, `--resume`, `-c, --continue` | same |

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

## Which resumes are verified (G-0328 point 8)

Every helper is assumed to resume until a real run shows it does not. Nothing below is verified yet. A row is flipped only by a real
run on a real helper, and the flip is an edit of this table (a test lists every platform of `helpersession.PLATFORMS` here).

| Platform word | CLI | Resume flag used | Verified |
| --- | --- | --- | --- |
| claude-code | Claude Code | `--session-id`, then `--resume` | unverified (assumed until a real run) |
| muse | Muse | `exec --session-id` | unverified (assumed until a real run) |
| kiro | Kiro | `--resume` | unverified (assumed until a real run) |
| opencode | OpenCode | none used here (`opencode acp`) | unverified (assumed until a real run) |
| codex | Codex | no run path yet | unverified (assumed until a real run) |
| copilot | Copilot | no run path yet | unverified (assumed until a real run) |
| kimi | Kimi | no run path yet | unverified (assumed until a real run) |
| amp | Amp | no run path yet | unverified (assumed until a real run) |
| droid | Droid | no run path yet | unverified (assumed until a real run) |
| vibe | Vibe | no run path yet | unverified (assumed until a real run) |
| agy | Agy | no run path yet | unverified (assumed until a real run) |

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

**Route CLIs as platforms (G-0387, owner order of 2026-12-21).** Copilot is an agent platform like OpenCode and Muse. Every CLI of the
route table has a platform word; only the ones in `routeplatform.BUILT` (now `copilot`) can be started. A start of another one is
refused: `not built yet`, and for auggie and qwen (no session shape in `umwayi/clisession.py`) `not built yet (no session shape)`.
A route run is **cooperative**: no hook runs inside the CLI. A reader (judge, guide, tester) is started with `--deny-tool=write
--deny-tool=shell --no-ask-user`; a builder (agent row `writes: true`) with `--allow-tool=write --allow-tool=shell
--deny-tool=shell(git push)`. The words were read from `copilot --help` (1.0.128); the builder words were not run against a real
build.

**One session.** `u-copilot` and `u-copilot-build` are two agent names with two permission modes, not two sessions: both resolve to
the one record `shared-copilot`, with the role told in each turn (`Role: NAME`, then the scribe duty). The first turn has no id; the
id the CLI prints (`data.sessionId` of the `session.start` line) is kept in the record and passed back as `--resume ID`. A busy turn
waits on the record lock and is never a second session. A read only turn and a writes turn differ only in the flags at the start.

The two rows (new, for the owner's `agents.yaml` of each root; `WORKDIR` is the agent work folder of that root, the same as the
`u-opencode` rows):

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
```

**What else must change before copilot sits where OpenCode sat** (each is an owner file or a seeded file, so none is done here):
`rules.yaml` names its agents (`type: agent_run` and `goal-agents-start` list `u-opencode` and `u-opencode-build`): add `u-copilot`
and `u-copilot-build` to both lists, or every start is asked. `umwayi/panel.py` has `PANEL_PLATFORMS = ("claude-code", "muse",
"opencode")`: a panel judge of platform `copilot` is refused until `copilot` is added there. Then `deploy/projects.json` project
`self`: replace `u-opencode` by `u-copilot` in `guides` and `testers` (and, after the panel rule, `panel`) and `u-opencode-build` by
`u-copilot-build` in `builders`; bench OpenCode by leaving it out. The root's `agents.yaml` and `rules.yaml` reach Modal only by
`modal volume put` into `seed/`.
