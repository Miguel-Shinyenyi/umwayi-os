date: 2026-12-08
pr: none
what: The node job of `.github/workflows/ci.yml` stops after 15 minutes (`timeout-minutes: 15`), about four times a normal run. A hung Node test held the node job of PR 276 for 1 h 17 min until the owner cancelled it; a re-run passed (G-0142, G-0143). The hanging test is not known yet (limit 348). Workflow: owner stop.
tests: `tests/test_ci_workflow.py` (the node job has the time limit) and the other CI workflow tests.
