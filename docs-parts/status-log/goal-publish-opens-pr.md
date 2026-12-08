date: 2026-12-08
pr: none
what: `umwayi goal publish` now opens a DRAFT pull request after it pushes the task branch (`umwayi/goalpr.py`, blocker B4 of G-0149). It asks the same `goal_publish` rule again, runs only when `origin` is that repo on GitHub, uses the owner's `gh` login with an allow list of environment names, and writes two logbook entries with counts and the pull request number. The text is built from the task record: Story, How it was built, Record, the built-by header and a `Built-by:` trailer; it passes the PR story check. It never merges or marks a pull request ready. Code: owner stop.
tests: `tests/test_goalpr.py` (text, argument list, number, open with every gh call replaced, environment) and the publish, push and action tests.
