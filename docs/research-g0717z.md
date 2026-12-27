# Research G-0717z: snapshot under the logbook lock, silent amendment votes, refused judges (e2e43, e2e44)

## Purpose

Close Q-1745, E44-01, E44-02, E44-13, E44-17, E44-18, E44-32 and E44-35, and find what starts a container of the deployed Modal app when a run app is stopped (E44-33, research only). Where in the flow: panel chat -> main goal -> modules -> goals -> tasks. The faults sit under the panel (votes, seats), under the container (snapshot, lease) and in the slice end lines. Each fix makes one step automatic or removes an outside step: the snapshot is consistent without a person checking the logbook, a guard file row reaches the owner without 20 judge runs, a damaged session is mended without a person.

## Current state

| Item | Cause read in the code | Fix | Test (`tests/test_g0717z_judges_snapshot.py`) |
|---|---|---|---|
| Q-1745 | `snapshot.save` walked the home with `tarfile.add(recursive=True)`: each file is read at its own moment, with no logbook lock. A writer that had written the entry but not yet the hash record (1.2 s apart in e2e42) gave a tar with the new `LOGBOOK.md` and the old `.umwayi/logbook.sha256`. | The walk leaves out `LOGBOOK.md` and `.umwayi/logbook.{pending,sha256,verified}`. They are added afterwards while this process holds `flock` on the same `.umwayi/logbook.lock` that `umwayi.logbook._lock` takes. `_lock` is private, so the module takes its own flock on the public path; the names are pinned against `umwayi.logbook`. After 30 s of a busy lock it adds the files without it (a late snapshot of a busy logbook beats none). | `SnapshotLogbook` |
| E44-02 | The amendment prompt (`amend._judge_prompt`, a guard file) named no codes and had no top line. A judge that wrote its own code (`rule_protected`) gave a line `parse_verdict` throws away; a long reply with a reject word ended silent. The queue vote reads such a reply with `panel.parse_lenient`. | `amendvote.prompt_for` puts the top line and the code list before the guard file's prompt (the nonce stays last). `amendvote.salvage` reads a reject with a code off the list, or a reject word at the start or end of the reply, as a reject, and says so. A word is never an accept (`panel.read_accept`). The old silent path, the reseat and the breaker stay. | `AmendReads` |
| E44-13 | `agent run` answers Ask me first when no rule starts the agent (`rules._decide`, no match). The seat was drawn again the next slice. | `agentresults.rule_refused_before` reads earlier slices; `shadow.rank_judges` seats such an agent after every other. The slice end line (`judgeslice.refused_rule_words`) names the agents, the rule `bedrock-agents-run` (docs/bedrock.md, e) and says the Yes is the owner's. `rules.yaml` is not touched. | `RefusedRules` |
| E44-17 | `verdictwhy` only labelled `session_corrupt`. | `helpersession.repair_corrupt`: the record moves to the next generation (new id, count 0) and the CLI's session folder named by the old id is renamed `ID.aside-DATE`. Nothing is deleted. `JudgeLog` calls it once per such run. Only Copilot has a folder entry (`CORRUPT_FOLDERS`), the one platform with the error seen. | `SessionRepair` |
| E44-18, E44-32 | Rows of owner files got two guard_file rejects, then rechecks and a never-panel line. | `panelstep.both_guard_file`: two rejects whose reason word is `guard_file` end the row as `owner` at once, no recheck. `panel.py` is untouched. | `GuardRows` |
| E44-01 | The lease file holds one number. A slice could not tell a shell from a slice. | `snapshot.mark_shell` writes `LEASE.shell` after `open_shell` took the lease; `take_lease` and `release` remove it. `lease_words` says an owner shell holds it and to type `exit` twice. | `ShellLease` |
| E44-35 | The table read `agent-results.jsonl`, written under `run.agent_of(role)` when a run ends. The `Run` lines read the ledger's reserved agent. A rotated or swapped builder differs. | `agentresults.join_ledger` adds a run line for an agent of the ledger with no record under its own name. | `LedgerJoin` |

### E44-33: what starts a container of the deployed app when a run app is stopped (research, no code change)

Both stops (`once-self-e2e42-1222.txt` line 965, 10:21Z, and `once-self-e2e45-2028.txt` line 235, 17:40Z) print `Stopping app - user stopped from CLI.` A container of the deployed app `ap-gVULxmQg5t9SCKpKylYf2T` (`umwayi-os-projects`, `APP_NAME` at `deploy/modal_projects.py:41`) started in the same minute. Read:

