date: 2026-12-14
pr: 416
what: one pull request is open at a time, umwayi's and the outside builder's together: goal publish waits while one from outside is open, and the limit in umwayi.json is 1
tests: `tests/test_one_pull_request_at_a_time.py` (4), `tests/goal/test_open_limit.py` (8 new).

On 2026-12-14 four pull requests were open on this repository at once: two that umwayi had opened and two from the outside builder. The rule until then let umwayi keep two of its own open and did not count one from outside at all. It was meant to make things faster and did the opposite. Each time one of the four merged, main moved under the other three, and each of those needed main merged in and its whole CI run again. Twice, two of them had taken the same known limit number.

It is like a single lane bridge. Letting four cars on from both ends does not get four cars across sooner: they meet in the middle and each has to back up. One car at a time gets everyone across faster. The picture stops being true in one place: umwayi does not stand still while it waits. It goes on building, and the finished work waits in review until the bridge is free.

This change does not hold a lock between reading the list of open pull requests and opening one, and it does not stop a person who opens a second by hand.
