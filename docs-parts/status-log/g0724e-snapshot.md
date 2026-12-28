date: 2026-12-28
pr: 596
what: G-0724e lane E. A running slice writes a snapshot every UMWAYI_SNAPSHOT_EVERY_MIN minutes (default 10) and once before the end steps. A restore says which snapshot and when it was saved. The session store pass line says changed and unchanged and skipped. Live lines: `Snapshot N restored; the slice before it was saved at`, `Session store: N unit(s) changed, M unchanged and skipped`.
tests: tests/test_g0724e_snapshot.py (7, 6 fail on main); test_deploy_container and five session store modules updated and pass.
