# Environment names read by umwayi and deploy

## Purpose

List every `UMWAYI_` environment name that the code under `umwayi/` and `deploy/` reads or sets, with one plain sentence for each: what it does, who sets it and its default. A test (`tests/test_environment_doc.py`) fails when a name found in the code is missing here, so the list cannot drift. Secrets are named in [the Modal page](modal-deploy.md); this page holds only names, never values.

## Current state

Who sets a name: the **driver** (`deploy/driver.py`), the **container** (`deploy/container.py`, for the slice and the driver child), the **owner** (a shell, a Modal Secret or the `switch` command), the **loop** (`umwayi/goalloop.py` and `umwayi/goalrun.py` for their children), or **tests only**. A word `0` or `1` is the only value read unless the sentence says otherwise. A name that ends in an underscore is a prefix: the rest of the name is a key.

### Switches the owner turns

- `UMWAYI_BOOT`: `0` stops the container from starting a first goal by itself. The owner sets it. Default on.
- `UMWAYI_BOOT_PER_DAY`: lowers the starts a day that Boot may make, to a whole number from 0 up to the built in ceiling. The owner sets it. Anything else is ignored.
- `UMWAYI_TEST_MODE`: exactly `1` lifts the daily rate counters only (automatic starts a day, Boot starts a day and its hard stop, main goal asks a day, merge asks per pull request and day, silent vote asks per head and day) to a ceiling of a million, still counts them, and prints one `TEST MODE:` line first in the slice log. Only the manual run sets it (`modal run deploy/modal_projects.py::once --test-mode`); the schedule and the deploy never do. Fix try cap, goal creation rounds, plan cap, scope and guard rules, never-panel table, kill switch, secrets rules and usage-limit marks are unchanged.
- `UMWAYI_READ_RUN`: `1` marks a read only judge run. A run that cannot write then takes the root run lock shared, not exclusive. `deploy/shadow.py` sets it for every judge ask. Default off.
- `UMWAYI_LIMITS_PAUSED`: `1` counts and prints the Boot daily ceiling and does not enforce it. The container sets it from the owner's `limits_paused` switch. Default on while the owner tests.
- `UMWAYI_LIMITS_PAUSED_UNTIL`: the last day of that pause as a date, never more than 14 days after it was set. The container sets it from the switch file. Default none.
- `UMWAYI_SESSION_PROBE`: `1` lets the slice ask each helper for a session probe; `0` or no word is off. The container sets it from the owner's switch.
- `UMWAYI_MODEL_ROWS`: `1` lets the slice spend requests on the model rows check; no word is off. The container sets it from the owner's switch.
- `UMWAYI_SEED_GOAL`: `1` lets the driver place a seeded main goal; no word is off. The container sets it from the owner's switch.
- `UMWAYI_FINISH_MAX_HOURS`: the cap of finish mode in hours (G-0723a, docs/research-g0723a.md). A positive number; no word, zero or a bad value keeps 6. At the cap with items left the run prints the cap line and stops as with STOP.
- `UMWAYI_FINISH_FILE`: set by the driver for each loop: the path of the FINISH flag file in the project home. The loop takes in no new work while the file exists. Not for the owner to set.
- `UMWAYI_SEED_QUEUE`: `1` lets the driver place a seeded queue; no word is off. The container sets it from the owner's switch.
- `UMWAYI_SHARED_SESSIONS`: `1` gives one session per CLI shared by every agent name of it; no word keeps one session for each agent name. The owner sets the switch, the container passes it on.
- `UMWAYI_JUDGE_PROBE`: `1` runs the judge probe in a normal slice; an only-this run runs it without the word. The container sets it from the owner's switch flag.
- `UMWAYI_ACP_PROBE`: `0` stops the ACP probe (session load of OpenCode) in an only-this run. Default on there.
- `UMWAYI_NEEDS_YOU_PANEL`: `0` sends every wait on the needs you list to the owner; `1` always lets the panel answer first. The container sets it for the driver child. Default on.
- `UMWAYI_GUARD_ASK`: `0` stops the loop asking the panel before the owner about a protected file. The owner or a test sets it. Default on.
- `UMWAYI_ADMIN_OWNER`: names the admin owner; only a project whose owner is that admin is treated as the admin's. The owner sets it in the accounts Secret. Fails closed when it is missing.
- `UMWAYI_CLI_`: the key is a CLI name, for example `UMWAYI_CLI_<NAME>` (the two Bedrock harness switches are `UMWAYI_CLI_BEDROCK_OPENCODE` and `UMWAYI_CLI_BEDROCK_AIDER`); the word `0` or `1` switches that CLI off or on (G-0559, owner order 2026-12-24: the two Bedrock harness switches are on by default, so `0` turns one off; the one line that turns both off is `python3 -m deploy.container cli PROJECT disable bedrock-harnesses`, G-0565). The owner sets it, and a slice passes the word to its driver. Default per CLI, in `umwayi/clienable.py`.
- `UMWAYI_CLI_BEDROCK_JUDGES`: the owner switch `bedrock-judges` (n56, Q-1977): `1` lets the read only Bedrock OpenCode rows sit as judges (allowed model families, output price at most US$2.50 per 1M, credits above the 5 percent stop, route not paused). OFF by default; the owner turns it on with `python3 -m deploy.container cli self enable bedrock-judges` (flag file `SWITCH_CLI_BEDROCK_JUDGES`); the code never turns it on. Read in `umwayi/clienable.py`.
- `UMWAYI_CLI_MUSE`: the CLI switch word of the Muse CLI, one case of `UMWAYI_CLI_`. The slice exports `0` from the owner's flag file when the owner switched Muse off; the skip line names it (G-0686d, R1-08).
- `UMWAYI_LOOP`: set by the project driver for each loop child (G-0564): the loop's name (`build-1`, `build-2`, `build-3`, `plan-1`, or `loop-N`), printed at its start and at the end of each task start line. No other code reads it.
- `UMWAYI_BEDROCK_PROXY_URL` and `UMWAYI_BEDROCK_PROXY_TOKEN`: set by the container for the driver while a Bedrock harness is on (G-0560): the local address of the credential proxy and its local token. `UMWAYI_PROXY_TOKEN` is the same token as the harness sees it, with dummy AWS words. None is an AWS secret. See `docs/bedrock-harnesses.md`.
- `UMWAYI_BEDROCK_TOKENS_FILE`: set by the container for the driver beside the proxy words (G-0687e): the path of the file in which the proxy writes the token total of each run word (`{"RUN": [input, output]}`, no secret). The run reads it to measure its spend.
- `UMWAYI_PROBE`: `0` or `1` turns the slice's probe of signed in route CLIs off or on. Default on inside a Modal container and off elsewhere.
- `UMWAYI_HOP_TIMEOUT_S`: seconds a vote worker waits for the main thread to take a logbook write (1 to 3600, default 60). After it the worker gets `logbook hop timed out after N s (the main thread was busy)` and the vote is not counted. G-0714e, `deploy/votepool.py`.
- `UMWAYI_PRUNE`: `0` turns off the automatic housekeeping of `deploy/prune.py` (old session files, snapshots beyond 3, old outside patches, docker leftovers). Default on. G-0714e.
- `UMWAYI_PRUNE_SESSION_DAYS`: age in days of a session store file that is removed (default 30). G-0714e.
- `UMWAYI_PRUNE_PATCH_DAYS`: age in days of an outside patch that is removed (default 14). G-0714e.
- `UMWAYI_PRUNE_CRASH_DAYS`: age in days of a saved crash file in `.umwayi/crashes` that is removed (default 30). G-0720a.
- `UMWAYI_VOTE_PARALLEL`: how many asks of one panel pass are voted at the same time (1 to 4, default 2; `1` is the old one after the other). G-0696b, `deploy/votepool.py`.
- `UMWAYI_ROOTSTATE_SNAPSHOT`: `0` makes every `rootstate.read` parse the goal, task and logbook files again. Default on: a read is kept while no file it reads has changed (stat data, files changed in the last 2 s never trusted). Q-1800, `deploy/rootstate.py`.
- `UMWAYI_JUDGE_PRIMER`: `0` turns the judge primer off. The owner or a test sets it. Default on.
- `UMWAYI_STANDBY_JUDGE`: `0` turns off the standby judge seat (Q-1933): a helper held back from the builder draw while a plan or pull request needs judges. Default on.

