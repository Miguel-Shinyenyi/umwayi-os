date: 2026-12-12
pr: 379
what: The story of a pull request can also be a short vertical video. The switch is the owner's `video` line in units.yaml (mode, per_video, per_day; off without it). On: the pull request carries a video script made from the builder's story, and after a slice the driver renders a clip locally (`deploy/storyclip.py`), scans its words, and hands it over only when it passes the owner's video audit limits. 0 units; posting is the owner's act.
tests: `tests/test_deploy_storyclip.py`; two real clips rendered by hand pass all 8 checks of the pack's audit script.
