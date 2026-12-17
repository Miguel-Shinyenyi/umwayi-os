section: Users and user accounts
title: Linked tools
number: 516

Part 7 of the users and user accounts module is pure code in `umwayi/accounttools.py`, behind the design in [the accounts design](accounts-design.md). One connection record per user and tool lives in `tools.json` under the user's folder, reached through the new `FileStore.tools_path` store method. The record holds the tool name, the account label, a state of unverified or verified, a `secret_ref` into the host's secret store, the account name the tool answered, and stamps. No record ever holds a token. Verification is an injected proof call: the part 10 prover will use the WHOAMI table in this module to call each tool's own whoami endpoint with the user's own token. Tests pass fakes. No page and no web app yet. Those are parts 10 and 11 of the design.

- A good proof flips a record to verified and stores the answered account name (it may differ from the label: both are kept). A bad proof, a raising prover, or a bad shape raises `The tool could not be verified.` and leaves an unverified record unchanged. A verified record whose proof later fails is set back to unverified with its account and stamp cleared.
- A tool account may differ from the sign in account. `other` takes a short tool name and its proof is always refused because it has no endpoint.
- At most 16 records per user and 3 per tool, one record per (tool, label). Five tools times 3 caps the reachable total at 15; the 16 cap guards future tools.
- Writes are the owner's only. An admin list of another user's tools is audited (what `get_user`) and visible to that user through `audit_for`.
- Isolation follows part 1: bad ids, other users' ids, path tricks, and corrupt or oversize files are refused with the fixed line. Token shaped text in a label, a ref, or an answered account is refused with the part 4 secret line through the part 4 check itself, and stored bytes never hold a token shape.
