date: 2026-12-14
pr: none
what: a pull request whose known limit has a number that main already has is merged with main by the loop and refused by the panel's merge step until then
tests: `tests/test_limit_number_clash.py` (8).

On 2026-12-14 main broke, and it nearly broke four more times. Each known limit gets the next free number when its branch is built. Two pull requests built side by side both took 422. Each wrote its own file, so git saw no conflict, GitHub said both could be merged, and each passed its tests alone. Once both were on main the docs build refused two limits with one number, and the tests of every open pull request failed. Later that day three more took 425, and main had to be merged into each before it could land, mostly by a person.

It is like two people booking the same seat on a train from two ticket desks that do not talk to each other. Each ticket is valid, each traveller passes the gate, and the trouble starts at the seat. Now the gate looks at the seat plan of the train before it lets the second traveller through, and sends that traveller back to the desk for another seat. The picture stops being true in one place: the gate's copy of the seat plan is a few minutes old, so two travellers who arrive in the same minute can still both get through.

This change does not test a pull request against the newest main in general, and it does not stop a person who merges by hand on GitHub. It checks this one kind of clash.
