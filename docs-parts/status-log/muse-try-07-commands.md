date: 2026-12-16
pr: none
what: Muse Code try 7, integration C: commands for starting a project and for its lessons
tests: python3 -m unittest tests.test_muse_try_07_commands

New umwayi/project.py plus project wiring in umwayi/cli.py. `umwayi project start NAME --owner OWNER [--licence MIT] [--dry-run]` is a thin owner command over projectstart: it reads the recorded agree from the talk record file of this root, reads the aim from the main goal file, prints what it will create, waits for the person to type the repository name, and then runs projectstart with the real gh runner of project.py. A dry run prints and calls nothing and writes nothing. `umwayi project lessons PATH --id ID [--file]` prints the lesson rows of the project at PATH and with --file writes them into the queue of this root through goallessons.file_lessons. The talk now mints a deterministic agreement id from the agreed tree and the day wherever it records agree, and the tree talk keeps a copy of the record for the start command.

It is like opening a second shop from the signed plan of the first: the plan stays on file, the name is read back before anything is built, and the lessons of the old shop are copied onto the counter of the new one.
