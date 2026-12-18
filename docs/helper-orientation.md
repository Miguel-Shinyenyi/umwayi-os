# Helper orientation: the overall context and the code map

## Purpose

Give each helper in use, once, in its one session, the overall context of the project and its code map. When it starts work it knows what it is doing. Owner request, 2026-12-18 (G-0338).

## Current state

Status: built, tested with fakes, NOT run on Modal or with a real helper.

### What the text holds

`umwayi/orient.py`, `compose`. Each part is capped and cut at a line with the fixed line `[cut]`. The whole text is at most 48 KiB. It is returned, never stored.

1. A fixed header: the agent name, its model, the project key, "this is your one session", and that swaps happen only on a usage limit.
2. The overall context: the first lines of the project's `CLAUDE.md` and `README.md`, the file names and first headings of `docs/` (never a body), and the headings of `MASTER_CONTEXT.md` when it exists. Up to 14 KiB.
3. The code map as a table: per area the file and line counts, and under it the five biggest files with how many tests the map found. It is read from `.umwayi/code-map.json`, the record of `umwayi/codemap.py`; when none exists the first start builds one in memory through `codemap.build` (wired at the launch site, never inside `orient.py`). Up to 24 KiB.
4. Only for a helper the data rule allows (`umwayi/datarule.py`, `reads_user_text`): the main goal (`main-goal.md`, 8 KiB) and the titles of the open queue rows (40 rows, no bodies). A helper the rule does not allow gets the fixed line `Personal files were not given to this helper.` and the public parts only.

Every line passes the scribe's line filter (`scribe.clean_line`): a key shaped run, a Bearer word, an email or a path outside the project drops the whole line.

### How it is delivered, with no extra model call

At the one launch site (`start` in `agents.run_agent`, `umwayi/agents.py`), `orient.for_start` puts the text ahead of the task prompt in a `<orientation>` block, when the helper's session does not hold it yet: a new session, a lost session (`Session: not found, started a new one.`), or a session that was started before this feature (its record has no `oriented` key). After the run started (exit code not 2 or 64) the record `.umwayi/sessions/NAME.json` gets `oriented` with the date and the size, nothing else. Every later start in that session adds nothing, because the session remembers.

If the text and the prompt together pass 100 KiB, nothing is added. If anything fails, the prompt goes as it was with one line: `Orientation: failed, the helper starts without it.` `UMWAYI_ORIENT=0` turns it off.

### Which helper repeats what

Every helper is assumed to resume until a real run shows it cannot (owner, 2026-12-18). So Claude Code, Muse and Kiro all get the full text once. A short text (header and the recorded code map, 12 KiB) is repeated at every start in two cases only:

- a platform named in `helpersession.NO_RESUME`. It is empty. An entry needs a real run that shows the platform cannot resume.
- a start where umwayi holds no session: `session: false` on the agent, or a platform with no session flag (OpenCode over ACP today). Nothing remembers there. The short repeat reads the recorded map only and never builds one.

### Cost

By default no extra call is made and nothing is stored. The text adds up to 48 KiB to the first prompt of each new session, which uses a little of that helper's allowance once.

`python3 -m umwayi.orient warm [--root PATH]` is the only extra call and is the owner's choice. It lists the helpers of agents.yaml once each. For a helper whose session does not hold the orientation it runs one short turn through the same `agents.run_agent` path with the instruction `Read this, then reply with the single word ready.` The orientation goes ahead of it by the normal rule, and the record is marked. It prints one line per helper: name, ok or failed, bytes sent. Without `--go` it is a dry run that prints names and sizes only. A helper that repeats at every start, or whose session holds it, is skipped. The `umwayi` command line has no `orient` word yet: its command map under `ui/` is generated and needs npm, so the module entry is used. The seed script (`docs/umwayi-seed.sh`) prints a closing line about it and does not call it.

### Independence

A judge or tester in the builder's session can remember the builder's reasoning. See [helper sessions](helper-sessions.md), section Independent review.

## Decisions log

- 2026-12-18, owner: seeding also gives every helper in use, and each of its models, the overall context and the code map in its one session.
- 2026-12-18, owner: assume every helper can resume until proven otherwise.

## Open questions

- Is a start with no session held (`session: false`, OpenCode over ACP) better served by the short text at every start, as built, or by none?
- Does Kiro `--resume` find the conversation when the task runs in a worktree, which is a new directory?
