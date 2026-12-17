date: 2026-12-17
pr: none
what: Grow --auto runs on its own in a standalone runner, apart from the driver's loop (muse try 7, growrunner)
tests: python3 -m unittest tests.test_muse_try_07_growrunner tests.test_muse_try_07_wire

The driver ran `grow --auto` every half hour and always got the no-panel line, because the lookup read the default projects file instead of the one the driver was started with, and only on an idle pass. Grow now reads its settings from the root itself (flags, environment, the named or default projects file, agents.yaml) and runs in its own runner, `python3 -m deploy.maingoal keep`, with a stop file, a pid lock, and a cap of 20 failed rounds. The driver no longer calls it.

It is like moving the night watering from the shop manager's closing round to its own timer with its own tap: the manager closes the shop, the timer waters the plants, and neither waits for the other.
