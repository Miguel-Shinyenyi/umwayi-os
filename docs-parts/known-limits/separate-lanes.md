section: The panel
title: The lanes and the per-task helper turn were never run with real helpers
number: 412

- `lanes: true` was run with fake loops and fake judges only. Not proven: a real judge beside a real build (two processes of one helper account at once, limit 404), and a real planning run beside a real build.
- A judge of the review lane is given a run id so that it takes the run lock shared. Its logbook entries then carry the mark of a supervised run, though no goal supervisor started it.
- The plan lane does not take a moved `main`; the build lane does. A plan made in the minutes between is made on the older `main`.
- The review lane and the steps after the slice never run at once in one driver. Two drivers on one home are not guarded against.
- The helpers take turns for each task only when the panel approves the plan. The owner's own `goal approve` names one builder and one tester for the goal.
- The logbook entry of an approval names the first builder and tester only. A task file that is lost and made again from the logbook reads as its goal's.
