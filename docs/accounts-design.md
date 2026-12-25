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

The module has eleven parts. Parts 1 to 10 are built. Part 11 is built in a parallel run from the same contract.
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

### Part 5: task board and mind map data (built)

Part 5 is pure code in `umwayi/accountboard.py`, tested in `tests/test_muse_try_08_board.py`. It has no network and no clock.
It builds read models from a project's work folder: the task list as a task board showing each task's progress through the steps of shadow mode, and a tree like mind map of the project.
Both are pure reads. They change nothing.
`accountprojects.project_root` returns the folder `<root>/accounts/<uid>/projects/<pid>/work/`, derived from the store root and the validated ids, never from user text, created on demand. The session user must own the project or be an admin; an admin read is audited and visible to that user.
The board steps are the state words of `goalpacket.STATES` in order. Tasks come from the goal records and from the open queue rows no goal was planned from (state `queued`, step 0).
Missing or corrupt records are skipped and counted under `unreadable`, never crashed on and never invented.
The story flag reads the builder's status part `docs-parts/status-log/<goal>-<task>.md`; the video flag reads the clip `videos/pr-<number>.mp4` the status part names; the number comes from the part's `pr` header.
The mind map returns the part 3 outline with, under each module the tree names, the nested nodes of `.umwayi/goal-tree.json`, each node's checks count, and the goal tasks and open queue rows attached to a leaf by the `[node ID]` tail tag.
No tree file means the modules only. A corrupt tree fails closed. A link inside the work folder is never followed.
Limits are 500 tasks newest first (open queue rows, then goal records) and 400 nodes.
Order: after part 4, with part 6, because both read the project the chat grows.

Checks for part 5:

- The board groups the project's tasks by shadow mode step. The map mirrors the project tree.
- An empty project gives empty models. A corrupt task or tree file fails closed.
- The builders write nothing. A test fails if any file changes.

Pure code: the board builder, the map builder.
Owner steps: none for part 5.

### Part 6: stories, videos and the project bible (built)

Part 6 is pure code in `umwayi/accountstory.py`, tested in `tests/test_muse_try_08_story.py`. It has no network and no clock.
`story` returns one task's goal, task, title, text (at most 8 KiB, cut with a fixed marker) and video flag.
`stories` lists the tasks that hold a story, newest first, each with the same fields minus the text plus a first line (at most 160 chars), at most `limit` (default 100).
`bible` returns the deterministic project bible text with four sections and no timestamps inside.
Order: after part 4, with part 5, before the pages.

Checks for part 6:

- Each task holds its story. The video record exists only when the option was on.
- The bible builds from the stories alone and is byte for byte stable across runs.
- Another user's stories are refused with one fixed line. A corrupt story fails closed.

Pure code: the story record, the video record, the bible builder.
Owner steps: none for the code. The video bytes live with the host store.

### Part 7: linked tools (built)

Part 7 is pure code in `umwayi/accounttools.py`, tested in `tests/test_muse_try_08_tools.py`. It has no network and no clock except a passed `now`.
It holds one connection record per user and tool: google, github, vercel, neon, and other.
Each record holds the tool name, the account label, a state of unverified or verified, a `secret_ref`, the account name the tool answered, and stamps.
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

### Part 8: issue reports and the admin handoff to the self build queue (built)

Part 8 turns a user's error or gap into a report record.
The record holds a kind, a short redacted text, and the user's id for the admin only.
The admin side turns reports into queue rows for the self build.
It uses the queue's own add command as the only writer.
Order: after part 7, with part 9, because reports need users and tools to exist first.
Built in `umwayi/accountreports.py`, tested in `tests/test_muse_try_08_reports.py`.
A report stores n, kind, redacted text (at most 500 chars), an owned pid or
None, state, the queue id or None, and when. The user reads their own
reports without any id field. The admin list returns each report with the
user id and is audited. `hand_off` calls the injected `queue_add` once with
`User report (<kind>): <text cut to fit>` and stores the returned id.

Checks for part 8:

- A report keeps the kind and the short text, and the text is redacted (no token, no key, no email).
- Only the admin side reads the user's id. The user reads their own reports without the id field.
- Queue rows come only from the queue's own add command. A guard test fails on any other writer.

