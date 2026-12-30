# Seed and sync between your machine and Modal

## Purpose

Record how the personal root files reach a project on Modal (built) and how both copies could stay in step (a design, waiting for a decision).

## Current state

**DESIGN, NOT BUILT** for the sync. The seed step (one way, machine to Modal, once) is built: `deploy/seed.py`, `docs/umwayi-seed.sh`, and `docs/onboard-existing-project.md`. This page records how it works, and proposes the two way sync for the owner to decide on.

## The decision behind it (owner, 2026-12-18)

The personal root files are data. They stay out of git. They go to Modal through the terminal. Both copies stay and sync.

## The seed, as built

Like `/etc/skel`, which fills a new user's home with defaults once and never overwrites what the user has:

1. Your machine: `bash docs/umwayi-seed.sh --project ID --root DIR --go` puts the personal files into `/seed/` on the project's Volume with `modal volume put`.
2. Slice start (`deploy/container.py run_slice`), after the home is restored and the user exists: `seed.apply` copies `/seed/` into `<home>/.seed/`, owned by the project's user, modes 0700 and 0600, and writes a note in the home. n59 (the marker `/seed/.applied`, a count only): the Volume marker `.applied` (and the drop of `.again`) comes at the next start, only when the home was restored from a snapshot whose note `<home>/.seed-pending` says the files were placed. A restored home without that note stages again. A warm container (home not wiped) commits the same way when the newest snapshot of the Volume is whole and holds the note; if the last end snapshot failed it stages nothing and tries again at the next start.
3. The driver's `prepare` (`deploy/driver.py`), after the clone: `seed.place` copies each staged file that is absent from the root into the root, adds the names to the root's `.git/info/exclude`, and removes the staging.

Why two steps: the driver clones into `<home>/root` only when `root/.git` is absent, and a clone into a folder that already holds files fails. So the files wait in `.seed` until the clone has made the root.

After the seed, each helper in use gets the overall context and the code map once in its one session: see [helper orientation](helper-orientation.md).

Failure behaviour: a seed that cannot be staged or placed prints one line and the slice goes on. A root that does not exist yet keeps the staging for the next start.

### What the state copy leaves out by name (G-0328 point 6)

With `--with-state`, a file or folder of the state folder is left out and counted when one of its WORD PARTS is `token`, `auth`,
`secret`, `key`, `credential`, `password`, `passwd` or `oauth`, the plural of one, or a run of them such as `authtoken` or `apikey`. The
parts are split at dots, hyphens, underscores, digits and camel case, so `api_key.txt`, `AuthToken.txt` and `credentials.json` are
left out, and `monkey.md`, `author.md`, `keyboard.md` and `turkey.md` are copied: `key` and `auth` are only part of a longer word
there. A harmless file that really is named `key.md` is still left out, which is the safe side.

## Who can read the project Volume

The seed lives in `/seed/` on the project's own Volume, so the question is who can read that Volume. This follows the rules of `docs/multi-user-linux-model.md`: a home is a user's, and a slice sees only its owner's files.

- **The project's own container.** `deploy/modal_projects.py` (line 105) mounts a project's Volume, `volumes[project.id]`, into that project's function only, with the login Volume read only. A project's function never mounts another project's Volume. I verified this by reading the code.
- **Another user's project.** It never mounts this Volume, because its function mounts its own. This holds while every project has its own Volume and its own function, which is how `_make` builds them.
- **The owner's own commands.** `modal volume put` and `modal volume ls` use the token in the owner's `~/.modal.toml`, so they reach whatever that Modal workspace admits.
- **Workspace members.** A Modal Volume is an object of the Modal workspace. Anyone the workspace admits can read it with the Modal tools; the code cannot narrow that. Who the workspace admits is a setting of the Modal account, and I did not and could not read it from here. With one owner this is the owner. It is a limit once a second person joins the workspace, and it is the same limit that `docs/multi-user-linux-model.md` lists for the login Volume (Q-0864).
- **Two owner functions mount every project's Volume.** `set_flag` and `shell_project` mount all of them (lines 143 and 160), and `shell_project` has the Secrets too. They are the owner's own terminal and flag tools. They are fine with one owner. With a second user's project they would show that user's Volume to the owner's shell, and they must change to take one project before that happens. `python3 -m deploy.projects check` now refuses a file with more than one distinct `owner` (`deploy.projects.single_owner`, G-0330 point 4), so the second owner cannot be added by accident before the two functions are scoped.

