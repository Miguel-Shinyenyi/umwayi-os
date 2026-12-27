# Research: review notes of guide row G-0410 (G-0716u)

## Purpose

Answer seven review notes of PR 582 with code, tests and this doc. Flow: the notes sit at the build step of a goal (tasks built in parallel, merged in order). The fixes make three things automatic: the exit 0 commit takes named in scope paths only (no owner look at a commit), a loop on a free rule block shows in the slice end line, and a refused judge start is counted instead of filed as an owner row.

## Current state

### Fetched (2026-12-27, WebFetch)
- Gitleaks README. https://raw.githubusercontent.com/gitleaks/gitleaks/master/README.md . Quote: "Gitleaks offers a configuration format you can follow to write your own secret detection rules:" and "If none of the four options are used, then gitleaks will use the default config." The page shows a rule as a `regex`, an optional `path` regex and `allowlists`. Emulated: a rule list that is matched on the PATH first (`giveup._SECRET_PATH`) and on the line text second (`scribe.clean_line`), with one default list and no per call config. Not emulated: entropy scoring, a user supplied allowlist, scanning of git history.
- Scope of the claim: the quote shows how a known scanner splits path rules from content rules. It does not list gitleaks' default patterns; those were not read and are not claimed.

### Unfetched (hints only, not relied on)
GitHub secret scanning patterns page; the detect-secrets plugin list.

### The path patterns (`umwayi/giveup.py`, `_SECRET_PATH`, case insensitive, `re.search` on the whole relative path)
secret, token, api key (`api[_-]?key`), password, passwd, credential, private, a name ending `.pem`, a name ending `.key`, a path part starting `.env` (`(^|/)\.env`), `id_rsa`, `id_ed25519`, a path part `.ssh` or `.aws` (`(^|/)\.ssh`, `(^|/)\.aws`), `.netrc`, `.npmrc`, `.pypirc`, keychain, git-crypt, a name ending `.p12`, a name ending `.pfx`.
Where it is used: `giveup.classify` (a `NEED: read` or `write` of such a path is never granted, it becomes one open question); `goalrun.exit0_commit_paths` (such a path is not committed by the supervisor unless the packet lists that exact file; a `.env*` file name is never committed). Also barred in `giveup.path_ok`: a first folder of `.git`, `.umwayi`, `.venv`, `node_modules`, a glob character, a link.

### The content scrub (`umwayi/scribe.py`, `clean_line`)
A granted file is read as text (12 KB, 160 lines), and a line is dropped whole when it holds a run of 20 or more token characters, a Bearer word, an email address, `password`, `passwd`, `secret`, `api_key` or `authorization` followed by `:` or `=`, a 40 character AWS shaped key, or an absolute path outside the worktree.

### What the tests prove (tests/test_g0716u_g0410.py, class N6)
A secret named file (`.env`, `config/api_key.txt`) is never read and its planted content is in no say line, no file of the run root and no queue row. A plain named file with a planted token line, a `password =` line and a Bearer line reaches the ONE re-ask prompt with those lines dropped, and the granted text is kept nowhere (the NEED record holds names and outcomes only). The granted text goes to no PR body: the story and body are built from the status part and the task events, never from the prompt.
Known limit: a granted file with a plain name that holds a short secret in a line with no key word (for example `db=abc`) passes the scrub. The path list and the key shape are the guard; a short value has no shape. Queued as a task row in the report.

## Decisions log

2026-12-27: the exit 0 commit names paths (`goalcommit.commit_paths`, `commit -- PATHS`), so an out of scope or secret named file stays in the tree and the try ends `tree_not_clean` or `no_commit`, never as a commit that holds it. The old stage was `add --all -- .`.
2026-12-27: `Free blocks` and `Refused judge starts` print only above 0 (the `Proof lines not printed` list is pinned by older tests).

## Open questions

Should a secret path that the packet lists by exact name still be committed by the supervisor? Recommended: yes, the planner chose that file for the task and the scope check already allows it (source: the scope rule of `goalpacket.scope_violations`).
