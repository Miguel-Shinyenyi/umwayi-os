date: 2026-12-18
pr: 502
what: a slice copies only the known credential file of Codex, Muse and OpenCode (an export, loaded with auth import), says why a CLI folder was refused, and shows a redacted status head
tests: python3 -m unittest tests.test_g0323_login_copy tests.test_g0304_logins tests.test_deploy_snapshot tests.test_deploy_container

The first real slice on Modal showed three faults in how sign ins reach a project's home. Codex and OpenCode were refused, Muse was copied but still read as not signed in, and nobody could see why, because the report named only the CLI.

Think of a hotel guest who asks for the room key and is handed the whole filing cabinet of the front desk. The desk clerk counts the pages, finds more than the rule allows, and refuses to hand anything over. The fix is to give the guest the one key card that opens the room, and to say in plain words why a request was turned down.

The picture stops being true for a CLI whose key card has a name nobody has checked. For Codex the file name comes from public docs and is unverified here. For OpenCode the owner's listing of 2026-12-18 showed the first guess, `auth.json`, was wrong: its login is inside a database that also holds session history, so OpenCode uses an export the owner makes with `opencode auth export` and the slice loads with `opencode auth import --standalone` as the project user, then deletes the copy.

This change adds a list of the known credential file per CLI. Only that file is copied in, kept fresh and written back. The refusal line now carries one fixed word: symlink, too_big, too_many or kind. When a status command says not signed in, the line adds its exit code and a redacted head of its first output line. The version call for OpenCode now gets a writable home, and Amp's long version number is read.

It does not sign anyone in, and the Claude token in the Secret is the owner's check.
