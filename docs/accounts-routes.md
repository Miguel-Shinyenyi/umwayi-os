# Accounts: the route contract

## Purpose

This page is the route contract of the accounts module. Parts 9, 10 and 11 were built from it in parallel, and it stays as the spec the admin functions, the routes and the pages are tested against.

## Current state

Three builds read only this file and the parts 1 to 8 modules. If a build needs something this file does not say, it stops and reports. Do not guess.

### Part 9: `umwayi/accountadmin.py` (pure)

Every function takes `store, session_user, admin_emails, now` first. `admin_emails` is the list of lowercase emails the caller read from the owner's file. A non admin is refused with the part 1 fixed line. Every call appends one audit entry per user whose data was read (the part 1 audit set is closed: reuse the words `list_users`, `get_projects`, `reports` that exist). Nothing else is written.

- `all_users(store, session_user, admin_emails, now) -> list` of `{"id", "display_name", "role", "created", "projects": int}`. No email field.
- `all_projects(store, session_user, admin_emails, now) -> list` of `{"uid", "pid", "name", "state"}` for every user.
- `all_reports(store, session_user, admin_emails, now, state=None) -> list`: the part 8 `admin_reports` result.
- `hand_off(store, session_user, admin_emails, report_ref, queue_add)`: the part 8 function, re-exported.

### Part 10: `umwayi/accountroutes.py` (pure) and `deploy/modal_web.py` (the only file that imports modal)

Cross site rule (G-0306). Every POST, PUT and DELETE under `/api/` must carry `Content-Type: application/json` (else 415). If `Sec-Fetch-Site` is present it must be `same-origin` or `none`; if `Origin` is present its host must equal the `Host` header, with a scheme of http or https (else 403). A caller that sends neither header is a non browser caller and is accepted, because a cross site request from a browser always carries one of them; the cookie is also `SameSite=Strict`. Reads are not checked. A passed rate window (chat, reports, sign in attempts) is 429 with the fixed line `accounts.RATE_LIMITED`. Sign in attempts are limited per source (10 in ten minutes). The web entry sets the header `x-umwayi-source` itself from the last `x-forwarded-for` entry or the connection address and replaces any value a client sent.

`accountroutes.dispatch(ctx, method, path, headers, body_bytes, now) -> (status:int, headers:dict, body_bytes)`. `ctx` is an object the wiring builds with: `store`, `admin_emails`, `session_key` (bytes), `client_id`, `google_keys` (callable returning the key list), `panel_reply` (the injected function of part 4), `prove` (the injected proof function of part 7), `queue_add` (part 8), `static` (a mapping path to bytes for the pages). The body and every answer are JSON (`application/json`) except static files. Errors: JSON `{"error": "<the module's fixed line>"}` with 400 (bad input), 401 (no or bad session), 403 (not admin or not yours), 404 (no such route), 405, 413 (body over 64 KiB), 429 (rate). A session is the cookie `session=<token>` (HttpOnly, SameSite=Strict, Secure) made by `accountauth.make_session`; every route except `POST /api/signin` and the static files needs it.

| Method and path | Calls | Body in | Answer |
| --- | --- | --- | --- |
| POST /api/signin | accountauth.verify_id_token, sign_in, make_session | {"id_token"} | {"user": {id, display_name, role}} and Set-Cookie |
| POST /api/signout | none | {} | {} and an expired cookie |
| GET /api/me | accounts.get_user | | {"user": ...} |
| GET /api/audit | accounts.audit_for | | {"entries": [...]} |
| GET /api/projects | accountprojects.list_projects | | {"projects": [...]} |
| POST /api/projects | create_project | {"name"} | {"project": ...} |
| GET /api/projects/{pid} | get_project | | {"project": ...} |
| GET /api/projects/{pid}/outline | project_outline | | {"outline": ...} |
| PUT /api/projects/{pid}/modules | set_modules | {"modules": [...]} | {"project": ...} |
| GET /api/projects/{pid}/agents | get_blocked | | {"blocked": [...], "all_blocked": bool} |
| PUT /api/projects/{pid}/agents | set_blocked | {"blocked": [names]} | {"blocked": [...], "all_blocked": false} |
| GET /api/projects/{pid}/goal | current_goal | | {"goal": ...} |
| PUT /api/projects/{pid}/goal | save_goal | {"text"} | {"version": n} |
| GET /api/projects/{pid}/goal/history | goal_history | | {"versions": [...]} |
| GET /api/projects/{pid}/goal/{n} | goal_at | | {"goal": ...} |
| GET /api/projects/{pid}/chat?after=N | accountchat.history | | {"messages": [...], "last_n": n} |
| POST /api/projects/{pid}/chat | accountchat.send | {"text"} | {"messages": [...]} |
| GET /api/projects/{pid}/board | accountboard.board | | the board |
| GET /api/projects/{pid}/mindmap | accountboard.mindmap | | the map |
| GET /api/projects/{pid}/stories | accountstory.stories | | {"stories": [...]} |
| GET /api/projects/{pid}/stories/{goal}/{task} | accountstory.story | | {"story": ...} |
| GET /api/projects/{pid}/bible | accountstory.bible | | {"bible": "text"} |
| GET /api/projects/{pid}/switches | accountswitches.list_waiting | | {"switches": [{"n", "seat", "from", "to", "kind", "when"}]}: the route switches of your own project that you have not answered (an admin: of any project) |
| POST /api/projects/{pid}/switches/{n}/answer | accountswitches.answer | {"answer": "agree" or "disagree"} | {"ok": true}: one word only, 20 a minute per user; your own project only (an admin: any project, audited) |
| GET /api/tools | accounttools.list_tools | | {"tools": [...]} |
| POST /api/tools | accounttools.link | {"tool","label","secret_ref","name"?} | {"tool": ...} |
| POST /api/tools/verify | accounttools.verify | {"tool","label"} | {"tool": ...} |
| DELETE /api/tools | accounttools.unlink | {"tool","label"} | {} |
| GET /api/reports | accountreports.my_reports | | {"reports": [...]} |
| POST /api/reports | accountreports.report | {"kind","text","project"?} | {"report": ...} |
| GET /api/self/state | selfview.state | | {"self": {...}} (admin only, private items) |
| GET /api/self/board | selfview.board | | the board of the self root (admin only) |
| GET /api/self/mindmap | selfview.mindmap | | the mind map of the self root (admin only) |
| POST /api/self/queue | selfview.add_task | {"title"} | {"task": {title, result, by}} (admin only) |
| GET /api/self/chat | selfview.chat_history | | {"messages": [...], "last_n"} (admin only) |
| POST /api/self/chat | selfview.chat_send | {"text"} | {"messages": [...]} (admin only) |
| GET /api/admin/users | accountadmin.all_users | | {"users": [...]} |
| GET /api/admin/projects | accountadmin.all_projects | | {"projects": [...]} |
| GET /api/admin/reports?state=S | accountadmin.all_reports | | {"reports": [...]} |
| GET /api/admin/switches | accountswitches.list_root | | {"switches": [...]}: the switches of the self project, admin only; empty when no folder is wired |
| POST /api/admin/switches/{n}/answer | accountswitches.answer_root | {"answer": "agree" or "disagree"} | {"ok": true}: admin only, 20 a minute |
| POST /api/admin/reports/{n}/handoff | accountadmin.hand_off | {"uid"} | {"report": ...} |
| GET / and GET /{page}.html and GET /static/{file} | none | | the pages of part 11 from ctx.static |

