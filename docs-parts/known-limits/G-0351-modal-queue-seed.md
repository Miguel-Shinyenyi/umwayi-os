section: Modal deploy
title: Modal queue rows carry a side letter, and a seed that replaces a file keeps a dated copy (G-0351)
number: 559

A queue row made on Modal is numbered `Q-M0001` onward from its own counter, set by the word `UMWAYI_QUEUE_SIDE=M` that the container and the driver pass (umwayi/taskqueue.py). The Mac keeps `Q-NNNN`, and each side counts only its own rows. Rows that came through the seed keep their ids. A Modal row made before this change and numbered `Q-NNNN`, such as Modal's `Q-0969`, stays as it is and can still match a Mac row of the same number: read it by its title. A Mac process started with that word in its environment would allocate M rows. A reopen made on Modal gets its new id from the queue file, not from the logbook reopen line. Unverified on Modal.

A seed that replaces a different file keeps one dated copy per replaced file per day in the home (`.seed-backup/DATE/`), and a second replace the same day overwrites that day's copy. Nothing prunes the folder. The seed prints one line naming the replaced files. It carries no `.umwayi/` state unless `--with-state` is given, and a file equal to the committed copy is not seeded: the audit of 2026-12-19 found nothing else the Modal run needs from the owner's root.
