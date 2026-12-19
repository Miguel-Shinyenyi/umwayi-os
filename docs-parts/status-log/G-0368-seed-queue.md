date: 2026-12-20
pr: none
what: The open task rows of a seeded queue go through goal next, ten a slice, after the main goal and before Boot.
tests: tests/test_g0368_seed_queue.py

The owner asked that the seed push the current queued tasks through goal creation too, once the helpers hold the context and the code map and the main goal has gone through main goal creation. The one path that already turns a queue row into a goal is `goal next`, so that is the path used. No second mechanism was built. The seed leaves a marker when it placed the queue file or a changed main goal. The next slice, after the main goal step and before Boot, starts `goal next` up to ten times, oldest open task row first, within the day's cap and a third of the slice. The row each start planned from is recorded by id and the sha256 of its title, the marker stays while rows remain and goes when `goal next` has no row left, and a fault prints one line and keeps the marker. The owner's file `queue.md` is only read. Plans wait for the panel, which `self` does not seat yet (Q-0941).
