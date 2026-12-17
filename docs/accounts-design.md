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
- "A project has a main goal, broken into modules built independently; a module has its own main goal."
- "A chat area per project to talk with the panel, with the conversation history; the main goal file and how it grows."
- "The task list as a task board showing each task's progress through the steps of shadow mode; a tree like mind map of the project."
- "On each task, the story the builder wrote and the generated video if that option was on; the system may use the stories to write a project bible (why the project exists, the real world problems it solves)."
- "A continued conversation updates the main goal, which updates the tasks."
- Free options only. Nothing private in this repository.

## Hosting

umwayi-os is deployed on Modal where others can reach it. The owner is the admin. Others create accounts there.
Vercel and Neon are tools a user links, not the host.
Secrets (the Google client id and secret, the session key, tokens) live in Modal Secrets set by the owner and are read from the environment at run time.
Nothing of that is ever in the repository, a record, or a test.

## Current state

The module has eleven parts. Parts 1 to 4 are built. Parts 5 to 11 are specified here and not built.
The order is 1, then 2, then 3, then 4, then 5 and 6, then 7, then 8 and 9, then 10, then 11.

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
On the host the files live on a Modal Volume. Neon may replace them later behind the same interface.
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

### Part 2: sign in with Google and sign up (built)

Part 2 is pure code in `umwayi/accountauth.py`, tested in `tests/test_muse_try_08_auth.py`. It has no network and no clock except a passed `now`.
`verify_id_token` checks a Google OpenID Connect id token (an RS256 JWT) against keys the caller gives. Fetching Google's keys is the host's job, not here.
It checks the header alg RS256 and a known kid, the RSA PKCS1 v1.5 SHA-256 signature in pure int arithmetic, the iss, the aud against the client id, the exp against now, the iat within 60 s past now, and email_verified true.
It returns `{"email", "name", "sub"}` with the email lowercased, or refuses with one fixed line: `The sign in could not be verified.`
A passed `verify_signature` function may replace the pure check. The pure check itself is `rsa_pkcs1_sha256_verify`.
Sessions are HMAC SHA-256 tokens `v1.<payload>.<mac>` from `make_session`, read by `read_session` with a constant time compare.
The key comes from the caller. The host reads it from the environment. Tests use an obviously fake string.
Expired or altered tokens are refused with the same fixed line.
`sign_in` turns a verified identity into a user through the part 1 store. The email finds the user. A new email signs up. Admin is only through the admin list. The stored role never changes through sign in.
A second sign in returns the same user. Two threads signing in the same new email create one user through the store lock.
The email never goes in a path.
Order: after part 1, before part 3, because everything else needs a signed in user.

Checks for part 2:

- A token signed by the small test RSA key (built with the standard library in the test) verifies, the email is lowercased, and a blank name falls back to the local part.
- A bad signature, a wrong audience, a wrong issuer, an expired stamp, a false email_verified, alg none, alg HS256, and an unknown kid are all refused with the same fixed line.
- A session round trip returns the user id. A tampered, expired, or wrong key token is refused.
- The first sign in creates the user. The second returns the same user. Two threads create one user.
- Admin only for a listed email. Later sign ins never change the role.
- No file under `umwayi/` holds a Google client id shape, a `GOCSPX-` secret, or a key block. The guard names key blocks, because the repo already frames data and signatures with BEGIN lines. `umwayi/accountauth.py` holds no BEGIN line at all.

Pure code: the token verifier, the sessions, the sign in.
Owner steps: create the Google client id, keep it out of the repo, set the client id and the session key in Modal Secrets. The host fetches Google's keys.

### Part 3: projects and modules (built)

