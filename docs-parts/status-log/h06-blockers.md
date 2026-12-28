date: 2026-12-28
pr: 598
what: H-06, a closed, refused or stale pull request no longer holds back a green accepted one (e2e50 #595 and #597). Closed pull requests are passed over, a cheap refusal goes on, closed word in the merge step. Research `docs/research-h06.md`.
tests: `tests/test_h06_blockers.py` (three pull request scenario, one class for each item); fails on the old code. Neighbour merge path modules pass.
