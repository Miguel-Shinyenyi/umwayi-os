date: 2027-01-01
pr: 617
what: Q-1991, a planning start waits for the update of main while the plan wish file (`.umwayi/goal.plan.want`) is fresh. The loop writes it only when a planning run keeps `take_main` out; `take_main` clears it when it holds the plan lock. In e2e65 the plan loop took that lock at every attempt and main stayed behind origin (`main_behind_origin`), so no plan or task started. A wait counts no miss. Stops for the owner.
tests: `tests/goal/test_q1991_plan_yields.py` ten tests (each of four behaviours fails when removed); lock, wish, take_main and loop modules one at a time.
