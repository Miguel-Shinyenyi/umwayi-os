section: Concurrency step 2 (run ids on entries)
title: spend and some entries are still not matched to one run
number: 397

- Spend counts the child's own run. When the ledger holds no reservation under its id, every new run of that agent in the window counts, as before.
- A helper whose environment is an allow list (an enforced start without the broker, an OpenCode run) does not get the supervisor's variable, so its hook's `umwayi check` entries have no id. They count against every run whose window holds them.
- An entry with no id, an id with no reservation (a refusal before the reservation) or the id of an ended run counts as before.
- A started helper is still told by any new reservation of the agent when the child's own id has none.
- The id comes from the environment. A process that is given another unsettled run's id writes entries that this run leaves out.
- A process that is given a run's id can add to that run's spend count (its reservation names the id as its parent), so it can use up another task's budget. It cannot lower the count. Each case is one `run_id_taken` line in `.umwayi/trouble.log`.
- The parent is read from the Checked line of the reservation entry. A reservation written before G-0256 names none.
