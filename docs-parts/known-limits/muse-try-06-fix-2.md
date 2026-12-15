section: Goal loop
title: what the open-budget doomed-cap pass and the refused-branch rename do not cover
number: 449

Repair of step 19 (Q-0641, 2026-12-15): in open mode a cap above 0 and below what umwayi counts for one run of the platform is treated the same as a spent budget. The first build, the fix try, the planning run and the replan start with the per-run cap, with the same open mode line and logbook entry as for a spent budget. In capped mode the doomed start refuses as before, through the same refusal lines. The one switch is `budget.limited`; `_cap_reading` stays mode blind on purpose and every caller passes the doomed cap through `open_pass_doomed`.

Repair of step 14 (Q-0639, Q-0640, 2026-12-15, repair Q-0642): a task the owner answered yes whose branch sits with no worktree at its recorded base while main does not hold that base is the refused kind. On start the branch is renamed to the first free kept name `umwayi/kept/<goal>-<task>-<N>` in lower case with plumbing only (`update-ref`: `kept_create` makes the kept name at the tip and fails when that name is taken, then `kept_drop_old` drops the old name only while it still points at the same tip), one plain line says so and names both branches, and the task builds from the start on a fresh branch from main. If the drop fails, the kept name is removed again only with the same guarded form and the branch still stands, and the task asks as before. When only a branch is left over, the leftover line names the branch and says `git branch -d`, not `git worktree remove`.

What the repair does not cover

- The pass still caps at the per-run cap. When even the per-run cap is below what umwayi counts for one run, the helper starts with the per-run cap anyway and `agent run` judges it as today, exactly as for a spent budget in open mode.
- The pass needs what a spent budget needs. An unreadable units file still gates the run, and a logbook that cannot be written still ends it as an unwritten record.
- The rename needs git to answer and the branch to be still. A branch checked out elsewhere, a branch that moved after the answer, tries left, or unreadable records ask as before, and no kept branch is made when the rename fails. A kept name is taken only by an existing kept branch; nothing else can take one because no check here builds that name except the rename.
- A kept branch is an ordinary branch the owner removes by hand. No sweep, reclaim, listing, removal or push counts it as a task branch, and `git branch -d` refuses a kept branch that holds unmerged work, so refused work stays until the owner decides.
- The module-wide git-word guard forbids the word `branch` in any argument list, and the rename passes it: no list holds that word. No guard test was edited.
