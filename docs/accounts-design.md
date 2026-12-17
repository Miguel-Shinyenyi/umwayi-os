# Users and user accounts

## Purpose

This module gives every person an account in umwayi-os.
A user opens an account, starts projects, and describes an idea in a chat with the panel.
A user can link outside tools with any account they own, after verification.
A user can report an error or a gap, and the report reaches the self build on the admin side.
The admin sees all users.
Each user sees only their own accounts and what is in them.

The requirements below are the owner's words. They stay in this doc.

- "Have a Google account that may link umwayi-os to other tools but umwayi-os is still flexible for the other tools to be from other accounts, linking just needs verification."
- "When other users face an error or gaps it asks the user to report the issue, which is taken by the self build on the admin side."
- "Admin can see all users. Users only see their accounts and what is in them. Each user can individually connect external tools swiftly with their Google account, GitHub, Vercel, Neon and other needed tools."
- From main-goal.md: "A user can have several projects, up to 10 for now. The owner is the admin. The owner's projects are the self build of umwayi-os and the hackathon projects, with more to come."
- From main-goal.md: "Open an account, start a project, and describe an idea in a chat with the panel."
- Free options only. Nothing private in this repository.

## Current state

The module has six parts. Part 1 is built. Parts 2 to 6 are specified here and not built.
The order is 1, then 2, then 3, then 4 and 5, then 6.

### Part 1: accounts core (built)

Part 1 is pure code in `umwayi/accounts.py`. It has no network and no clock except a passed `now`.
A user record holds an id, a display name, an email, a role, and a created stamp.
The id is random 16 hex. It is validated everywhere it is used as a path part.
An email never appears in a path.
The email is stored lowercase, as given by a verified identity.
The role is `admin` or `user`.
A Store interface (`open`, `get`, `put`, `list`, plus project and audit calls) sits in front of a FileStore backend.
The backend writes one JSON file per user under `<root>/accounts/<id>/user.json`.
It writes with `fsutil.atomic_write` and under a file lock.
Projects per user live under `<root>/accounts/<id>/projects.json`.
A user has up to 10 projects for now (`MAX_PROJECTS = 10`).
The 11th project is refused with one fixed line: `A user has up to 10 projects for now.`
Admin is only for an email in the admin list passed in.
The list holds lowercase emails and the caller reads it from an owner file.
Admin is never self declared and never changed through the API.
Every read and write function takes the session user and returns only that user's data.
`list_users` and `get_user` of another user need role admin.
Each admin read of a user's data appends one audit entry (who, what, which user, when) to `<root>/accounts/audit.jsonl`.
The named user reads their own lines through `audit_for`.
Every function refuses with one fixed line and no detail on a bad id, an id that is not the session user's, a path trick (`..`, slash, absolute), a corrupt file, or a file over 64 KiB.
Corrupt files fail closed.

Checks for part 1:

- Create a user. The user whose email is in the admin list is admin and nobody else is.
- User A cannot read B's projects or user file. An admin can, and the read is audited, and B sees the audit line.
- The 11th project is refused with the fixed line.
- Path tricks are refused. A corrupt file is refused. A file over 64 KiB is refused.
- An exception mid write leaves the old file in place.
- Two threads adding projects do not exceed 10.

Pure code: the record, the roles, the isolation, the limit, the store, the audit log.
Owner steps: none for part 1. The admin list file is the owner's file (see the open questions).

### Part 2: sign in with Google (specified, not built)

Part 2 verifies a Google id token (OpenID Connect) against the provider's published keys.
The verifier is pure: it takes the token, the keys, and the expected client id, and returns the verified email or a refusal.
Tests use fake keys and never touch the network.
The owner creates the Google client id in the Google Cloud console.
That is an owner step. The client id is never stored in the repo.
Order: after part 1, before part 3, because linking needs a signed in user.

Checks for part 2:

- A token signed by the fake keys with the right audience verifies, and the email is lowercased.
- A token with a bad signature, a wrong audience, or an expired stamp is refused with one fixed line.
- The repo holds no client id and no key. A guard test fails if one appears.

Pure code: the token verifier.
Owner steps: create the client id, keep it out of the repo, set it on the host.

### Part 3: linked tools (specified, not built)

Part 3 holds one connection record per user and tool: google, github, vercel, neon, and other.
Each record holds the tool name, the account label, and a state of unverified or verified.
A tool account may differ from the sign in account.
Verification is a proof call with the user's own token to the tool's own whoami endpoint.
The token itself is never in a file of the repo or in a record.
The record holds only a `secret_ref` into the host's secret store.
Order: after part 2, because linking needs a signed in user.