Pure code: the record, the redaction, the handoff to the queue command.
Owner steps: none, unless the queue lives on the host (see the open questions).

### Part 9: admin view (built)

Part 9 lists all users, projects, and reports for the admin.
It is read only. It changes nothing.
Every admin read of a user's data is written to the audit log from part 1.
The user can see the lines that name them.
Order: after part 7, with part 8, before the web app.
Built in `umwayi/accountadmin.py`, tested in `tests/test_muse_try_08_admin.py`.
`all_users` comes from the part 1 `list_users` call with the email dropped and a project count added.
`all_projects` reads each project file directly for the part 3 derived state and appends one `get_projects` audit entry per user.
`all_reports` passes through to the part 8 `admin_reports`, with `now` accepted for a uniform signature and unused.
`hand_off` is the part 8 function re-exported unchanged.

Checks for part 9:

- The admin lists every user, project, and report. A non admin is refused with one fixed line.
- Each admin read appends an audit entry. The named user sees it through `audit_for`.
- The view writes nothing except audit entries. A test fails if any other file changes.

Pure code: the listings, the refusal, the audit writes.
Owner steps: none for the code. The privacy rules are an open question below.

### Part 10: the Modal web app (built)

Part 10 is the deployed app on Modal. Its routes call parts 1 to 9 and hold no account logic of their own.
The routes are `umwayi/accountroutes.py` (pure `dispatch`), the real wiring is `deploy/accountwire.py` (pure of modal: the real whoami `prove`, the real `queue_add`, the Google keys fetch, the panel stub), and the deploy file is `deploy/modal_web.py`, in the style of `deploy/modal_projects.py`.
No file under `umwayi/` imports modal; the Modal client is used only by `deploy/modal_web.py`.
The app reads secrets from the environment, fetches Google's keys, checks sessions on each call, and refuses strangers and non admins on admin routes.
Part 9 (`umwayi/accountadmin.py`) landed in parallel: `dispatch` calls it through `ctx.admin` and imports it lazily only on admin routes, so the routes module loads with part 9 absent and tests inject a fake with the same four names.
Order: after part 9, before the pages.

Checks for part 10:

- Each route calls its part against fakes. No route test touches the network.
- A call without a valid session is refused with 401. An admin route refuses a non admin with 403.
- The app holds no secret and no token. A guard test fails if one appears in the three new files, and fails if any file under `umwayi/` imports modal.

Pure code: the routes against fakes, in `umwayi/accountroutes.py`, tested in `tests/test_muse_try_08_routes.py`. The Modal wiring lives only in `deploy/modal_web.py`.
Owner steps: create the Modal app, attach the Volume, set the Secrets (client id, session key), deploy.

### Part 11: the pages (built)

Part 11 adds the pages: open an account, sign in, start a project, chat, board, map, stories, bible, link a tool, report an issue, and the admin lists.
The pages call parts 1 to 9 through the part 10 routes. They hold no account logic of their own.
Built in `accounts-ui/` (`index.html`, `projects.html`, `project.html`, `tools.html`, `report.html`, `admin.html`, `app.js`, `style.css`), tested with Node's `node --test` in `accounts-ui/tests/` and guarded by `tests/test_muse_try_08_pages.py`.
Order: last, after parts 1 to 10.

Checks for part 11:

- Each page works against fakes for parts 1 to 10. No page test touches the network.
- A user page never shows another user's data. An admin page refuses a non admin.
- The pages hold no secret and no token. A guard test fails if one appears.

