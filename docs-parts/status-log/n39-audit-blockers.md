date: 2026-12-29
pr: 610
what: N39 (third audit of e56). The judge hold counts only tasks with an open pull request (the N38 filter, shared) and ends after one slice; a restarted loop clears the drain flag; start cause `standby`; ten first docstring lines.
tests: test_n39_audit_blockers (11 own): 8 fail on a git archive copy of HEAD, all pass now; n37, n38, n34, n32, n31, loop_drain, goal_loop pass.
