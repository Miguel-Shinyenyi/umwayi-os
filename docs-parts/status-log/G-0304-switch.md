date: 2026-12-17
pr: 492
what: G-0304 part 2: three helper seats and the swap when one reaches its limit
tests: python3 -m unittest tests.test_g0304_switch

The owner ordered that three helpers work at a time. Claude Code stays in one seat, and the other two seats are filled from a pool of OpenCode, Muse and the routes the owner accepted after a recorded probe. When a helper in a rotating seat reaches its limit, its seat goes to a fresh helper, the old helper is marked used up for an hour, and one fixed line says so. The new module `umwayi/routeswitch.py` keeps this in `.umwayi/routes.json`, which holds the used up times, the seats and the last 50 switches with the answer of the user and of the project admin. An unreadable file leaves only Claude Code. The hand-over gives the incoming helper the previous helper's notes and the code map slice of the task, so the context does not sit in one helper. A start-over gets a fresh path name.

Think of three chairs at a table. One chair is bolted down for Claude Code. When the person in a loose chair gets tired, a rested person takes the chair and reads the minutes of the meeting and the floor plan before speaking. The picture stops being true for how tired is decided: a failed run with no limit message is shown to the owner first and counts as tired only on a second one in a row (G-0309).

This change calls nothing yet. The supervisor and the driver are not wired to it, the one hour rest is a guess, and the pull request number above is the one that merged.
