date: 2026-12-31
pr: 615
what: Q-1990, a voted plan that both judges refused or split and that nobody answered is stopped once per slice (`driver.retire_stale_plan`), so it no longer holds a ready slot as `already_voted` (e2e61 to e2e63: four plans waited three runs). Names the reason in the log. Stops for the owner.
tests: `tests/test_deploy_driver.py` three tests (two fail on the old code); sibling driver tests one module at a time.
