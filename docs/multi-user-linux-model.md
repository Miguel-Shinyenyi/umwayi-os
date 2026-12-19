# The Linux user model for many users

## Purpose

umwayi-os was built for one owner. A second user who signs up finds that most things are the owner's: one notification topic, one GitHub token, one Claude token, one login Volume, one `admins.txt`, and a project file that only a pull request can change.

Linux solved this class of problem long ago. It has users, groups, home folders, a `sudo` role, per user jobs, quotas and a way to add and remove an account. Its design is public and its source is open. This page maps each multi user gap of umwayi-os to the Linux mechanism that solves it. The rule is the owner's (2026-12-18): copy the proven design, then build it.

This page copies the design, not the code. The mapping was written from the design of Linux (`/etc/passwd`, `/etc/group`, `sudoers`, `/etc/skel`, `useradd`, `userdel`, `crontab`, `systemctl --user`, cgroups, `ulimit`, PAM). It has not been checked against the kernel or shadow-utils source. A build task that needs a detail reads the real source first.

## Current state

What already follows the Linux model:

- An account id is 16 hex characters and names a folder, as a uid names a home. The id format is `_ID_RE` in `umwayi/accounts.py` (line 77, checked at lines 97 and 103). The login code has the same format as `USER_ID` in `deploy/logins.py` (line 35, a test keeps the two equal), and `owner_base` (line 52) refuses any other value before a folder is read.
- A slice runs as a project user created by `useradd --create-home --home-dir ... ` (`ensure_user`, `deploy/container.py` line 62, home mode 0700 at line 69) and every helper command runs through `runuser -u USER --` (`as_user`, `deploy/container.py` line 370).
- A login folder is copied in with folders mode 0700 (`deploy/logins.py` lines 219 and 220) and files mode 0600 owned by that user (`_put`, lines 224 to 230), and the copies are deleted before a snapshot (`remove`, `deploy/logins.py` line 236, called at `deploy/container.py` line 517).

The line numbers are of the branch this page was changed on (2026-12-18). They move when the files change. The names (`_ID_RE`, `USER_ID`, `owner_base`, `ensure_user`, `as_user`, `_put`, `remove`) are what to search for.

What does not follow it is listed in the table below, with the queue task for each. The queue rows are Q-0818 to Q-0837. This design task is Q-0838.

| Gap (queue row) | Linux mechanism to copy | What it means here |
|---|---|---|
| A project is a hand edit of `deploy/projects.json` and a redeploy (Q-0818, Q-0828) | `useradd` makes an account at run time, and nothing is rebuilt | A project record is created when a user adds a project. It is a file or a database row in the accounts store. The Modal app reads it at run time. A cron entry is a row, not a code change. |
| Every slice gets every Secret (Q-0819) | A login starts with a clean environment. PAM and the login shell give a process only that user's variables. | Each slice gets only the Secret names of its own owner. The fixed list `SECRET_NAMES` becomes a lookup by the owner key. |
| One notification topic (Q-0820) | `~/.forward` and per user mail | Each owner has a notification target in their own record. |
| The repo, logo and git identity are hard coded (Q-0821) | The passwd entry holds the real name of each account. Git reads `user.name` from it. | A project record holds the repo, the git name and the email. Nothing in code names the admin repo. |
| Other users' login folders are visible in a slice (Q-0822, Q-0834) | A home is mode 0700. A process runs as one uid and sees only its own home. Namespaces separate the rest. | A slice mounts only its owner's folder. A second Volume per user, or a per user subfolder mount, replaces the mount of the whole login Volume. |
| `owner` is one key, with no team (Q-0823) | Groups (`/etc/group`). Access follows membership. | A project has an owner uid and a group of members. A member's logins are used by name, never copied to another. |
| Stop, status, logs and queue are CLI only (Q-0824, Q-0825) | `crontab -e` and `systemctl --user` | An owner stops, starts and reads their own project from the web, and needs no admin. The admin can do the same for every project. |
| `admins.txt` is one hand edited file (Q-0826) | `sudoers` and drop in files in `sudoers.d`, scoped per command | An admin right is a row with a scope: all projects, or a named one. A row is added and removed from the web by an admin. |
| No quota per user (Q-0827, Q-0836) | cgroups, `ulimit`, disk quota | A user has a cap on total units a day, a count of slices and a size, across all their projects. The cap is checked before a slice starts. |
| Sign in status exists for three CLIs (Q-0829) | Each PAM module reports its own result | Each CLI has a status check or an honest "unchecked" line. The web shows one line per CLI. |
| A project cannot choose helpers (Q-0830) | A user picks a shell and an editor in their own profile | An owner sets a helper order in their own record. The panel needs at least the helpers that user has signed in. |
| No per user defaults (Q-0831) | `/etc/skel` is copied into every new home | A new project starts from a skeleton of files, and the owner can change their copy. |
| No account deletion or export (Q-0832) | `userdel -r` removes the home. An archive is taken first. | A user can export a project and delete an account. Delete removes the login folder, the project Volume and the account record, and logs it. |
| The web app and the runner share no store (Q-0833) | One filesystem, with permissions | The board reads the same project record and the same status file that the runner writes. |
| The blocklist is one global list (Q-0835) | A global `/etc` file plus a per user override in the home | The admin list stays global. A user adds their own list in their record. |
| The pins follow the admin's Mac (Q-0837) | A package manager holds versions for the whole system | The image pins are decided by one rule and a test, not by one person's machine. |
| Onboarding and sign in for non admins (Q-0822) | `passwd` and `ssh-copy-id` for a user's first login | A user signs in to each CLI from the web with a device code, and the file lands in their own folder. |

