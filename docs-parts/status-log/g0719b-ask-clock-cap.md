date: 2026-12-28
pr: 589
what: G-0719b (G-0413 notes 2 and 3). One ask clock pause counts for at most 24 h (`askclock.MAX_PAUSE_S`); the start says when the cap bites; the slice end line says `Ask clock: paused N h` (minutes under an hour). Test pin: the seed rewrite never touches the owner copy and only the four prefix keys.
tests: `tests/test_g0718c_ask_clock.py`, `tests/test_g0350a_personal_files.py`, `tests/test_g0644_unanswered_ask.py`, `tests/test_g0715k_seed_cost.py`.