Do not seed employer or customer data. The seed holds the queue, the logbook, the memory folder and three whole files; the dry run of `docs/umwayi-seed.sh` lists every file name and size before anything is copied.

## The sync, proposed

The problem: the queue and the logbook change on both sides. Modal appends rows and log lines while a slice runs. You add tasks, answer questions and edit `main-goal.md` on your machine. Three ways are known from systems that already solve this.

### A. One primary, one standby, with a lease (Postgres)

At any time one side is the primary and takes writes. The other is a standby that only receives. A lease says which is which, and a standby takes over only when the lease is free or expired. `deploy/snapshot.py` already has `take_lease`, `release` and `stop_asked` for the slice itself.

- Good: no merge, no conflict. Simple to reason about. It matches how a slice already holds a lease.
- Bad: you cannot add a task while Modal is the primary unless the machine hands the write to Modal through a channel. A person who edits offline loses the edit or must wait.
- Failure cases: a lease that is never released (needs an expiry), both sides think they are primary after a network split (needs a fencing number written into every file).

### B. Append only rows with distinct id ranges, last writer wins for the rest (a grow only set plus a register)

The queue is rows. A new row gets an id from a range owned by its side (your machine: `Q-0xxx`; Modal: a second range). A row is never rewritten in place; a change is a new line that names the row. The merge of two copies is the union of the rows, and for one field of one row the later stamp wins. Logbook lines are appended with the side's name, so the union is the sum.

- Good: both sides write at any time. No lease. The merge is the same code on both sides.
- Bad: needs the queue to carry stamps and a side name. `main-goal.md`, `agents.yaml` and `autonomy.yaml` are whole files, not rows, so they need a separate rule (below).
- Failure cases: clocks that disagree (use a counter per side, not wall time), a row edited on both sides in the same second (the tie breaks by side name, and the loser is kept in the log).

### C. Copy files (rsync)

Copy newer files in each direction.

- Good: nothing to build but the command. `modal volume get` and `put` do it.
- Bad: two edits of one file make the later copy overwrite the earlier one without a word. For an append only queue and a logbook that is data loss.
- Failure cases: all of the above, silently.

### Recommendation

Use **B for the queue and the logbook**, and **A for the three whole files** (`main-goal.md`, `agents.yaml`, `autonomy.yaml`): your machine is the primary for them, Modal receives them, and Modal never writes them. Do not use C except for the first copy, which is the seed.

This was a recommendation and the owner said yes on 2026-12-18. It was written before anything was built, because it changes how the queue file is written (stamps and a side name), and the queue file is the owner's.

## Not verified

None of the seed has run on Modal. The tests use fake folders and a fake `modal` program. A real first slice with a seed is the check, and the sync has no check because it has no code.

## Decisions log

