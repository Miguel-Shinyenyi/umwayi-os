section: Sign-in
title: A token login is accepted on a measured shape, with no plan word to check
number: 347

- The accepted shape was measured once, on one account, on 2026-12-07. If Claude Code changes what `auth status --json` reports for a token, the check refuses it as not confirmed, and the shape must be measured again.
- A token login reports no plan, so umwayi cannot tell which subscription the token belongs to. The plan word `owner token` is fixed text, not read.
- Build 4 passes the token only on a Seatbelt start, and Seatbelt refuses every start until `CHECKED_ON_MAC` is set by the owner's check. Until then a token agent still signs in by its subscription.
- Once passed, the helper and every process it starts can read the token from its environment, and the network is open (limit 344). Nothing stops a helper from sending it elsewhere.
