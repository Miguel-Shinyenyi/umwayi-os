section: Sign-in
title: A token login is accepted on a measured shape, with no plan word to check
number: 347

- The accepted shape was measured once, on one account, on 2026-12-07. If Claude Code changes what `auth status --json` reports for a token, the check refuses it as not confirmed, and the shape must be measured again.
- A token login reports no plan, so umwayi cannot tell which subscription the token belongs to. The plan word `owner token` is fixed text, not read.
- The check passes for a token agent today only if its own environment holds a token login; nothing passes the token yet (build 4), so in practice such an agent still signs in by its subscription.
