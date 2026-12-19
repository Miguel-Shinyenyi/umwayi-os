section: Modal deploy
title: Cursor and Grok sign ins are login paths, unproven on Modal (G-0346)
number: 551

The folders `.cursor` and `.grok` are in `snapshot.LOGIN_PATHS`, so a snapshot leaves them out and a slice copies them from the owner's folder on the logins Volume. Not proven: that either CLI keeps its sign in token in that folder, that a slice can use the copied files, or that `agent login` is the right Cursor command (Cursor's docs could not be read). The whole folder rule applies, so `.cursor/mcp.json` and `.grok/config.toml` also come from the Volume and not from the project home. The image does not install Cursor or Grok: that needs checksummed downloads, and the project home snapshot keeps the installs for now. Cursor and Grok share one program, so the lock group `agent-host` from G-0345 still keeps them from running together.
