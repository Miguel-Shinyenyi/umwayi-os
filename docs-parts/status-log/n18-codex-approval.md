date: 2026-12-29
pr: 607
what: Every non interactive codex run (reader, resumed reader, builder, warm up turns) carries `-c approval_policy="never"` after `exec`, so a codex judge no longer ends exit 2 asking a person. The sandbox word is unchanged. Files `umwayi/clisession.py`, `umwayi/routeplatform.py`.
tests: `tests/test_n18_codex_approval.py` pins the exact argv; `tests/test_g0388_route_platforms_more.py`, `test_g0372_cli_session_flags.py`, `test_g0398_cli_session_ids.py` updated.
