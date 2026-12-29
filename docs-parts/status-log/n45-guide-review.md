date: 2026-12-29
pr: 610
what: N45 (guide row G-0423). The part file test no longer flags an archive roll. A test fails the build when a status row of the merge base is in neither the log nor the archive (PRs 604, 607, 609 lost none). Written files order goals and the redraw skips benched, blocked and read only seats: confirm tests.
tests: test_n45_status_log_rows (5), test_n45_written_file_order_edge (7), test_n45_redraw_seats (5) pass; the last two fail on a git archive copy with the code bent.
