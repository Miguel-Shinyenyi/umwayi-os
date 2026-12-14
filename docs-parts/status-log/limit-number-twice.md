date: 2026-12-14
pr: none
what: the known limit of pull request 405 has the number 423; main had two limits numbered 422 and its docs build was refused
tests: none new; `tests.test_docs` and `tests.test_w21_goldens` fail on main without this and pass with it.

Pull requests 404 and 405 each added a known limit and each took the next free number, 422. Each was green alone, because neither held the other's file. The panel merged 404, Claude Code merged 405 after it from outside without merging main into it first, and main then held two limits with one number. The docs build refuses that, so the docs tests of every open pull request turned red.

It is like two clerks who each take the next ticket number from their own copy of the roll. Each ticket is fine alone, and the clash shows only when both reach the same counter. Here one ticket is torn up and the next number is written on it. The picture stops being true in one place: the merge tool already renumbers when main is merged into a branch, so the clash happens only when a branch is merged without that step.

This change does not stop it from happening again. That is a task of the queue: a pull request is merged only when it holds the tip of main, or main is merged into it first.
