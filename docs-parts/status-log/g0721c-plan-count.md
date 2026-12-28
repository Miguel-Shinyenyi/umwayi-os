date: 2026-12-28
pr: 591
what: G-0721c lane C. A file-stuck goal counts no queued task. The plan wait ends when the ready count drops. A queue row skipped for a pull request says pull_first and is asked first next round.
tests: tests/test_g0721c_plan_count.py (9) fails on main; lane, loop caps, plan_lane_held, loop_one_waiting, plan_skip, merge_path, driver run one at a time.
