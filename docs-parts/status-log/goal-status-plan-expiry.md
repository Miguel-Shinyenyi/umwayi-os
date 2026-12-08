date: 2026-12-08
pr: none
what: `goal status` names the deadline of a waiting plan (`Approve before 2026-12-15 02:33 UTC.`), shows a plan past its 7 days as EXPIRED with no approve line (before, it still said waits for you, denied now), and says why a goal stopped because its plan expired. Blocker B3 of the self-build list (G-0149): G-0010 expired unseen and the owner's approve four days later was refused. The expiry rule is unchanged. Code: owner stop.
tests: `tests/goal/test_plan_expiry.py` (deadline named, expired shown, stopped goal says why) and the status golden, approvals, cli and watch tests.