### Set by the container for the driver child

- `UMWAYI_ALL_HELPERS`: `1` lets the role pools take every eligible helper; `0` keeps the owner's list. The container sets `1` unless the word is `0`.
- `UMWAYI_POOL`: `0` turns the elastic agent pool off (G-0715l). The container sets `1` unless the word is `0`; the driver runs one pool pass a slice only with `1`.
- `UMWAYI_POOL_SIZE`: the floor of drawable agents per role, default 6 (1 to 12). `UMWAYI_POOL_SIZE_BUILDER`, `_TESTER`, `_GUIDE` and `_JUDGE` set one role.
- `UMWAYI_POOL_MAX`: the most pool agents in one project, default 12.
- `UMWAYI_POOL_IDLE`: the idle slices before a pool agent is discarded, default 3.
- `UMWAYI_POOL_PER_SLICE`: the most spin ups in one slice, default 2 (the most it can be). One discard a slice, fixed.
- `UMWAYI_PIN_MODELS`: `1` makes Claude Code and Muse runs use the agent's own model pin. The container sets `1` unless the word is `0`.
- `UMWAYI_CLAIM`: `1` makes a goal claim itself on the remote before it starts. The container and the driver set it. Default off elsewhere.
- `UMWAYI_CLAIM_ENCRYPT`: `1` adds a private note, encrypted with git-crypt, to the claim. Default off.
- `UMWAYI_QUEUE_SIDE`: the side letter for new queue rows and goals; `M` on Modal. The container and the driver set it. Unset on the Mac.
- `UMWAYI_SEATS`: `1` seats the builders and lets a busy role redirect to another helper. The driver and the container set it. Unset: a builder starts as it always did.
- `UMWAYI_COOPERATIVE_CONTAINER`: `1` marks a slice of the admin's project that runs cooperatively on Linux. The container sets it for that project only.
- `UMWAYI_SIGNIN_STATES`: names and booleans only (for example `claude=1,codex=0`, or `-`). The container sets it, only when probing is on, to hand the early sign in states to the driver; the driver then checks every working CLI by one real probe after the seed step and marks a CLI that is not signed in.
- `UMWAYI_NOTIFY_REPLY_TOPIC`: the ntfy topic the owner answers a sign in notice on (`done` or `skip`, optional helper name). The value is a secret and is never printed. Unset: no reply is read. The owner sets it; it may equal `NTFY_TOPIC`.
- `UMWAYI_NOTIFY_STATE`: a file path. The driver sets it so the panel step and the needs-you notice share one store of what was already sent, so a plan or queue row is named once per state.
- `UMWAYI_WARM_OPENCODE`: `1` makes the driver warm each OpenCode agent's database after the seed step. The container sets it unless `UMWAYI_OPENCODE_OWN_DB` is `0`.
- `UMWAYI_OPENCODE_OWN_DB`: `0` turns off each OpenCode agent's own database and its warm up. The owner sets it. Default on.
- `UMWAYI_HELPER_VERSIONS`: the installed helper versions as one plain line. The container sets it and the driver writes it to the logbook.
- `UMWAYI_HELPER_PIN`: the helper version pin the container read, or `none`. The container sets it; the driver writes it to the logbook.
- `UMWAYI_SPENT_SESSION`: a number, the session turns this slice measured. The container sets it; the driver prints the line.
- `UMWAYI_SPENT_ROWS`: a number, the model rows requests this slice measured. The container sets it; the driver prints the line.
- `UMWAYI_PROJECT`: the project's name, the key of its helper sessions. The deploy may set it. Default a hash of the real path of the root.
- `UMWAYI_PROJECT_KIND`: the project kind, for example `hackathon`. The driver sets it. A hackathon project with no blocklist pushes nothing.
- `UMWAYI_GUIDES`: guide agent names with commas between them, from the project's `guides`. The driver sets it; a name from outside is removed.
- `UMWAYI_PANEL`: panel agent names with commas between them, read with `UMWAYI_GUIDES` by main goal creation. The owner or the driver sets it. Default none.
- `UMWAYI_LANE`: `plan` or `build`. The driver names the lane of a loop for a project with `lanes`. Any other word means one loop does both.
- `UMWAYI_LOOP_LEFT_S`: the seconds left before the loop's deadline when it starts. The driver sets it. A loop started by hand has none.
- `UMWAYI_PROXY_CAPS`: the Bedrock proxy call caps as text, for example `150 calls a run, 600 a slice`. The driver sets it from `deploy/bedrockproxy.py`; the loop prints it in the slice limits line. Without it the line says the caps are not named.
- `UMWAYI_PROJECTS`: a path to the projects file, used when no `--projects` flag is given. The owner sets it. Default the repo's own file.

