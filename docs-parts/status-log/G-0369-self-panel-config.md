date: 2026-12-20
pr: 523
what: the self project seats a panel so plans are approved by the panel, not the owner (Q-0941)
tests: tests.test_modal_projects, tests.test_g0304_deploy, tests.test_g0316_seats, tests.test_deploy_container pass; the project row loads with the new fields

The first planning goal on Modal (G-M0004) made a plan and then waited for the owner, because the self row had no panel. The owner said the panel should approve and agreed panel_after 3. The row now names three judges, one per platform, and the rotating guides, builders and testers. The driver's vote step runs after each slice for every plan that waits. The never-panel list still goes to the owner. Unverified on Modal.

G-0519: a codex guide on Modal (G-M0056) gave an answer the plan check refused as unclear, and the log said only that. A refused answer now prints one line with fixed shape: Guide NAME answer refused as unclear: S chars, N lines, first word WORD (plan, goal, task, other or empty). A plan line in an earlier codex message is read when the last message has none. A plan refused as unclear from a queue row counts as a goal creation round, and the next guide in the turn plans the row again.
