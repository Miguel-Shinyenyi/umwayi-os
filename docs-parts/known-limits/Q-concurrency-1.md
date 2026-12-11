section: Concurrency step 1 (queue lock and one-step reservation)
title: Spend, blocked calls and failures are still matched to a run by time and helper name
number: 394

`queue.md` has one writer at a time (a lock on the root folder, so no lock file appears) and a budget reservation is checked and written in one step.
AI helpers still take turns on `.umwayi/run.lock`. Before they may run at once, each log entry needs a run id.
A trouble between two runs is one line in `.umwayi/trouble.log` and one open queue task.
