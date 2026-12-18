# The Linux user model for many users

## Purpose

umwayi-os was built for one owner. A second user who signs up finds that most things are the owner's: one notification topic, one GitHub token, one Claude token, one login Volume, one `admins.txt`, and a project file that only a pull request can change.

Linux solved this class of problem long ago. It has users, groups, home folders, a `sudo` role, per user jobs, quotas and a way to add and remove an account. Its design is public and its source is open. This page maps each multi user gap of umwayi-os to the Linux mechanism that solves it. The rule is the owner's (2026-12-18): copy the proven design, then build it.

This page copies the design, not the code. The mapping was written from the design of Linux (`/etc/passwd`, `/etc/group`, `sudoers`, `/etc/skel`, `useradd`, `userdel`, `crontab`, `systemctl --user`, cgroups, `ulimit`, PAM). It has not been checked against the kernel or shadow-utils source. A build task that needs a detail reads the real source first.

## Current state

What already follows the Linux model:

- An account id is 16 hex characters and names a folder, as a uid names a home (`umwayi/accounts.py`, `deploy/logins.py`).
- A slice runs as a project user created by `useradd` and `runuser` (`deploy/container.py`).
- A login folder is copied in mode 0700 and owned by that user, and deleted before a snapshot.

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

- 2026-12-18: the owner said again that Linux, which is open source, already solves users and accounts, and umwayi-os must copy it. This page is the answer for the multi user tasks.
- 2026-12-18: Q-0818 to Q-0837 are not built one by one. They are built as parts of one design: a per user record that holds a uid, groups, a home, a skeleton, a notification target and a set of Secret names.
- 2026-12-18: the order of the first three parts is the project record (Q-0818), the Secret set per owner (Q-0819) and the notification target (Q-0820). They are the shortest path to one extra user.

## Open questions

- Where does the per user record live: the accounts Volume, a file in each project's Volume, or both? Linux keeps one passwd file and one home per user. The accounts Volume is the passwd file here. A project Volume is the home.
- How does a Modal function mount only one user's login folder? A Modal Volume mounts whole. The options are a Volume per user, or a copy step by a small function that holds the whole Volume read only and hands one folder over. A Volume per user matches Linux best. It costs one Volume per user.
- Who may create a project record: any signed in user within their quota, or only after the admin approves? Linux gives `useradd` to root only. A signup form is the web equivalent of an admin that approves by policy.
- Which of the 20 rows does the owner want first, if not the three above?
