# Helper sessions: one session per helper and per project

## Purpose

Record how a helper keeps one session across tasks and roles, so it remembers earlier work, and what that costs.

## Current state

Status: built, tested with fakes, NOT run on Modal (Q-0901, owner 2026-12-18). The first real slice will show whether a resumed session behaves as the help text says.

### The rule

A helper does not start a new session on every task. It keeps one session per helper (the agent name) and per project, and resumes it. This holds for every role the helper takes: builder, tester, panel judge, guide. Every role starts through `umwayi agent run NAME`, so one place carries it (`once` in `agents.run_agent`, using `umwayi/helpersession.py`).

The session id is a UUID from a SHA-256 of the project key, the agent name and a generation number. The project key is the deploy's `UMWAYI_PROJECT` word, else a hash of the real path of the root. No path, user name or secret goes into the id. A session is never shared across projects or users.

### What resumes, per platform

The flags come from each CLI's own `--help`, read on 2026-12-18.

- Claude Code: the first start passes `--session-id UUID`. Later starts pass `--resume UUID`. Before a resume, umwayi looks for the file `UUID.jsonl` under `~/.claude/projects/*/`. It reads the name only.
- Muse: `muse exec` has `--session-id UUID`. Its help does not say that an existing id resumes. Muse takes part only when the agent says `session: true`, and then carries the same id each time.
- OpenCode, Kiro and the rest: no flag is used. They start as today.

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

## Decisions log

- 2026-12-18, owner: one session per helper and per project, never shared across projects or users.
- 2026-12-18, owner: it holds for every role of the helper (builder, tester, panel judge, guide); `session: false` on an agent is the opt out.
- 2026-12-18, owner: never a second session for a busy helper; the role goes to another free helper, else waits, else is not started.

## Open questions

- Does the caller of a skipped run (a tester or a judge) retry later? It sees an exit 2 as for any helper that could not start. A real slice will show how often it happens.
- Does Muse resume an existing `--session-id`? Only a real run can say.
- Which roles should opt out for independence? The owner chooses per agent.
