date: 2026-12-27
pr: 580
what: G-0714b (owner decisions of 2026-12-27). Sources check runs the proxy_body check first and re-asks the builder once in the same try; the OpenCode plugin passes the hook's deny text; an unparseable open question answer is retried once; an ended ask files one open question; an owner file is written by the panel only after the owner's Yes row (merges, plans, amendments of rules.yaml). Code: owner stop (guard files and a guard adapter).
tests: `tests/test_g0714b_owner_decisions.py`, `tests/adapters/test_opencode_plugin.py`, `tests/test_g0702b_unmatched_calls.py`.
