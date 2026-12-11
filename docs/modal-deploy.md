# umwayi-os on Modal: tests on a Linux container first

## Purpose

The owner asked (G-0170) to run umwayi-os on Modal, test it and record it, as the first step toward long goals that run in the cloud while the owner is away (the auto mode design, S3 of G-0149). This page says what is built, how the owner runs it, and what is not proven. `deploy/modal_app.py` is outside the `umwayi` package: the core stays standard library only, and only this file imports `modal`.

## Current state

### What is built

- `deploy/modal_app.py`: one Modal function that runs a fixed test suite in one Linux container (Debian slim, Python 3.12, git), one CPU, 2 GiB, a 30 minute timeout, and no secret attached. It is started with `modal run`, never deployed, so nothing keeps running after a run ends.
- Three suites, a fixed list: `smoke` (a few fast modules), `goal` (the goal suite: the supervisor end to end with fake helpers, no model), `landlock` (the Landlock tests: does this kernel offer it).
- Each run writes one small result (suite, exit code, the unittest summary line, the kernel release, the time) to the Modal Volume `umwayi-os-root` under `results/`, and prints it. No test output beyond the summary is kept.
- `tests/test_modal_app.py` reads the file as source, because CI has no `modal` package: the suites are fixed and exist, the timeout is at most 30 minutes, no secret or key name appears, it is never deployed, and `.git`, `.umwayi` and `memory/private` are not shipped.

### How the owner runs it

1. Once, on the Mac: `python3 -m pip install modal`, then `python3 -m modal setup` (a browser sign-in). Claude Code never types or reads the token.
2. From the umwayi-os folder, in order, each recorded:
   - `modal run deploy/modal_app.py --suite smoke`
   - `modal run deploy/modal_app.py --suite goal`
   - `modal run deploy/modal_app.py --suite landlock`
3. Each prints one line: `suite NAME: exit N, Ran N tests in Ns OK, kernel RELEASE`.

### Projects that run by themselves (G-0256)

The aim: umwayi-os runs away from the laptop, several independent projects side by side, and reaches the owner only when a person is needed or work is done. Nothing below runs until the owner sets `enabled` for a project and deploys.

| File | What it does | Test |
| --- | --- | --- |
| `deploy/projects.json`, `deploy/projects.py` | The projects: id, kind (`self` or `hackathon`), public repo, branch prefix, Volume, queue file, daily cap in UU, schedule, enabled. A hackathon project needs an open source licence, and its repo is asked about once without a token (a 200 is the proof that it is public). | `tests/test_deploy_projects.py` |
| `deploy/driver.py` | The starter outside the goal system: one slice of `umwayi goal loop all` for one project. Starts the loop again after its restart exit, asks it to drain before the slice ends, stops at the daily cap and at the stop flag. | `tests/test_deploy_driver.py` |
| `deploy/notify.py`, `deploy/rootstate.py` | Messages over ntfy: needs owner, budget, done, kill, each once, and one digest a day. Ids and counts only. | `tests/test_deploy_notify.py` |
| `deploy/safety.py` | The pre-push hook: a push that holds an entry of the owner's blocklist is refused with a count, never the word. | `tests/test_deploy_safety.py` |
| `deploy/snapshot.py` | Numbered, checked snapshots of a project's home on its Volume, a lease and the owner's stop flag. | `tests/test_deploy_snapshot.py` |
| `deploy/container.py` | The steps of one container around the driver, as root. | `tests/test_deploy_container.py` |
| `deploy/modal_projects.py` | The Modal app: one function, one Volume and one schedule per project. Names four Secrets, reads none. | `tests/test_modal_projects.py` (as source) |

