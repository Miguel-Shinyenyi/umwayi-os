section: Helpers
title: The import path fix and the new probe pass rule of G-0331 are tested against fakes only
number: 539

A probe run on Modal is the only proof. The OpenCode import now builds its `runuser` command with the found path, but it has not run on Modal, so it is not known that the import then exits 0, or that OpenCode then answers with the owner's login and not on its free tier. The pass rule accepts a line that is the word `ready` anywhere in the output, so a CLI that prints that word in some other meaning with exit 0 would count as answered. The `ok` line names the model asked for, which for Claude Code and Muse is `default`, not a model that was read from the answer. Kimi's failure after a sign in (`Prompt turn ended with reason: failed`) has no known cause.
