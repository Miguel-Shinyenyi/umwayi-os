section: The periodic scan uncalled check (muse try 7, rule u)
title: the uncalled check only sees merge-added public functions in three folders, and one same-file mention counts as used
number: 502

These are facts of the code of this change (`umwayi/scan.py`, rule u). Nothing else was changed.

- Only functions and classes added by a merge commit are ever candidates. The scan reads `git log --merges --first-parent` since the last scan date, or the last 30 days for the first scan, and `git diff` of each merge's first parent range. A function added by a direct push to main, by an unmerged branch, or by an edit that is not a merge is never a finding.
- Only public module level `def` and `class` lines in `umwayi/`, `deploy/` and `tools/` count. Methods, nested functions, private and dunder names, `main`, and anything in a file named like `*_cli.py` are skipped before any counting starts.
- A name counts as used when any line outside its own definition line names it as a whole word, including a mention in a comment or docstring of the same file, an export through `__all__`, or a string inside `getattr`. Only test files (`tests/`, `test_*.py`) are excluded from the search, so a helper called only from tests still reports as uncalled, and a helper whose only mention is in prose docs also reports, because docs are not searched.
- A project whose code is not a git checkout gets no uncalled findings at all. Any git failure prints one fixed line (`scan: uncalled skipped, git could not be read`) and the rule gives nothing, so a finding is never invented from an unreadable history.
- Verified on this repository's own history: the guard functions pull request 477 added to `umwayi/goalci.py` would have flagged only their uncalled entry point at merge time, because the helpers already called each other in the same file; with the wiring of pull request 479 in the tree, none of them reports today.