- 2026-12-18, owner: the files are personal and stay out of git. They are copied to Modal through the terminal. A seed and migrate step is added. Both copies stay and sync.
- 2026-12-18, built: the seed (one way, once, never overwriting).
- 2026-12-18, owner (chat): yes to all four recommendations. The shape is B for the queue and the logbook, A for the three whole files (`main-goal.md`, `agents.yaml`, `autonomy.yaml`). A task added on the machine during a slice is picked up by the next slice. Modal never writes the three whole files; they are edited on the machine. The machine pulls the Modal copy only when the owner asks at first, and after each slice once that is proven.
- 2026-12-19, owner said yes (G-0347): rule A is built for a repeat seed. A seed staged with the `.again` marker REPLACES `main-goal.md`, `agents.yaml` and `autonomy.yaml` in the root (the owner's machine is the primary), written under a temporary name and then renamed, never through a link. Every other file stays skip if it exists. A first seed overwrites nothing. Cause: a stale `agents.yaml` from the 2026-12-18 seed stayed on Modal for ever and the first goal start failed on it (unconfirmed until the owner runs `agent validate` there).
- 2026-12-19, confirmed on Modal with `agent validate` (G-0347): the seeded `agents.yaml` names a folder of the owner's machine in every `workdir:`, which does not exist in the container, so all agents failed the check "workdir must be an existing folder" and the first goal could not start. The seed now rewrites each `workdir:` that is an absolute path missing in the container to `<home>/agentwork` and makes that folder (0700), whenever it places or replaces `agents.yaml`. A workdir that exists is left alone, no other line changes, and a link or a file where the folder should be refuses the rewrite. The report line shows `workdirs rewritten N` when N is above 0 (`python3 -m deploy.seed` output in the slice log).
- 2026-12-19, owner said yes (G-0351): the range of rule B is a side letter. The owner's machine numbers its rows `Q-0969`; a container sets `UMWAYI_QUEUE_SIDE=M` (a word, set by `deploy/container.py` and the driver) and numbers its rows `Q-M0969` from its own counter, so the two can never collide. Rows that came through the seed keep their ids. A Modal row made before this change and numbered `Q-NNNN` stays as it is.
- Status: the sync is decided and NOT BUILT. It is the task Q-0884.

## Open questions

None open. The four questions were answered on 2026-12-18 (see the decisions log).
- 2026-12-19 (G-0350a): `rules.yaml` and `units.yaml` are TRACKED in the repo, with a generic copy the clone already has, and the owner's live copies differ (the rules that let the goal agents start; the open budget). So the seed carries both, and a staged copy REPLACES the generic one on any seed, not only on `.again`. In the placed `rules.yaml`, each `cwd__prefix`, `path__prefix` and `input_path__prefix` that names a worktree root of another machine becomes this root's worktree root (the root's real path plus `-worktrees`). The driver then runs `git update-index --skip-worktree` on each replaced file (as on the owner's machine), so the root stays a clean fast forward. The seed line adds `rule paths rewritten N` and `hidden from git N`. `guidance.yaml`, `credits.yaml`, `jobs.yaml` and `umwayi.json` equal the committed copies and are not seeded.
- 2026-12-19 (G-0351): the owner said yes to Modal getting the live `units.yaml` (the open budget as it is) and everything the live root has that the code needs. The audit of the live root found nothing more to seed: `credits.yaml`, `guidance.yaml`, `jobs.yaml`, `umwayi.json` and `PROJECT.md` equal the committed copies; the `.umwayi/` state (goal tree and grow files, usage limit record, run folders, locks, serve token) belongs to the owner's machine and is not seeded (a seed staged with `--with-state` still carries the safe part). A replaced file now leaves a dated copy of the old one in the home, `<home>/.seed-backup/YYYY-MM-DD/<name>` (outside the root's git tree, snapshotted with the home), and the seed prints one line naming the replaced files. To undo the hiding of a replaced file in the root: `git update-index --no-skip-worktree rules.yaml` (or `units.yaml`), then `git checkout -- rules.yaml` for the committed generic copy. To restore a dated copy: `cp ~/.seed-backup/YYYY-MM-DD/rules.yaml root/rules.yaml` as the project user (the home of the project user).

## Who owns a goal

The Mac and Modal push to the same repo, so the repo says which side runs a goal (G-0352, `umwayi/goalclaim.py`).