### Set by the loop for its children

- `UMWAYI_RUN_ROLE`: the role (`guide`, `builder`, `tester` or another role word of 3 to 16 lower case letters) of the panel that a caller names when it starts `agent run`; `agents.py` writes it on the reserve entry as `; role NAME` (G-0706d, E37-24). The caller sets it. Default none.
- `UMWAYI_ROW`: the platforms a busy role may go to, comma separated. The loop sets it at each helper start and removes it when there is none.
- `UMWAYI_WORK_READER`: `1` starts a helper as a reader of the worktree lock. The loop sets it for helpers that only read.
- `UMWAYI_FINAL_LOOK`: `1` marks the final look run in a log and for a test double. Nothing in umwayi reads it.
- `UMWAYI_RUN`: the run id of an `agent run` or chat. umwayi makes the id and replaces any value from outside.
- `UMWAYI_SUPERVISED_RUN`: `ID:ROOT`, the run id the goal supervisor gives the `agent run` it starts, for its budget reservation. An id for another root is not used.
- `UMWAYI_MAX_READY_PLANS`: a whole number of 1 or more changes how many plans the plan lane keeps ready. The owner or a test sets it. Default 3.
- `UMWAYI_SCRIBE`: `0` turns off the note a builder's task writes of the files it changed. Default on.
- `UMWAYI_SNAPSHOT_EVERY_MIN`: minutes between the snapshots of a running slice (`deploy/container.py`, G-0724e). A fraction is allowed; not a number or not above zero gives the default. The owner sets it. Default 10.
- `UMWAYI_RESTARTED`: `1` in the driver's environment when the container before this slice was stopped inside its slice (a preemption; `deploy/container.py`, H04). Set by the container, never by the owner. The ask clock line then says that a restart redid the slice.
- `UMWAYI_SESSIONS`: `0` turns every helper session off. Tests use it. Default on.
- `UMWAYI_REVIEW_BESIDE`: `0` runs the guide's check after the tester, not beside it. The owner sets it. Default beside.
- `UMWAYI_ORIENT`: `0` adds nothing to any helper prompt. Tests use it. Default on.
- `UMWAYI_TASK_SLICE_CAP`: characters of the code map slice (purpose, imports, imported_by of the files a task names) in a builder prompt (G-0416, `umwayi/orient.py`). `0` turns the slice off. Default 3000.
- `UMWAYI_PRIOR_ART`: `0` turns off the plan check of prior art. Tests use it. Default on.
- `UMWAYI_STANDIN_FLOW`: `0` turns off the driver's shadow flow (the stand-in main goal talk and the grow pass in a thread; G-0672q). Default on, for a project that names a panel of three and a guide.
- `UMWAYI_NEARBY_TESTS`: `0` turns off the nearby test run after the builder step (G-0714a, `umwayi/nearby.py`). Default on.
- `UMWAYI_NEARBY_SECONDS`: the time cap of one nearby run, 30 to 3600 seconds. Default 900. The modules run in batches of 12, one process after the other, inside this cap (G-0716v).
- `UMWAYI_NEARBY_MODULES`: the most test modules of one nearby run, ranked by relevance, 12 to 200 (G-0716v, `umwayi/nearby.py`). Default 40.
- `UMWAYI_RESEARCH`: `0` turns off the research check (`Sources:` line, research step, research block). Tests use it. Default on.
- `UMWAYI_LOGIN_REFUSED`: a list such as `agy=symlink,grok=too_many`. The container sets it after the login copy so the driver child knows which helpers had their login files refused, and says a copy fault instead of `not signed in`.
- `UMWAYI_SLICE_ID`: one id the driver sets in the environment of its children (the loops and the review lane). `umwayi/saidmemo.py` keys its shared memory by it, so every lane reads the same memory. Unset: the parent process id.
- `UMWAYI_SLICE_SECONDS`: the slice length in seconds, set by the driver in the environment of its loops. `umwayi/gapfeed.py` (`row_slice_seconds`) reads it to park a gap row after two slices. Unset: the default slice.
- `UMWAYI_COPILOT_CHECK`: `ok` or `fail`. The container sets it after the one `copilot -p hi --no-auto-update` check of the slice (`fail` for any exit but 0, a timeout included). The container sign in probe and the driver probe read it, so the check line and the sign in verdict agree. Unset: the probe runs by itself.
- `UMWAYI_LOG_TAG`: the project id the container sets in its own environment, so the credential proxy (a child of the container) prints `[tag]` in its lines like every other line of the slice (G-0686e). Unset: the proxy line has the time and no tag.
- `UMWAYI_SIGNIN_SAID`: `1` when the container's early sign in pass said its lines, `0` when it waited for the seed step. The driver reads it so the lines are said once. Unset: the driver says them.
- `UMWAYI_TESTER_SHELL`: the project's test command, set by `umwayi/goalrun.py` in the environment of a tester child only (removed for every other role). `umwayi/routeplatform.py` lets a read-only Copilot tester run exactly that command (`--allow-tool=shell(CMD)`) and keeps writes denied. A value with `; | & $ ( ) ' "` or an empty value is ignored and the tester keeps its shell denied.

