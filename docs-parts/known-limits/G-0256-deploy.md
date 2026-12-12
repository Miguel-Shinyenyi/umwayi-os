section: Modal
title: The project runner was never run on Modal, and a cut task is not resumed
number: 403

- `deploy/modal_projects.py` is read as source by its test. No real `modal` imported it, so an option name may be wrong at the first run.
- No AI helper is installed or signed in in the image. Headless sign-in of any helper on Modal is not proven.
- A task that a dying container cut goes on from the newest snapshot (limit 404). A snapshot is written every half hour while a slice runs, so at most that much is redone. Such a snapshot can hold a file that was being written; git's leftover lock files are removed at restore, and nothing else is repaired.
- The lease on a Volume is not a lock: two containers that start at the same moment can both take it. Slices are shorter than the schedule to keep them apart.
- The drain waits for the task in hand. A task longer than the drain window (a quarter of the slice, at most 30 minutes) is cut at the end of the slice.
- The daily cap is read once a minute, so a helper run that is going may pass it by its own cap.
- The blocklist scan matches plain text, whatever the case. A name that is split, encoded or inside a binary file is not found. It reads at most the first megabyte of what the push adds. A helper that runs with the loop's environment could read the blocklist variable.
- Plans are approved by a person at a terminal, so an unattended project stops at each new plan and sends a message.
- Notifications need the ntfy service. A message that cannot be sent is tried again at the next slice, not sooner.
