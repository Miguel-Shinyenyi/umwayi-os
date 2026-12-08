date: 2026-12-08
pr: none
what: A design note for the self-build fix loop (S2 of G-0149), docs only: `docs/goal-fix-loop-design.md`. Part 1, a read only failure reader that turns a failed task or a failed CI run into a short fix packet with names only, never log text. Part 2, fix tries under the gate and the budget, at most 3 failed tries and then the owner. The GitHub access note now says 3 tries, the owner's number of 2026-12-07. Nothing built.
tests: none new; the docs, link and status part checks.
