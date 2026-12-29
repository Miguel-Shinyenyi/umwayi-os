date: 2026-12-29
pr: 607
what: Copilot with login files but a stale or revoked token (PR 604 file check). The first real call now marks the builder sign_in (benched until its login changes, up to 24 hours), not exit_2 for 10 minutes. Also pins that ci_map_table.md lists only files that read outside tests/ and umwayi/. Research in docs/research-n15.md.
tests: tests.test_n15_copilot_stale_token (6 tests, fail first on a git archive copy), tests.test_ci_map, test_g0575_cooling, test_g0580_readiness, test_g0706g_failcause, test_g0707c_failcause_readers pass.
