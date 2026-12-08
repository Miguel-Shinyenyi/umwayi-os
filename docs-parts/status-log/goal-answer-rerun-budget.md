date: 2026-12-08
pr: none
what: `goal answer G T yes` now says what yes means before anything runs: the builder starts the task over from its packet, then the tester and the guide's check, and how many UU of the task budget are left, which a rerun does not reset; with nothing left it says the next start stops at once for budget. Blocker B2 of the self-build list (G-0149): G-0011 was answered without that. The budget rule itself is unchanged. Code: owner stop.
tests: `tests/goal/test_answer_rerun.py` (the lines, a spent budget, no budget, yes and no) and the owner command tests.
