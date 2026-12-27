date: 2026-12-27
pr: 581
what: G-0715j (e2e41). The judge seat has a pool (roster grows past projects.json), a word is never read as an accept and a reasonless reject is silent, a judge silent on a subject is not seated on it again in the slice, an idle reserve breaks a split plan once, a parked task with an open gap row holds its files, one panel order line, one cause for a refusal. Code: owner stop (guard file panel.py).
tests: `tests/test_g0715j_panel_judges.py` (23 tests); fake roots and judge runs, no network.
