date: 2026-12-29
pr: 607
what: Q-1906. The slice end hold read a stale merge-wait.json entry (PR 601, merged the day before) and said "the merge step runs now". The hold now reads the PR state first, says one line and drops the entry; merge_judged drops such entries too. Result in docs/research-n23.md.
tests: test_n23_stale_hold_entry (6) fails on a git archive copy of HEAD (4 fail), passes now; test_n11_slice_hold, test_deploy_driver and 12 more merge wait modules pass.
