date: 2026-12-15
pr: 446
what: Try 6 fix 1: a plan the panel sent to the owner no longer stops the plan lane, a queued task counts as work in hand only when it can start, and at most 5 plans may wait for the owner
tests: python3 -m unittest tests.test_muse_try_06.Q0554RepairOwnerWaitTests

A planning desk had a rule to keep three drawings ready, written so that it drew the second and third right after the first. Then one drawing went upstairs for the owner to sign, and the owner was out. The desk still counted that drawing as the one in hand and drew nothing more, while every job on the floor waited for the same signature. Six orders lay unopened. That is what the first real run on try 6 did with the plan of goal G-0241.

Now the desk tells two kinds of waiting apart. A drawing the inspectors have not judged yet still holds the desk. A drawing that went upstairs does not: the desk opens the next order. Jobs that cannot start because they sit behind the owner are not counted as work in hand. The desk stops at five unsigned drawings and says so.

The picture stops being true in one place: the desk is code, and it knows a drawing went upstairs only from the vote entry in the logbook, in either of the two forms that entry has had.
