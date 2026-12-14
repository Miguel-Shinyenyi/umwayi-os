section: Shadow mode, try 2
title: Two faults that kept a task from the queue to a merged pull request with no person stepping in
number: 439

This try fixed four faults seen live on 2026-12-14, and `tests/test_muse_try_02.py` proves each. No older test was changed.

- Q-0520: the guide's beside check prompt carries the results umwayi itself recorded for the unittest checks, so a guide that may not run shell commands judges without running anything. Each line holds the command and the fixed word pass or fail, never helper prose. No permission was added.
- Follow up of pull request 421: `umwayi goal show` prints `read by umwayi in the tree:` lines under each task of a plan that waits for approval, the same lines the judges of the plan get. A tree that cannot be read prints nothing extra.
- Q-0505: the root is not fast forwarded while a helper run is going in it. The goal loop's update and the driver's root care step skip the update this time when a run outside the goal locks holds the run lock of `umwayi/runlock.py`, print one line, and do it at the next chance. Supervised goal runs still go through the goal locks as before.
- Q-0530: the panel answers an `unclear` wait once when the task's recorded tester verdicts all passed. A yes goes through the owner's existing Yes rule for `panel_answer`, as for an owner's yes. No rule was added or changed.

Not covered: The supervisor now runs the unittest checks itself beside the tester, so those checks run twice. The Q-0505 skip only covers runs that hold the run lock; a fast forward from any other tool still moves watched files under a helper. The Q-0530 answer needs at least one recorded tester verdict, so a task the tester never checked still waits for the owner. The agents guard tests fail in this sandbox because the telemetry receiver cannot start; they fail the same on the untouched base.

The owner said yes on 2026-12-14 to one more change, built in try 1 and held back then: a `panel_reject` event keeps each rejecting judge's own line with its codes, and the fix prompt carries each line after the fixed sentences, read as data. A line is at most 200 printable ASCII characters. It is still a helper's text: a judge that was misled by the diff can pass that on to the builder of the fix.
