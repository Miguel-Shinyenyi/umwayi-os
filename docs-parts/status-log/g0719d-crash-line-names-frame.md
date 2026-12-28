date: 2026-12-28
pr: 589
what: Q-1784 (E47-03). The crash line of umwayi/cli.py now names the innermost umwayi or deploy frame (file, line, function) and the command words, never the message. The frames go to a private file .umwayi/crashes/<UTC>-<pid>.txt (mode 0600) through the scribe secret filter.
tests: tests/goal/test_goal_loop.py 2 new (line, file); fail on old code; test_exit_codes, petition, reopen, schedule, agents run/acp, check_log pass; 2 snapshot helpers skip crashes.