Rules for the routes: no account logic of their own; every path parameter is checked against `[0-9a-f]{16}` (pid), `G-[0-9]{4}` (goal), `T-[0-9]{2}` (task), digits (n); a route never reads the cookie from anywhere but the header; no route prints a token; the app holds no secret (the client id and the session key come from the environment in `deploy/modal_web.py` only). `modal` is imported only in `deploy/modal_web.py`; a guard test fails if any other file imports it or holds a secret shaped value.

### Part 11: the pages (`accounts-ui/*.html`, `accounts-ui/*.js`, plain files, no build step, no outside library, no network except `fetch` of the routes above)

Pages: `index.html` (sign in with Google through the Google sign-in script URL as a constant, then redirect), `projects.html` (list and start a project), `project.html?pid=` (tabs: goal and chat, board, map, stories, bible), `tools.html` (link and verify tools), `report.html` (report an issue), `admin.html` (the three admin lists, hand off). All logic is in `accounts-ui/app.js` as pure functions `render*(data) -> html string` plus one `api(method, path, body)` that is the only caller of `fetch` and is injected in tests. A page never shows another user's data (it only shows what the routes return), escapes every value it puts in HTML, and holds no secret or token (the Google client id is read from a `<meta name="client-id">` that the server fills from its environment; the repository file holds the word `CLIENT_ID_HERE`). Tests: Node's own `node --test` with a fake `api`, and Python tests that read the files: every `api(` path used in the pages exists in the table above; no `innerHTML` assignment with an unescaped value; no secret shape; no `http://` URL; every page file named above exists.


## The self project (Q-0806)

The admin sees umwayi-os itself as a project that builds itself: `self.html`, linked from `admin.html` only. The six `/api/self/...` rows above serve it. They are admin only: the admin check runs first, so a user who is not the admin gets the one fixed refusal and learns nothing, not even whether the self project is connected. A connected self project not yet read answers 404 with `The self project is not connected.`; a state file that cannot be read answers 503.

The wiring puts two optional fields on `ctx`: `self_root` (a folder, read live; a local run) or `self_state` (the file `selfstate.json` that `deploy/selfstate.py` rewrites every 10 seconds from inside the running slice; the web app cannot read a running container's disk), plus `self_queue_add(title)` (on Modal it appends to an inbox file that the publisher runs, so the answer is `waiting`) and `self_reload()` (a Volume reload). A state file older than 60 seconds reads as `The self build is not running.` with its age, and the last data stays visible. Every successful call is one audit entry with the word `self_view`.

The page can add a queue task (`queue add --kind task --if-not-open`) and talk with the panel. It has no route to approve a goal, mark one merged, stop or run one, answer a queue row, seal the logbook or merge a pull request: those stay in the command line, and a test pins that no such path is routable.

## Decisions log

The route table, the error codes and the page rules above are the decisions. Each is pinned by a test in tests/test_muse_try_08_admin.py, tests/test_muse_try_08_routes.py or tests/test_muse_try_08_pages.py.

## Open questions

The panel reply answers with a fixed stub line until the owner sets `UMWAYI_PANEL_AGENT`. The user's chat text then goes to that helper, so the choice of agent is the owner's.
