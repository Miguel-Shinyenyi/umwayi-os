date: 2026-12-18
pr: none
what: G-0304 part 3: a run asks the seats for a helper and tells the switch how it ended
tests: python3 -m unittest tests.test_g0316_seats

Part 2 built the three helper seats and the swap rules, and part 3 is meant to put them to work. This change adds the seam between the rules and a runner. `umwayi/seats.py` picks the helper for a seat, runs it through a function the caller passes in, and tells the switch how the run ended. A known limit message gives the seat to the next accepted helper, the incoming helper gets the previous helper's notes and the code map slice, and a hand over that fails leaves the seat empty with a fixed line. Seat 0 is Claude Code and needs no file. A task that carries a user's text asks the data rule first, and with no rule in place it seats nobody. The new `deploy/seatwire.py` gives the seam a real runner and the account data rule.

Picture a shift board in a workshop. Each chair has a name card. When a worker says they cannot go on, the foreman reads the reason, slides a rested worker into the chair, hands over the notes of the shift, and writes one line on the board. Claude Code's card is glued down. A job that carries a customer's papers only goes to workers the customer rule allows. The picture stops being true in one place. The foreman here does not yet stand on the shop floor, because the driver that would call the seats is an owner file, so nothing calls them.

The tests use fake helpers and a fake clock, and they pass on main and on the G-0309 switch. They cover a swap on a known limit, the hand over, a failed hand over, no swap on the first unknown stop, a held lock, a failed probe, Claude Code in seat 0, a user text task, a failed write, and the wait for answers.
