date: 2026-12-18
pr: none
what: the seats are wired into the one helper run, and a user answers the route switches of their own projects
tests: python3 -m unittest tests.test_g0318_seat_wiring tests.test_g0316_seats tests.test_muse_try_08_routes

The seats were built last time and nothing called them. This change puts them to work in one place. Every helper run of the deploy side goes through `shadow._agent_run`, which now asks the seat wire who holds the seat of the named helper, runs that one, and tells the switch how the run ended. A helper that reaches its limit is replaced for the next run, Claude Code never moves, a broken routes file runs the named helper as before and says so, and a run with a user's text never seats a free route. No owner file is touched.

The second part is for people. A route switch can be seen and answered by the user whose project it belongs to. Two new routes list the waiting switches of a project and take one word, agree or disagree. A user reaches only their own projects. The admin reaches any project, and that read is audited the same way every other admin read of a user's folder is. The project page shows a small block when a switch waits, and the admin page shows the switches of umwayi-os.

Picture a rota on a noticeboard. When one person on the rota calls in tired, the foreman puts a rested person in their place and pins a note. The note goes to the owner of the job and to the manager, and each may tick a box saying they agree. The job never waits for the ticks.

The tests use fake helpers, a fake clock and the real account store. They cover a swap on a known limit, the next run using the new route, Claude Code fixed, a bad routes file, a user text run, a user who answers only their own project, the admin who answers any project, a fixed set of answers, the cross site rules, the rate limit and the page. Builder runs are not seated yet; the limits part says why.
