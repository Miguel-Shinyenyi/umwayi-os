section: Modal deploy
title: The open task rows of a seeded queue go through goal next, ten a slice
number: 566

- After the main goal push, the next slice starts `goal next` up to ten times, oldest open task row first, each a planning goal made from one row. This is the one path that already turns a queue row into a goal. No tree grow runs for rows and no `agree` of the owner is waited on: the plans wait for the panel as every plan does. Rows that ask the owner to decide, rows of another module and rows already in work are passed over by `goal next` itself.
- `goal next` chooses the row. The record `.umwayi/queue-pushed.json` (row id and the sha256 of the title) counts what was pushed and decides what remains. A changed title counts as remaining again, but `goal next` may still pass the row over, because a goal of it is in work or was refused; the slice stops at the first row it already pushed.
- The starts are bounded by the day's cap (20 UU of plan budget each, none when the spent amount is unknown), by a third of the slice and by ten. The marker stays while rows remain. Each start spends helper allowance and plan budget. Unverified on Modal.
- The seed asks for the push when it placed `queue.md` or a changed main goal. A queue that was already on the project and a main goal that did not change ask for nothing.
- `self` has no panel in `deploy/projects.json` (Q-0941), so the plans these starts make wait until the panel is seated.
