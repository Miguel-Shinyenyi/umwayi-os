section: Grow pass tools
title: What the guide's G-0305 fixes do not cover
number: 510

- A root that cannot say whether it is behind origin/main (not a git checkout, no `origin/main` ref, or a failing git call) still runs the grow pass, because a project with no remote is a normal project. The pass prints one fixed line, so silence is never read as a clean answer. A root that is known to be behind runs nothing, as before.
- The saved asks hold full prompts. A prompt can hold project code and, on a bad day, a pasted secret, and the saved text is not redacted. The folder is made with mode 700 and each file with mode 600, and a private root refuses `--save-asks` unless excerpts are allowed, but nothing removes a secret that was in the prompt.
- The schema file for a Muse structured reply sits in `.umwayi/tmp` of the root (mode 600) and is removed when the process ends. A killed process leaves the file there, in the project's own ignored folder.
- `permission_profile` is not checked against Muse's own list, because the installed Muse help names none. The first run command built with a profile prints one line on standard error that says so. A wrong name fails when Muse starts.
- The config audit is a string match. It shows that a key name appears in code, not that the code reads it as a config key.
- `session: true` builds a `--session-id` only when the caller passes a task id. The goal supervisor does not pass one today.
