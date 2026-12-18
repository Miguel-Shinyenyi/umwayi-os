date: 2026-12-18
pr: none
what: probe fixes for codex, copilot and vibe, three masked output lines, and a platform probe for claude, muse and opencode
tests: python3 -m unittest tests.test_g0328_probe_platforms tests.test_g0304_routes tests.test_g0324_probe_setup tests.test_g0327_probe_points

The owner ran `probe_routes` on Modal after the G-0324 deploy. Amp, Droid and Antigravity answered. Codex, Copilot, Kimi and Vibe failed, and Claude Code, Muse and OpenCode were not in the probe at all, because they are agent platforms and not routes. This change answers each of those, from the help text of the CLIs on this machine and from the output the owner pasted. Codex now carries `--skip-git-repo-check`. Copilot sends no effort flag when it has no model named, because its default refused one. A route counts as answered when it exits 0 and its last line, after a known preamble, is short and holds `ready`, so Vibe's key reading line no longer hides a working answer.

Kimi is not changed. Its help lists `-p` as the one prompt flag, which the route already sends, so its cause stays unknown until the next probe prints up to three masked output lines instead of one. A new `probe_platforms` runs after the routes in the same call, as the same user: one turn of Claude Code (the only CLI that gets the subscription token), Muse and OpenCode (its export is loaded first). The probe function now has the Secret `umwayi-cli-signin`.

All of this is UNVERIFIED on Modal until the owner reruns `probe_routes` after the deploy. Every test uses fakes. The shard seconds are local wall times, the mean of three runs.