Pure code: the pages against fakes.
Owner steps: none beyond part 10. The part 10 run maps these files into `ctx.static`, including the logo file the headers name.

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
- The work folder is derived, not given (part 5). `project_root` builds `<root>/accounts/<uid>/projects/<pid>/work/` from the store root and the list held ids, after the part 3 ownership check, so no user text ever reaches a path. It is created on demand and a link at its place is refused.
- The work helper takes no clock (part 5). Audits need a stamp, so an admin `project_root` read is logged with when None, like the part 4 admin poll read.
- The board reuses the existing state words (part 5). Steps are `goalpacket.STATES` in order, queue rows not yet goals read as `queued` at step 0, and a state outside that list maps to step None instead of a new word.
- Skip and count, never crash and never invent (part 5). An unreadable goal, task, story part, clip or queue row is skipped and counted under `unreadable`. A corrupt tree fails closed because the map cannot be drawn from it, while a missing tree gives the modules only. A link anywhere a task file lives is never followed; the task counts as unreadable.
- Story, video and number read from the records the builders already write (part 5). The story flag parses the status part, the number is its `pr` header, and the video flag checks `videos/pr-<number>.mp4`. Part 6 writes those records; part 5 only reads them.
- Caps for part 5: 500 tasks newest first (open queue rows by row number, then goal tasks by goal and task), 400 nodes. An admin board or map view appends one audit entry per backing read, all with what `get_project`.
- No second store for stories (part 6). The story is the free text of the builder's status part the repo already writes, read with `goaldocs.read_status_part`, and the video flag checks the clip path part 5 reads. The title rule is the part 5 rule, repeated beside it so the story module stays free of private imports.
- A missing story is None, not a refusal (part 6). Only a corrupt or oversize record fails closed, because a task without a story yet is the normal case. The single read fails closed while the list skips unreadable entries, like the part 5 board.
- The bible is built from sorted entries, not from read order (part 6). Both the walk and the section writers sort by goal and task, so a shuffled planting gives the same bytes. The fixed cue list and the 12 line cap keep `Problems solved` deterministic.
- Part 6 takes no clock. The part 3 reads it needs (`get_project`, `current_goal`) run with when None, like the part 4 admin poll read and the part 5 work helper, so an admin bible view is audited and visible to that user.
- Caps for part 6: story text 8 KiB with a fixed cut marker, part file 64 KiB, first line 160 chars, list limit 100, problems 12 lines.
- One tools file per user behind a new store method (part 7). `FileStore.tools_path` validates the id like `project_dir` and returns `<root>/accounts/<uid>/tools.json`. Writes are atomic under the store lock and the file keeps the 64 KiB cap, so the part 1 limits live in one place.
- The secret guard is reused, not copied (part 7). `link` and `verify` call the part 4 `accountchat._check_secret` itself, so no literal secret shape sits in the new module or its test, and a token shaped label, ref, or answered account is refused with the part 4 secret line.
- A failed proof raises one fixed line (part 7). A bad proof, a raising prover, or a bad shape raises `The tool could not be verified.` An unverified record is then unchanged; a verified record whose proof later fails is set back to unverified with its account and stamp cleared.
- The tools audit reuses what `get_user` (part 7). The part 1 audit set stays closed, like the chat reusing `get_project`. Only an admin list of another user's tools is audited; writes stay owner only, so even an admin cannot unlink or verify another user's record.
- The WHOAMI table is pure data (part 7). Each known tool names its whoami URL, the response field that names the account, and the Bearer header style. `other` maps to none, so its proof is always refused. The vercel and neon fields are the most defensible guess, not a checked fact.
- Caps for part 7: 16 records per user, 3 per tool, label 80 chars, `other` name 40 chars, answered account 80 chars, `secret_ref` `[a-z0-9._-]{1,64}`. A duplicate (tool, label) is refused. Five tools times 3 caps the reachable total at 15; the 16 cap guards future tools.
- One reports file per user behind a new store method (part 8). `FileStore.reports_path` validates the id like `project_dir` and returns `<root>/accounts/<uid>/reports.json`. Writes are atomic under the store lock with gapless n rechecked on every read, so a planted line fails closed. A stored report holds no user id and no email; the folder already says whose it is.
- The redaction reuses the part 4 patterns, never copies them (part 8). `redact` runs the compiled part 4 shapes through substitution instead of refusal, then emails, 24 plus runs, `/Users/` and `/home/` paths, and controls. Whitespace collapses and the text cuts at 500 chars. A text that redacts to nothing is refused with its own fixed line before anything is stored.
- The rate stamps live beside the user, not the report (part 8). Ten reports per rolling hour pass, counted in `<root>/accounts/<uid>/report-rate.json` by the passed `now`, like the part 4 chat rate file. A corrupt file fails closed because the limit cannot be checked.
- The admin audit gains one word (part 8). The part 1 audit set stays closed, so `reports` joins it the way `get_project` did in part 3: the smallest accounts.py change beside the new store method. An admin list or handoff appends one entry per user with a listed report, and the named user sees it through `audit_for`.
- The admin list adds the id in memory only (part 8). `my_reports` returns the stored records unchanged with no id field, while `admin_reports` returns each record with the user id attached. No email ever enters a record or a path.
- The queue title comes from the redacted text only (part 8). `hand_off` builds `User report (<kind>): <text cut to fit>`, at most 200 chars with pipes flattened to spaces, calls the injected `queue_add` once, and stores the returned id while flipping the state to `queued`. Only a `new` report passes, so a queued report is never queued twice. A raise or a bad id shape leaves the report `new` with its own fixed line.
- The guard names writers, not readers (part 8). The board and the story read queue rows through `taskqueue.list_rows`, so the guard test strips docstrings and fails only on `queue.md`, `taskqueue.add`, and `queue add` in code plus on any queue file written during a handoff.
- Caps for part 8: report text 500 chars, 200 reports per user, reports file 256 KiB, 10 reports per rolling hour, rate file 64 KiB, title 200 chars. A closed state validates but nothing in this part sets it; part 9 or 10 will own that step.
- The admin definition stays uniform in part 9: stored role admin plus the email in the passed admin list, the part 8 rule. `all_users` checks it before delegating to the part 1 `list_users`, so a stale stored role alone never passes once the owner drops the address.
- One audit entry per user per call (part 9). `all_users` inherits its entries from `list_users`. `all_projects` reads each project file directly instead of an audited read and appends one `get_projects` entry per user after that user's projects read cleanly, so a refused call logs nothing for users it never reached. A corrupt file fails closed for the whole call, because the contract returns plain lists with no `skipped` key.
- The state rule stays in part 3 (part 9). The admin module checks the project shape fail closed and calls `accountprojects._state_of` to derive it, the way part 8 reuses the part 4 secret patterns instead of copying them.
- No accounts.py change for part 9. The store already serves `list`, `get_projects`, `project_dir`, and `append_audit`, so the smallest extension is none at all.
- Caps for part 9: none of its own. It inherits the part 1 file cap, the part 3 project file cap, and the part 8 report caps. `all_reports` keeps the part 8 state filter.
- The routes map by the exception or the line (part 10). `AuthRefused` is 401; an `AccountsError` with a content line (the part 4 secret line, the empty report line, the failed proof line, the failed handoff line) is 400; every other `AccountsError` is 403, because parts 1 to 9 reuse one fixed line for a bad id, another user's data, a path trick, a corrupt file, a full chat, a full project list, and a passed rate window alike. A not-your-project line is therefore 403, not 404. Route level faults (bad JSON, a missing field, a bad path or query value) are 400 with the part 1 line through a separate internal fault, so they never read as forbidden.
- No status 429 in part 10 (part 10). Parts 4 and 8 refuse a passed rate window with the same fixed line as every other refusal, so the routes cannot tell rate from forbidden and map both to 403. 429 stays unmapped until a part gives rate its own line.
- The session cookie is HttpOnly, SameSite Strict, Secure (part 10). Sign in sets it with the path and a one day max age; sign out sets the same cookie expired. The routes read the session only from the Cookie header, never from a query or an authorization header.
- The body cap is 64 KiB (part 10). A longer body is 413 before any JSON parsing. Every path parameter is checked at the route: 16 hex for a pid, `G-` plus 4 digits, `T-` plus 2 digits, digits for n.
- Part 9 arrives through `ctx.admin` (part 10). The routes call the four contract function names on the attribute and import the real module lazily only on admin routes, because part 9 was built in parallel. Tests inject a fake with the same names.
- The chat answer wraps the send result (part 10). `accountchat.send` returns the one stored panel message, while the contract answers `{"messages": [...]}`; the route wraps it in a list. The caller already holds the user message it just sent.
- modal is imported at the top of `deploy/modal_web.py` only (part 10). No file under `umwayi/` imports it, which the new guard test asserts. The repository deploy guard still names the two older Modal files and fails on this third one, because this run may not edit guard tests; the owner updates that guard to three files. The same holds for the two `umwayi/` capability guards: the real `prove` needs `urllib` and the real `queue_add` needs `subprocess`, which only the listed older modules may import, so the owner adds `accountwire.py` to both lists.
- The token env name is a fixed prefix plus the validated ref (part 10). `prove` reads `UMWAYI_TOOL_` plus the uppercased `secret_ref` with `-` and `.` turned to `_`, only after the ref passes the part 7 shape. Unknown tools, missing tokens, non https endpoints, and any failure answer `{"ok": False, "account": None}` without raising and without logging the token.
- The queue writer is one fixed list argv (part 10). `queue_add` runs the queue's own add command with kind task, a 20 second timeout, and no shell, and returns the first `Q-` number the command prints. A failure raises and the part 8 handoff turns it into its own fixed line.
- The panel reply runs one helper turn when an agent is named (part 10, wired on the owner's order). `accountwire.panel_reply_from_env` reads `UMWAYI_PANEL_AGENT`: unset or blank keeps the stub that returns `The panel is not connected yet.` with no goal change; set, it sends one prompt per chat message through the helper path (`shadow._agent_run`). The project name, goal, outline and recent messages go in data blocks carrying a nonce, and a goal is saved only after the user types `agree` (G-0682c, `deploy/chatwire.py`: stored research, a `Sources:` check, a three member vote through the `maingoal` talk code, `main-goal.md` written in the project folder after a backup, and a project with code absorbed first). The tag line only proposes a goal. A failing or empty helper stores the fixed could-not-answer line and changes nothing. Each project keeps a block list of helpers in `agents.json` (part 12, `umwayi/accountagents.py`, routes `GET` and `PUT /api/projects/{pid}/agents`): every helper may see a project by default, since the text sits in one central place, and the user can block some. The panel uses the first helper named in `UMWAYI_PANEL_AGENT` (a comma list) that the project does not block; none left means no helper runs and a fixed line answers. A block file that cannot be read blocks every helper. The multi round tree dialogue of the terminal (`goaltalk.py`) is not reused: a chat turn is one answer. The vote and the verdict of `maingoal` are.
- One escaper and one fetch caller (part 11). Every render function returns a string with each value through `esc()`, and `api()` is the only caller of `fetch`, so the guard test checks one function and one call site instead of every page.
- Pages read routes, never data (part 11). A page only shows what the routes return, so isolation stays in parts 1 to 9 and the page cannot leak another user's data by itself.
- Polling stops when hidden (part 11). The chat polls every 5 seconds while visible and clears its timer on hide, so background tabs make no calls.
- Sign in posts the id token once (part 11). The Google script URL is a constant, the client id comes from a meta tag the server fills, and the repo holds `CLIENT_ID_HERE`, so no secret or token shape ever sits in the pages.
- The self project is the admin's live view of umwayi-os (Q-0806, owner decision 2026-12-17): interactive, live and with private items. It reuses the board and mind map read models over a plain work folder (`accountboard.board_of_root`, `mindmap_of_root`), keeps its chat in the admin's own account folder under a reserved id that is in no project list, and has no route for any owner command. Live on Modal means a thread in the slice publishes one state file every 10 seconds (about 10 seconds old at most); locally the page reads the folder directly. The admin's task requests reach the container through an inbox file the publisher runs, so the web app never runs the queue command itself.

## Open questions

- How is the admin list kept. Owner decision. Today it is the file `admins.txt` in the store root, one lowercase email per line, owner only, read when the app starts. Recommended: keep the file, because part 1 already reads the list the caller passes in, and add a restart note to the owner steps.
- Where do tokens live. Today a user's own tool token reaches the process as the environment value `UMWAYI_TOOL_<REF>`, which comes from a Modal Secret the owner creates, so the owner sees each token and one secret per tool does not scale. The recommended scale answer is to store each token encrypted in the user's own folder on the Volume, with one encryption key in one Modal Secret, and to use the tool's own OAuth consent where it offers one. The cost is that the owner still holds the key. Open for the owner; see the known limit on tool tokens.
- How private is the admin's view. Owner decision. Today the admin lists see the user id, name, role and project counts with no email, and each read is audited; the named user sees those lines. Recommended: keep these fields, show no chat text and no goal text to the admin, and keep audit lines until the owner sets a period (the file now rotates instead of refusing).
- Hosting and the store were answered in part 2. Hosting is Modal (see Hosting above). The store is files on a Modal Volume behind the store interface, Neon later.
- The multi user gaps, and the Linux mechanism chosen for each, are in [the Linux user model](multi-user-linux-model.md).
