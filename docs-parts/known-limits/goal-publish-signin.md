section: Goal publish
title: The push signs in with whatever account gh has active, and no real publish has run yet
number: 350

These are facts of the code of this change.

- The credential helper is `gh auth git-credential`, so the push signs in as the account that is active in the owner's `gh`. On the owner's Mac two accounts are signed in, and the active one was refused a push to umwayi-os on 2026-12-08. umwayi does not choose or switch the account (Q-p4 of docs/goal-publish-design.md).
- No real publish to GitHub has run with this change: the tests push to a bare repo on this computer, where git asks no credential helper.
- The helper path goes through a shell, as git runs every `!` helper. Only an absolute path of letters, digits and `._/-` is used; any other path gives no helper.
- `HOME` is passed to the push so `gh` finds its config; `gh` can then read anything its config points at.
