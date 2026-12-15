date: 2026-12-15
pr: 438
what: Muse Code try 5: fix tries record and pass on why they failed, a repeat goes to another builder, a faulty plan goes back once, repairs with a builder get 900 seconds, answered tasks go on from their branch, one clock for logbook dates, no doomed helper start
tests: python3 -m unittest tests.test_muse_try_05

A job that fails inspection used to go back to the bench with a slip that said only "failed, try again". The worker repeated the same mistake, the slip came back the same, and after three rounds the foreman was called to a job nobody could explain. umwayi worked like that: a fix try stopped by a rule or by its scope left no word of which rule or which file, the next try was told nothing, a repair that needed a builder was cut off after two minutes, and a helper the budget refused was started three times with its own explanation thrown away.

Now the slip says what went wrong and the next worker reads it. A third attempt at the same mistake goes to a different worker. A plan that lists a file that is not there goes back to the planner once. A job that cannot be paid for is not started, and the last lines of a helper that dies are kept. The panel can merge around midnight, because every logbook entry of the driver uses one clock.

The picture stops being true in one place: the workers are programs, and the slip is built by code from recorded facts, never from what a helper wrote. This change raises no budget, lets no judge build, and does not change who may edit the rules.
