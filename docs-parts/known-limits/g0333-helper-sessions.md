section: Helper sessions (Q-0901), found while building it
title: a helper resumes one session per project, and only Claude Code is known to resume
number: 540

These are facts of the code of this change. No real helper ran with it.

- Every helper is assumed to resume until a real run shows it cannot. Claude Code resumes with `--resume UUID`, Muse `exec` carries the same `--session-id UUID` and Kiro passes `--resume` (the most recent conversation of its directory); none of these has run on Modal. OpenCode (over ACP) has no session flag and starts as before. The platform list of `helpersession.NO_RESUME` is empty.
- A session shared by all roles of a helper means a judge or tester can remember the builder's reasoning. The opt out is `session: false` on the agent in `agents.yaml`, an owner file not edited here.
- A busy helper sends the role to the next free helper of the row (seats on), or waits up to 600 seconds, then the run is not started (exit 2). No second session is ever made, so a long build can make a judge or tester skip a run.
- No compaction and no new generation when a session is full are built.

The busy helper redirect gets its row of helpers from the goal loop (`UMWAYI_ROW`, made by `seats.redirect_row`). A run started outside the goal loop has no row, so it lists no other helper: the role waits for the lock and is then skipped.
