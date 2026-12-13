date: 2026-12-13
pr: 390
what: A reject of the panel reaches the fix builder as fixed sentences for the judges' words (never their line). The first split vote of a task starts one fix try. A fix builder that a rule blocked is a failed try and the task stays in review. A signal that cut a run puts the task back to `queued (resumed)`.
tests: `tests/goal/test_rejects_reach_builder.py`, `tests/test_panelstep.py`, `tests/test_deploy_driver.py`, `tests/goal/test_goalrun.py`; fake helpers and fake judges only, no real run yet.
