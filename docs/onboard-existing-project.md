# Bring an existing project to umwayi-os on Modal

## Purpose

Say how a person with an existing project brings it to umwayi-os on Modal, using only steps that exist in the code, and say which step does not exist yet.

## Current state

This page is for a person who already has a project and wants umwayi-os to keep building it, or to rebuild it, with the current code as context. It is a plan of steps that exist now plus one step that does not. Every command below was read from the code. The end to end run of these steps on a project that is not umwayi-os is **unverified**.

## The idea

A project on Modal is one Linux user, one home, one clone and one root, kept on a Volume (`docs/multi-user-linux-model.md`). The code comes from git. The personal files do not: the queue, `agents.yaml`, `autonomy.yaml`, `main-goal.md`, `memory/` and the logbook stay out of git by design. The seed step (`deploy/seed.py`) is how those files reach the Volume. It works like `/etc/skel`: it copies a file only where none exists.

## Steps

1. **Public repo.** The project's code must be in a public GitHub repo. A slice clones it. A private repo is not supported here.
2. **Add the project to `deploy/projects.json`.** One entry: `id`, `kind`, `repo`, `branch_prefix`, `volume`, `queue_file`, `daily_cap_uu`, `schedule`, `enabled`, `licence`, and `owner` (the 16 hex id of the person who owns the sign ins). `python3 -m deploy.projects check` must exit 0. This is a change to a guarded file, so it goes through a pull request and the owner's yes.
3. **Make the code map on your own machine.** From a clone of the project: `python3 -m umwayi --root DIR map build` writes `.umwayi/code-map.json` (areas, files, languages, the test ladder). `python3 -m umwayi --root DIR map show` prints it. Check that the areas look right. If the project keeps a file that maps source files to test files, pass it with `--test-map FILE`.
4. **Write the main goal and the queue** in the root: `main-goal.md` (what the project is for, in plain words) and the queue file named by the project's `queue_file`. Tasks go in with `python3 -m umwayi --root DIR queue add --kind task "title"`.
5. **See what would be copied.** `bash docs/umwayi-seed.sh --project ID --root DIR` is a dry run. It prints names and sizes. It never prints a file's contents. Add `--with-state` to include `.umwayi/` (locks, pids, tokens and backups are left out and only counted).
6. **Copy it.** The same command with `--go` runs one `modal volume put` per top level entry into `/seed/` on the project's Volume. It uses the program named by `MODAL_BIN`. It refuses to copy when the plan has a refused entry (symlink, not a regular file, too big, too many, too large).
7. **Sign the helpers in** for this owner, once (`docs/modal-deploy.md`, the login Volume). The seed carries no credential.
8. **Run one slice** and read its output. The slice prints one line of counts: `seed staged, N files, refused R`, then `seeded N files, skipped M that already exist`. A skipped file is a file the project's root already had; the seed never overwrote it. When the root has no approved goal and open task rows, the slice then starts one planning goal itself (G-0343, `deploy/boot.py`) and prints `Boot:` lines. A project with no approving panel has that one plan approved by the driver only when it lists no file; otherwise the plan waits for you.
9. **Rebuild the map on Modal.** The goal creation of a slice builds the code map itself (`deploy/maingoal.py` calls `codemap.build(root)`), so the map is rebuilt from the clone each time.

## Rules the seed keeps

- No file is ever overwritten. To change a file that was seeded, change it in the root (the project's own tools do) or delete it there and seed again.
- To seed again (a new file on your machine): `bash docs/umwayi-seed.sh --project ID --root DIR --again --go`. It replaces the files in `/seed/` and adds a marker file `/seed/.again`. The next slice stages once more, then removes the marker.
- The names of the seeded files are added to the root's own `.git/info/exclude`, so a builder cannot commit a personal file into the public repo.
- A file that is a symlink, a device or a folder pretending to be a file is refused, never followed.
- The slice prints counts, never names or contents.

## What does not exist yet

- **Sync back.** Nothing copies the Modal root back to your machine, and nothing merges changes made in both places. `docs/modal-seed-and-sync.md` is the design. Until it is built, treat the Modal root as the place the project is built in, and pull it down by hand with `modal volume get` when you want a copy.
- **Rebuild with the current code as context** is the map plus the main goal. Whether the planning helpers use the map well on a project that is not umwayi-os is **unverified**.
- **Another user's sign ins.** Each person signs in to each CLI themselves, into their own login folder. The owner's subscriptions are not shared.

## Decisions log

- 2026-12-18, owner: the personal root files stay out of git and go to Modal through the terminal. Existing projects are to be supported, with the code map as the context.
- 2026-12-19 (owner, Q-0940): step 8 now ends with the driver starting the first planning goal; the owner no longer runs `deploy.first_goal` by hand for it.

## Open questions

- Does the planning of a goal use the code map well on a project that is not umwayi-os? Unverified.
- Which of the projects.json edit and the owner id steps should become a command, so a user does not edit a guarded file?
