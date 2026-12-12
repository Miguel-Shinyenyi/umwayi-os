date: 2026-12-12
pr: 382
what: The Muse credit reading is a weekly notice that only informs. A reading a week old is told to the owner once a week and still used; its age stops no run (before: older than two days stopped every Muse run). When a panel run of Muse says the credits ended, Muse is refused for that day and the owner is told that no usage credits are left.
tests: `tests/test_muse_route.py`, `tests/budget/test_credits.py`, `tests/test_deploy_notify.py`; the words Muse prints when credits end were not seen for real.
