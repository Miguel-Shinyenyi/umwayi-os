section: Modal deploy
title: Boot says why it skipped, a try with no plan frees its day marker, and OpenCode counts as signed in (G-0354)
number: 561

Boot (deploy/boot.py) now prints one `Boot: skipped, ...` line for each real reason it does nothing: a try already made today, a goal still in play (named, with whether it has no plan or waits for approval), no plannable queue row, or the daily cap. The owner's own switches (UMWAYI_BOOT=0, the kill flag, the stop flag) stay silent. When the try made a goal but the planning run did not start, the day marker is removed and the goal is named as left unplanned. Boot does not plan that goal again by itself: `goal stop` is the owner's command, so the owner stops the unplanned goal and the next slice starts a new first goal. A goal left unplanned and not stopped keeps blocking Boot, and now says so.

OpenCode has no status command. It is counted as signed in for the panel only when its login files are on the Volume and its credentials import returned 0 in the same slice, so the panel line reads 3 of 3 when Claude Code, Muse and OpenCode are all in. That is a judgement from files and the import, not a call to OpenCode: a real OpenCode call is still the route probe's job. Unverified on Modal.
