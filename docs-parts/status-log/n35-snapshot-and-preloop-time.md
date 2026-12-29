date: 2026-12-29
pr: 609
what: A slice whose driver ended cleanly no longer writes a full snapshot before the end steps (the SIGTERM delta covers a kill there; an error exit keeps it). A snapshot takes its checksum while the tar is written, with no read back, and says one line: MB, files, tar and hash seconds, ten biggest folders. The helper version calls run side by side. Files `deploy/container.py`, `deploy/snapshot.py`.
tests: `tests/test_n35_snapshot_and_preloop_time.py`, `tests/test_g0724e_snapshot.py`.
