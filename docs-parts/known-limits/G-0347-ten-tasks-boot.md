section: Modal deploy
title: The boot fault line now shows a short redacted message; the cause of the Modal ConfigError is unproven (G-0347)
number: 552

On Modal 2026-12-19 the first goal start printed only `Boot: it failed (ConfigError)`. The line now also shows the first line of the message (at most 120 characters, home paths and key shaped runs replaced). The cause is not proven: the likely one is that `agents.load` reads the root's `agents.yaml`, which came from the 2026-12-18 seed, and `seed.place` never overwrites a file that exists. Not proven on Modal: the deferred sign in check (the report waits when the project user is not in the passwd file yet), the `configured` word for Codex and agy, and the `old` mark after 24 hours. The qwen sign in field is `unknown`. A Grok JSON shaped answer does not pass the probe's `ready` check today, by design of that check.

Owner said yes 2026-12-19: a seed staged with `.again` now replaces `main-goal.md`, `agents.yaml` and `autonomy.yaml` in the root (deploy/seed.py). Other files are still never overwritten. Unverified on Modal: the first repeat seed there. `.cursor` and `.grok` stay whole folder login paths, so their tool settings come from the logins Volume.
