section: Deploy
title: The seed step has never run on Modal, and the two way sync is a design only (G-0326)
number: 533

These are facts of the code of this change. No slice ran with it on Modal.

- The seed step (`deploy/seed.py`, `docs/umwayi-seed.sh`) is tested with fake folders and a fake `modal` program. A real `modal volume put` into `/seed/`, a real first slice that stages it and the driver that places it are unproven.
- The seed copies a file only where none exists. A file the clone already made is skipped, and a file changed on your machine after the first seed does not reach Modal unless you seed again with `--again`.
- Only counts are printed. When a file is skipped you cannot see which one from the slice output. The dry run of the script names files on your own terminal only.
- The seed leaves locks, pids, sockets, tokens and a `backup/` folder out of `.umwayi/` and counts them. Whether anything else in `.umwayi/` is tied to the machine it was made on is not known.
- Nothing syncs back. A change made on Modal does not reach your machine, and a change made on your machine after the seed does not reach Modal. `docs/modal-seed-and-sync.md` is a design with three options and a recommendation, waiting for the owner's decision.
- The onboarding page (`docs/onboard-existing-project.md`) was read from the code and not run on a project that is not umwayi-os.