Checks for part 3:

- A record starts unverified. A good proof call flips it to verified. A bad one leaves it unverified.
- The proof call runs against a fake endpoint in tests. No test touches the real tools.
- A record holds no token. A guard test fails if a token shaped value appears.

Pure code: the record, the state changes, the proof call runner with a fake endpoint.
Owner steps: token storage on the host, one secret per user and tool (see the open questions).

### Part 4: issue reports (specified, not built)

Part 4 turns a user's error or gap into a report record.
The record holds a kind, a short redacted text, and the user's id for the admin only.
The admin side turns reports into queue rows for the self build.
It uses the queue's own add command as the only writer.
Order: after part 3, with part 5, because reports need users and tools to exist first.

Checks for part 4:

- A report keeps the kind and the short text, and the text is redacted (no token, no key, no email).
- Only the admin side reads the user's id. The user reads their own reports without the id field.
- Queue rows come only from the queue's own add command. A guard test fails on any other writer.

Pure code: the record, the redaction, the handoff to the queue command.
Owner steps: none, unless the queue lives on the host (see the open questions).

### Part 5: admin view (specified, not built)

Part 5 lists all users, projects, and reports for the admin.
It is read only. It changes nothing.
Every admin read of a user's data is written to the audit log from part 1.
The user can see the lines that name them.
Order: after part 3, with part 4, before the pages.

Checks for part 5:

- The admin lists every user, project, and report. A non admin is refused with one fixed line.
- Each admin read appends an audit entry. The named user sees it through `audit_for`.
- The view writes nothing except audit entries. A test fails if any other file changes.

Pure code: the listings, the refusal, the audit writes.
Owner steps: none for the code. The privacy rules are an open question below.

### Part 6: pages in the interface (specified, not built)

Part 6 adds the pages: open an account, sign in, start a project, link a tool, report an issue, and the admin lists.
The pages call parts 1 to 5. They hold no account logic of their own.
Order: last, after parts 1 to 5.

Checks for part 6:

- Each page works against fakes for parts 1 to 5. No page test touches the network.
- A user page never shows another user's data. An admin page refuses a non admin.
- The pages hold no secret and no token. A guard test fails if one appears.

Pure code: the pages against fakes.
Owner steps: hosting for the pages (see the open questions).

## Decisions log

- File backend behind a store interface. Part 1 stores JSON files so tests plant temp roots and run with no service. Neon can replace the files later behind the same interface.
- Random 16 hex ids, validated everywhere. An email never goes in a path, so no path trick and no email leak through file names.
- Role from the admin list only. The caller passes lowercase emails read from an owner file. No API changes a role.
- Ten projects per user for now. The owner's words set the number. The 11th is refused with one fixed line.
- One fixed refusal line with no detail. Bad ids, other users' ids, path tricks, corrupt files, and oversize files all get the same line, so refusals leak nothing.
- Tokens stay out of the repo and out of records. A linked tool record holds only a `secret_ref` into the host's secret store.
- Verification by proof call. A linked tool is verified only by a call with the user's own token to the tool's own whoami endpoint.
- Admin reads are audited and visible. Every admin read of a user's data is logged, and the named user can read those lines.
- The queue's own add command is the only writer. Reports enter the self build queue through no other path.
- Free options only. Nothing private in this repository. Tests use example.test addresses.

## Open questions

- Where is it hosted. The choice is Vercel with a Python or JS runtime, or staying local only. Open. The default I would take is Vercel with a Python runtime, because the core is Python and part 1 runs there unchanged.
- What is the store. The choice is files or Neon as the store instead of files. Open. The default I would take is files first behind the store interface, then Neon when users share one host, because the interface makes the swap small.
- How is the admin list kept. The choice is a file of verified emails in the root, owner only, or another list. Open. The default I would take is a file of verified emails in the root, owner only, because part 1 already reads the list the caller passes in.
- Where do tokens live. The choice is the host's secret store with one secret per user and tool, or another store. Open. The default I would take is the host's secret store with one secret per user and tool, because records then hold only a `secret_ref`.
- How private is the admin's view. The choice is which fields the admin sees and how long audit lines are kept. Open. The default I would take is the admin sees all fields for support, every read is audited, and the named user always sees the audit lines, because that matches the owner's words with the least new machinery.
