# Exit codes

## Purpose

Every umwayi command answers with the same small set of exit codes, so a script, a hook or the owner can tell Yes, No, Ask me first and a usage error apart without reading the text.

## Current state

Every command uses the same codes:

| code | meaning |
| --- | --- |
| 0 | Yes, or done |
| 1 | refused: something was checked and found wrong, nothing was changed |
| 2 | No, or an unexpected error (a crash is treated like No, never like Yes). The crash line names the error type, the innermost umwayi frame (file, line, function) and the command words, never the message; the frames go to a private file `.umwayi/crashes/<UTC>-<pid>.txt` (mode 0600) |
| 3 | Ask me first |
| 64 | usage or config error: wrong arguments, a value that is not allowed, or a missing or invalid `umwayi.json`, jobs file or workflow file |

A missing or broken `rules.yaml` is not a config error: it gives Ask me first.

### Which commands use which codes

| commands | codes |
| --- | --- |
| `umwayi check` | 0 Yes, 2 No, 3 Ask me first, 64 usage |
| `logbook verify`, `archive verify` | 0 ok, 1 a problem found |
| `umwayi enforce check`, `umwayi enforce set` | 0 done or every configured agent can be enforced as its mode asks, 2 an agent cannot be enforced in enforced mode (a fixed reason) or an unexpected error, 3 Ask me first (a switch to cooperative away from the owner's terminal or without the typed word; a settings file that no logbook entry explains), 64 usage or a bad settings file or agents.yaml (W78); never 1 |
| `umwayi agent`, `umwayi schedule`, `umwayi budget` | 0, 2, 3 or 64, never 1 |
| `umwayi login` | 0 every agent it checks is signed in at the end, 2 one is not (or cannot be checked, or its sign-in failed), 3 every one that is not was held by the kill switch or Ask me first (2 wins), 64 usage or a bad agents file; never 1 (W28) |
| `umwayi rules validate` | 0 the rules file loads and every rule is well formed, 64 it does not (with the line and the rule id of the first problem) or usage, 2 an unexpected error; never 1 or 3 (W58a) |
| `umwayi rules due` | 0 no rule has lapsed, 3 a rule has lapsed or `rules.yaml` is missing or broken, 64 usage, 2 an unexpected error, never 1 |
| `umwayi view snapshot` | 0 done, 1 the logbook failed its tamper check (nothing written), 2 an unexpected error, 64 usage (a bad `--out` or `--date`); never 3 |
| `umwayi feedback export` | 0 the summary was printed, 2 the logbook is missing or did not pass its check (a hand edit, a broken chain, a format problem; no summary is printed) or an unexpected error, 64 usage; never 1 or 3 (W33) |
| `umwayi feedback send` | 0 the bundle was written for you to send by hand, or you did not type yes (nothing written, nothing sent), 2 refused (not a real terminal, the kill switch on or unreadable, the logbook missing or not passing its check, a file or logbook entry that could not be written) or an unexpected error, 64 usage (both `--note` and `--note-file`, a note file that cannot be read or is over 16 KB, an `--out` that is not a new `.txt` file in an existing folder); never 1 or 3 (W29) |
| `umwayi up` | 0 every check is ok (with `--goal`: the plan waits for your approval), 2 a check failed (the logbook check, an agent not signed in or not checkable, not a git repo or no main branch, a goal folder that cannot be read) or `goal start` refused or an unexpected error, 3 Ask me first (the kill switch on or unreadable, `rules.yaml` or `guidance.yaml` missing or a changed source, or `goal start` gave Ask me first), 64 usage or config (a bad option, `umwayi.json`, the agents file, `guidance.yaml`); 2 wins over 3; never 1 (W44) |
| `umwayi serve` | 0 stopped by Ctrl-C or SIGTERM, 1 the logbook failed its tamper check (nothing started), 2 an unexpected error, a socket that did not read back as 127.0.0.1, or a stop that could not be recorded, 64 usage or config (a bad `--port` or `--page`, a port in use, no valid token, another server holds the lock); never 3 |
| `umwayi serve token create`, `rotate` | 0 done (the token is shown once, on a terminal), 1 refused (a record exists, none exists, or the output is not a terminal), 2 an unexpected error or an entry that could not be written, 64 usage (a bad `--days`); never 3 |
| `umwayi concerns check` | 0 the record is well formed, 2 any failure (one line each), an unreadable record or an unexpected error, 64 usage; never 1 or 3 (W19) |
| `umwayi routing check` | 0 the routing table or task log is well formed, 2 any failure (one line each), an unreadable file or an unexpected error, 64 usage (a missing path, an extra argument, a bad `--date`); never 1 or 3 (W19 part 3b) |
| `umwayi stalls check` | 0 nothing found, 3 Ask me first (a finding: a stall, the same error twice, an approval past its deadline, a status with no last event time; one line each), 2 an unreadable or malformed events file or an unexpected error, 64 usage; never 1 (W19 part 5) |
| `umwayi goal docs build`, `check` | 0 done or up to date, 2 a refusal (a bad part, a link that does not resolve, an em dash), a difference between the files and the build, or an unexpected error, 64 usage (any `goal` command not listed here, or a wrong argument); never 1 or 3 (W9.9) |
| `umwayi guidance list [--hub PATH]`, `verify --hub PATH` | 0 done (verify: every hub hash matches), 3 Ask me first (verify: a hub entry does not match; list: a mismatch; a missing guidance.yaml, a changed source), 64 a malformed guidance.yaml or wrong usage (a `--hub` that is not a folder), 2 an unexpected error; never 1 (W19.1) |
| `umwayi goal start`, `show`, `approve`, `run`, `status`, `answer`, `merged`, `stop`, `report`, `map` | `map` (W37): 0 the goal map was printed (what could not be read is a note in it), 2 an unexpected error, 64 usage; `start`: 0 a plan waits for your approval, 2 a refused plan or an unexpected error, 3 Ask me first (the rules, the kill switch, the budget, the run lock or the goal lock); `show`, `status`, `report`: 0 printed, 2 an unexpected error (`show` with roles: also a role that is refused, W54); `approve`, `answer`, `merged`, `stop`: 0 done, 2 refused (not a terminal, timed out, not the right state, a failed check, a proposal that changed or a task with no history under `--accept-proposed`; nothing changed) or an unexpected error; `run`: 0 no task failed or was stopped, 2 a task failed or was stopped, 3 a task needs you, the kill switch is on or a lock was held; every one: 64 usage or a config error, never 1, and a command with both a 2 and a 3 reason gives 2 (W9.8, W9.R3.2) |
| `umwayi goal publish GOAL TASK --repo OWNER/NAME` | 0 the task branch was pushed to `origin` and a draft pull request was opened (or `origin` is not on GitHub, so none was), 2 No (the branch was pushed but the draft pull request could not be opened, which it says, a No rule for `goal_publish`, a task not in review on its branch, a branch moved since review, an `origin` that is not the repo, a push git refused or that failed, a logbook entry not written) or an unexpected error, 3 Ask me first (no Yes rule or an Ask me first rule for `goal_publish` on the repo, the kill switch on or unreadable), 64 usage (a bad goal id, task id or repo, a missing `--repo`); never 1. It opens a pull request only as a draft and never merges it (goal publish step 3, [the design](goal-publish-design.md)) |
| `umwayi goal sync --repo OWNER/NAME` | 0 done: every task in review whose branch has a merged pull request was recorded merged (observed), and the oldest task in review with no opened draft was published, or there was nothing to publish, or a pull request of the repo is still open (it waits); 2 refused (not a terminal, an `origin` that is not the repo on GitHub, a record that cannot change, or `goal publish` said No) or an unexpected error; 3 Ask me first (the kill switch on or unreadable, a merged or open list GitHub gave that cannot be read, or `goal publish` said Ask me first); 64 usage (a bad or missing `--repo`); never 1. One line per action. It never merges and never marks a pull request ready |
| `umwayi goal fix GOAL TASK --read` | 0 the try 1 fix packet of a failed or needs-owner task was printed, 2 a task in another state, a record or event log that cannot be read, or no such goal or task (nothing changed), 64 usage (a bad goal id or task id, a missing `--read`); never 1 or 3. It writes nothing in any case (G-0017, [the design](goal-fix-loop-design.md)) |
| `umwayi goal guard [TASKFILE]` | 0 Yes (guidance.yaml is good and the task record passes), 3 Ask me first (a task record that breaks an enforce rule or cannot be read, a missing guidance.yaml, a source that changed), 64 a malformed guidance.yaml or wrong usage, 2 an unexpected error; never 1 (W19.1) |
| `umwayi serve token revoke`, `status` | `revoke` 0, 1 (no record), 2; `status` 0 (it prints "No token." too); 64 usage; never 3 |
| `umwayi decision reopen` | 0 done, 1 refused (the record does not fit or is not intact; nothing changed), 2 an unexpected error, 64 usage (a bad id, hash, reason, name or date); never 3 |
| `umwayi petition` | 0 added, or the same petition already open; 1 refused (not a No rule, a limit, a broken logbook or rules file; nothing written); 2 an unexpected error; 64 usage (a bad rule id, helper or reason); never 3 |
| `umwayi autonomy record` | 0 recorded, 1 refused (no hash chain, a logbook that is not intact, a `--ref` already recorded with the outcome; nothing written), 2 an unexpected error, 64 usage |
| `umwayi autonomy status` | 0 printed, 2 an unexpected error, 64 a bad `--class` or `--date`; never 1 or 3 |
| `umwayi autonomy validate` | 0 valid (or no file), 64 invalid (every problem with a line number), 2 an unexpected error; never 1 or 3 |
| `umwayi queue first` | as the other queue commands; 64 also for a row that is not an open task row |
| `umwayi queue answer` | as the other queue commands; 64 also for a decision without `--revisit-if` and a task with it |
| `umwayi provenance sign GOAL TASK` | 0 signed; 2 a refusal (not the owner's terminal, no key, not in the agent, the owner did not type yes, no record, signed already); 3 the kill switch; 64 usage |
| `umwayi verify PATH` | 0 made by umwayi and unchanged; 3 made by umwayi and changed since; 2 no record, or a refusal (the logbook does not verify, a signed record that is not trusted); 64 usage (a link, a folder, a path outside the root, no key). Never 1 |
| any command given a path longer than the system allows | 64, a usage error that does not print the path |
| the layer 9 adapters | never 1; any error blocks (Kiro 0 or 2, generic 0, 2 or 3) |

Each layer's doc lists its own codes in full.

## Decisions log

Newest first. Each row names where it was decided.

| Date | Decision | Reason |
| --- | --- | --- |
| 2026-12-08 | `umwayi goal sync` uses 0, 2, 3 and 64, never 1: an open pull request is 0 (sync did its work and waits), a GitHub answer that cannot be read is 3, and the code of the one publish it runs is its code | G-0027 T-01, the same codes as `goal publish` (W9.R3.2). |
| 2026-12-08 | `umwayi goal fix --read` uses 0, 2 and 64, never 1 or 3: it asks no rule and writes nothing, so it has no Ask me first | G-0017 T-01, the same codes as `goal show` (W9.R3.2). |
| 2026-12-07 | `umwayi goal publish` uses 0, 2, 3 and 64, never 1: the kill switch and Ask me first are 3, a No rule and a refused or failed push are 2 | G-0011 T-01, the same codes as the other goal commands (W9.R3.2). |
| 2026-11-11 | `umwayi autonomy record` uses 0, 1, 2 and 64; `status` 0, 2 and 64; `validate` 0, 2 and 64; `umwayi check` keeps 0, 2, 3 and 64, and a move gives 0 | Layer 13, L13.5 (design.md, "Commands and exit codes"). |
| 2026-11-11 | `umwayi petition` uses 0, 1, 2 and 64; the same petition already open is 0 | Layer 13, L13.3 (13.R6.5, design.md "Commands and exit codes"). |
| 2026-11-11 | `umwayi decision reopen` uses 0, 1, 2 and 64; `queue answer` gives 64 for a missing or misplaced `--revisit-if` | Layer 13, L13.2 (design.md, "Commands and exit codes"). |
| 2026-11-11 | `umwayi rules due` uses 0, 3, 64 and 2, never 1; 3 when a rule lapsed so a scheduled job can notice (L13-Q9, proposal used) | L13.1, 13.R3.3. |
| 2026-11-11 | UI.5: no new exit code. The page in `ui/` and `site/` is not a command and returns none; the owner checks panel only shows commands to type, and the exit codes it asks the owner to record are those of the commands in the NOTES files | 12.R7 |
| 2026-11-12 | `umwayi serve` and its token commands use 0, 1, 2 and 64 and never 3 | W6.R15.1 and W6.R4.12. A request through the server carries the same codes in its `code` field, and 3 is Ask me first there (the word `ask`, `kill` or `budget`). |
| 2026-11-11 | `umwayi view snapshot` uses 0, 1, 2 and 64 and never 3: it asks the rules nothing and the kill switch does not stop it | 12.R4.8 (UI.2). Code 1 is its tamper check refusal, as for `logbook verify`; the owner needs the counts most when the switch is on. |
| 2026-11-10 | A path longer than the system allows is a usage error (64), not an unexpected error (2) | The security scan (S.2, PR 37). |
| 2026-11-10 | Layer 11 and the budget governor follow the layer 10 codes: 0, 2, 3, 64, never 1 | 11.R6 and B.R3; the steering file's older code 1 for refusals is not used by new commands. |
| 2026-11-08 | Unexpected errors exit 2 in `umwayi check` and inside helper and workflow steps, never 1 or 3 (H.5) | Hardening, PR 9: a crash is treated like No, never like Yes. |
| 2026-11-08 | Config and usage errors exit 64 in every command (8.5) | Layer 8, PR 8: a usage error is never read as an answer. |

## Open questions

None open.
