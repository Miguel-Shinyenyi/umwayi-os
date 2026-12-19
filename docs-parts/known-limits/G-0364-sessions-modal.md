section: Modal deploy
title: Claude Code's session history is kept between slices without its credentials; other CLIs still start a new session each slice
number: 566

Only `.claude/projects` is kept (`snapshot.SESSION_PATHS`), because the repo names that store itself. The session folders of Muse, Codex and the other CLIs are not known from a source here, so their whole login folder stays out of a snapshot (unverified: Muse takes `--session-id`, but where it keeps the history is not known). A kept session holds conversation text, never a credential, and a file over 50 MiB or a link is left out. Not run on Modal: a real resume of a Claude session in the next slice is the proof. The `Session:` line of each start shows whether it resumed. A seed does not warm the helpers: the line says so and they get the update at their next start.
