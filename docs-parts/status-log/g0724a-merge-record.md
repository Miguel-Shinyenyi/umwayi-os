date: 2026-12-28
pr: 596
what: G-0724a, e2e49 E49-10, E49-08, E49-04. The driver fast forwards main before it records a merge, records a merge made by anyone within one minute, and moves main once for a plan lane refused as main_behind_origin. Live lines: `Loop: main was fast-forwarded to origin/main.`, `Loop: N merged pull request recorded in this pass, so the files are free.`, `Loop: main could not be updated now (a goal run is going), so ...`.
tests: tests/test_g0724a_merge_record.py (17) fail on main; g0721a, g0721b, g0717x, deploy_driver, g0713e run one at a time.