**The Linux ideas this copies** (the owner's design reminder, 2026-12-11):

| Linux idea | The part here | What is copied | What is not |
| --- | --- | --- | --- |
| Users and homes | A project is the user `umwayi-ID` with its home at mode 0700 and its own clone and umwayi root inside it | No project reads another's files; the tool is installed once and read by all | Groups and quotas per user; the admin project has no special rights yet |
| A service supervisor (init) | `deploy/driver.py` starts the loop, starts it again when it asks, ends it in order | Restart on a known exit, a bounded number of times; a drain before the time is up | No restart on a crash inside a slice: the next slice is the restart |
| Process ids and reaping | Each helper run has a run id (PR 361); a run inside a run names its parent; a task whose supervisor died is marked lost and gets a queue row | Every run is accounted to one owner; nothing that died is forgotten | A lost task is planned again by a person or the planner, not resumed in place |
| Signals | SIGUSR1 asks the loop to end after the work in hand; SIGTERM then SIGKILL only at the end of the slice | A polite signal before a hard one | |
| Resource limits (cgroups) | A daily cap in UU per project, read from the project's own budget ledger; spend is reserved before it happens | A cap per owner of the work | CPU and memory are Modal's limits, not counted in UU |
| Locks freed by the kernel | The working files are on the container's disk, so `flock` behaves as on any Linux and a dead holder holds nothing | Locks never outlive their holder | The Volume is not a lock: two containers are kept apart by a lease only |
| A lease with an end | `snapshot.take_lease`: a container's claim on a project runs out by itself | Dead is told from slow by a time limit | Two containers that look at the same moment can both get it |
| Write a new file, then rename | Snapshots, the lease, the notifier's state and the hook are all written this way | A kill in the middle leaves the old file whole | |
| A database checkpoint and its log | A snapshot is a checkpoint; the logbook inside it is the log the next loop recovers from | Restore takes the newest snapshot whose checksum matches, else the one before | No log shipping between snapshots: work since the last snapshot of a killed container is redone |
| Sequence numbers and duplicates (TCP) | Snapshots are numbered; a message has a key and is sent once | A repeat does no harm | |
| Flow control and retry (TCP) | A helper at its usage limit is paused and started again; a message that failed is tried at the next look | Wait, then send again, a bounded number of times | No backoff that grows |

**What only the owner does.**

1. Creates four Modal Secrets. This repo holds only their names and the names of the variables they set:
   - `umwayi-github` sets `GH_TOKEN`: a fine grained token for the project's public repo (contents and pull requests).
   - `umwayi-ntfy` sets `NTFY_TOPIC`: a random topic name of at least 16 letters and digits. Subscribe to it in the ntfy app.
   - `umwayi-blocklist` sets `UMWAYI_BLOCKLIST`: names that must never be pushed, one per line.
   - `umwayi-helper` sets the sign-in variable of the AI helper that the project's `agents.yaml` names.
2. Runs `modal run deploy/modal_projects.py::probe` and reads the facts it prints (see Q-m3).
3. Sets `"enabled": true` for a project in `deploy/projects.json` through a pull request, then `modal deploy deploy/modal_projects.py`.
4. Starts and approves the first goal of a project in a shell of its container: plans are still approved by a person at a terminal.
5. Stops a project: `modal run deploy/modal_projects.py::flag --project ID`. The loop ends after the work in hand and no slice starts until `--no-stop`.

### Not built, not proven

- **No real run on Modal yet.** `deploy/modal_projects.py` was never imported by a real `modal`: the names of its options are from Modal's documents and may need a change at the first run.
- **No AI helper in the image.** A helper must be installed and signed in headless in the container. Until one is, a slice ends with what the loop says when a helper cannot start.
- **A task cut by a dying container is not resumed.** It is marked lost and gets a queue row; its branch and worktree stay in the snapshot only if one was written after it.
- **Landlock on Modal.** Modal containers run under gVisor, which may not offer Landlock; the `landlock` suite finds out. Nothing here is called enforced or confined.
- **The spend.** umwayi's budget governor counts UU of the AI helpers. It does not count what Modal charges for the containers.
- **Weeks of unattended running** are not shown by any test here.
- **A hackathon project.** The lane is the same code with kind `hackathon` (the licence, the public check, the blocklist that must be there). No such project is in the projects file.

## Decisions log

- 2026-12-08 (owner, G-0170): deploy umwayi-os on Modal, test it and record it; `modal run` only, no standing deploy; the owner signs in once and the builder never handles a token.
- 2026-12-08 (this page): steps 1 to 3 (smoke, the goal suite with fake helpers, Landlock) are built as one file with a fixed list of suites; the real goal is a later owner stop.

- 2026-12-11 (owner, G-0256): built as one pull request outside the goal loop, because the runner the loop would need did not exist. Projects are Linux users. Secrets are created by the owner and named here only. The working files stay on the container's disk and the Volume holds snapshots, which answers Q-m1.
- 2026-12-11 (owner): the goal loop keeps its rule of starting no process. The starter is `deploy/driver.py`, outside the goal system.

## Open questions

- **Q-m1.** For the real goal, does the whole root live on the Volume, or is it cloned fresh from GitHub each run? Recommendation: on the Volume, because the logbook and the worktrees are the state a restart needs.
- **Q-m2.** If Landlock is missing on Modal, which confinement there? Recommendation: bubblewrap if the container allows it; otherwise say cooperative and run only public goals.
- **Q-m3.** `probe` reports whether `useradd` and `runuser` work in the container, whether `flock` works on its disk and on a Volume, and whether a Volume keeps a file's owner and mode. If `useradd` fails, projects cannot be separate users there and the design needs the owner's word.
- **Q-m4.** Which AI helper signs in headless on Modal, and with which variable? Recommendation: try the one the self project already uses, with one small goal capped at about 300 UU.
