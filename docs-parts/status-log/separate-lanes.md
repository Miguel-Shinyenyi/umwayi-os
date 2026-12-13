date: 2026-12-13
pr: 386
what: A project with `lanes: true` plans, builds and reviews side by side: one loop only plans, the loops only build, and the panel acts in a program of its own during the slice. A judge then runs beside a build (it is given a run id).
tests: `tests/goal/test_loop_lanes.py`, `tests/test_deploy_driver.py` (LaneTests), `tests/test_deploy_projects.py`; fake loops and judges only, never run with real helpers (known limit 412).
