section: Users and user accounts
title: Accounts core is file backed, 10 projects per user, admin reads are audited
number: 510

Part 1 of the users and user accounts module is pure code in `umwayi/accounts.py`, behind the design in [the accounts design](accounts-design.md). One JSON file per user lives under `<root>/accounts/<id>/user.json`, projects under `<root>/accounts/<id>/projects.json`, and the audit log under `<root>/accounts/audit.jsonl`. There is no sign in, no linked tool, no report, and no page yet. Those are parts 2 to 6 of the design.

- A user has up to 10 projects for now. The 11th is refused with one fixed line: `A user has up to 10 projects for now.`
- Admin is only for an email in the admin list the caller passes in. It is never self declared and never changed through the API.
- Every other refusal uses one fixed line with no detail: `The account request was refused.` It covers a bad id, another user's id, a path trick, a corrupt file, and a file over 64 KiB. Reads over 64 KiB include the audit log, so `audit_for` refuses once the log passes that size until a later part pages it.
- Every admin read of a user's data appends an audit entry, and the named user reads those lines through `audit_for`. Own reads log nothing.