## Decisions log

- 2026-12-18 (owner, chat): the owner said again that Linux, which is open source, already solves users and accounts, and umwayi-os must copy it. This page is the answer for the multi user tasks. The same instruction is in the memory note `feedback_emulate-proven-systems`.
- 2026-12-18 (owner, chat, "yes to all recommendations"): Q-0818 to Q-0837 are not built one by one. They are built as parts of one design: a per user record that holds a uid, groups, a home, a skeleton, a notification target and a set of Secret names.
- 2026-12-18 (owner, chat, "order: Q-0818, Q-0819, Q-0820 first, then Q-0840 and Q-0861"): the order of the first three parts is the project record (Q-0818), the Secret set per owner (Q-0819) and the notification target (Q-0820). They are the shortest path to one extra user.

- 2026-12-18 (owner, chat, "yes to all recommendations"), owner yes to every recommendation on this page. There is no written link: the place of each approval is the chat of that day, and this list is its record:
  - The per user record lives in the accounts Volume, which plays the passwd file. A project's own Volume is that user's home.
  - A slice sees only its owner's logins. The way to get there is one login Volume per user, mounted only into that user's slices (Q-0864). This matches a 0700 home.
  - A project record is created only after the admin approves it, until per user quotas exist (Q-0827). Then a user creates one within their quota, and the admin can suspend a project (Q-0865).
  - The first parts to build are Q-0818, Q-0819 and Q-0820, then Q-0840 and Q-0861.

## Where tokens live

**This is a design, not built (task Q-0879).** The owner decided on 2026-12-18 (chat): tokens live in an encrypted store, and the key comes from the user's own Google sign in. The owner then added that slices must run without the user's constant attention, so the key cannot be one that exists only while the user is signed in.

The design that meets both:

- Each user has their own key. The user's Google sign in unwraps it once. After that the key is kept **sealed** for slices, so a scheduled slice can open the store with nobody present. The user can revoke the sealed key at any time, and their slices then stop until they sign in again.
- A slice gets only its owner's key (Q-0819) and runs as its own project user (see Current state), so one user's slice cannot read another user's tokens.
- This is the same shape as a Linux login keyring plus a separate non interactive credential for cron jobs.

| Threat | Covered |
|---|---|
| Someone who copies a Volume but not the Secrets | Covered. The Volume holds only encrypted tokens. |
| One user's slice reading another user's tokens | Covered by the per owner key and the separate project user. |
| A slice that can read both the Volume and the Secret | **Not covered.** It can read the tokens. A cron job that runs as you can read what you can read, and this is the same limit. Nobody can remove it while slices run unattended. |
| A key that has leaked | Covered by rotation and revocation, below. |

Who rotates: the user rotates their own key (a new Google sign in wraps a new key, and the store is re written under it). The admin rotates the master Secret that seals the user keys. Revoking a sealed key is the user's, and the admin can revoke any.

## Quotas

Each per user quota is **open**. The owner sets the numbers. Until then there is no cap, and a project needs the admin's approval (Q-0865).

| Quota | Number |
|---|---|
| Units a day, across all of a user's projects | open |
| Slices a day | open |
| Projects per user | open |
| Size of all of a user's Volumes | open |
| Slice length, cpu and memory (Q-0836) | open |

## Which rows have a task

All 17 rows of the table have a queue task. None needs a new one. Read from the queue on 2026-12-18.

| Row | Task |
|---|---|
| A project is a hand edit | Q-0818, Q-0828 |
| Every slice gets every Secret | Q-0819 |
| One notification topic | Q-0820 |
| Hard coded repo, logo and git identity | Q-0821 |
| Other users' login folders visible in a slice | Q-0822, Q-0834 (Q-0864 for the Volume per user) |
| `owner` is one key | Q-0823 |
| Stop, status, logs and queue are CLI only | Q-0824, Q-0825 |
| `admins.txt` | Q-0826 |
| No quota per user | Q-0827, Q-0836 (Q-0865 for approval until quotas) |
| Sign in status for three CLIs | Q-0829 |
| A project cannot choose helpers | Q-0830 |
| No per user defaults | Q-0831 |
| No account deletion or export | Q-0832 |
| The web app and the runner share no store | Q-0833 |
| The blocklist is one global list | Q-0835 |
| The pins follow the admin's Mac | Q-0837 |
| Onboarding and sign in for non admins | Q-0822 |

The token store (this page, "Where tokens live") is Q-0879. This page is Q-0838.

## Open questions

The quota numbers above are open, and the owner sets them. The four questions of 2026-12-18 are answered in the decisions log above.
