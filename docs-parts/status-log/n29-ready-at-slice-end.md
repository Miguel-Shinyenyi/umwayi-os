date: 2026-12-29
pr: 609
what: E56-12 (Q-1926). A draft pull request opened in the last loop pass is marked ready by an end step (goalloop.ready_at_end, Driver.ready_at_slice_end) after the draft runs end. The panel line says a draft's checks are skipped.
tests: test_n29_ready_at_slice_end (9) errors on a git archive copy of HEAD, passes now; pinning modules pass.
