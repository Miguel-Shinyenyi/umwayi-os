date: 2026-12-29
pr: 609
what: Q-1912. Roles were drawn at plan approval and used hours later. The first start of a task now checks the drawn builder, tester and guide against the current free list and draws again when out, with one log line. Result in docs/research-n24.md.
tests: test_n24_roles_at_start (9) fails on a git archive copy of HEAD (9 errors), passes now; test_g0694d_benched, test_g0713e_audit and 3 more pass.
