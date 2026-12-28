# Helper orientation: the overall context and the code map

## Purpose

Give each helper in use, once, in its one session, the overall context of the project and its code map. When it starts work it knows what it is doing. Owner request, 2026-12-18 (G-0338).

## Current state

Status: built, tested with fakes, NOT run on Modal or with a real helper.

### What the text holds

`umwayi/orient.py`, `compose`. Each part is capped and cut at a line with the fixed line `[cut]`. The whole text is at most 48 KiB. It is returned, never stored.

1. A fixed header: the agent name, its model, the project key, "this is your one session", and that swaps happen only on a usage limit.
2. The overall context: the first lines of the project's `CLAUDE.md` and `README.md`, the file names and first headings of `docs/` (never a body), and the headings of `MASTER_CONTEXT.md` when it exists. Up to 14 KiB.
3. The code map as a table: per area the file and line counts, and under it the five biggest files with how many tests the map found. It is read from `.umwayi/code-map.json`, the record of `umwayi/codemap.py`; when none exists the first start builds one in memory through `codemap.build` (wired at the launch site, never inside `orient.py`). Up to 24 KiB. G-0722b (owner order 2026-12-28): the record is version 2 and also holds, per Python file, its purpose, its defs, the files it imports (`imports`), the files that import it (`imported_by`), the tests that import it (`tested_by`) and the log lines it prints (`log_index`), all by `ast` with fixed code (`umwayi/codegraph.py`). The orientation slice above is unchanged: it lists no file purposes, so the goal's files are not known there. A helper reads the rest on demand, one file at a time and never the whole record: `umwayi map show FILE`, `umwayi map deps FILE [--depth N]` (N 1 to 3), `umwayi map where TEXT`. Each reads `.umwayi/code-map.json`, builds nothing and changes nothing. Version 1 files still read. Research: [research-g0722b.md](research-g0722b.md).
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

By default no extra call is made at a start and nothing is stored. The text adds up to 48 KiB to the first prompt of each new session, which uses a little of that helper's allowance once.

### The warm up: when the main goal is set or changes (owner, 2026-12-18)

Sessions lose context over time or start to slip, so every helper in use gets one context update turn when the project's main goal is written the first time and every time it is updated.

The hook is `_warm_helpers` in `deploy/maingoal.py`. It is called at the two places where the panel talk writes the main goal: `talk` (the file is created after the owner types agree) and `_tree_talk` (the agreed tree adds its dated part). It calls `orient.on_main_goal(root)`.

Per helper, once each and never a loop (at most as many turns as helpers in use):

1. The turn text is the fixed block `<orientation kind="update">`, then (on a refresh, when the session already held an orientation) the line `Update: the main goal changed, read the new text below.`, then the updated overall context, the code map and, only if the data rule allows this helper, the main goal text, then `</orientation>`, then the fixed instruction: `This is a context update only. No action is required. Do not change any file, do not start any task, do not run any command. Reply with the single word ready.`
2. It goes through the same `agents.run_agent` path with `bounded=True`: the helper's one session (resumed, never a second one), no wait, and never another helper. A text that starts with `<orientation` is not wrapped a second time.
3. A helper that is busy, or at a usage limit (`orient.limited`: every model used up for an OpenCode agent; a helper at a limit on another platform fails its warm turn with its usage limit line and is warmed at its next start, because only the seats module reads the route state), is skipped with a line and is not swapped. A fault or a failed turn gives `Orientation: warm up failed for NAME, it will be tried at its next start.` In all three cases a marker file `.umwayi/sessions/NAME.stale` is written, so the next real start of that helper gets the full orientation. A file is used in place of clearing the record key, because a busy helper rewrites the record when its run ends and would bring the old key back.
4. A helper with no session held by umwayi (`session: false`, OpenCode over ACP) is skipped with a line: it gets the short text at every start.
5. A turn costs helper allowance only and no umwayi units. A fault in the whole hook is one line and never fails the main goal change. `UMWAYI_ORIENT=0` turns the hook and the first prompt text off.

The manual form is `python3 -m umwayi.orient warm [--root PATH]`: a dry run that prints names and sizes, and `--go` runs the same turns. The `umwayi` command line has no `orient` word yet: its command map under `ui/` is generated and needs npm, so the module entry is used. The seed script (`docs/umwayi-seed.sh`) prints a closing line about it and does not call it.

Not hooked: a main goal written by `umwayi/projectstart.py` into a new project's folder, and one the owner edits by hand. The first real start of a helper there gets the full orientation anyway, because its session is new.

### Independence

A judge or tester in the builder's session can remember the builder's reasoning. See [helper sessions](helper-sessions.md), section Independent review.

## Decisions log

- 2026-12-18, owner: seeding also gives every helper in use, and each of its models, the overall context and the code map in its one session.
- 2026-12-18, owner: assume every helper can resume until proven otherwise.

## Open questions

- Is a start with no session held (`session: false`, OpenCode over ACP) better served by the short text at every start, as built, or by none?
- Should a hand edit of `main-goal.md` also warm the helpers (the driver could compare a hash of the file)? Not built.
- Does Kiro `--resume` find the conversation when the task runs in a worktree, which is a new directory?
