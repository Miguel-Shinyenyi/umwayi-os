date: 2026-12-12
pr: 371
what: A hands-off run goes on by itself and builds nothing twice. `goal next` passes over a row that is in work, closes a row whose goal is merged, gives the guide what the row says, and never plans one row a third time. The guide can answer that the work is already done (`{"covered": true}`); nothing is built and the row is closed. The driver takes `--slices N`, stops a plan the acting panel refuses and a plan that was left behind, fast forwards a root whose only change is a credit reading, and prints its messages when no topic is set.
tests: `tests/goal/test_goal_next.py`, `tests/goal/test_loop_keeps_ready.py`, `tests/test_deploy_driver.py`, `tests/test_deploy_notify.py`; fakes only.
