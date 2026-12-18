section: Helpers
title: The seats work through one helper run, and a user answers the switches of their own projects (G-0318)
number: 531

`shadow._agent_run` in `deploy/shadow.py` is the one helper run of the deploy side. It now asks `deploy/seatwire.py` which helper holds the seat of the named one, runs that helper and tells the switch how the run ended. The main goal questions, the amendment vote, the panel reply and the panel step all go through it.

- Builder runs are not seated. A goal's builder starts in `umwayi/goalrun.py`, which runs `umwayi agent run NAME` for the name it was given, so a builder that reaches its limit is not swapped by this change. A second change in `umwayi/goalrun.py` would be needed.
- A judge swapped out of its seat is replaced by whatever holds its home seat (OpenCode seat 1, Muse seat 2) or, when it sits in the other seat, by itself. A name that is no seat helper runs as named and is never reported. Claude Code is seat 0 and never moves.
- A routes file that cannot be read runs the named helper as it was, says so in one fixed line and records nothing. A run with a user's text then starts nothing.
- The panel reply carries a user's text, so no free route is seated for it. This needs the data rule of G-0309 in `umwayi/routeswitch.py`. Until that is in main, a run with a user's text starts nothing, and a first unknown stop swaps as a limit does.
- The accounts pages list the waiting switches of the user's own projects and take one word, agree or disagree. The admin sees every project and the self project when the wiring sets `ctx.self_root`; the Modal wiring does not set it yet, so the self list is empty until the owner adds that one line.
- The admin's read of another user's project is audited with the existing `get_project` entry, not a new one. The answer stores the party (user or admin), the word as a boolean and the time, nothing else.
- At most 20 answers a minute per user. The count lives in a file next to the user's chat count.
