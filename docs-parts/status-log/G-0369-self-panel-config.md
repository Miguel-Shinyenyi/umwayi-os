date: 2026-12-20
pr: 523
what: the self project seats a panel so plans are approved by the panel, not the owner (Q-0941)
tests: tests.test_modal_projects, tests.test_g0304_deploy, tests.test_g0316_seats, tests.test_deploy_container pass; the project row loads with the new fields

The first planning goal on Modal (G-M0004) made a plan and then waited for the owner, because the self row had no panel. The owner said the panel should approve and agreed panel_after 3. The row now names three judges, one per platform, and the rotating guides, builders and testers. The driver's vote step runs after each slice for every plan that waits. The never-panel list still goes to the owner. Unverified on Modal.
