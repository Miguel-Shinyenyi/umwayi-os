date: 2026-12-16
pr: none
what: Wire the loop to run the goal creation steps and the retries itself (muse try 7, items Auto-6 to Auto-8)
tests: python3 -m unittest tests.test_muse_try_07_wire

The loop runs the creation steps itself now instead of waiting for a person: the plan lane syncs the goal tree with the merges it has seen and draws the missing vetted leaves into the queue, `grow --auto` grows a finished tree on an idle pass when a guide and two judges seat, a stale wait requeues itself once the root is current, and a refused panel-run answer or merge leaves one logbook entry.

It is like a night crew that sweeps the floor, restocks the shelves, reopens the shop door once the delivery is inside, and leaves one note when a machine says no, instead of waking the owner for each chore.
