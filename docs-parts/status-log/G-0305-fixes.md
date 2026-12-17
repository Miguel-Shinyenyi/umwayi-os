date: 2026-12-17
pr: 485
what: The guide's G-0305 points on pull request 484, fixed by Claude Code
tests: python3 -m unittest tests.test_g0305_fixes

The guide read pull request 484 and sent seven points. This change fixes them, one by one, with a test for each that can fail. A root that cannot tell whether it is behind origin/main now says so in one line, and the limits page says why it still runs: a project with no remote is a normal project. A failing write of the saved asks index is no longer silent. The saved asks folder is private, mode 700, and each file mode 600, and the limits page says the text is not redacted. The Muse schema file moved from the shared temp folder to the project's own ignored folder. The config audit says keys not found in code, so nobody reads it as proof. The effort help text names Muse, and a wrong status header of an older part is corrected.

Think of a mail room. Before, a letter with no return address went on silently, a failed stamp was dropped without a word, and the sorting tray sat on a public table. Now the clerk calls out the missing address, says when a stamp fails, and the tray sits in a locked drawer. The picture stops being true for the contents of a letter: a locked drawer does not remove a secret that was written in it.

This change does not make the saved asks safe to share, does not check Muse's profile names, and does not pass the task id to the supervisor.
