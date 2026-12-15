date: 2026-12-15
pr: none
what: Try 6 fix 2: in open mode a cap below one run starts with the per-run cap, and a yes on a refused branch renames it aside and rebuilds
tests: python3 -m unittest tests.test_muse_try_06.Q0641OpenDoomedCapTests tests.test_muse_try_06.Q0639RefusedOrphanTests

Two real runs on 2026-12-15 showed two faults. Goal G-0212 task T-02, a fix try in open budget mode, had 30 UU of the goal budget left while one muse run counts 100 UU. The start refused the doomed cap and stopped the goal with `goal_budget_spent`, so open mode passed a budget of 30 and stopped on a budget of 30. Goals G-0194 task T-02 and G-0210 task T-02 came back as `needs owner (leftover)` after the owner's yes, with a line about removing a worktree, though no worktree was left, only a branch at a base main does not hold.

Now a cap above 0 and below one run counts as a spent budget in open mode, for the first build, the fix try, the planning run and the replan: the run starts with the per-run cap, with the same open mode line and logbook entry. And such a branch is the refused kind: the start renames it to the first free `umwayi/kept/<goal>-<task>-<N>` with plumbing only (`update-ref`: `kept_create`, then `kept_drop_old`), says so naming both branches, and builds from the start on a fresh branch from main. A branch-only leftover names the branch and says `git branch -d`. Capped mode is unchanged.

The rename passes the module-wide git-word guard: no argument list holds the word `branch`.