- **Goal ids.** A goal made on Modal is `G-M0001` onward (the same word `UMWAYI_QUEUE_SIDE=M` as the queue rows), so the two sides never share a goal id, a claim name or a branch. The goal made before this change, `G-0001`, keeps its id.
- **The claim.** With `UMWAYI_CLAIM=1` in the environment (the Modal container and the driver set it), a side pushes one new branch, `umwayi/claim/G-NNNN`, before it starts the goal. A push that makes a branch that exists is refused, so the check and the claim are one step. The branch holds one commit whose message is `umwayi claim G-NNNN side=M at=TIME run=ID` and nothing else. The side is the letter of `UMWAYI_QUEUE_SIDE` (`M` on Modal), or `mac` when that word is unset.
- **Lose.** A refused push means the other side holds the goal. This side reads the message, prints `Goal G-0001 is claimed by SIDE since TIME, so this side does not start it.` and ends the run with exit 2 and the cause `claim_held`. It moves no state and asks nothing of the owner. A claim of the same side is its own, so a re run goes on.
- **Fail closed.** No network, no token, a refusal for another reason, or a claim message that cannot be read: the goal is not started, and one line says so. No line holds a value of the environment. With the word unset nothing changes: a local only project works as before.
- **Stale.** A claim older than 6 hours (`STALE_CLAIM_S`) whose goal has no newer commit on a task branch can be taken over by the other side. The old claim is deleted only while it still is that commit, then claimed again, and only a win counts.
- **Release.** The branch is deleted when every task of the goal is merged and when the goal is stopped (`goal stop`). A failed delete is ignored.
- **Encryption (option, default off).** `UMWAYI_CLAIM_ENCRYPT=1` asks for a private note on the claim, encrypted with git-crypt. The code only checks whether git-crypt is set up in the repo and never runs `git-crypt unlock` or touches a key. The encrypted note is NOT built yet, so with the option on the claim is refused with a line saying whether git-crypt was missing or the note is not built. A plain note is never pushed. A project cannot set the option in its own settings yet: it is an environment word.
- **See the claims.** `git ls-remote origin 'refs/heads/umwayi/claim/*'`. **Free a stuck claim by hand.** `git push origin --delete umwayi/claim/G-0001`.

## The open task rows of a seeded queue go through goal next (G-0368)

A seed that placed `queue.md`, or changed the main goal, leaves the marker `.umwayi/queue-pending` (the day, no text). The next slice, after the main goal step and before Boot, starts `goal next` up to ten times, oldest open task row first, each a planning goal from one row, within the day's cap (20 UU of plan budget each) and a third of the slice. It prints `Queue: N open tasks pushed through goal creation from the seed (ids ...)` and `Queue: about K open task rows remain, the next slice goes on.` The record `.umwayi/queue-pushed.json` holds the row id and the sha256 of its title. The marker stays while rows remain. This step is off until the owner turns it on (`python3 -m deploy.container switch self seed_queue on`, or `UMWAYI_SEED_QUEUE=1` in a local run; `0` is always off). The plans wait for the panel like every plan.

## A seeded main goal goes through main goal creation (G-0367)

A seed that writes a main goal whose text differs from the one last pushed leaves the marker `.umwayi/main-goal-pending` in the project's root. It holds the sha256 of the text, never the text. The next slice, before Boot starts the first goal, does this in order:

1. Every helper in use gets the project context and the code map in its one session (`umwayi/orient.py`, `on_main_goal`). A busy or limited helper is skipped and gets the text at its next start, with no swap. One line counts them: `Orientation: warmed N, skipped N, failed N ...`.
2. One grow pass runs from the main goal to a vetted tree (`deploy/maingoal.py`, `grow`) with the guide and two judges the project seats (`deploy/projects.json`, `agents.yaml`). A project that seats none prints one line and keeps the marker.
3. The pushed sha is recorded in `.umwayi/main-goal-pushed`, the marker goes, and the slice prints `Main goal: pushed through main goal creation from the seed (sha ...)`. The same text is never pushed twice.

This step is off until the owner turns it on (`python3 -m deploy.container switch self seed_goal on`, or `UMWAYI_SEED_GOAL=1` in a local run; `0` is always off). The open task rows of a seeded queue go through goal creation the same way (below).
