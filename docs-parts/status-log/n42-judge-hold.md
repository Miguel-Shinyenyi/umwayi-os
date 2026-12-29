date: 2026-12-29
pr: 610
what: N42 (e2e57). A refusal note alone no longer holds a judge 6 hours; a second refusal does. A guessed return time over one day is cut to one day, so Copilot is probed daily.
tests: test_n42_judge_hold_guessed_window (8): key tests fail on a git archive copy of HEAD, pass now; g0507, g0618 updated; limit and judge modules pass.