### Secrets, paths and the web part

- `UMWAYI_BLOCKLIST`: names that must never be pushed, one per line. The owner sets it from the `umwayi-blocklist` Secret. It is never written to the repo.
- `UMWAYI_TOOL_`: the prefix of a secret a tool account needs; the rest is the upper case secret name. The accounts code builds the name; the owner supplies the value.
- `UMWAYI_GOOGLE_CLIENT_ID`: the Google OAuth client id the sign in page verifies against. The owner sets it in the `umwayi-accounts` Secret.
- `UMWAYI_SESSION_KEY`: the random key that signs sessions on the sign in routes. The owner sets it in the `umwayi-accounts` Secret.
- `UMWAYI_PANEL_AGENT`: one helper name, or a comma separated list in order of choice, that answers the user's chat on the web page. Unset: a fixed stub line.
- `UMWAYI_PANEL_ROOT`: the folder the panel helper runs from. Default the current folder.
- `UMWAYI_SELF_STATE`: the path of the self build state file the page reads. Default `selfstate.json` in the mounted self state folder.
- `UMWAYI_SELF_STATE_DIR`: a folder; when set, a thread publishes the self build's live state there. The owner sets it on the self project's slice only.
- `UMWAYI_SELF_ROOT`: a work folder the page reads live. Local runs only; unset on Modal.
- `UMWAYI_TELEMETRY_CAPTURE`: a path for the owner's one capture of a real telemetry export, names and shapes only. Default none.

## Decisions log

| Date | Decision | Why |
|------|----------|-----|
| 2026-12-23 | The list lives in this page, not in `docs/modal-deploy.md` | That page is at the line limit. A test keeps this list whole (Q-1233, G-0529). |

## Open questions

- None. A name added to the code needs a line here in the same pull request, or the test fails.
