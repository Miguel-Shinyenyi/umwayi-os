date: 2026-12-28
pr: 597
what: Lane h01, guide reviews G-0415 and G-0416. The driver's end hold counts a queued task that holds a kept branch as a fix try ready, as the loop does (`goalloop.fix_holds`); a stopped task is ready in neither. One test from an ended veto window to the merge and `publish_next`; a finish mode test from a merged, unrecorded pull request to the empty pipeline; `set_flag` run on a fake volume; the signature test of Q-1835 no longer flaky.
tests: `tests/test_g0725a_pipeline_end.py` (6), `tests/test_muse_try_08_routes.py`, `tests/test_g0721b_blocker_release.py`; fake gh and git only.
