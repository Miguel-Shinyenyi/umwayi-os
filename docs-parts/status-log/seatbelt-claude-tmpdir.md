date: 2026-12-08
pr: none
what: A confined start sets `CLAUDE_CODE_TMPDIR` to the helper's private temporary folder, next to `TMPDIR`. Measured on the owner's Mac on 2026-12-08 in the control run of token test two (no token): under the Seatbelt profile umwayi builds, Claude Code opened `/tmp/claude-501`, which the profile does not list, and failed with EPERM; with `CLAUDE_CODE_TMPDIR` set it ran and said not logged in. Seatbelt still refuses every start until `CHECKED_ON_MAC` is set. Code: owner stop.
tests: `tests/agents/test_seatbelt_claude_tmpdir.py` (both names set to the private folder, in one place) and the confined run tests.
