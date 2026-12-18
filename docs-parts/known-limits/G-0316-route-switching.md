section: Helpers
title: The helper seats are built and tested, but nothing in the driver calls them yet (G-0316)
number: 528

`umwayi/seats.py` is the one place where a run asks for a helper and tells the switch how the run ended. `deploy/seatwire.py` gives it a real runner and the data rule. Both are tested with fake helpers only: no real CLI was started and no helper was swapped on a real limit message.

- Nothing calls the seats. The call site belongs in `deploy/panelstep.py` or `deploy/driver.py`, which are owner files, so the one line that wires it is left for the owner: `deploy.seatwire.run_task(root, seat, prompt, task=..., files=..., user_text=...)` in place of the single helper run of a step. Until the owner adds it, every run still uses the helper it used before, and the switch changes nothing.
- The seats depend on the fixes of G-0307 to G-0309 in `umwayi/routeswitch.py` and `umwayi/routetable.py` (the data rule, the unknown stop that swaps only on a repeat, the routes lock, the checked probe record). Without them a task that carries a user's text seats no helper at all, which is safe but stops that task. Four of the 28 tests are skipped in a tree that lacks them.
- The limit message of each route is a guess. A run is read for the words of its route, then for generic words (rate limit, quota, 429), and only the first 64 KiB of its output is read. A real limit message that no pattern matches counts as an unknown stop: it swaps the helper on its second one in a row, and shows the first to the owner.
- The one hour rest after a limit is a guess. The real reset time of each plan is unverified.
- A switch is shown to the user and to the project admin through `seats.waiting`, and their answers are stored by `seats.answer`. The page that shows the list and takes the answer is not built: the app has no route for it yet, and a new account route is an owner stop.
- The hand over passes the previous helper's notes file and the code map slice. If the code map cannot be built the seat stays empty and the line says so. The empty seat is filled at the next run.
