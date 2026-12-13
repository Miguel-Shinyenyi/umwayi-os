date: 2026-12-14
pr: 401
what: `docs/goals.md` has room again: four sections built on 2026-12-13 moved, with no change to their words, to `docs/goal-loop-2026-12-13.md`, and the page keeps a margin of 580 lines under its cap of 600
tests: `tests/test_docs.py`: `test_docs_goals_md_keeps_a_margin_under_the_cap`.

Before this change the goals page had 599 lines and its cap is fewer than 600. A task that added one line to it failed the docs test, and two tasks that both added lines conflicted. On 2026-12-13 this stopped G-0179 T-03 at its publish and failed the CI of pull request 402 at 601 lines, and each time a person had to step in.

It is like a bookshelf that is packed tight to the last centimetre. Every new book means taking the whole row out, and two people who each bring one book get in each other's way. Moving four books to a second shelf and marking a line a hand's width before the end fixes it until the shelf fills again. The picture stops being true in one way: nothing moves the next books by itself, the test only says when the line is crossed.

This change does not change any word of the moved sections, any behaviour or any rule. It does not give other pages a margin.
