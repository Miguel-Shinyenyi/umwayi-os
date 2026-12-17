date: 2026-12-17
pr: none
what: Muse try 8, part 1 of users and user accounts: design doc plus accounts core
tests: tests/test_muse_try_08_accounts.py

Wrote the module design in [the accounts design](accounts-design.md): six parts (accounts core, sign in with Google, linked tools, issue reports, admin view, pages), each with its checks and its owner steps, and the open questions with the default for each. Built part 1 only: `umwayi/accounts.py` with the user record, roles from a passed admin list, isolation with an audited admin path, the 10 project limit, and a FileStore backend behind a store interface. Verified with 26 tests on planted temp roots and a demo run that creates an admin and two users, refuses cross reads, and prints the audit lines.
