date: 2026-12-18
pr: none
what: a design page that maps the 20 multi user gaps of umwayi-os to the Linux mechanism that solves each
tests: python3 -m unittest tests.test_docs tests.test_generated_files

The owner has said more than once that umwayi-os should copy how Linux handles users and accounts, because Linux already solved it and its design is open. A scan on 2026-12-18 found twenty places where umwayi-os assumes a single user, and they were queued as tasks without that mapping. This page adds the mapping. For each gap it names the Linux mechanism, such as a uid and gid for an account, a mode 0700 home, groups for teams, sudoers for the admin role, a skeleton folder for new accounts, per user cron and units for stop and status, and quotas for limits. It then says what that means for umwayi-os in one sentence.

Picture a block of flats. The owner was the only tenant, so one key, one mailbox and one electricity meter were enough. Linux is the building code that tells us to give each tenant their own key, mailbox, meter and a rule for who may enter whose flat. The page lists the building code and leaves the building work to the queue tasks, which come next in goal creation.

No code changes. The page links from the accounts design page and the questions it leaves open are written at its end.
