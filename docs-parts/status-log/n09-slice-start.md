date: 2026-12-29
pr: 603
what: Quiet faults of e2e51 and e2e52. A codex approval setting is its own cause, not a usage limit (Q-1875). The session store skips units of benched helpers (Q-1884). The Copilot check reads login files and spends no request (Q-1883). Notices name the pull request state (Q-1899).
tests: `tests/test_n09_quiet_checks.py` plus the notice, judge, session store and Copilot modules, one at a time.
