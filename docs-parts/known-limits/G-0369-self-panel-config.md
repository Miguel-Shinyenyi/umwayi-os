section: Modal deploy
title: The self project seats a panel, which votes on plans
number: 568

The `self` row of `deploy/projects.json` now names a panel (`u-guide`, `u-muse`, `u-opencode`, one judge per platform), `panel_approves: true`, `panel_after: 3` (the owner's number, 2026-12-20: three agreeing shadow rows before the panel acts alone), and rotating `guides`, `builders` and `testers` from `agents.yaml`. Before this, `driver.vote_waiting` returned at its first line, so every plan of a file changing goal waited for the owner. The never-panel list (security controls, the panel's own rules, money, public posting, destructive acts) still goes to the owner. Unverified on Modal: no panel vote has run there yet, and each vote costs helper allowance. This closes queue row Q-0941.
