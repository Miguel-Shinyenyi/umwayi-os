date: 2026-12-20
pr: none
what: Every signed in CLI gets its real session words: the probe creates or resumes each CLI's one project session (G-0372)
tests: tests/test_g0372_cli_session_flags.py

The session probe of pull request 524 found a session flag only for Claude Code and Muse. The owner had the help of each installed CLI read on this Mac. Six more CLIs now have a shape in `umwayi/clisession.py`. Copilot, Vibe and OpenCode are given the project's session id. Codex, Droid and Amp cannot be given one, so the id is read from the first turn, kept in the session record and passed back next time. Kimi and Agy take an id when resuming but print none that is searched for, so they stay in the probe in a fresh turn and the line says so.

Three fallbacks keep the filter honest. A resume that does not answer is created again. A session word the CLI refuses is probed in a fresh turn, so a wrong flag never takes a working helper out of the shuffle. An id that cannot be read is reported and never guessed. A new session that answered gets the context and the code map. A resumed one gets none.

This is not run on Modal yet. Where each CLI prints its id is not confirmed by any help text. On Modal only Claude's history folder is kept in the snapshot (Q-1016), so a resume of another CLI may fail and be created again.
