section: Users and user accounts
title: Sign in verifies Google tokens, sessions are HMAC, the host holds keys
number: 511

Part 2 of the users and user accounts module is pure code in `umwayi/accountauth.py`, behind the design in [the accounts design](accounts-design.md). It verifies a Google id token against caller given keys, mints and reads HMAC session tokens, and signs in through the part 1 store with sign up on first sight. There is no project, no chat, no board, no story, no linked tool, no report, no web app, and no page yet. Those are parts 3 to 11 of the design.

- Every refusal uses one fixed line with no detail: `The sign in could not be verified.` It covers a bad signature, a wrong audience or issuer, an expired stamp, an unverified email, a wrong alg, an unknown kid, a tampered or expired session, and a bad identity.
- The module holds no key and no secret. Google's keys come from the caller, the session key comes from the environment, and Modal Secrets hold both on the host. A guard test fails if a client id shape, a secret shape, or a key block shape appears under `umwayi/`.
- A token verifies only for the Google issuers, the configured audience, an expiry after now, an issued stamp at most 60 s past now, and a true email_verified. The signature check is PKCS1 v1.5 SHA-256 in pure int arithmetic, or an injected check the host passes.
- A session token is `v1.<payload>.<mac>` over HMAC SHA-256 with a constant time compare. The default life is 86400 s. The reader returns the user id or refuses.
- The first sign in creates the user. The second returns the same user. Two threads racing one email create one user. Admin is only for a listed email, and later sign ins never change the role.
