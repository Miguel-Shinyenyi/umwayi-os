date: 2026-12-17
pr: none
what: Muse try 8, part 2 of users and user accounts: design corrected to Modal plus sign in and sign up
tests: tests/test_muse_try_08_auth.py

Corrected the module design to eleven parts on Modal: the host is Modal, the store is files on a Modal Volume behind the same interface with Neon later, and parts 3 to 11 now cover projects and modules, chat, board and map, stories and bible, tools, reports, admin, the web app, and pages. Built part 2 only: `umwayi/accountauth.py` verifies a Google id token with a pure RSA check, mints HMAC sessions, and signs in through the part 1 store with sign up on first sight. Checked with 33 tests on planted temp roots plus a demo run that verifies a token, signs up, and reads a session. Not done: parts 3 to 11, the Modal app, and the pages.
