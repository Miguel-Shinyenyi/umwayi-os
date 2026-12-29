date: 2026-12-29
pr: 610
what: N44 (audit 6). An old guessed month end mark reads as one day after its file mtime. A closed PR task needs a branch that changed a listed file. hold_due text fixed.
tests: test_n44_stale_marks_merge_proof (21): fail on a git archive copy of HEAD, pass now; n40 to n43, g0456, g0482, g0686d, g0705k pass.
