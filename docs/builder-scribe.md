# Builder scribe: a background job that maps the build and writes the notes

## Purpose

Record how a builder's work is mapped and noted while it runs, so a helper that takes over after a usage limit has a record it did not have to ask the first helper for.

## Current state

Status: built, tested with fakes, NOT run beside a real builder or on Modal (G-0334, owner 2026-12-18).

`umwayi/scribe.py` holds the `Scribe`. `_Run.run_child_once` in `umwayi/goalrun.py` starts one beside a builder run (never a tester, guide or check) and stops it in a `finally`. It needs a task and a worktree. It makes no model call and starts no process of its own: `git status` goes through the existing git list, and the code map is `umwayi/codemap.py`.

Every 15 seconds, and once more at the stop, it replaces two files whole (temp file, then rename) in `.umwayi/handover/<goal>-<task>/`:

- `notes.md`, at most 32 KiB: task, agent, commit, a timeline of how many files changed, the files with their status, area, names and tests, and the last 20 filtered lines the builder printed.
- `slice.json`, at most 64 KiB: `{"task", "agent", "updated", "files": [{"path", "area", "language", "status", "symbols", "tests"}], "areas", "commit"}`. When the cap bites, whole files are dropped, never half a JSON.

`scribe.read(root, task_id)` and `scribe.paths(root, task_id)` are the only readers. A task id with a separator or `..` is refused. The code map is rebuilt at most once a minute and only when the set of changed files changed.

What it never records: the contents of a file, a patch body, an environment value. A builder output line with a run of 20 or more token characters that is not a long name (`scribe.name_like`: letters, digits and underscores only, at most 2 digits and no run of 3, not all hex, at most 80 long, and every word part of 2 or more letters has a vowel, so `build_the_handover_notes_text` stays and a random key does not; when in doubt it is a key, because a lost name is better than a leaked key), a Bearer word, an email address, a name like password or authorization followed by `:` or `=`, or an absolute path outside the worktree is dropped whole.

`UMWAYI_SCRIBE=0` turns it off. Any fault in it is counted, one line is printed once (`Scribe: stopped, the build goes on.`) and the builder result is unchanged.

Designs copied: a write ahead log (record as it happens, replace whole) and Linux auditd (a separate small job keeps the record).

## Decisions log

- 2026-12-18, owner: a builder helper has a background job that maps the build as it is built and writes the notes.
- 2026-12-18, owner: a swap depends only on a usage limit, so the scribe has no unit or budget condition.

## Open questions

1. The hand over (G-0335) reads these files. Until it is built nothing reads them.
2. Should the files be removed when the task merges? Today they stay under `.umwayi/`, which is not tracked.