1. Cron. `deploy/modal_projects.py:128` sets `schedule = modal.Cron(project.schedule) if project.enabled else None`. `deploy/projects.json` has `"enabled": false` and `"schedule": "0 */6 * * *"`. A cron fires at minute 0 of hours 0, 6, 12 and 18. 10:21Z and 17:40Z are neither. Not cron.
2. Retries and spawn. `modal_projects.py` has no `retries=`, no `.spawn(` and no `min_containers`. Not those.
3. Web endpoint. `modal_projects.py` has none. `deploy/modal_web.py:184` has `@modal.asgi_app()` but it is the app `umwayi-os-web` (`modal_web.py:33`), another app.
4. The one call into the deployed app. `modal_projects.py:146`: `modal.Function.from_name(APP_NAME, "save_logins").remote(project.id, payload)`. `save_logins` is declared at `modal_projects.py:194` in the same file, so a `modal run` has an ephemeral copy, but `from_name` refers to the function of the DEPLOYED app of that name. It is called from `keep_logins`, which `deploy/container.py` calls through `_end_logins` at lines 1819, 1867 and 1884; the last is in the `finally` of the slice ("whatever way the slice ended (an error, a kill signal)"). When the owner stops the run app, the slice's cleanup still runs and its `.remote` call starts a `save_logins` container of the deployed app.

Finding: the function is `save_logins` of the deployed app, called by the slice's own end of slice sign in refresh (`container.py:1884`), not a cron, retry or endpoint. It also starts at every normal slice end, so it is expected, not a fault of the stop. Not proven from a Modal log (the container list of the app was not read: the owner's run). The check for the next run: in the Modal dashboard, the container started in the stop minute is of function `save_logins`, and the slice log has the line `sign in refresh` just after `Stopping app`. If the container is of `project_self` instead, the cron is on and the finding is wrong.

## Sources

Fetched 2026-12-27:

- SQLite online backup API, https://www.sqlite.org/backup.html: "Whether or not the backup process is restarted as a result of writes to the source database mid-backup, the user can be sure that when the backup operation is completed the backup database contains a consistent and up-to-date snapshot of the original." Emulated: a consistent read of a store that a writer changes. Not emulated: restart on a write (a tar of a home cannot restart per file; the lock keeps the writer out for the few milliseconds of four small files).
- PostgreSQL continuous archiving, https://www.postgresql.org/docs/current/continuous-archiving.html: "Any internal inconsistency in the backup will be corrected by log replay (this is not significantly different from what happens during crash recovery)." and "When taking a base backup of an active database, this situation is normal and not an error." Emulated: the file copy of a live store is not consistent by itself. Not emulated: log replay. The logbook has its own repair for a torn end (`umwayi logbook recover`, an owner command), so the snapshot's job is not to need it.
- Modal apps guide, https://modal.com/docs/guide/apps: "Ephemeral Apps are stopped automatically when the calling program exits." and "The App is persisted indefinitely until you stop it via the web UI or the modal app stop command." A run app and the deployed app are two apps.
- Modal `Function.from_name`, https://modal.com/docs/reference/modal.Function: "Reference a Function from a deployed App by its name."

## Decisions log

- 2026-12-27: no import of `umwayi` in `deploy/snapshot.py` (its text says standard library only); the logbook names are copied and pinned by a test.
- 2026-12-27: a busy logbook lock for 30 s does not block the snapshot: the half hour snapshot exists to bound a loss.
- 2026-12-27: a read accept stays no accept in the amendment vote; only a reject is read from words.
- 2026-12-27: `amend.py`, `panel.py` and `logbook.py` are guard files and are not edited; every change sits in `deploy/` or in other files of `umwayi/`.
- 2026-12-27: a scratch `bisect.py` in `$TMPDIR` (not of this task) shadowed the standard library when a test ran with `$TMPDIR` as the working folder and forked without end. It now raises on import. Never run tests with `$TMPDIR` as the working folder.

## Open questions

- Q1. The rule `bedrock-agents-run` does not name the `u-bedrock-read-*` agents. Recommendation: the owner adds their names to the rule's `agent` list (the text of docs/bedrock.md, e, with the names added); until then they sit last in the draw. Backed by the log: four refusals of 1.5 s each in e2e44.
- Q2. E44-33 needs the container list of the deployed app for the stop minute to turn the finding into a proof.
- Q3. The session repair covers Copilot's folder only. Other CLIs get the record reset and no folder move until their folder name is known from a run.
