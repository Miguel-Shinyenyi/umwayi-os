date: 2026-12-29
pr: 610
what: N43 (audit 5). A closed PR task is merged only when main holds the same blobs as its branch. Rules fail open for a bad or non-agent_run file. Drop judges by helper. Rules read once.
tests: test_n43_closed_pr_content (5), test_n43_rules_and_helpers (7): fail on a git archive copy of HEAD, pass now; n40, n41, n33 pass.