Part 3 is pure code in `umwayi/accountprojects.py`, tested in `tests/test_muse_try_08_projects.py`. It has no network and no clock except a passed `now`.
It grows the part 1 project list into real projects under `<root>/accounts/<uid>/projects/<pid>/`: `project.json` holds id, owner, name, created and modules, and `goal-versions.jsonl` holds one version per line (n, sha256, size, when, by, text).
`create_project` adds through the part 1 call, so the 11th project is refused with the part 1 fixed line.
`save_goal` appends a version only when the text differs from the current one, refuses text over 256 KiB, and returns the version number.
`goal_history` returns the versions without text plus added and removed line counts, so a page can show how the main goal grows.
`set_modules` stores at most 12 modules with unique slug ids. Module goals are not versioned.
The project state is derived from its modules: no modules is draft, all done is done, all draft is draft, anything between is building.
`project_outline` returns the plain tree a page draws as a mind map.
Reads follow the part 1 isolation rules: an admin read of another user's project is audited with what `get_project` and visible to that user, and writes stay owner only.
A continued conversation updates the main goal (part 4), which updates the tasks.
Order: after part 2, before part 4, because the chat hangs off a project.

Checks for part 3:

- A project holds its modules, each module its own main goal, all under the owning user.
- Each main goal edit appends a version. Any version reads back. The growth shows in order.
- Another user's project is refused with one fixed line. A corrupt version file fails closed.
- The email never goes in a path. Versions stay under the project dir.

Pure code: the project record, the module records, the versioned main goal, the outline.
Owner steps: none for part 3.

### Part 4: chat (built)

Part 4 is pure code in `umwayi/accountchat.py`, tested in `tests/test_muse_try_08_chat.py`. It has no network and no clock except a passed `now`.
Each project keeps `chat.jsonl` with one message per line (n, role, text, when, and the goal version on a panel message that saved a new main goal).
`send` stores the user message first, then runs the injected `panel_reply` with the project name, the part 3 outline, the current main goal text, and the last 10 messages.
A raising panel or a bad shape stores one system line (`The panel could not answer. Nothing was changed.`) and keeps the user message.
A reply goal that differs saves through part 3 `save_goal` with the version kept on the panel message; an identical goal saves nothing; an oversize goal stores the panel message without a version plus a system message with the fixed refusal line.
Limits are 8 KiB per message, 2000 messages per project (the 2001st is refused with `This chat is full for now.`), 30 user messages per rolling 60 seconds per user across projects by the passed `now` (stamps in `<root>/accounts/<uid>/chat-rate.json`), and a secret guard that refuses shaped text with `That looks like a secret. It was not saved. Keep secrets in the host's settings.` without storing it.
Reads follow the part 1 isolation rules: an admin read of another user's chat is audited with what `get_project` and visible to that user, and writes stay owner only.
Order: after part 3, before parts 5 and 6, because the board and the bible read what the chat grows.

Checks for part 4:

- Messages persist in order per project. History reads them back oldest first, with `after` paging and `last_n`.
- The reply runs through the injected function. Tests use a fake. The real panel keeps the same call shape; it is wired in part 10.
- Another user's project chat is refused with one fixed line. A corrupt history fails closed.

Pure code: the message record, the history, the send with the injected reply.
Owner steps: none for the code. The real panel wiring is the host's (part 10).

### Part 5: task board and mind map data (specified, not built)

Part 5 builds read models from a project's tasks and tree: the task list as a task board showing each task's progress through the steps of shadow mode, and a tree like mind map of the project.
Both are pure reads. They change nothing.
Order: after part 4, with part 6, because both read the project the chat grows.

Checks for part 5:

- The board groups the project's tasks by shadow mode step. The map mirrors the project tree.
- An empty project gives empty models. A corrupt task or tree file fails closed.
- The builders write nothing. A test fails if any file changes.

Pure code: the board builder, the map builder.
Owner steps: none for part 5.

### Part 6: stories, videos and the project bible (specified, not built)

Part 6 keeps the builder's story per task and the video record when that option was on, and builds a deterministic project bible from the stories: why the project exists and the real world problems it solves.
Same stories give the same bible.
Order: after part 4, with part 5, before the pages.

Checks for part 6:

- Each task holds its story. The video record exists only when the option was on.
- The bible builds from the stories alone and is byte for byte stable across runs.
- Another user's stories are refused with one fixed line. A corrupt story fails closed.

Pure code: the story record, the video record, the bible builder.
Owner steps: none for the code. The video bytes live with the host store.

### Part 7: linked tools (specified, not built)

