date: 2026-12-20
pr: none
what: helper sessions survive a Modal slice, and each start says what it did about its session
tests: tests.test_g0364_sessions_modal

The owner's rule is one session per helper and project for the whole build, with the context and the code map given before any work. The code for it exists (helpersession and orient), but the first planning goal on Modal showed no sign of it, and the reason was in the snapshot code: a project's snapshot left every sign in folder out whole and the end of a slice deleted them, so Claude Code's own session history under .claude/projects was lost with its credentials and nothing could be resumed. Now only that session path is kept in the snapshot and is not deleted at the end of a slice, while the credentials, the account file and every other CLI folder stay out. A session never goes to the private sign in Volume. Each start also prints one fixed line, so a slice log shows whether the session was new, resumed or short, and a seed that writes the main goal says that it does not warm the helpers. Closes the session gap named in the owner's question of 2026-12-20. Not run on Modal.
