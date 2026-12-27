date: 2026-12-27
pr: 582
what: G-0716s (E42-60, E42-61). A judge whose end record met the logbook lock is asked once more after one wait (`logwrite.pause`); still busy, it is told as `busy`, nobody is benched, and the revote seats another judge on that subject. A refusal by the gate, kill switch or run lock is told as `refused`, never `sign_in`. No lock held 20 s was found: the 20.4 s is the ask time.
tests: `tests/test_g0716s_busy_judges.py`.