Part 7 holds one connection record per user and tool: google, github, vercel, neon, and other.
Each record holds the tool name, the account label, and a state of unverified or verified.
A tool account may differ from the sign in account.
Verification is a proof call with the user's own token to the tool's own whoami endpoint.
The token itself is never in a file of the repo or in a record.
The record holds only a `secret_ref` into the host's secret store.
Order: after part 2, because linking needs a signed in user, and before the web app, because the routes expose it.

Checks for part 7:

- A record starts unverified. A good proof call flips it to verified. A bad one leaves it unverified.
- The proof call runs against a fake endpoint in tests. No test touches the real tools.
- A record holds no token. A guard test fails if a token shaped value appears.

Pure code: the record, the state changes, the proof call runner with a fake endpoint.
Owner steps: token storage on the host, one secret per user and tool (see the open questions).

### Part 8: issue reports and the admin handoff to the self build queue (specified, not built)

Part 8 turns a user's error or gap into a report record.
The record holds a kind, a short redacted text, and the user's id for the admin only.
The admin side turns reports into queue rows for the self build.
It uses the queue's own add command as the only writer.
Order: after part 7, with part 9, because reports need users and tools to exist first.

Checks for part 8:

- A report keeps the kind and the short text, and the text is redacted (no token, no key, no email).
- Only the admin side reads the user's id. The user reads their own reports without the id field.
- Queue rows come only from the queue's own add command. A guard test fails on any other writer.

Pure code: the record, the redaction, the handoff to the queue command.
Owner steps: none, unless the queue lives on the host (see the open questions).

### Part 9: admin view (specified, not built)

Part 9 lists all users, projects, and reports for the admin.
It is read only. It changes nothing.
Every admin read of a user's data is written to the audit log from part 1.
The user can see the lines that name them.
Order: after part 7, with part 8, before the web app.

Checks for part 9:

- The admin lists every user, project, and report. A non admin is refused with one fixed line.
- Each admin read appends an audit entry. The named user sees it through `audit_for`.
- The view writes nothing except audit entries. A test fails if any other file changes.

Pure code: the listings, the refusal, the audit writes.
Owner steps: none for the code. The privacy rules are an open question below.

### Part 10: the Modal web app (specified, not built)

Part 10 is the deployed app on Modal. Its routes call parts 1 to 9 and hold no account logic of their own.
The deploy file is `deploy/modal_web.py`, in the style of `deploy/modal_projects.py`. It imports modal only there. No other file imports modal.
The app reads secrets from the environment, fetches Google's keys, checks sessions on each call, and refuses strangers and non admins on admin routes.
Order: after part 9, before the pages.

Checks for part 10:

- Each route calls its part against fakes. No route test touches the network.
- A call without a valid session is refused. An admin route refuses a non admin.
- The app holds no secret and no token. A guard test fails if one appears, and fails if any file but `deploy/modal_web.py` imports modal.

Pure code: the routes against fakes. The Modal wiring lives only in `deploy/modal_web.py`.
Owner steps: create the Modal app, attach the Volume, set the Secrets (client id, session key), deploy.

### Part 11: the pages (specified, not built)

Part 11 adds the pages: open an account, sign in, start a project, chat, board, map, stories, bible, link a tool, report an issue, and the admin lists.
The pages call parts 1 to 9 through the part 10 routes. They hold no account logic of their own.
Order: last, after parts 1 to 10.

Checks for part 11:

- Each page works against fakes for parts 1 to 10. No page test touches the network.
- A user page never shows another user's data. An admin page refuses a non admin.
- The pages hold no secret and no token. A guard test fails if one appears.

