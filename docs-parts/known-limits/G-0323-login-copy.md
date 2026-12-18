section: Helpers
title: A slice copies only the known credential file of Codex, Muse and OpenCode, and the file names are partly unverified (G-0323)
number: 532

`deploy/snapshot.py` has a list, `LOGIN_FILES`, of the one credential file of three CLIs. A slice copies, reads back and writes back only those files for those CLIs. It does not copy the folder around them.

- The names come from three places. Codex: its docs say `.codex/auth.json`. Nobody has run it on the image, so this is unverified. Muse: the owner's own login output said "Credential saved to .../.config/muse/auth.json". OpenCode: its public docs say `.local/share/opencode/auth.json`. This is unverified, and OpenCode's other folder, `.config/opencode`, is no longer copied at all.
- A CLI that keeps a second file it needs to start, such as a config or a device id, will read as not signed in even with its credential file in place. The new `status_head` on the sign-in line shows the first line of what the status command said, so the next run tells which.
- A CLI that refreshes its token by writing a different file than the listed one keeps no refresh on the Volume. Only the listed file is written back.
- Every other CLI keeps the whole-folder rule: a symlink, a file over 1 MiB, a kind that is not a file or a folder, or more than 64 files refuses the folder whole. The refusal now carries one word, `symlink`, `too_big`, `too_many` or `kind`.
- The status head is a redacted first line, at most 120 characters. The scrub is by pattern: an email address, a `Bearer` value, a key shaped run of 20 or more characters, and the text after a colon that follows the word token, key or secret. A secret in another shape would not be removed. When the scrub removes more than half of the line, only the exit code is shown.
- The version of OpenCode and Amp was `unknown` for two reasons found in the code, not on the image: OpenCode makes a log folder under the home before it prints and the version call gave it a home that does not exist, and Amp's third number has ten digits, which the pattern did not accept. Both are fixed; whether they read right on the image is unverified until the next run.
