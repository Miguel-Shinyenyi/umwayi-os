date: 2026-12-29
pr: 610
what: N40 (e2e50, PR 595). A task parked as pr_closed is closed as merged when main has its files, else handed to goal creation as a gap row, in shadow mode. One line per task.
tests: test_n40_closed_pr_parked (7): 5 fail on a git archive copy of HEAD, all pass now; gap, owner and shadow modules pass.