Pure code: the pages against fakes.
Owner steps: none beyond part 10.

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
- Modal is the host. Others reach umwayi-os there, the owner is the admin, and others create accounts. Vercel and Neon are linked tools, not the host.
- Files on a Modal Volume behind the store interface, Neon later. Part 1 runs unchanged and the Volume path is the root.
- Sign up on first verified sign in. No separate registration: the verified email finds the user or creates it.
- Keys and secrets stay with the host. The verifier takes caller given keys, the session key comes from the environment, and Modal Secrets hold both. Tests use fake keys and an obviously fake session key.
- Pure RSA check with the standard library, plus an injected check hook. The default path verifies PKCS1 v1.5 SHA-256 with int arithmetic. The host may pass its own check without changing the claims.
- Sessions are versioned HMAC tokens. `v1.<payload>.<mac>` with a constant time compare. Expired or altered tokens are refused with the same fixed line.
- One user under threads. Find or create goes through the store lock, so two threads racing one email create one user.
- The guard names key blocks, not every BEGIN line. The repo already frames data and signatures with BEGIN markers, so the guard lists client id, secret, and key block shapes, and the auth module itself holds no BEGIN line at all.
- The panel reply is an injected function (part 4), so the fake and the real panel are the same call.
- The main goal is stored as versions (part 3), so its growth can be shown.
- The part 1 project list stays the source of truth (part 3). Creation goes through `accounts.add_project`, so the limit and its fixed line live in one place.
- A project is addressable only through its list entry (part 3). The pid must sit in the owning user's list before any path is touched, so path tricks match nothing and no id check is duplicated.
- The project state is derived, not stored (part 3). `project.json` holds no state. The state follows from the module states.
- A goal version is appended only on change, keyed by sha256 (part 3). The sha, the size and the gapless numbering are rechecked on every read, so a planted line fails closed.
- Admin project reads audit with what `get_project` (part 3). Writes stay owner only, like part 1 self only writes.
- Project files sit behind one new store method (part 3). `FileStore.project_dir` validates both ids and returns the folder. All part 3 caps and shapes stay in the new module.
- Caps for part 3: goal text 256 KiB, module goal 8 KiB, 12 modules, project file 256 KiB, versions file 8 MiB. Anything past a cap is refused with the fixed line.
- The chat stores the user message first (part 4). The reply can fail after the user line is stored, so the user line lands before the panel call and the reply handling stores at most two more lines. Nothing the panel does can unstore the user's words.
- The panel reply is validated as a shape (part 4). A non dict, a non message text, or a non string goal counts as a bad shape and stores the system line, so a broken panel reads as one fixed line instead of corrupt history.
- An oversize reply goal keeps the reply and refuses the save (part 4). The panel text may hold reasoning the user should see, so the panel message is stored without a version and a system message with the fixed line follows it. The goal file is unchanged.
- Secret shapes are built from pieces (part 4). The guard test fails on a literal secret shape under `umwayi/`, so the patterns concatenate short fragments and no literal ever sits in the source or a test. Tests build their values from pieces too.
- Append one line plus fsync for chat (part 4). Like the part 3 versions file and the part 1 audit log, each message is one full line write under the file lock, and readers recheck gapless numbering, so a crash mid write fails closed on the next read.
- The rate stamps live beside the user, not the project (part 4). The limit counts a user's messages across projects, so the stamps sit in `<root>/accounts/<uid>/chat-rate.json`. A corrupt file fails closed because the limit cannot be checked.
- The chat history takes no clock (part 4). Polling passes the last seen n, not a stamp, so an admin poll read is audited with when None. The send clock stays numeric because it drives the rate window.
- The chat audit reuses what `get_project` (part 4). The part 1 audit set is closed, so a new what would need an accounts change; a chat read is a project read, and the named user sees it through the same `audit_for` path.
- Caps for part 4: message text 8 KiB, 2000 messages per project, 30 sends per rolling 60 seconds, history page at most 200, chat file 24 MiB, rate file 64 KiB. The full chat and the secret guard keep their own fixed lines; all else uses the part 1 line.
- modal is imported only in `deploy/modal_web.py` (part 10), so every other part stays pure and testable with fakes. The real panel is wired there too: it calls the same `send` shape with the goal talk code as `panel_reply`.

## Open questions

- How is the admin list kept. The choice is a file of verified emails in the root, owner only, or another list. Open. The default I would take is a file of verified emails in the root, owner only, because part 1 already reads the list the caller passes in.
- Where do tokens live. The choice is the host's secret store with one secret per user and tool, or another store. Open. The default I would take is the host's secret store with one secret per user and tool, because records then hold only a `secret_ref`.
- How private is the admin's view. The choice is which fields the admin sees and how long audit lines are kept. Open. The default I would take is the admin sees all fields for support, every read is audited, and the named user always sees the audit lines, because that matches the owner's words with the least new machinery.
- Hosting and the store were answered in part 2. Hosting is Modal (see Hosting above). The store is files on a Modal Volume behind the store interface, Neon later.
