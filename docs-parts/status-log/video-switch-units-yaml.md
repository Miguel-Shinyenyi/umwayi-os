date: 2026-12-12
pr: none
what: The switch of the story video is the owner's `video` line in units.yaml (mode, per_video, per_day; off without it), read through `units.video_gate`. The projects file key `story_video` of pull request 379 is gone. A story video is a local render, so its estimate is 0 UU and it is within the caps while they are above 0.
tests: `tests/test_deploy_storyclip.py`; no real run with the line turned on yet.
