date: 2026-12-13
pr: 386
what: Under `goal loop all` a task that needs the owner halts only its own goal; the other goals go on and the line says so. Before, it held every start (G-0171 T-01 kept three approved tasks idle). Unreadable records still hold every start.
tests: `tests/goal/test_goal_loop_all.py` (three cases, two changed from the old rule), `tests/goal/test_loop_one_waiting.py` (one changed).
