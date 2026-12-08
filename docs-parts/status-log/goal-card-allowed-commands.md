date: 2026-12-08
pr: none
what: The task card of every goal helper names the shell commands a Yes rule allows for its platform (one command per call, no pipe, chain or redirect), and tells it to read and search with its own tools; the guide's planning prompt asks for test commands written as `python3 -m unittest`. Finding F1 of G-0012: the tester was not told the allowed commands, ran `python` and `grep`, got Ask me first, and exited 1 without running its checks. Guidance only: the gate still decides every call. Code: owner stop.
tests: `tests/goal/test_card_commands.py` (the named commands, platform only, cap, the planning prompt) and the task card, goal run and failed report tests.
