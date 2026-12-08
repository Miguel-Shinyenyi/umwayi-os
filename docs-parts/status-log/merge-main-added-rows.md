date: 2026-12-08
pr: none
what: `python -m tools.merge_main` solves one more kind of conflict by itself: a hand written markdown page where both sides only added table rows or list items, such as two decisions rows on the same day. Both are kept, ours first, and a row both added is kept once. Any other conflict still stops for a person. Two PRs (296, 297) stopped on exactly this. Tool: owner stop.
tests: `tests/test_merge_main.py` (the resolver: rows and items kept, anything else left for a person; a real merge where both branches added a row) and the refusal tests.
