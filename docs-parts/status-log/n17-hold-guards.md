date: 2026-12-29
pr: 607
what: The slice end hold is checked against the function timeout (19800 s, fits with 990 s spare, pinned by a test). It is released at once when the accepted pull request is closed or its veto window is withdrawn, with a `Slice end released:` line that says why. Tests prove an already_done answer cannot hide a real failure and a repeated start adds the allowance once. Files `deploy/slicehold.py`.
tests: `tests/test_n11_slice_hold.py`, `tests/test_n12_already_done_allowance.py`, `tests/test_modal_projects.py`.
