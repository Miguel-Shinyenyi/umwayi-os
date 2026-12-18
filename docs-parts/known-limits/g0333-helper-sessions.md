section: Helper sessions (Q-0901), found while building it
title: a helper resumes one session per project, and only Claude Code is known to resume
number: 540

These are facts of the code of this change. No real helper ran with it.

- Only Claude Code resumes with a flag we read from its help (`--resume UUID`). Muse takes `--session-id` and only with `session: true`; whether an existing id resumes is not proven. Other platforms start as before.
- A session shared by all roles of a helper means a judge or tester can remember the builder's reasoning. The opt out is `session: false` on the agent in `agents.yaml`, an owner file not edited here.
- A busy helper sends the role to the next free helper of the row (seats on), or waits up to 600 seconds, then the run is not started (exit 2). No second session is ever made, so a long build can make a judge or tester skip a run.
- No compaction and no new generation when a session is full are built.
