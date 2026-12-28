date: 2026-12-28
pr: 589
what: G-0719a, guide review G-0413 notes 1 and 4. docs/panel.md lists in one place every stop that holds a panel merge, read from panelstep.merge, and says plainly that only umwayi/panel.py is on the never list (outside shadow mode); logbook.py and amend.py are not. Dead code owner_stop_first_line is removed; pr_author_and_stop becomes pr_author (author only); a stale docstring in goal.py is fixed.
tests: tests/test_g0719a_stops.py (4), test_muse_try_06 pr_author test; stops pinned to panelstep and panel code; docs only part fails on no code.
