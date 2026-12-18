date: 2026-12-18
pr: none
what: a helper keeps one session per helper and per project, for every role, and resumes it
tests: tests/test_g0333_helper_sessions.py

The owner asked that helpers stop starting a new session on every task. They should keep one session that remembers earlier work, and resume it. The scope is the helper and the project, never shared across projects or users, and it holds for every role: builder, tester, panel judge and guide.

Every role starts through `umwayi agent run NAME`, so the change sits in one place, the `once` step of `run_agent`. A new module, `umwayi/helpersession.py`, makes a stable UUID from the project key and the agent name, keeps a names-only record under `.umwayi/sessions/`, and passes the platform's own flags: `--session-id` the first time and `--resume` after, for Claude Code. Muse takes part only with `session: true`. An agent with `session: false` keeps its opt out.

Two processes must not resume one session at once. A lock per helper session holds for the run. There is never a second session: a role whose helper is busy goes to the next free helper of the row (seats on, the data rule asked first), or waits up to 600 seconds and is then not started, with a fixed line and exit 2. This is a busy redirect, not a usage limit swap. A lost session starts a new one with a fixed line. The docs say plainly that a shared session lowers the independence of a judge or tester, and name the opt out. Tests use fakes only. No real helper ran with it.
