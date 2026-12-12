date: 2026-12-12
pr: 382
what: The panel's veto window before a merge is 3 minutes (`panel.VETO_MINUTES`); it was 30. The owner: too long for now. A file `STOP-MERGE` in the root, or the kill switch, still stops the merge inside the window.
tests: `tests/test_deploy_driver.py`, `tests/test_panelstep.py` (they read the constant); no real merge by the panel has run yet.
