date: 2026-12-12
pr: 380
what: The panel's veto window before a merge no longer holds the driver. The head and the end of the window are written to `merge-wait.json` in the home; slices go on; after the time the merge is finished with no new vote (`panelstep.finish`), after reading the stop file, the checks and the head again.
tests: `tests/test_panelstep.py`, `tests/test_deploy_driver.py`; not yet seen on a real merge.
