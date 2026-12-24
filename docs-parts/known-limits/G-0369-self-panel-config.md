section: Modal deploy
title: The self project seats a panel, which votes on plans
number: 568

The `self` row of `deploy/projects.json` now names a panel (`u-guide`, `u-muse`, `u-opencode`, one judge per platform), `panel_approves: true`, `panel_after: 3` (the owner's number, 2026-12-20: three agreeing shadow rows before the panel acts alone), and rotating `guides`, `builders` and `testers` from `agents.yaml`. Before this, `driver.vote_waiting` returned at its first line, so every plan of a file changing goal waited for the owner. The never-panel list (security controls, the panel's own rules, money, public posting, destructive acts) still goes to the owner. Unverified on Modal: no panel vote has run there yet, and each vote costs helper allowance. This closes queue row Q-0941.

Tasks of one goal now build side by side when their plans share no file (G-0563). A plan that does not name every file the task changes is caught only after the build: the task is re-queued in series and its first build is kept under a kept branch name and built again. Two tasks that change different files can still break each other in meaning (a shared contract); the check after the merge into the goal branch is what catches that. The goal loop itself still calls `goal._run_one(ctx, goal)` with no task, so a second loop takes the first free startable task of the goal, not the one its budget check chose.

G-0564: the file guard compares the plan files, not what a task really writes; a task that writes a file it did not list is not caught before the merge (the post build check of the design is not built). Two goals that change different files can still break each other in meaning. Not proven on Modal: only fakes ran.
