section: Modal deploy
title: A seeded main goal goes through a grow pass, and the queue rows through goal next (G-0367, G-0368)
number: 570

- A changed `main-goal.md` written by the seed is marked and pushed by the next slice: the helpers are warmed (context and code map, one session each), then one grow pass makes the vetted tree. This is the grow step of main goal creation. The talk with the panel stays the owner's step on their machine, and its result is what the seed carries.
- It needs a guide and two judges seated for the project. `self` now has a `panel` in `deploy/projects.json` (PR 523, Q-0941). A project that seats none prints one line and keeps the marker.
- The grow pass costs helper allowance (the guide and two judges), not umwayi units. Unverified on Modal.

- After the main goal push, the next slice starts `goal next` up to ten times, oldest open task row first, each a planning goal made from one row. This is the one path that already turns a queue row into a goal. No tree grow runs for rows and no `agree` of the owner is waited on: the plans wait for the panel as every plan does. Rows that ask the owner to decide, rows of another module and rows already in work are passed over by `goal next` itself.
- `goal next` chooses the row. The record `.umwayi/queue-pushed.json` (row id and the sha256 of the title) counts what was pushed and decides what remains. A changed title counts as remaining again, but `goal next` may still pass the row over, because a goal of it is in work or was refused; the slice stops at the first row it already pushed.
- The starts are bounded by the day's cap (20 UU of plan budget each, none when the spent amount is unknown), by a third of the slice and by ten. The marker stays while rows remain. Each start spends helper allowance and plan budget. Unverified on Modal.
- The seed asks for the push when it placed `queue.md` or a changed main goal. A queue that was already on the project and a main goal that did not change ask for nothing.
- `self` now seats a panel in `deploy/projects.json` (PR 523, Q-0941), with `panel_after 3`, so these plans are voted on as shadow rows first.
