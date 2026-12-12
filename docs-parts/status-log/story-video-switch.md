date: 2026-12-12
pr: 379
what: The story of a pull request can also be a video, behind the owner's switch `story_video` in the projects file (off by default). On: the pull request carries a video script made from the builder's story, and the driver renders a clip locally with vhs after a slice (`deploy/storyclip.py`). No helper runs for it; posting is the owner's act.
tests: `tests/test_deploy_storyclip.py`; one real clip rendered by hand, none yet from a real pull request.
