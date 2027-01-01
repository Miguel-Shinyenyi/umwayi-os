date: 2027-01-01
pr: 616
what: Q-1989, `goalstate.repair` makes a task file that sits at the SAME position as the logbook but says another state agree with the logbook (it wins, W9.R13.5) and writes one repair line. On Modal the file of G-M0219 T-01 said failed (empty) and the logbook said needs owner (fix_cap), both at position 10, so every write was refused and the fix try looped.
tests: `tests/goal/test_q1989_repair_same_seq.py` five tests (two fail and one errors on the old code); sibling repair, ask and slice end modules one at a time.
