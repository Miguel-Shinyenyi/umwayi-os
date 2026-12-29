date: 2026-12-29
pr: 610
what: N38 (e2e57). A task in review counts as a wait for gap rows only while a pull request of it is open now. No open pull request: the pass counts and one line says so.
tests: test_n38_in_review_needs_pr (6): 2 fail on a git archive copy of HEAD, all pass now; the gap and wait modules pass.
