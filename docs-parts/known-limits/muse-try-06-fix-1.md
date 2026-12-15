section: Goal loop
title: what the owner-wait repair of the plan lane does not cover
number: 448

Repair of step 3 (Q-0554, 2026-12-15): a plan the panel sent to the owner neither counts as the kept plan nor stops a new planning run, so the plan lane keeps filling up to three ready while the owner is asked. A plan that still waits for the panel still counts and still holds. A queued task counts toward the keep only when it may start (`gr.start_past`). At most five owner-waiting plans may exist; at that number the lane plans nothing new and says so in one line. Each pass says one line with the counts and what came of the planning.

What the repair does not cover

- Owner-sent is read from the logbook only. A plan counts as waiting for the owner only with a panel vote on the plan of that goal with result `owner (why)` or `approve (why)`, or a retried-approval wait note for it (step 12 writes both). A plan the owner holds for any other reason, or whose entry is missing, still counts as waiting for the panel and still holds the lane.
- An unreadable logbook keeps every waiting plan on the panel side. The lane then holds as before; the records gate stops the planning anyway before the counts matter.
- The cap is fixed at five with no env switch. At five owner-waiting plans the lane plans nothing new until the owner answers or approves one; no plan is dropped or approved by the lane itself.
- Stacked work still counts. A queued task behind queued or running siblings of its own goal still counts toward the keep: its turn comes. Only a task behind an owner stop, a task that needs the owner, a stop it shares files with, or unreadable records counts nothing.
- No budget changes. Every plan still spends the recorded plan budget through the same `goal next` as the first; the kill switch, the plan lock, the plan misses, the pull request rule and the module scoping are unchanged.
- The per-pass line names the row only when a plan was made. Otherwise it names the owner-waiting count, the ready count of at most three (and the module when one is named), and what came of the planning.
- No real helper ran. Every new check uses a fake guide (`plan_line`), made task records and hand-written logbook vote entries; the budget refusals use the real budget readers with spent ledgers.
