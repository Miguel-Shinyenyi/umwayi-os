date: 2026-12-29
pr: 608
what: Auditor blockers on n24 to n26. Test leak of relative root r fixed. Q-1911 refusal stop needs 3 refusals and 60 s quiet after the last (no progress). Slot wait line true for limits above 1. Gap row wait capped at the 3600 s lease (Q-1905).
tests: test_n27_audit_fixes (20) fails on a git archive copy of HEAD (5 fail, 9 errors), passes now; n24 to n26 modules and the gap, scribe, goalrun modules pass.
